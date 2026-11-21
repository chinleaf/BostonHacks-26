# Workload A

Up Next:

## A1 — feed logger (2026-11-21, ~15:00 ET)

Commit: `A1: feed logger writing car_observations from the V3 stream` (hash in `git log`; a
commit can't contain its own hash).

### What landed
- `app/feed/stream.py`: `SSEParser`, `ObsRow`, `ParseStats`, `vehicle_rows`, `event_rows`,
  `Backoff` (1→60 s), async `stream_events`. One row per `attributes.carriages[].label`,
  verbatim string; `attributes.label` (consist string) never used. `ts` = `updated_at`.
- `app/feed/writer.py`: `write_rows(conn, rows)`, one `unnest` insert per event with
  `ON CONFLICT (car_label, ts) DO NOTHING`; returns the inserted count.
- `app/feed/run.py`: `python -m app.feed.run`. Exits 2 unless `FEED_WRITE=1` (before any
  network/DB). Also exits 2 if `MBTA_API_KEY` is empty. Reconnects on `httpx.HTTPError` /
  `psycopg.OperationalError` with backoff; stats line every 60 s. On Windows it uses a
  selector event loop (psycopg async needs it).
- Tests: 9 in `tests/feed/test_stream.py` + `test_writer.py`, all red-proofed. DB tests use
  `TEST_DATABASE_URL` (must end in `_test`), created + migrated by `tests/feed/conftest.py`.

### API version
- Pinned `MBTA-Version: 2026-11-06`. Changelog fetched 2026-11-21: the 2026-11-06 entry only
  makes `/services` and `/shapes` reject `include`. Nothing about `/vehicles` or streaming.
  The changelog lists only breaking changes, so silence isn't proof streaming is unchanged.

### Live run (local dev DB, Saturday ~14:49–15:00 ET, restart at minute 5)
Distinct cars per route (whole run):

| route | distinct cars | rows |
|---|---|---|
| Blue | 42 | 1026 |
| Green-B | 23 | 639 |
| Green-C | 17 | 563 |
| Green-D | 33 | 1211 |
| Green-E | 22 | 752 |
| Mattapan | 2 | 186 |
| Orange | 54 | 930 |
| Red | 78 | 954 |

Label shape: every route has length-4 labels only.

| route | len | min | max | distinct |
|---|---|---|---|---|
| Blue | 4 | 0702 | 0791 | 42 |
| Green-B | 4 | 3624 | 3894 | 23 |
| Green-C | 4 | 3608 | 3888 | 17 |
| Green-D | 4 | 3606 | 3922 | 33 |
| Green-E | 4 | 3601 | 3891 | 22 |
| Mattapan | 4 | 3234 | 3238 | 2 |
| Orange | 4 | 1402 | 1551 | 54 |
| Red | 4 | 1520 | 1967 | 78 |

- Blue labels have a leading zero (`07xx`): kept verbatim, which C's pad must match.
- Mattapan (`32xx`) and Green (`36xx`–`39xx`) are both 4-digit `3xxx` but did not overlap.
- Cross-line collisions (Green-* folded to one line): **0 rows**.
- Freshness: lag 4.0 s then 4.6 s, 60 s apart; count 6718 → 7397.
- Restart dedupe: reset after restart attempted 271, inserted 14; no `UniqueViolation`.
- `skipped_empty_carriages`: none on any route. Malformed vehicles/events: 0.

### Host run command (6b, not done yet — human on the teammate's computer)
```
tmux
until FEED_WRITE=1 make run-logger >> ~/a1-logger.log 2>&1; do sleep 5; done
```

### Deferred checks
- Host logger running with fresh rows (6b).
- A human-read car number found in `car_observations` with the right route (6b.4).
- B6's single-writer handoff: `max(ts)` within 60 s after the switch.
- `LiveFeed` answering `/catch` at M1.

Up Next: A2 — live snapshot, history and the `FeedReader`.
