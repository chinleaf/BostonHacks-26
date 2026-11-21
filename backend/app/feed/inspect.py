"""python -m app.feed.inspect <label> [--minutes 10] [--watch 30]

Runs the same embedded start path as the API, in its own process, and NEVER writes
(write=False whatever FEED_WRITE says). Prints the car's live vehicle, its train history via
LiveFeed.trains_with_car, then the snapshot age every 5 s. Never prints the API key, request
headers or DATABASE_URL.
"""

from __future__ import annotations

import argparse
import asyncio
import logging
import sys
from datetime import timedelta

from app import feed
from app.core.types import TrainObservation

FIRST_RESET_TIMEOUT_S = 30.0


def _fmt(o: TrainObservation, snapshot_only: bool) -> str:
    line = (
        f"{o.ts.isoformat()} {o.vehicle_id} {o.trip_id} {o.route_id} {o.stop_id} "
        f"{o.current_status} {o.lat} {o.lon} {','.join(o.car_labels)}"
    )
    return line + (" [snapshot]" if snapshot_only else "")


async def main(label: str, minutes: float, watch: float) -> int:
    logging.getLogger("httpx").setLevel(logging.WARNING)
    logging.getLogger("httpcore").setLevel(logging.WARNING)
    await feed._start(None, embedded=True, write=False)
    try:
        live = feed.get_feed()
        snapshot = live.snapshot
        loop = asyncio.get_running_loop()
        deadline = loop.time() + FIRST_RESET_TIMEOUT_S
        while snapshot.last_event_at is None:
            if loop.time() > deadline:
                print(f"no reset within {FIRST_RESET_TIMEOUT_S:.0f}s", file=sys.stderr)
                return 1
            await asyncio.sleep(0.2)
        vehicles, cars = snapshot.counts()
        print(f"snapshot: vehicles={vehicles} cars={cars} age_s={snapshot.age_s():.1f}")

        current = snapshot.vehicle_for_car(label)
        if current is None:
            print(f"car {label}: not in snapshot")
        else:
            print(f"car {label}: now on {_fmt(current, False)}")

        since = live.now() - timedelta(minutes=minutes)
        # Sync DB call: run it off the loop so the consumer keeps going.
        obs, snapshot_only = await asyncio.to_thread(live.trains_with_car_detailed, label, since)
        db_count = sum(1 for o in obs if (o.vehicle_id, o.ts) not in snapshot_only)
        print(
            f"trains_with_car({label}, last {minutes:g} min): {len(obs)} observations "
            f"({db_count} from DB, {len(obs) - db_count} snapshot-only)"
        )
        print("ts vehicle trip route stop status lat lon cars")
        for o in obs:
            print(_fmt(o, (o.vehicle_id, o.ts) in snapshot_only))

        elapsed = 0.0
        while elapsed < watch:
            await asyncio.sleep(5)
            elapsed += 5
            print(f"t+{elapsed:.0f}s snapshot_age_s={live.snapshot_age_s():.1f}")
        return 0 if obs else 1
    finally:
        await feed.stop(None)


def cli() -> None:
    parser = argparse.ArgumentParser(prog="python -m app.feed.inspect")
    parser.add_argument("label")
    parser.add_argument("--minutes", type=float, default=10.0)
    parser.add_argument("--watch", type=float, default=30.0)
    args = parser.parse_args()
    loop_factory = asyncio.SelectorEventLoop if sys.platform == "win32" else None
    code = asyncio.run(main(args.label, args.minutes, args.watch), loop_factory=loop_factory)
    raise SystemExit(code)


if __name__ == "__main__":
    cli()
