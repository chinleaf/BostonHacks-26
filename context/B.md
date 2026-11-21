# Workload B

Up Next:

## Log

### 2026-11-21 ~12:50 ET (hour ~0:45, M0): B1 scaffold, contract and schema

- Commit: `B1: scaffold, contract, schema and ownership check` on `main`. The hash is in the B1 report, since this entry is written before committing (no amend).
- Landed: frozen files (Makefile, compose, `.env.example`, `.gitignore`, `pyproject.toml`, `OWNERSHIP.toml`, `scripts/migrate.py`, `scripts/check_ownership.py`); `000_schema.sql` (6 tables, `car_observations` hypertable, no FEED_STALE in `catches.reason`); `app/core/*`; `main.py` with the single error shape; stub routers serving `contract/examples/` from disk; real `auth/tokens.py` and `auth/deps.py`; `contract/api.md` plus 19 example files; 85 core tests, all red-proofed.
- Example names follow S0: `car_detail.json`, `leaderboard_day_coins.json`, `error.json` (401), `catch_request.json`; new files `error_not_found.json` and `error_validation.json`.
- Removed six byte-identical root duplicates (`A (1).md` and so on) added by 7929f95, with the human's approval.
- Deferred checks: real Sign in with Apple token (B2, then M1 with C2); accepted catch through A's LiveFeed (M1); FEED_STALE from a real stream stall (A6, then M1); `make test-C` once C1 creates the Xcode project.

Up Next: B2 sign-in endpoints
