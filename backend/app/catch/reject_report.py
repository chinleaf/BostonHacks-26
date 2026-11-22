"""Reject report for the B7 threshold review: python -m app.catch.reject_report

    python -m app.catch.reject_report [--database-url URL] [--hours N]
                                      [--exclude-handle H ...] [--csv]

Shows how real catch attempts were judged, so the humans can pick B7b's thresholds: rejects
grouped by reason (distance, GPS accuracy, fix age), TOO_FAR near misses against RADIUS_M,
how far station-rule accepts were from the train, stale-fix ages and TOO_FAST accuracy.

Read-only, enforced: the connection runs with default_transaction_read_only=on, so it can't
write even by mistake. No clock (invariant 1): --hours is anchored to the newest catch's
server_ts, never to "now". All aggregation is SQL; percentiles use percentile_disc, so every
number printed is an observed value. Prints the database host and name, never the password.

min_distance_m is the distance from the fix to the NEAREST observation of the car's train in
the window (verify.py), not to the matched one, and the radius applies per observation with
the fix's accuracy, so a TOO_FAR row can show min_distance_m <= RADIUS_M.
"""

from __future__ import annotations

import argparse
import csv
import os
import sys
from datetime import timedelta
from typing import Any

import psycopg

from app.catch import thresholds as T
from app.core.types import ReasonCode

CONTEXT_REASONS = ("UNKNOWN_CAR", "NOT_RUNNING", "TOO_FAR")
TOO_FAR_BUCKETS = (("<=R", None, 1.0), ("R-1.5R", 1.0, 1.5), ("1.5R-2R", 1.5, 2.0),
                   ("2R-3R", 2.0, 3.0), (">3R", 3.0, None))
STALE_BUCKETS = (("0-10 min", None, 600), ("10-15 min", 600, 900), ("15-30 min", 900, 1800),
                 (">30 min", 1800, None))

# Rows in the window (anchored to the newest server_ts), minus excluded handles.
_BASE = """
with anchor as (select max(server_ts) as t from catches),
windowed as (
  select c.*, u.handle, extract(epoch from c.server_ts - c.fix_ts)::float8 as age_s
  from catches c join users u on u.id = c.user_id
  where %(hours)s::float8 is null
     or c.server_ts >= (select t from anchor) - make_interval(secs => %(hours)s::float8 * 3600)
),
base as (select * from windowed where not (handle = any(%(exclude)s::text[])))
"""


def connect(url: str) -> psycopg.Connection:
    """A sync connection that cannot write."""
    return psycopg.connect(url, options="-c default_transaction_read_only=on")


def _thresholds() -> dict[str, Any]:
    names = ("RADIUS_M", "ACCURACY_MULT", "WINDOW_BEFORE_FIX", "FIX_MAX_AGE", "RIDE_WINDOW",
             "MAX_SPEED_MPS", "FEED_MAX_AGE_S", "STATION_HOPS")
    out = {}
    for n in names:
        v = getattr(T, n)
        out[n] = f"{v.total_seconds():g}s" if isinstance(v, timedelta) else v
    return out


def _bucket_sql(column: str, buckets, scale: float) -> str:
    parts = []
    for _label, lo, hi in buckets:
        cond = [f"{column} is not null"]
        if lo is not None:
            cond.append(f"{column} > {lo * scale!r}")
        if hi is not None:
            cond.append(f"{column} <= {hi * scale!r}")
        parts.append(f"count(*) filter (where {' and '.join(cond)})")
    return ", ".join(parts)


def _one(conn, sql: str, params: dict) -> tuple:
    return conn.execute(_BASE + sql, params).fetchone()


