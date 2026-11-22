from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest

from app.feed import backfill_cars
from app.feed.stream import ObsRow
from app.feed.writer import write_rows

T0 = datetime(2026, 11, 21, 21, 0, 0, tzinfo=UTC)
M = timedelta(minutes=1)

ORPHANS = """
select o.car_label from (select distinct car_label from car_observations) o
left join cars c on c.label = o.car_label where c.label is null order by 1
"""


def row(label: str, route: str | None, ts: datetime = T0, vid: str = "V1") -> ObsRow:
    return ObsRow(
        ts=ts,
        car_label=label,
        vehicle_id=vid,
        trip_id="t1",
        route_id=route,
        stop_id="70075",
        current_status="STOPPED_AT",
        lat=42.35,
        lon=-71.06,
    )


async def car(conn, label: str):
    cur = await conn.execute(
        "select label, line, series, first_seen, tier, tier_provisional, tier_computed_at "
        "from cars where label = %s",
        (label,),
    )
    return await cur.fetchone()


async def insert_obs(conn, label: str, route: str | None, ts: datetime) -> None:
    await conn.execute(
        "insert into car_observations (ts, car_label, vehicle_id, trip_id, route_id) "
        "values (%s, %s, 'V1', 't1', %s)",
        (ts, label, route),
    )


def run_backfill(test_db_url, capsys) -> str:
    assert backfill_cars.main(["--database-url", test_db_url]) == 0
    return capsys.readouterr().out


@pytest.mark.asyncio
async def test_writer_creates_car(conn):
    await write_rows(conn, [row("3801", "Green-B")])
    assert await car(conn, "3801") == ("3801", "green", "38", T0, "common", True, None)


@pytest.mark.asyncio
async def test_writer_route_mapping(conn):
    rows = [
        row("1520", "Red"),
        row("1402", "Orange"),
        row("0702", "Blue"),
        row("3601", "Green-E"),
        row("3234", "Mattapan"),
        row("9999", None),
    ]
    await write_rows(conn, rows)
    cur = await conn.execute("select label, line, series from cars order by label")
    assert await cur.fetchall() == [
        ("0702", "blue", "07"),
        ("1402", "orange", "14"),
        ("1520", "red", "15"),
        ("3234", "mattapan", "32"),
        ("3601", "green", "36"),
    ]
    cur = await conn.execute("select count(*) from car_observations where car_label = '9999'")
    assert (await cur.fetchone())[0] == 1  # still observed, just no car


@pytest.mark.asyncio
async def test_writer_does_not_touch_existing_car(conn):
    await conn.execute(
        "insert into cars (label, line, series, first_seen, tier, tier_provisional, "
        "tier_computed_at) values ('1406', 'orange', '14', %s, 'epic', false, %s)",
        (T0, T0),
    )
    before = await car(conn, "1406")
    await write_rows(conn, [row("1406", "Orange", ts=T0 + 30 * M)])
    assert await car(conn, "1406") == before


@pytest.mark.asyncio
async def test_backfill_every_label_has_car(conn, test_db_url, capsys):
    await insert_obs(conn, "1520", "Red", T0 + 5 * M)
    await insert_obs(conn, "1520", "Red", T0 + 2 * M)  # earlier, inserted second
    await insert_obs(conn, "1402", "Orange", T0 + 3 * M)
    await insert_obs(conn, "3601", "Green-C", T0 + 4 * M)
    await insert_obs(conn, "8888", None, T0 + 1 * M)
    out = run_backfill(test_db_url, capsys)
    assert "inserted=3 " in out and "skipped_no_line=1" in out and "multi_line_labels=0" in out
    cur = await conn.execute(ORPHANS)
    assert await cur.fetchall() == [("8888",)]
    assert (await car(conn, "1520"))[:4] == ("1520", "red", "15", T0 + 2 * M)
    assert (await car(conn, "3601"))[1] == "green"
    again = run_backfill(test_db_url, capsys)
    assert "inserted=0 first_seen_moved=0" in again


@pytest.mark.asyncio
async def test_backfill_moves_first_seen_earlier_only(conn, test_db_url, capsys):
    t1 = T0 + 10 * M
    for label in ("1520", "1521"):
        await conn.execute(
            "insert into cars (label, line, series, first_seen, tier, tier_provisional, "
            "tier_computed_at) values (%s, 'red', '15', %s, 'rare', false, %s)",
            (label, t1, t1),
        )
    await insert_obs(conn, "1520", "Red", T0)  # earlier than first_seen -> moves to T0
    await insert_obs(conn, "1521", "Red", t1 + 5 * M)  # later -> unchanged
    out = run_backfill(test_db_url, capsys)
    assert "inserted=0 first_seen_moved=1" in out
    assert await car(conn, "1520") == ("1520", "red", "15", T0, "rare", False, t1)
    assert await car(conn, "1521") == ("1521", "red", "15", t1, "rare", False, t1)
