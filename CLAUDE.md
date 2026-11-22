# T-Dex — ground truth for every Claude Code session

Read this file first, every session. If a prompt conflicts with this file, this file wins: stop and report the conflict instead of guessing.

Precedence: `CLAUDE.md` > `workloads/<X>.md` > `context/<X>.md` > the prompt.

## What we're building

An iOS app where MBTA subway riders "catch" train cars by typing the number printed inside the car. The server accepts a catch only if its own log of the MBTA V3 vehicles feed shows that car's train near the player's last GPS fix in the last few minutes. Accepted catches earn coins by rarity, fill a Dex, and rank players on a leaderboard. Full spec: https://claude.ai/artifact/TiQh18AJwBP1jDRTwibawK

MVP only: sign in, catch, coins, Dex, leaderboard, plus a stations map added after M1 (C7–C10, all C). No fog of war, quests, turf wars or costumes until after the demo.

## Workloads, branches and ownership

Four people, four branches, no shared files after M0. A branch may only create or modify the paths in its own row.

| Workload | Branch | Owns |
| --- | --- | --- |
| A — feed and rarity | `wl/a-feed` | `backend/app/feed/**`, `backend/app/rarity/**`, `backend/tests/feed/**`, `backend/tests/rarity/**`, `backend/tests/fixtures/feed/**`, `backend/migrations/1??_*.sql`, `context/A.md` |
| B — catch API and anti-cheat | `wl/b-catch` | `backend/app/auth/**`, `backend/app/catch/**`, `backend/tests/auth/**`, `backend/tests/catch/**`, `backend/migrations/2??_*.sql`, `deploy/**`, `context/B.md` |
| C — iOS catch flow and stations map | `wl/c-ios-catch` | `ios/**` except `ios/TDex/Collection/**` and `ios/TDexTests/Collection/**`; `backend/app/read/stations.py`; `backend/tests/read/test_me_stations.py`; `context/C.md` |
| D — collection and leaderboard | `wl/d-collection` | `backend/app/read/**` except C's two stations files, `backend/tests/read/**`, `backend/tests/fixtures/seed/**`, `backend/migrations/4??_*.sql`, `ios/TDex/Collection/**`, `ios/TDexTests/Collection/**`, `README.md`, `context/D.md` |

