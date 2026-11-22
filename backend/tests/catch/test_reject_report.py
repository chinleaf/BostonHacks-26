"""B7a: the read-only reject report, against B4's test DB with every value seeded by hand."""

from __future__ import annotations

import uuid
from datetime import timedelta

import psycopg
import pytest

from app.catch import reject_report as rr
from tests.catch.fakes import NOW

SEC = timedelta(seconds=1)


def add_catch(db, user_id, *, verdict="rejected", reason=None, min_distance_m=None,
              accuracy_m=20.0, age_s=60.0, server_ts=None, train_here=None):
    server_ts = server_ts or NOW
    db.conn.execute(
        """
        insert into catches (user_id, car_label, idempotency_key, lat, lon, accuracy_m, fix_ts,
                             server_ts, verdict, reason, min_distance_m, train_here,
                             nearest_station_id)
        values (%s, '1704', %s, 42.0, -71.0, %s, %s, %s, %s, %s, %s, %s, %s)
        """,
        (user_id, uuid.uuid4(), accuracy_m, server_ts - age_s * SEC, server_ts, verdict,
         reason, min_distance_m, train_here, None if train_here is None else "S0"),
    )


@pytest.fixture
def seeded(db):
    """Part 5's rows: 10 TOO_FAR, 2 STALE_LOCATION, 3 accepted, 2 UNKNOWN_CAR (+1 probe)."""
    u = db.user_id
    for i in range(1, 11):  # min_distance 100..1000, accuracy 10..100, fix age 30..300 s
        add_catch(db, u, reason="TOO_FAR", min_distance_m=100.0 * i, accuracy_m=10.0 * i,
                  age_s=30.0 * i, server_ts=NOW + i * SEC)
    add_catch(db, u, reason="STALE_LOCATION", min_distance_m=50.0, age_s=11 * 60)
    add_catch(db, u, reason="STALE_LOCATION", min_distance_m=50.0, age_s=-2 * 60)
    for d in (0.0, 300.0, 900.0):
        add_catch(db, u, verdict="accepted", min_distance_m=d)
    add_catch(db, u, reason="UNKNOWN_CAR", train_here=True)
    add_catch(db, u, reason="UNKNOWN_CAR", train_here=False)
    probe_id, _ = db.add_user("probe")
    add_catch(db, probe_id, reason="TOO_FAR", min_distance_m=150.0)
    return db


@pytest.fixture
def report(catch_db_url):
    def run(hours=None, exclude=()):
        with rr.connect(catch_db_url) as conn:
            return rr.build_report(conn, hours, list(exclude))
    return run


# 1 -------------------------------------------------------------------------------------------
def test_counts_by_verdict_and_reason(seeded, report):
    rep = report()
    assert rep["verdicts"] == {"accepted": 3, "rejected": 15}
    assert rep["reasons"] == {
        "UNKNOWN_CAR": 2, "FEED_STALE": 0, "NOT_RUNNING": 0, "STALE_LOCATION": 2,
        "TOO_FAR": 11, "SAME_TRAIN": 0, "DUPLICATE": 0, "TOO_FAST": 0,
    }
    assert list(rep["per_reason"]) == ["UNKNOWN_CAR", "STALE_LOCATION", "TOO_FAR"]
    assert rep["per_reason"]["TOO_FAR"]["count"] == 11
    assert rep["header"]["rows"] == 18


# 2 -------------------------------------------------------------------------------------------
def test_too_far_percentiles_are_observed_values(seeded, report):
    s = report(exclude=["probe"])["per_reason"]["TOO_FAR"]
    assert (s["min_distance_p10"], s["min_distance_p50"], s["min_distance_p90"]) == (
        100.0, 500.0, 900.0,
    )
    assert s["min_distance_null"] == 0
    assert (s["accuracy_p50"], s["accuracy_p90"]) == (50.0, 90.0)
    assert (s["fix_age_s_p50"], s["fix_age_s_p90"]) == (150.0, 270.0)
    assert s["train_here_share"] == 0.0


# 3 -------------------------------------------------------------------------------------------
def test_too_far_histogram_buckets(seeded, report):
    h = report(exclude=["probe"])["too_far_histogram"]
    assert h["buckets"] == {"<=R": 4, "R-1.5R": 2, "1.5R-2R": 2, "2R-3R": 2, ">3R": 0}
    assert (h["cap_m"], h["cap_bucket"]) == (800.0, "1.5R-2R")


# 4 -------------------------------------------------------------------------------------------
def test_accepted_over_radius(seeded, report):
    a = report()["accepted_distances"]
    assert a == {"count": 3, "min_distance_p50": 300.0, "min_distance_p90": 900.0,
                 "min_distance_max": 900.0, "over_radius": 1}


# 5 -------------------------------------------------------------------------------------------
def test_train_here_share(seeded, report):
    assert report()["per_reason"]["UNKNOWN_CAR"]["train_here_share"] == 0.5


def test_stale_histogram(seeded, report):
    st = report()["stale_fixes"]
    assert st == {"count": 2, "buckets": {"0-10 min": 1, "10-15 min": 1, "15-30 min": 0,
                                          ">30 min": 0}}


# 6 -------------------------------------------------------------------------------------------
def test_exclude_handle_drops_probe(seeded, report):
    full, without = report(), report(exclude=["probe"])
    assert full["reasons"]["TOO_FAR"] - without["reasons"]["TOO_FAR"] == 1
    assert without["header"]["excluded"] == 1 and full["header"]["excluded"] == 0
    assert without["header"]["rows"] == full["header"]["rows"] - 1


# 7 -------------------------------------------------------------------------------------------
def test_hours_window_is_anchored_to_newest_catch(seeded, report):
    add_catch(seeded, seeded.user_id, reason="TOO_FAR", min_distance_m=5000.0,
              server_ts=NOW - timedelta(hours=3))
    assert report()["reasons"]["TOO_FAR"] == 12
    rep = report(hours=2)
    assert rep["reasons"]["TOO_FAR"] == 11
    assert rep["header"]["anchor_server_ts"] == (NOW + 10 * SEC).isoformat()


# 8 -------------------------------------------------------------------------------------------
def test_connection_is_read_only(seeded, catch_db_url):
    with rr.connect(catch_db_url) as conn, pytest.raises(psycopg.errors.ReadOnlySqlTransaction):
        conn.execute("insert into users (auth_sub, handle) values ('dev:x', 'nope')")


# 9 -------------------------------------------------------------------------------------------
def test_empty_database_prints_none_everywhere(db, catch_db_url, capsys):
    assert rr.main(["--database-url", catch_db_url]) == 0
    out = capsys.readouterr().out
    assert out.count("(none)") == 6  # every section but the header
    assert "RADIUS_M" in out
    assert rr.main(["--database-url", catch_db_url, "--csv"]) == 0
    csv_out = capsys.readouterr().out
    assert csv_out.startswith("section,key,metric,value\n")
    assert csv_out.count(",(none),") == 6


def test_cli_needs_a_database_url(monkeypatch, capsys):
    monkeypatch.delenv("DATABASE_URL", raising=False)
    assert rr.main([]) == 2


def test_text_and_csv_render_seeded_report(seeded, catch_db_url, capsys):
    assert rr.main(["--database-url", catch_db_url]) == 0
    out = capsys.readouterr().out
    assert "(none)" in out  # TOO_FAST has no rows
    assert "falls in bucket 1.5R-2R" in out
    assert "tdex_test" in out and "tdex@" not in out  # database name, never credentials
