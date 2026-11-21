# T-Dex

T-Dex is an iOS game for MBTA subway riders. You "catch" a train car by typing the number printed inside it. The server accepts a catch only if its own log of the MBTA V3 vehicles feed shows that car's train near your last GPS fix in the last few minutes. Accepted catches earn coins by rarity, fill your Dex, and rank you on a daily, weekly and all-time leaderboard.

> **Honesty rule for this file.** Every number below has the command that reproduces it printed beside it. Where a command can only run on merged `main` or in production, the number is a `TODO(M2): run <command>` placeholder, not a guess.

---

## 1. Run it locally

### Prerequisites

- Docker (for TimescaleDB)
- Python 3.12
- GNU `make`
- Xcode 16 on a Mac, for the iOS app only

### Environment

Copy `.env.example` to `.env` and fill it in. The `Makefile` loads `.env` and exports every variable.

```sh
cp .env.example .env
```

| Variable | What it's for |
| --- | --- |
| `DATABASE_URL` | Postgres the API and logger use |
| `TEST_DATABASE_URL` | Separate database the backend tests use |
| `JWT_SECRET` | Signs our own HS256 session tokens. **Secret.** |
| `APPLE_BUNDLE_ID` | Audience for Sign in with Apple tokens |
| `MBTA_API_KEY` | MBTA V3 API key. **Secret.** |
| `DEV_AUTH` | `1` enables `POST /auth/dev` (handle-only sign-in) |
| `FEED_EMBEDDED` | `1` runs the feed consumer inside the API process |
| `FEED_WRITE` | `1` lets this process write `car_observations`. Exactly one process may have it. |
| `FEED_MODE` | `live` or `replay` |
| `REPLAY_FIXTURE` | Recorded feed fixture, replay only |
| `REPLAY_AT` | Replay start time, replay only |

Never commit `.env`, and never paste its values into chat, logs or issues.

On Windows, use `127.0.0.1` instead of `localhost` in the database URLs. `localhost` adds a slow lookup to every connection.

### Backend

```sh
make install        # python -m venv backend/.venv, then pip install -e backend
make db-up          # docker compose up -d --wait db   (TimescaleDB)
make migrate        # apply backend/migrations/*.sql in filename order
make test           # all backend tests (needs TEST_DATABASE_URL to exist and be migrated)
make run-logger     # standalone feed logger: python -m app.feed.run
make run-api        # API on port 8000: uvicorn app.main:app --host 0.0.0.0 --port 8000
```

Per-workload tests: `make test-A`, `make test-B`, `make test-C` (backend core tests plus `xcodebuild test`), `make test-D`.
`make db-reset` drops the database volume and starts it again. `make ownership` checks that a branch only touched its own paths.

Create the test database once, then migrate it:

```sh
docker compose exec db createdb -U tdex tdex_test
DATABASE_URL="$TEST_DATABASE_URL" make migrate
```

**One writer.** Exactly one process writes `car_observations`. Either run `make run-logger` with `FEED_WRITE=1` and the API with `FEED_EMBEDDED=1 FEED_WRITE=0`, or stop the logger and run the API with `FEED_EMBEDDED=1 FEED_WRITE=1` (production). With `FEED_EMBEDDED` unset, the API has no live snapshot, so every catch is rejected as `FEED_STALE`. That's deliberate.

Check the API is live and the feed is fresh:

```sh
curl -s http://127.0.0.1:8000/health | jq
```

`snapshot_age_s` should stay small and `observations_last_5m` should keep growing between calls.

### iOS app

```sh
xcodebuild test -project ios/TDex.xcodeproj -scheme TDex -destination 'platform=iOS Simulator,name=iPhone 16'
```

Or open `ios/TDex.xcodeproj` in Xcode 16 and run the `TDex` scheme. Until C5 points the app at a real server, it runs against the bundled mock responses in `ios/TDex/API/Mocks/`.

---

## 2. How the anti-cheat works

You type a car number. The phone sends it with its latest GPS fix. The server accepts the catch only if **its own log** of the MBTA V3 vehicles feed shows that car's train near your fix within the last few minutes. The phone's word alone is never enough.

The checks run in this order, and the first failure wins:

| # | Reason code | Rejected when |
| --- | --- | --- |
| 1 | `UNKNOWN_CAR` | The number isn't a car we know. |
| 2 | `FEED_STALE` | Our own feed snapshot is too old to judge. |
| 3 | `NOT_RUNNING` | The car hasn't appeared in the feed recently. |
| 4 | `STALE_LOCATION` | Your GPS fix is too old. |
| 5 | `TOO_FAR` | The car's train wasn't near your fix around the time of the fix. |
| 6 | `SAME_TRAIN` | You already caught a car on this same train and trip. |
| 7 | `DUPLICATE` | You already caught this car recently. |
| 8 | `TOO_FAST` | Your catches imply travel faster than a train can go. |

Count of reason codes, one example response per code:

```sh
ls contract/examples/catch_rejected_*.json | wc -l      # → 8
```

