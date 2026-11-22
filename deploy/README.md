# Production deploy (B6b, B6bb)

Decisions (humans, 2026-11-21): production runs on **Mohamed's Mac**, reachable from phones
through a **Cloudflare quick tunnel** (HTTPS, works on cellular). Secrets are **generated on
the host** and never shared over chat. `MBTA_API_KEY` is provided by hand. The **dev-handle
login (`/auth/dev`) is enabled** in production: anyone with the URL can sign in as any handle,
which is accepted for the demo. **A's standalone logger runs on A's own computer** against A's
local database, which holds every hour logged so far; B6bb moves that history into production.

Production is one process: the API with the embedded feed consumer as the only writer of
`car_observations` (`FEED_EMBEDDED=1 FEED_WRITE=1`), against its own TimescaleDB
(compose project `tdex-prod`, volume `tdex_pg_prod`, `127.0.0.1:5433`). It never touches a
dev database on 5432 and never reads the repo-root `.env`.

## Files

| File | Runs on | Does |
| --- | --- | --- |
| `env.example` | Mac | Template for `deploy/.env` (gitignored by the root `.env` rule) |
| `init_env.sh` | Mac | Creates `deploy/.env` with a fresh `JWT_SECRET` and DB password; prints neither |
| `docker-compose.prod.yml` | Mac | The prod database: own project, volume and localhost-only port |
| `run.sh` | Mac | Starts the prod DB, applies migrations, runs uvicorn on `127.0.0.1:$PORT`; `run.sh jobs` runs cutover step 6 |
| `tunnel.sh` | Mac | Cloudflare quick tunnel to the API; prints the public `https://…trycloudflare.com` URL |
| `verify.sh` | Mac | Live checks, read where the data lands (DB rows and `/me`) |
| `export_history.sh` | A's computer | Read-only export of `car_observations`, `cars`, `stations` to one `.tar.gz` |
| `import_history.sh` | Mac | Idempotent import of that file into production, in one transaction |

> **Never run `import_history.sh` against a dev database, and never export from production.**
> The import only ever targets the `tdex-prod` project; the export only reads.

## One-time setup (Mohamed's Mac)

```sh
brew install python@3.12 cloudflared      # plus Docker Desktop, running
git clone https://github.com/chinleaf/BostonHacks-26.git tdex-prod && cd tdex-prod
git switch wl/b-catch                     # main after M2
make install                              # backend/.venv with python3.12
chmod +x deploy/*.sh
deploy/init_env.sh                        # writes deploy/.env, prints no secrets
open -e deploy/.env                       # paste MBTA_API_KEY; APPLE_BUNDLE_ID optional
```

Use a separate clone (as above) so production keeps running while you work in your usual one.
Never commit, print, screenshot or paste `deploy/.env`.

## Cutover (in exactly this order)

Two writers at once is harmless (`ON CONFLICT DO NOTHING`); zero writers loses data. So
production starts writing **before** A's logger stops, and the history moves **after**.

1. **Mac: start production and wait for the writer.**

   ```sh
   caffeinate -i deploy/run.sh               # terminal 1, leave running
   deploy/tunnel.sh                          # terminal 2, leave running; prints the URL
   curl -s http://127.0.0.1:8000/health      # terminal 3: the API is consuming the stream
   deploy/verify.sh                          # check 1 must show < 60
   sleep 60; deploy/verify.sh                # again 1 minute later: still < 60
   ```

   - **API consuming:** A6's real `/health` must show `"snapshot_age_s"` under 15 (and
     `"replay": false`). That's the live snapshot `/catch` checks; over 60 means `FEED_STALE`,
     and `86400.0` means no feed at all.
   - **Writer landing rows:** both `verify.sh` runs must show the newest `car_observations`
     row under 60 s old. This is read from the DB, so it proves rows land, which `/health`'s
     snapshot age alone does not. (Check 1 is all that matters here; the script exits
     non-zero until both pass.)

2. **A's computer: stop A's logger** (Ctrl-C on `make run-logger`). Nothing is lost: production
   has been writing since step 1.

3. **A's computer: export the history** from the repo root of A's clone:

   ```sh
   deploy/export_history.sh                  # or: deploy/export_history.sh <compose-dir>
   ```

   It prints the file path (`tdex_history_<YYYYmmddTHHMMSSZ>.tar.gz`) and its manifest, and
   exits non-zero if `car_observations` is empty.

4. **Move the file to the Mac** by AirDrop or USB. It holds train data only: no secrets, no
   users, no catches.

5. **Mac: import it** from the prod clone:

   ```sh
   deploy/import_history.sh ~/Downloads/tdex_history_<stamp>.tar.gz
   ```

   It prints inserted / updated / in-file counts per table and ends with `OK`. Importing the
   same file again is safe and inserts 0.

6. **Mac: backfill cars, then recompute rarity, against production:**

   ```sh
   deploy/run.sh jobs
   ```

   It uses the same `deploy/.env` and `DATABASE_URL` as `run.sh` and runs, in this order:

   1. `python -m app.feed.backfill_cars`: a `cars` row for every car in `car_observations`.
      A's older history has cars that never got one, and without a row a car gets no tier
      and every catch of it is `UNKNOWN_CAR`.
   2. `python -m app.rarity.job`: tiers every `cars` row from the whole history. It only
      tiers cars that have a row, which is why the backfill must come first.
   3. Tier counts per line (`line | tier | cars | not_computed`); `not_computed` must be 0.

   Both jobs print the database name, never the URL, and both are safe to rerun: the
   backfill only adds missing cars and only ever moves `first_seen` earlier, and the rarity
   job recomputes the same tiers (only `tier_computed_at` advances). A car whose route maps to
   no line is skipped by the backfill (`skipped_no_line` in its output).

7. **Mac: verify.**

   ```sh
   deploy/verify.sh
   ```

   The `history` line must now span hours (from A's first logged hour), not minutes.

Then give C the tunnel URL from step 1 for the app's base URL. It changes whenever
`tunnel.sh` restarts.

## Rollback

**A restarts their logger first**, before anything else. Then stop production (Ctrl-C in
terminals 1 and 2). The prod DB keeps its data in the `tdex_pg_prod` volume.

## Live verification (B6, with C5)

1. A phone on a real train catches a car, signed in with a dev handle, and gets accepted.
2. On the Mac: `deploy/verify.sh <that_handle>`. It must show a fresh writer, the history span,
   the catch row with `verdict = accepted` and its ledger rows, and `GET /me` coins equal to
   that user's ledger sum. It exits non-zero on any failure.

`GET /health` (A6) is a second signal, not the proof: its `snapshot_age_s` says the API is
consuming the stream; `verify.sh` says the rows landed.

## Stop and restart

- Stop: Ctrl-C both terminals. The DB keeps running (`restart: unless-stopped`).
- Restart: the same two commands. `run.sh` re-applies nothing that is already applied.
- After a restart, give C the new tunnel URL.
- Deleting the `tdex_pg_prod` volume deletes production data: that is a human decision.
