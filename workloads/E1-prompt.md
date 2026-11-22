# E1: Hand Collection/ to C and add the design's optional contract fields

Runs on `main` · done by the merge captain · after E0, before C11 and B8. Can run the same sitting as E0.

## Part 1 — Read first

- `CLAUDE.md` and `workloads/B.md`, `C.md` and `D.md`. Your human has copied the new versions over the old ones. C now builds the app to the "T-Dex iOS" design. `ios/TDex/Collection/**` and `ios/TDexTests/Collection/**` move from D to C. B gets B8; D gets an optional D8.
- `OWNERSHIP.toml` and `backend/tests/core/test_ownership.py` (E0 already added the `read/stations.py` cases).
- `contract/api.md`: the `POST /catch` and `GET /leaderboard` sections.
- `backend/tests/core/test_stubs_match_contract.py` and `ios/TDexTests/ContractTests.swift`: how each one discovers example files.

**Pre-checks. Stop and report if either fails:**

1. `git log main..wl/d-collection -- ios/` is empty, and D's owner confirms there is no uncommitted work under `ios/TDex/Collection/`. Moving ownership while D has unmerged iOS work would strand it.
2. E0 is on `main`: `git log --oneline | grep E0`.

## Part 2 — Goal and done condition

After this commit, C can edit T-Dex and Leaderboard, and the contract documents three optional response fields the design needs. No existing response changes shape, so B's and D's current code and tests still pass untouched.

**Done when:**

- Ownership is moved, with the tests proving it.
- `api.md` documents the optional fields.
- The variant examples exist.
- `make test`, `make ownership` and the iOS test suite all pass on `main`.

## Part 3 — Files

**Modify:**

- `OWNERSHIP.toml`
- `backend/tests/core/test_ownership.py`
- `contract/api.md`
- `CONTEXT.md` (append)
- the four planning files, already replaced on disk; commit them as they are

**Create:**

- `contract/examples/variants/catch_accepted_with_station.json`
- `contract/examples/variants/catch_rejected_TOO_FAR_train_here.json`
- `contract/examples/variants/catch_rejected_TOO_FAR_no_train.json`

**Must not touch:**

- Any existing file in `contract/examples/`. Existing examples keep their exact bytes, so B's, D's and C's byte-match tests stay green.
- All app code.

## Part 4 — Implementation and decisions

1. **Ownership.** In `OWNERSHIP.toml`:
   - Remove the `Collection/` exclusions from `wl/c-ios-catch`, so C owns all of `ios/**`.
   - Remove `ios/TDex/Collection/**` and `ios/TDexTests/Collection/**` from `wl/d-collection`.

   Add four cases to `test_ownership.py`:

   - C touching `ios/TDex/Collection/DexRootView.swift` passes.
   - D touching it fails.
   - D touching `backend/app/read/queries.py` still passes.
   - C touching `backend/app/read/router.py` still fails.

   *Red-proof:* restore D's Collection glob and see the second case fail. Then restore your change.

2. **`api.md`, `POST /catch`.** Document as **optional**: absent until B8 ships, and clients must work without them.
   - On 200 accepted: `station_id` (string), the parent station of the matched train.
   - On 200 rejected with reason `UNKNOWN_CAR`, `NOT_RUNNING` or `TOO_FAR`:
     - `nearest_station_id` (string)
     - `train_here` (bool): whether any train is stopped at or approaching that station or its neighbors within the check window.

   State the client rule: `train_here == false` → "No T nearby". Otherwise → "Car invalid".

3. **`api.md`, `GET /leaderboard`.** Document `players` (int) as optional: the number of users with points in the window.

4. **Variant examples.**
   - Copy the existing `catch_accepted.json` and `catch_rejected_TOO_FAR.json`, and add the optional fields to the copies.
   - Use real parent station IDs from production. Reuse the two IDs E0 put in `me_stations.json`.
   - Make one TOO_FAR variant `train_here: true` and the other `train_here: false`.
   - Put them in `contract/examples/variants/` so tests that walk `contract/examples/*.json` don't pick them up.
   - Run both contract tests and confirm they ignore the subfolder. If one walks recursively and now fails, stop and report rather than editing that test.

5. **Tell the team:**
   - D's owner: Collection/ is now C's. D's next commit must not touch it.
   - B's owner: B8 is in `workloads/B.md`.
   - C's owner: run C11 only after rebasing onto this commit.

## Part 5 — Tests

The ownership cases and their red-proof. Then `make test` and the iOS suite, both unchanged and passing.

## Part 6 — Live verification

1. `git diff --stat HEAD~1` lists only the Part 3 files. `git diff HEAD~1 -- contract/examples/*.json` (top level) is empty.
2. Paste the test summaries.
3. On `wl/d-collection` after D rebases, `touch ios/TDex/Collection/x.swift`, then `make ownership` fails. Remove the file. Ask D's owner to run this and paste the output.

## Part 7 — Commit and log

1. Commit as `E1: Collection/ to C, optional design fields in contract`.
2. Append to `CONTEXT.md` under Key decisions: "Post-M1: app built to the T-Dex iOS design by C (C9–C14). Collection/ moved D→C. Optional fields: catch station_id / nearest_station_id / train_here (B8), leaderboard players (D8)."
3. Stop. Don't push. Everyone rebases onto `main`.

## Part 8 — Report back

- Commit: hash and message
- Pre-check outputs
- The ownership test output, with the red-proof
- Whether either contract test walks subfolders
- The test summaries and `git diff --stat`
- Concerns