def build_report(conn: psycopg.Connection, hours: float | None = None,
                 exclude: list[str] | tuple[str, ...] = ()) -> dict:
    """The whole report as plain data. Pure SQL reads; no clock, no writes."""
    p = {"hours": hours, "exclude": list(exclude)}
    R = T.RADIUS_M
    in_window, rows, anchor = _one(
        conn, "select (select count(*) from windowed), (select count(*) from base),"
              " (select t from anchor)", p)

    verdicts = dict(conn.execute(
        _BASE + "select verdict, count(*) from base group by verdict", p).fetchall())
    by_reason = dict(conn.execute(
        _BASE + "select reason, count(*) from base where verdict = 'rejected' group by reason",
        p).fetchall())

    per_reason: dict[str, dict] = {}
    for r in conn.execute(_BASE + """
        select reason, count(*),
               percentile_disc(0.1) within group (order by min_distance_m),
               percentile_disc(0.5) within group (order by min_distance_m),
               percentile_disc(0.9) within group (order by min_distance_m),
               count(*) filter (where min_distance_m is null),
               percentile_disc(0.5) within group (order by accuracy_m),
               percentile_disc(0.9) within group (order by accuracy_m),
               percentile_disc(0.5) within group (order by age_s),
               percentile_disc(0.9) within group (order by age_s),
               count(*) filter (where train_here)
        from base where verdict = 'rejected' group by reason
        """, p).fetchall():
        stats = dict(zip(("count", "min_distance_p10", "min_distance_p50", "min_distance_p90",
                          "min_distance_null", "accuracy_p50", "accuracy_p90", "fix_age_s_p50",
                          "fix_age_s_p90"), r[1:10], strict=True))
        if r[0] in CONTEXT_REASONS:
            stats["train_here_share"] = r[10] / r[1]
        per_reason[r[0]] = stats
    # ReasonCode order first; anything unexpected is kept (appended), never silently dropped.
    ordered = {c.value: per_reason[c.value] for c in ReasonCode if c.value in per_reason}
    ordered.update({k: v for k, v in per_reason.items() if k not in ordered})
    per_reason = ordered

    hist = _one(conn, f"select {_bucket_sql('min_distance_m', TOO_FAR_BUCKETS, R)},"
                      " count(*) filter (where min_distance_m is null)"
                      " from base where reason = 'TOO_FAR'", p)
    cap = T.ACCURACY_MULT * R
    cap_bucket = next(lbl for lbl, lo, hi in TOO_FAR_BUCKETS
                      if (lo is None or cap > lo * R) and (hi is None or cap <= hi * R))

    acc = _one(conn, f"""
        select count(*),
               percentile_disc(0.5) within group (order by min_distance_m),
               percentile_disc(0.9) within group (order by min_distance_m),
               max(min_distance_m),
               count(*) filter (where min_distance_m > {R!r})
        from base where verdict = 'accepted'""", p)
    stale = _one(conn, f"select count(*), {_bucket_sql('age_s', STALE_BUCKETS, 1.0)}"
                       " from base where reason = 'STALE_LOCATION'", p)
    fast = _one(conn, """
        select count(*), percentile_disc(0.5) within group (order by accuracy_m), max(accuracy_m)
        from base where reason = 'TOO_FAST'""", p)

    return {
        "header": {
            "database": f"{conn.info.host}:{conn.info.port}/{conn.info.dbname}",
            "window_hours": hours,
            "anchor_server_ts": anchor.isoformat() if anchor else None,
            "rows": rows,
            "excluded": in_window - rows,
            "thresholds": _thresholds(),
        },
        "verdicts": {"accepted": verdicts.get("accepted", 0),
                     "rejected": verdicts.get("rejected", 0)},
        "reasons": {c.value: by_reason.get(c.value, 0) for c in ReasonCode},
        "per_reason": per_reason,
        "too_far_histogram": {
            "count": sum(hist[:5]) + hist[5],
            "buckets": dict(zip((b[0] for b in TOO_FAR_BUCKETS), hist[:5], strict=True)),
            "min_distance_null": hist[5],
            "cap_m": cap,
            "cap_bucket": cap_bucket,
        },
        "accepted_distances": {
            "count": acc[0], "min_distance_p50": acc[1], "min_distance_p90": acc[2],
            "min_distance_max": acc[3], "over_radius": acc[4],
        },
        "stale_fixes": {
            "count": stale[0],
            "buckets": dict(zip((b[0] for b in STALE_BUCKETS), stale[1:], strict=True)),
        },
        "too_fast": {"count": fast[0], "accuracy_p50": fast[1], "accuracy_max": fast[2]},
    }


# --- output ----------------------------------------------------------------------------------


def _fmt(v: Any) -> str:
    if v is None:
        return "-"
    if isinstance(v, float):
        return f"{v:.1f}"
    return str(v)


