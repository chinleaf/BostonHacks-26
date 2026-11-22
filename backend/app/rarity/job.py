"""Rarity job: python -m app.rarity.job [--database-url URL]

Every cars row gets a tier from its logged minutes:
- minutes on a service day = distinct date_trunc('minute', ts) values that day;
- M_c = minutes summed over the D service days that have any observation (D is global);
- line_mean = mean over the line's cars of M_c / D;
- smoothed_c = (M_c + K * line_mean) / (D + K), K = 1;
- rank within the line ascending by (smoothed, label): fewest minutes = rarest;
- rank 1 = Legendary (human decision); then rank*100 <= 5n Epic, <= 20n Rare, <= 50n
  Uncommon, else Common (integer math);
- tier_provisional = D < 7.
- late joiners (A8): log_start = min(ts) over car_observations with ts <= now. A car is a late
  joiner when first_seen > log_start + 1 h AND now - 24 h < first_seen <= now (a car first seen
  after `now` has not joined yet and ranks as before). Late joiners are not
  ranked, not counted in n or the line mean, and get Common. Cars present when the log began
  are never late joiners; after 24 h a late joiner ranks normally.

One clock (invariant 1): `now` is a parameter, never read here; no SQL now() either.
Service days come only from app.core.servicetime (invariant 6). Writes cars.tier,
tier_provisional and tier_computed_at only, never catches or coin_ledger (invariant 5).
"""

from __future__ import annotations

import argparse
import os
import sys
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from fractions import Fraction

import psycopg
from psycopg.conninfo import conninfo_to_dict

from app.core.servicetime import service_date, service_day_start
from app.core.types import Line, Tier

K = 1
PROVISIONAL_BELOW_DAYS = 7
LATE_JOIN_AFTER_START = timedelta(hours=1)
WARMUP = timedelta(hours=24)
_TIER_ORDER = (Tier.LEGENDARY, Tier.EPIC, Tier.RARE, Tier.UNCOMMON, Tier.COMMON)


def tier_for(rank: int, n: int) -> Tier:
    """Tier of the rank-th rarest car (1-based) out of n on its line."""
    if rank == 1:
        return Tier.LEGENDARY
    if rank * 100 <= 5 * n:
        return Tier.EPIC
    if rank * 100 <= 20 * n:
        return Tier.RARE
    if rank * 100 <= 50 * n:
        return Tier.UNCOMMON
    return Tier.COMMON


def service_days(min_ts: datetime, max_ts: datetime) -> list[tuple[date, datetime, datetime]]:
    """Half-open service days (service_date, start, next_start) covering [min_ts, max_ts]."""
    days = []
    start = service_day_start(min_ts)
    while start <= max_ts:
        nxt = service_day_start(start + timedelta(hours=27))  # next date even on DST days
        days.append((service_date(start), start, nxt))
        start = nxt
    return days


def late_joiners(
    cars: list[tuple[str, str, datetime]], log_start: datetime, now: datetime
) -> set[str]:
    """Labels of cars (label, line, first_seen) that joined the log late and recently."""
    return {
        label
        for label, _line, first_seen in cars
        if log_start + LATE_JOIN_AFTER_START < first_seen <= now and first_seen > now - WARMUP
    }


@dataclass
class Result:
    D: int
    provisional: bool
    tiers: dict[str, Tier]  # label -> tier
    minutes: dict[str, int]  # label -> M_c
    per_line: dict[str, Counter] = field(default_factory=dict)

    def lines(self) -> list[str]:
        out = [f"D={self.D} provisional={self.provisional} cars={len(self.tiers)}"]
        for line in Line:
            c = self.per_line.get(line.value, Counter())
            n = sum(c.values())
            counts = " ".join(f"{t.value}={c.get(t, 0)}" for t in _TIER_ORDER)
            out.append(f"{line.value} n={n} {counts}")
        return out


