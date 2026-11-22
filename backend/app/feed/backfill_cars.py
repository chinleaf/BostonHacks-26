"""python -m app.feed.backfill_cars [--database-url URL]

One cars row for every car label ever observed. Idempotent. first_seen only ever moves
earlier (never later), and new rows are born common and provisional (A8); an existing car's tier is never touched.
Prints the database name only, never the URL.
"""

from __future__ import annotations

import argparse
import os
import sys

import psycopg
from psycopg.conninfo import conninfo_to_dict

from app.feed.stations import ROUTE_LINES


def _sql_literal(value: str) -> str:
    return "'" + value.replace("'", "''") + "'"


def line_case(column: str = "route_id") -> str:
    """CASE route_id -> line, generated from ROUTE_LINES (the one mapping)."""
    whens = " ".join(
        f"when {_sql_literal(route)} then {_sql_literal(line.value)}"
        for route, line in sorted(ROUTE_LINES.items())
    )
    return f"(case {column} {whens} end)"


def _per_label() -> str:
    case = line_case()
    return f"""
    select car_label, min(ts) as first_seen,
           (array_agg({case} order by ts) filter (where {case} is not null))[1] as line,
           count(distinct {case}) as n_lines
    from car_observations group by car_label
    """


def backfill_sql() -> str:
    return f"""
    with s as ({_per_label()}),
    upserted as (
      insert into cars (label, line, series, first_seen, tier, tier_provisional)
      select car_label, line, left(car_label, 2), first_seen, 'common', true
      from s where line is not null
      on conflict (label) do update set first_seen = least(cars.first_seen, excluded.first_seen)
        where excluded.first_seen < cars.first_seen
      returning (xmax = 0) as inserted
    )
    select count(*) filter (where inserted), count(*) filter (where not inserted) from upserted
    """


def backfill(conn: psycopg.Connection) -> dict:
    """Run the backfill on an open connection, in one transaction. Returns the counts."""
    with conn.transaction():
        stats = conn.execute(
            f"""
            with s as ({_per_label()})
            select count(*) filter (where line is null),
                   coalesce(array_agg(car_label order by car_label)
                            filter (where n_lines > 1), '{{}}')
            from s
            """
        ).fetchone()
        inserted, moved = conn.execute(backfill_sql()).fetchone()
    return {
        "inserted": inserted,
        "first_seen_moved": moved,
        "skipped_no_line": stats[0],
        "multi_line_labels": list(stats[1]),
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m app.feed.backfill_cars")
    parser.add_argument("--database-url", default=os.environ.get("DATABASE_URL", "").strip())
    args = parser.parse_args(argv)
    if not args.database_url:
        print("set DATABASE_URL or pass --database-url", file=sys.stderr)
        return 2
    print(f"backfill_cars: database {conninfo_to_dict(args.database_url).get('dbname')!r}")
    with psycopg.connect(args.database_url) as conn:
        r = backfill(conn)
    multi = r["multi_line_labels"]
    print(
        f"inserted={r['inserted']} first_seen_moved={r['first_seen_moved']} "
        f"skipped_no_line={r['skipped_no_line']} multi_line_labels={len(multi)}"
    )
    if multi:
        print(f"multi-line labels (kept the earliest line): {', '.join(multi)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