def _sections(rep: dict) -> list[tuple[str, list[tuple[str, str, Any]] | None, list[str]]]:
    """(title, rows of (key, metric, value) or None for '(none)', notes) per section."""
    h = rep["header"]
    header = [("database", "", h["database"]),
              ("window", "hours", "all" if h["window_hours"] is None else h["window_hours"]),
              ("window", "anchor_server_ts", h["anchor_server_ts"]),
              ("window", "rows", h["rows"]), ("window", "excluded", h["excluded"])]
    header += [("threshold", k, v) for k, v in h["thresholds"].items()]

    verdicts = [("verdict", k, v) for k, v in rep["verdicts"].items()]
    verdicts += [("reason", k, v) for k, v in rep["reasons"].items()]
    if not h["rows"]:
        verdicts = None

    per = [(reason, m, v) for reason, s in rep["per_reason"].items() for m, v in s.items()]

    tf = rep["too_far_histogram"]
    hist = [("TOO_FAR", b, n) for b, n in tf["buckets"].items()]
    hist.append(("TOO_FAR", "min_distance_null", tf["min_distance_null"]))
    hist_notes = [(f"RADIUS_M = {T.RADIUS_M:g} m; the {tf['cap_m']:g} m cap "
                  f"(ACCURACY_MULT x RADIUS_M) falls in bucket {tf['cap_bucket']}."),
                  ("<=R rows can still be TOO_FAR: min_distance_m is to the nearest observation "
                  "in the window, while the radius applies per observation and per fix accuracy.")]

    a = rep["accepted_distances"]
    acc = [("accepted", k, v) for k, v in a.items()]
    acc_notes = [(f"over_radius = accepted with min_distance_m > RADIUS_M ({T.RADIUS_M:g} m), "
                 f"i.e. through the +/-{T.STATION_HOPS}-stop station rule.")]

    st = rep["stale_fixes"]
    stale = [("STALE_LOCATION", b, n) for b, n in st["buckets"].items()]
    stale_notes = ["0-10 min holds only future-dated fixes (older than FIX_MAX_AGE otherwise)."]

    tfst = rep["too_fast"]
    fast = [("TOO_FAST", k, v) for k, v in tfst.items()]

    return [
        ("1. Header", header, []),
        ("2. Verdicts", verdicts, []),
        ("3. Per reason (rejects)", per or None, []),
        ("4. TOO_FAR near misses (min_distance_m vs RADIUS_M)", hist if tf["count"] else None,
         hist_notes),
        ("5. Accepted distances", acc if a["count"] else None, acc_notes),
        ("6. Stale fixes (fix age)", stale if st["count"] else None, stale_notes),
        ("7. Speed (TOO_FAST)", fast if tfst["count"] else None, []),
    ]


def render_text(rep: dict) -> str:
    out = []
    for title, rows, notes in _sections(rep):
        out.append(title)
        if rows is None:
            out.append("  (none)")
        else:
            for key, metric, value in rows:
                out.append(f"  {key:<16} {metric:<20} {_fmt(value):>14}")
            out += [f"  note: {n}" for n in notes]
        out.append("")
    return "\n".join(out)


def write_csv(rep: dict, stream) -> None:
    w = csv.writer(stream, lineterminator="\n")
    w.writerow(["section", "key", "metric", "value"])
    for title, rows, _notes in _sections(rep):
        if rows is None:
            w.writerow([title, "(none)", "", ""])
            continue
        for key, metric, value in rows:
            w.writerow([title, key, metric, "" if value is None else value])


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m app.catch.reject_report")
    parser.add_argument("--database-url", default=os.environ.get("DATABASE_URL", "").strip())
    parser.add_argument("--hours", type=float, default=None,
                        help="only the last N hours before the newest catch (default: all)")
    parser.add_argument("--exclude-handle", action="append", default=[], metavar="H",
                        help="drop this user's catches (repeatable), e.g. a probe account")
    parser.add_argument("--csv", action="store_true", help="one tidy CSV instead of text")
    args = parser.parse_args(argv)
    if not args.database_url:
        print("set DATABASE_URL or pass --database-url", file=sys.stderr)
        return 2
    with connect(args.database_url) as conn:
        rep = build_report(conn, args.hours, args.exclude_handle)
    if args.csv:
        write_csv(rep, sys.stdout)
    else:
        print(render_text(rep))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
