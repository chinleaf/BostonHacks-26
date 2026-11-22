# T-Dex shared context

## Log

- 2026-11-21 — B1 (M0): frozen files, contract, schema, stubs and ownership check on `main`.
- 2026-11-21 — B1c (merge captain): DB port bound to 127.0.0.1; `.env.example` uses 127.0.0.1 (not localhost: ~2.5 s per connection on Windows, and hangs once the port is IPv4-only); core test stops expecting stub bytes from `/auth/*`. **Update your local `.env` to 127.0.0.1 and run `make db-up` again.**
- 2026-11-21 — B1d (merge captain): core test drops the `POST /catch` byte-for-byte stub case (B4 made it real; tests/catch covers it). Its 401 cases stay.

## Key decisions

- DB access is an async `psycopg_pool` pool (`app.core.db.get_conn`); `connect()` is sync for CLIs and jobs.
- `tzdata` and `psycopg[pool]` added to the dependency list.
- Response timestamps are ISO 8601 UTC with `Z` and no fractional seconds.
- `current_user` returns an `int` user id, with no DB lookup.
- `PriorCatch` and `ApiError` live in `app/core/types.py`.
- `FEED_STALE` is excluded from `catches.reason` by a DB check, so it can never be stored.
- `make db-reset` added (fresh DB volume for the merge captain at M1/M2).
- B1e: `tests/core` no longer byte-compares owner endpoints (`/health`, `/me`, `/dex`, `/cars`, `/leaderboard`, auth, catch); owners test their own shapes. Core keeps the 401s, 404, the 422 shape (via the handler, DB-free) and the contract files. Declare `current_user` **before** `get_conn` in every route so the 401s stay DB-free.
- Example filenames follow S0: `car_detail.json`, `leaderboard_day_coins.json`, `error.json` (401), plus `error_not_found.json`, `error_validation.json`, `catch_request.json`.
- The Makefile picks `.venv/Scripts` on Windows and `.venv/bin` elsewhere.
- Post-M1: C owns the stations map (C7 export, C8 /me/stations in read/stations.py, C9 map, C10 sheet). Stations and lines bundled from MBTA; IDs checked against the stations table.
- Post-M1: app built to the T-Dex iOS design by C (C9–C14). Collection/ moved D→C. Optional fields: catch station_id / nearest_station_id / train_here (B8), leaderboard players (D8).

## Up Next

- A, B, C, D branch from `main` after M0.
