import numpy as np

from pulse.db import connect
from pulse.training import MIN_BUCKETS, dataset, features


def test_real_training_data():
    with connect() as db:
        data = dataset(db)
        assert len(data) >= MIN_BUCKETS and data.index.is_monotonic_increasing
        assert np.isfinite(features(data)).all().all()
        assert (data.iloc[:, 1:6].sum(axis=1) == data.volume).all()
        result = db.execute("""SELECT model_version,count(*),min(bucket),max(bucket),
                    count(*) FILTER(WHERE score>cutoff) FROM scores
                    GROUP BY model_version ORDER BY model_version DESC LIMIT 1""").fetchone()
        assert result and result[1] > 0
        print("Scored windows", *result)