**Frozen after M0** (changed only at a merge point, by the merge captain, with everyone's agreement): `CLAUDE.md`, `CONTEXT.md`, `PROMPTING.md`, `workloads/**`, `OWNERSHIP.toml`, `Makefile`, `scripts/**`, `contract/**`, `docker-compose.yml`, `.env.example`, `.gitignore`, `backend/pyproject.toml`, `backend/app/__init__.py`, `backend/app/main.py`, `backend/app/core/**`, `backend/tests/__init__.py`, `backend/tests/fixtures/__init__.py`, `backend/tests/core/**`, `backend/migrations/000_schema.sql`, `backend/migrations/.gitkeep`, `LICENSE`. `OWNERSHIP.toml` must list every one of these under a `frozen` section, so `make ownership` never sees them as unowned.

`make ownership` runs `scripts/check_ownership.py`, which compares `git diff --name-only main...HEAD` against `OWNERSHIP.toml` for the current branch and exits non-zero on any path outside it. Run it before every commit. A failure means the commit is wrong, not the check.

**Every file already exists.** S0 created every file the plan names, empty, inside its owner's folder. A commit fills files; it rarely creates new ones. A new file is fine only inside your own paths. If you need one outside them, stop.

Reading another workload's code is fine. Importing it is fine where this file lists it as an interface. Editing it is never fine.

**Xcode project file.** `ios/TDex.xcodeproj` is owned by C and uses Xcode 16 buildable (synchronized) folders, so adding a Swift file under `ios/TDex/` does not change `project.pbxproj`. If `project.pbxproj` ever shows up in D's diff, stop and tell your human.

## Interfaces between workloads

All of these live in frozen files, so nobody can change them on a branch.

- **`contract/api.md` + `contract/examples/*.json`.** Every endpoint's request and response, one example file per response, including one rejected-catch example per reason code. Backend stubs and both iOS mock transports serve these files.
- **`backend/app/core/types.py`.** `Line`, `Tier` and `COINS`, `ReasonCode`, `TrainObservation`, `Station`, `CatchRequest`, `Verdict`, and the protocols `FeedReader` and `StationIndex`.
- **`backend/app/core/servicetime.py`.** `service_date(ts)` and `week_start(ts)`. Service day = local date of `ts − 3 h` in America/New_York. Weeks start Monday 03:00 local.
- **`backend/app/feed/__init__.py`** (A implements). `get_feed() -> FeedReader`, `get_stations() -> StationIndex`, `start(app)` and `stop(app)`, which `main.py` calls in its lifespan. B1 ships stubs: `NullFeed` (no trains, age 0) and an empty station index.
- **`backend/app/auth/deps.py` and `backend/app/auth/tokens.py`** (B implements, real from B1). `current_user` FastAPI dependency; `mint(user_id)` and `verify(token)` for our own HS256 JWT. D's code and tests may import both.

```python
# backend/app/core/types.py — the protocols, as frozen at M0
class FeedReader(Protocol):
    def now(self) -> datetime: ...                    # the ONLY source of "now" for catch and read code
    def snapshot_age_s(self) -> float: ...
    def is_replay(self) -> bool: ...
    def trains_with_car(self, car_label: str, since: datetime) -> list[TrainObservation]: ...
    def train_history(self, vehicle_id: str, trip_id: str | None, since: datetime) -> list[TrainObservation]: ...

class StationIndex(Protocol):
    def nearest(self, lat: float, lon: float) -> Station | None: ...
    def neighbors(self, parent_stop_id: str, hops: int = 1) -> set[str]: ...   # includes itself
    def parent_of(self, stop_id: str) -> str | None: ...                     # platform stop id -> parent station id
```

## Invariants

Each of these has a test that goes red when it's broken. Never weaken one to make a commit pass. Stop and report instead.

1. **One clock.** Catch and read code gets "now" from `get_feed().now()`, never `datetime.now()`, `utcnow()` or `time.time()`. Guard: `tests/core/test_no_wallclock.py` scans `app/catch`, `app/read` and `app/rarity` with `ast`. Replay mode depends on this.
2. **One writer.** Exactly one process writes `car_observations`, the one started with `FEED_WRITE=1`. The table has a unique index on `(car_label, ts)` and every insert uses `ON CONFLICT DO NOTHING`.
3. **Ledger, not counters.** Coins exist only as `coin_ledger` rows. No column anywhere is incremented in place.
4. **Rejects pay nothing.** A rejected catch is stored with its reason and never creates a ledger row. `FEED_STALE` is not stored at all, because it's our fault, not the player's.
5. **Tier frozen at catch time.** `catches.tier_at_catch` is copied when the catch is accepted. The rarity job never updates `catches` or `coin_ledger`.
6. **Service time.** Daily and weekly boundaries come only from `servicetime.py`.
7. **Downstream, not upstream.** Every live verification checks the effect where it lands: rows in the table, a value read back through the API. Never only an exit code, a log line or "no errors". This project's classic failure is a layer reporting success while the next layer receives nothing.

## Conventions

- Python 3.12, FastAPI, psycopg 3 with plain SQL, pytest, ruff. No ORM.
- Dependencies are declared once in `backend/pyproject.toml` at M0. If a commit truly needs a new one, stop and report. Don't add it.
- Migrations: numbered raw SQL files applied in filename order by `scripts/migrate.py`, which records applied files in `schema_migrations`. Never edit an applied migration. Ranges: `000` shared, `1xx` A, `2xx` B, `4xx` D.
- All timestamps are `timestamptz` and stored as UTC.
- Secrets live in `.env` (gitignored): `MBTA_API_KEY`, `JWT_SECRET`, `APPLE_BUNDLE_ID`, `DATABASE_URL`. Never print, log, commit or paste them.
- Commit message: `<ID>: <summary>`, e.g. `A2: live snapshot and train history`. The body says what changed, the test result (including the red-proof), and the live-verification result.
- One prompt, one commit. Claude Code never pushes, merges, rebases or force-anythings. Humans do that.

## Commands

| Command | Does |
| --- | --- |
| `make db-up` | Start TimescaleDB in Docker |
| `make migrate` | Apply pending migrations |
| `make test` / `make test-A` … `make test-D` | All tests, or one workload's tests plus `tests/core` |
| `make ownership` | Fail if this branch touched paths it doesn't own |
| `make run-api` | API on :8000, with the embedded feed consumer if `FEED_EMBEDDED=1` |
| `make run-logger` | Standalone feed logger (`python -m app.feed.run`) |

## Merge points

| Point | When | What happens |
| --- | --- | --- |
| S0 | ~0:10 | The skeleton commit lands on `main`: every folder and file in the repo, empty. C may branch from here. |
| M0 | ~0:45 | B1 fills the frozen files and stubs on `main`. Everyone else branches from it. |
| M1 | hour 12 | Merge to `main` in order A, B, D, C. After each: fresh DB, `make migrate`, `make test`. Then every branch rebases onto `main`. Deferred checks get run. |
| M2 | hour 18 | Same order. Feature freeze: only fixes after this. |

Merge captain: B's owner. Because ownership doesn't overlap, merges should have zero conflicts. A conflict means someone broke ownership, so find out who before resolving it.

## Decisions reserved for humans

Never put these in a Claude Code prompt as Claude's decision. Your human decides, then the prompt states the decision.

- API keys, secrets, and which host runs production.
- Sign in with Apple vs the dev-handle login. Sign in with Apple needs a paid Apple Developer membership.
- Final anti-cheat thresholds (B7), chosen from logged rejects.
- Deleting or rewriting production data.
- Anything on `main`.
