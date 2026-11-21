"""GET /leaderboard and the /me ranks. Plain psycopg 3 SQL, no ORM.

Windows: day = service_day_start(now), week = week_start(now), all = unbounded; the upper
bound is always now. Bounds come only from app.core.servicetime (invariant 6), and now only
from get_feed().now() (invariant 1), passed in by the router.

Metrics:
- coins: sum(coin_ledger.delta) with ts in the window (a ledger sum, never catches x tier);
- cars: count(distinct car_label) of accepted catches with server_ts in the window.

Ordering (deterministic): score desc, then the earliest event time at which the user's
running total within the window equals their final score, then user_id. Users whose score
is not positive are unranked (contract: me.rank is null at 0) and never appear in entries.

Cache: only the top 50 per (window, metric) is cached, for 30 s of feed time. The caller's
row is computed fresh on every request and is never stored in or read from the cache.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Literal

import psycopg
from psycopg.rows import dict_row

from app.core.servicetime import service_day_start, week_start
from app.read.queries import iso_z

Window = Literal["day", "week", "all"]
Metric = Literal["coins", "cars"]

TOP_N = 50
CACHE_TTL = timedelta(seconds=30)

# One row per scoring event: (user_id, ts, inc). %(start)s null means no lower bound.
_EVENTS = {
    "coins": """
        select l.user_id, l.ts, l.delta as inc
          from coin_ledger l
         where l.ts <= %(now)s
           and (%(start)s::timestamptz is null or l.ts >= %(start)s)
    """,
    # A car counts once, at the caller's first accepted catch of it inside the window.
    "cars": """
        select c.user_id, min(c.server_ts) as ts, 1 as inc
          from catches c
         where c.verdict = 'accepted'
           and c.server_ts <= %(now)s
           and (%(start)s::timestamptz is null or c.server_ts >= %(start)s)
         group by c.user_id, c.car_label
    """,
}

# The default window frame with ORDER BY is RANGE ... CURRENT ROW, so events sharing a ts
# (a catch row and its discovery row) are summed together before comparing to the score.
_RANKED = """
with events as ({events}),
running as (
    select user_id, ts, sum(inc) over (partition by user_id order by ts) as running
      from events
),
totals as (
    select user_id, sum(inc) as score from events group by user_id
),
reached as (
    select t.user_id, t.score, min(r.ts) as reached_at
      from totals t
      join running r on r.user_id = t.user_id and r.running = t.score
     group by t.user_id, t.score
),
ranked as (
    select r.user_id, r.score,
           row_number() over (order by r.score desc, r.reached_at, r.user_id) as rank
      from reached r
     where r.score > 0
)
"""

_TOP_SQL = {
    metric: _RANKED.format(events=events)
    + """
select k.rank::int as rank, k.user_id, u.handle, k.score::int as score
  from ranked k
  join users u on u.id = k.user_id
 where k.rank <= %(limit)s
 order by k.rank
"""
    for metric, events in _EVENTS.items()
}

_ME_SQL = {
    metric: _RANKED.format(events=events)
    + """
select k.rank::int as rank, u.id as user_id, u.handle,
       coalesce(t.score, 0)::int as score
  from users u
  left join ranked k on k.user_id = u.id
  left join totals t on t.user_id = u.id
 where u.id = %(user_id)s
"""
    for metric, events in _EVENTS.items()
}

# (window, metric) -> (computed_at, window_start, top). Feed time, not wall time.
_cache: dict[tuple[str, str], tuple[datetime, datetime | None, list[dict]]] = {}


def clear_cache() -> None:
    """Drop every cached top list. tests/read/conftest.py calls this between tests."""
    _cache.clear()


def window_start(window: Window, now: datetime) -> datetime | None:
    """UTC lower bound of the window, from servicetime only."""
    if window == "day":
        return service_day_start(now).astimezone(UTC)
    if window == "week":
        return week_start(now).astimezone(UTC)
    return None


async def _top(
    conn: psycopg.AsyncConnection, window: Window, metric: Metric, now: datetime
) -> list[dict]:
    start = window_start(window, now)
    hit = _cache.get((window, metric))
    if hit is not None:
        computed_at, cached_start, top = hit
        # 0 <= age guards a clock that moved backwards (replay, tests); the start check
        # drops a list computed before a service-day or week boundary.
        if cached_start == start and timedelta(0) <= now - computed_at < CACHE_TTL:
            return top
    async with conn.cursor(row_factory=dict_row) as cur:
        await cur.execute(_TOP_SQL[metric], {"now": now, "start": start, "limit": TOP_N})
        top = [dict(r) for r in await cur.fetchall()]
    _cache[(window, metric)] = (now, start, top)
    return top


async def caller_row(
    conn: psycopg.AsyncConnection, user_id: int, window: Window, metric: Metric, now: datetime
) -> dict | None:
    """The caller's {rank, user_id, handle, score}, always computed fresh, never cached.
    rank is None when the score is 0. None if the user does not exist."""
    async with conn.cursor(row_factory=dict_row) as cur:
        await cur.execute(
            _ME_SQL[metric],
            {"now": now, "start": window_start(window, now), "user_id": user_id},
        )
        row = await cur.fetchone()
    return dict(row) if row is not None else None


async def leaderboard(
    conn: psycopg.AsyncConnection, user_id: int, window: Window, metric: Metric, now: datetime
) -> dict | None:
    """The leaderboard_day_coins.json shape. None if the caller does not exist."""
    me = await caller_row(conn, user_id, window, metric, now)
    if me is None:
        return None
    top = await _top(conn, window, metric, now)
    return {
        "window": window,
        "metric": metric,
        "window_start": iso_z(window_start(window, now)),
        "entries": [dict(e) for e in top],  # copies: callers never mutate the cache
        "me": me,
    }


async def coin_ranks(conn: psycopg.AsyncConnection, user_id: int, now: datetime) -> dict:
    """rank_day, rank_week, rank_all (coins metric) for /me. Bypasses the cache."""
    ranks = {}
    for window in ("day", "week", "all"):
        row = await caller_row(conn, user_id, window, "coins", now)
        ranks[f"rank_{window}"] = row["rank"] if row else None
    return ranks
