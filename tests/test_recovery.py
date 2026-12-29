from datetime import UTC, datetime, timedelta

from pulse.collector import archive_gap, expired_replay


def test_replay_horizon(tmp_path, capsys):
    now = datetime.now(UTC)
    old = {"ts": (now - timedelta(hours=3)).isoformat()}
    recent = {"ts": (now - timedelta(minutes=5)).isoformat()}
    assert expired_replay([old], 2)
    assert not expired_replay([old], 4)
    assert not expired_replay([recent, old], 2)
    checkpoint = tmp_path / "live-east.cursor"
    checkpoint.write_text("123")
    archive_gap(checkpoint, 123, "OutsideRetention")
    assert not checkpoint.exists()
    assert next(tmp_path.glob("live-east.gap-*")).read_text() == "123"
    assert "coverage_gap" in capsys.readouterr().out


def test_analytics_position():
    from pulse.analytics import batch_end, resume_position
    from pulse.db import connect

    with connect() as db, db.transaction(force_rollback=True):
        db.execute("CREATE TEMP TABLE events (n bigint PRIMARY KEY)")
        db.execute("CREATE TEMP TABLE pipeline (service text, detail jsonb)")
        db.execute("""INSERT INTO pipeline VALUES ('analytics','{"through":2147478941}')""")
        assert resume_position(db) == 0
        assert batch_end(db, 0) == 0
        assert batch_end(db, 2147478941) == 2147478941
        db.execute("INSERT INTO events VALUES (101), (102)")
        assert resume_position(db) == 100
        db.execute("INSERT INTO events SELECT generate_series(2147483648,2147489648)")
        assert batch_end(db, 2147478941) == 2147489647
        assert batch_end(db, 2147489647) == 2147489648
        assert batch_end(db, 2147489648) == 2147489648
        db.execute("""UPDATE pipeline SET detail='{"through":2147483648}'""")
        assert resume_position(db) == 2147483648
