# Workload B

## Log

### 2026-11-21 ~12:50 ET (hour ~0:45, M0): B1 scaffold, contract and schema

- Commit: `B1: scaffold, contract, schema and ownership check` on `main`. The hash is in the B1 report, since this entry is written before committing (no amend).
- Landed: frozen files (Makefile, compose, `.env.example`, `.gitignore`, `pyproject.toml`, `OWNERSHIP.toml`, `scripts/migrate.py`, `scripts/check_ownership.py`); `000_schema.sql` (6 tables, `car_observations` hypertable, no FEED_STALE in `catches.reason`); `app/core/*`; `main.py` with the single error shape; stub routers serving `contract/examples/` from disk; real `auth/tokens.py` and `auth/deps.py`; `contract/api.md` plus 19 example files; 85 core tests, all red-proofed.
- Example names follow S0: `car_detail.json`, `leaderboard_day_coins.json`, `error.json` (401), `catch_request.json`; new files `error_not_found.json` and `error_validation.json`.
- Removed six byte-identical root duplicates (`A (1).md` and so on) added by 7929f95, with the human's approval.
- Deferred checks: real Sign in with Apple token (B2, then M1 with C2); accepted catch through A's LiveFeed (M1); FEED_STALE from a real stream stall (A6, then M1); `make test-C` once C1 creates the Xcode project.

Up Next: B2 sign-in endpoints

### 2026-11-21 ~13:20 ET (hour ~1:15, M0): B1b force LF line endings and pin ruff

- Landed: root `.gitattributes` (`* text=auto eol=lf`, plus binary rules for png/jpg/gz and `-text` for xcassets), added to `[frozen].paths` in `OWNERSHIP.toml`; `ruff==0.17.6` pinned in `backend/pyproject.toml`. Renormalizing changed no other tracked file.
- CRLF fix verified in a fresh `core.autocrlf=true` clone: 0 files contain `\r` and `make test` passes. A clone at B1 (5da4d3d) had 59 such files and 23 failing tests.
- Deferred checks unchanged from B1.

Up Next: B2 (needs WSL2 or a containerized API; see Concerns)
