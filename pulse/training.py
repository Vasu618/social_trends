"""Chronological evaluation on observed five-second activity only."""

import os
import tempfile
import time
from pathlib import Path

import mlflow
import mlflow.sklearn
import numpy as np
import pandas as pd
from sklearn.ensemble import IsolationForest

from pulse.collector import log
from pulse.db import connect, heartbeat, migrate

NAME = "observed-activity"
MIN_BUCKETS = 120
FEATURES = ["volume", "posts", "likes", "replies", "reposts", "follows", "deleted"]
REFIT = max(60, int(os.getenv("RETRAIN_SECONDS", "3600")))


def dataset(db):
    rows = db.execute("""SELECT bucket,volume,posts,likes,replies,reposts,follows,deleted
                  FROM activity ORDER BY bucket DESC LIMIT 17280""").fetchall()[::-1]
    df = pd.DataFrame(rows, columns=["bucket", *FEATURES]).set_index("bucket")
    if df.empty:
        return df
    breaks = df.index.to_series().diff().dt.total_seconds().ne(5)
    # Collection or replay can start partway through a bucket.
    df = df.loc[breaks[breaks].index[-1] :].iloc[1:].copy()
    return df


def features(data):
    x = data.drop(columns=["volume"]).div(data.volume, axis=0)
    x["log_volume"] = np.log1p(data.volume)
    return x


def robust(x, median, scale):
    return np.max(np.abs((x.to_numpy() - median) / scale), axis=1)


def train(df):
    if len(df) < MIN_BUCKETS:
        raise ValueError("insufficient contiguous observations")
    cut = int(len(df) * 0.8)
    x = features(df)
    tr, te = x.iloc[:cut], x.iloc[cut:]
    forest = IsolationForest(n_estimators=128, random_state=17).fit(tr)
    median = tr.median().to_numpy()
    scale = np.maximum(1.4826 * (tr - median).abs().median().to_numpy(), 1e-6)
    cutoff = float(np.quantile(-forest.score_samples(tr), 0.95))
    base_limit = float(np.quantile(robust(tr, median, scale), 0.95))
    score = -forest.score_samples(te)
    base = robust(te, median, scale)
    flags, refs = score > cutoff, base > base_limit
    metrics = {
        "forest_alert_rate": float(flags.mean()),
        "baseline_alert_rate": float(refs.mean()),
        "both_alert": int((flags & refs).sum()),
        "disagreements": int((flags != refs).sum()),
        "rank_correlation": float(
            pd.Series(score).corr(pd.Series(base), method="spearman")
        ),
        "mean_score": float(score.mean()),
        "threshold": cutoff,
        "baseline_threshold": base_limit,
    }
    with mlflow.start_run() as run:
        mlflow.log_params(
            {
                "train": len(tr),
                "holdout": len(te),
                "train_start": str(tr.index[0]),
                "test_start": str(te.index[0]),
                "end": str(te.index[-1]),
                "seed": 17,
                "trees": 128,
                "quantile": 0.95,
                "bucket_seconds": 5,
            }
        )
        mlflow.log_metrics(metrics)
        with tempfile.TemporaryDirectory() as tmp:
            df.to_csv(Path(tmp) / "observations.csv")
            te.assign(forest_score=score, baseline_score=base).to_csv(
                Path(tmp) / "holdout.csv"
            )
            mlflow.log_artifacts(tmp)
        mlflow.log_dict(
            {
                "median": median.tolist(),
                "scale": scale.tolist(),
                "columns": list(x),
                "cutoff": cutoff,
                "base_limit": base_limit,
            },
            "baseline.json",
        )
        info = mlflow.sklearn.log_model(
            forest,
            name="forest",
            registered_model_name=NAME,
            signature=mlflow.models.infer_signature(tr, forest.predict(tr)),
            serialization_format="skops",
            skops_trusted_types=["sklearn.tree._tree.Tree"],
            pip_requirements=[
                "scikit-learn==1.7.2",
                "numpy==2.2.6",
                "skops",
                "pandas==2.3.3",
            ],
        )
        version = int(info.registered_model_version)
        loaded = mlflow.sklearn.load_model(f"models:/{NAME}/{version}")
        np.testing.assert_allclose(-loaded.score_samples(te), score)
        log(
            "registry_verified",
            run=run.info.run_id,
            version=version,
            train=len(tr),
            test=len(te),
            start=str(tr.index[0]),
            test_start=str(te.index[0]),
            end=str(te.index[-1]),
            **metrics,
        )
    return loaded, version, median, scale, cutoff, base_limit


def infer(db, data, bundle):
    forest, version, median, scale, cutoff, base_limit = bundle
    x = features(data)
    scores = -forest.score_samples(x)
    baseline = robust(x, median, scale)
    with db.transaction():
        db.cursor().executemany(
            """INSERT INTO scores
            (bucket,model_version,score,cutoff,baseline,baseline_cutoff)
            VALUES(%s,%s,%s,%s,%s,%s) ON CONFLICT DO NOTHING""",
            [
                (t.to_pydatetime(), version, float(s), cutoff, float(b), base_limit)
                for t, s, b in zip(x.index, scores, baseline)
            ],
        )
        heartbeat(
            db, "model", version=version, through=str(x.index[-1]), status="scoring"
        )


def run():
    migrate()
    mlflow.set_tracking_uri(os.getenv("MLFLOW_TRACKING_URI", "http://127.0.0.1:15001"))
    mlflow.set_experiment("Bluesky observed activity")
    bundle, due, last = None, 0, None
    with connect() as db:
        while True:
            data = dataset(db)
            if time.monotonic() >= due and len(data) >= MIN_BUCKETS:
                bundle = train(data)
                due = time.monotonic() + REFIT
                # Only held-out and future intervals can be scored.
                last = data.index[int(0.8 * len(data)) - 1]
            if bundle is None:
                heartbeat(
                    db,
                    "model",
                    status="insufficient history",
                    have=len(data),
                    need=MIN_BUCKETS,
                )
            elif not data.empty and data.index[-1] > last:
                infer(db, data.loc[data.index > last], bundle)
                last = data.index[-1]
            time.sleep(5)


if __name__ == "__main__":
    run()