def compute(
    cars: list[tuple[str, str]],
    minutes: dict[str, int],
    D: int,
    warmup: frozenset[str] = frozenset(),
) -> Result:
    """Pure: tiers for cars [(label, line)] given M_c per label and D.

    Cars in `warmup` are Common and take no part in ranking, n or the line mean.
    """
    by_line: dict[str, list[str]] = defaultdict(list)
    for label, line in cars:
        by_line[line].append(label)
    tiers: dict[str, Tier] = {}
    per_line: dict[str, Counter] = {}
    for line, all_labels in by_line.items():
        labels = [lb for lb in all_labels if lb not in warmup]
        counts: Counter = Counter()
        n = len(labels)
        if n:
            line_mean = sum(Fraction(minutes.get(lb, 0), D) for lb in labels) / n
            smoothed = {lb: (minutes.get(lb, 0) + K * line_mean) / (D + K) for lb in labels}
            ranked = sorted(labels, key=lambda lb: (smoothed[lb], lb))
            for rank, lb in enumerate(ranked, start=1):
                t = tier_for(rank, n)
                tiers[lb] = t
                counts[t] += 1
        for lb in all_labels:
            if lb in warmup:
                tiers[lb] = Tier.COMMON
                counts[Tier.COMMON] += 1
        per_line[line] = counts
    return Result(
        D=D,
        provisional=D < PROVISIONAL_BELOW_DAYS,
        tiers=tiers,
        minutes={lb: minutes.get(lb, 0) for lb, _ in cars},
        per_line=per_line,
    )


_RANGE = "select min(ts), max(ts) from car_observations where ts <= %(now)s"

_MINUTES = """
with days(day, s, e) as (
  select * from unnest(%(days)s::date[], %(starts)s::timestamptz[], %(ends)s::timestamptz[])
)
select o.car_label, d.day, count(distinct date_trunc('minute', o.ts)) as minutes
from car_observations o join days d on o.ts >= d.s and o.ts < d.e
where o.ts <= %(now)s
group by o.car_label, d.day
"""

_UPDATE = """
update cars c set tier = u.tier, tier_provisional = u.prov, tier_computed_at = %(now)s
from unnest(%(labels)s::text[], %(tiers)s::text[], %(provs)s::bool[]) as u(label, tier, prov)
where c.label = u.label
"""


def run_job(conn: psycopg.Connection, now: datetime) -> Result | None:
    """Recompute every car's tier as of `now`, in one transaction. None if no observations."""
    if now.tzinfo is None:
        raise ValueError("now must be timezone-aware")
    with conn.transaction():
        lo, hi = conn.execute(_RANGE, {"now": now}).fetchone()
        if lo is None:
            return None
        days = service_days(lo, hi)
        rows = conn.execute(
            _MINUTES,
            {
                "now": now,
                "days": [d[0] for d in days],
                "starts": [d[1] for d in days],
                "ends": [d[2] for d in days],
            },
        ).fetchall()
        D = len({day for _, day, _ in rows})
        minutes: dict[str, int] = defaultdict(int)
        for label, _day, m in rows:
            minutes[label] += m
        car_rows = conn.execute("select label, line, first_seen from cars").fetchall()
        warmup = frozenset(late_joiners(car_rows, lo, now))
        result = compute([(r[0], r[1]) for r in car_rows], minutes, D, warmup)
        labels = sorted(result.tiers)
        conn.execute(
            _UPDATE,
            {
                "now": now,
                "labels": labels,
                "tiers": [result.tiers[lb].value for lb in labels],
                "provs": [result.provisional] * len(labels),
            },
        )
    return result


def run_job_once(conninfo: str, now: datetime) -> Result | None:
    """Open a short-lived connection, run the job, commit, close."""
    with psycopg.connect(conninfo, autocommit=False) as conn:
        return run_job(conn, now)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m app.rarity.job")
    parser.add_argument("--database-url", default=os.environ.get("DATABASE_URL", "").strip())
    args = parser.parse_args(argv)
    if not args.database_url:
        print("set DATABASE_URL or pass --database-url", file=sys.stderr)
        return 2
    from app.feed import get_feed  # the one clock

    print(f"rarity job: database {conninfo_to_dict(args.database_url).get('dbname')!r}")
    result = run_job_once(args.database_url, get_feed().now())
    if result is None:
        print("no observations")
        return 0
    for line in result.lines():
        print(line)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