- **Rejects pay nothing.** A rejected catch is stored with its reason and never creates a coin ledger row.
- **`FEED_STALE` isn't stored at all,** because it's our fault, not the player's. It returns HTTP 503.
- The exact thresholds (feed age, radius, time windows, speed) are named constants, tuned from logged rejects at B7:

  ```sh
  grep -nE "^[A-Z_]+ *=" backend/app/catch/thresholds.py
  ```

Coins exist only as `coin_ledger` rows, never as a counter. To check that a player's coins equal their ledger:

```sh
psql "$DATABASE_URL" -c "select user_id, sum(delta) from coin_ledger group by user_id order by user_id;"
# compare with: curl -s -H "Authorization: Bearer $TOKEN" http://127.0.0.1:8000/me | jq .coins
```

`TODO(M2): run both commands on merged main and confirm the numbers match.`

### What it doesn't stop

- **Spoofed GPS plus the public feed.** The MBTA feed is public. Someone who fakes their phone's location to sit on a train's live position, and reads car numbers off the feed, can pass every check. The app sends iOS's "simulated location" flag with each catch, but the server doesn't act on it yet.
- **Catches from a platform.** A player standing on a platform as a train passes is genuinely near that car, so the catch is accepted even though they never rode it.

---

## 3. Why rarity is "provisional"

A car's tier comes from how often it shows up in our feed log. With only a few days logged, those frequencies are noisy, so every tier is marked **provisional** (`tier_provisional: true`) while fewer than 7 service days are logged. The rule is in the rarity spec:

```sh
grep -n "tier_provisional" workloads/A.md      # → tier_provisional = D < 7
```

How many service days we've logged so far:

```sh
psql "$DATABASE_URL" -c "select count(distinct ((ts at time zone 'America/New_York') - interval '3 hours')::date) from car_observations;"
```

`TODO(M2): run the command above on production and record the day count here.`

A tier is frozen onto the catch when it's accepted (`catches.tier_at_catch`), so later rarity changes never alter coins already earned.

---

## 4. Replay mode (demo fallback)

Replay serves a recorded hour of the feed instead of the live stream, so the full catch path works even when trains aren't cooperating.

```sh
createdb tdex_replay       # or: docker compose exec db createdb -U tdex tdex_replay
DATABASE_URL=postgresql://tdex:tdex@127.0.0.1:5432/tdex_replay make migrate
FEED_MODE=replay \
REPLAY_FIXTURE=<path to the recorded fixture> \
REPLAY_AT=<ISO 8601 start time of the recording> \
DATABASE_URL=postgresql://tdex:tdex@127.0.0.1:5432/tdex_replay \
FEED_EMBEDDED=1 FEED_WRITE=0 DEV_AUTH=1 \
make run-api
```

`TODO(M2): fill in the real REPLAY_FIXTURE path and REPLAY_AT value once A7 lands.`

- **Separate database.** Replay uses its own `DATABASE_URL` (for example `tdex_replay`), so replayed catches never reach the real leaderboard. The API refuses to start in replay mode against the production database.
- **Clearly labelled.** Every response carries `replay: true`, and the app shows a "Replay" banner on the result card.
- **The clock moves.** In replay, "now" is `REPLAY_AT` plus the wall time since the process started, so location-age checks still behave.

Cars and stations that work in replay are listed in `backend/tests/fixtures/feed/SCENARIOS.md`.

---

## 5. Three-minute demo script

Target length: 3 minutes. `TODO(M2): time a teammate running this from the README alone and record it here.`

**Before the demo:** the production API is up with `FEED_EMBEDDED=1 FEED_WRITE=1`. `curl -s https://<prod host>/health | jq` shows a small `snapshot_age_s`. The phone is signed in, with location permission granted.

1. **Live catch (about 1 minute).** On a Red, Orange, Blue or Green Line train, open the **Catch** tab. Read the car number printed inside the car and type it in. The result card shows the car's tier and the coins awarded. If it's rejected, the card names the reason, which is part of the story. Point out that the server checked its own feed log, not the phone.
2. **Dex (about 1 minute).** Switch to the **Dex** tab. The header reads "caught N of M" for the line. Caught cars show their number. Uncaught cars are silhouettes with only a tier badge. Tap the car you just caught: tier, "provisional" note, your ride count, and where and when you first caught it.
3. **Leaderboard (about 1 minute).** Switch to the **Leaderboard** tab. Flip Today / Week / All time and Coins / Cars. Your own row is highlighted, or pinned at the bottom if you're outside the top. Pull down to refresh.

**Fallback: replay (clearly labelled).** If no train is reachable or the feed is down, say so out loud. Start replay as in section 4, sign in with `/auth/dev`, and catch a car listed in `SCENARIOS.md` at its listed station. Every response says `replay: true` and the app shows the "Replay" banner. Replayed catches live in `tdex_replay` and never touch the real leaderboard.

```sh
TOKEN=$(curl -s -X POST http://127.0.0.1:8000/auth/dev -H 'Content-Type: application/json' -d '{"handle":"demo_rider"}' | jq -r .token)
curl -s -H "Authorization: Bearer $TOKEN" "http://127.0.0.1:8000/leaderboard?window=day&metric=coins" | jq
```
