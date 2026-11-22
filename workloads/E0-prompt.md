# E0: Stations map contract, C's backend carve-out, and plan amendment

Runs on `main` · done by the merge captain · after M1, before C starts C7

## Part 1 — Read first

- `CLAUDE.md`. Its frozen list includes `contract/**`, `OWNERSHIP.toml`, `backend/tests/core/**`, `CLAUDE.md` and `workloads/**`. That's why this commit exists: frozen files change only on `main`, by the captain, with the team's agreement.
- Three files your human has copied over the current ones: `CLAUDE.md`, `workloads/C.md` and `workloads/D.md`. C now owns the whole stations map (C7–C10). The ownership table gives C exactly two backend files inside D's folder: `backend/app/read/stations.py` and `backend/tests/read/test_me_stations.py`.
- `OWNERSHIP.toml`, `scripts/check_ownership.py` and `backend/tests/core/test_ownership.py`, to see how exclusions are expressed. C's row already excludes `Collection/`.
- `backend/app/read/router.py` (D's), `contract/api.md`, and one example such as `contract/examples/me.json`.
- `backend/tests/core/test_stubs_match_contract.py` and `ios/TDexTests/ContractTests.swift`, to see whether either one walks every file in `contract/examples/`.

## Part 2 — Goal and done condition

C can build the entire stations map without touching any other workload's files. D, who is busy with UI, never has to touch it.

**Done when:**

- The contract documents `GET /me/stations`, and `contract/examples/me_stations.json` and `contract/map_data.md` exist.
- `OWNERSHIP.toml` gives `wl/c-ios-catch` the two carve-out files and takes them away from `wl/d-collection`.
- `read/stations.py` exists as a stub router serving the example, wired into D's router with one line.
- The ownership tests prove the carve-out in both directions.
- `make test`, `make ownership` and the iOS test suite all pass.
- Every station ID in the example exists in the production `stations` table.

## Part 3 — Files

**Create:**

- `contract/examples/me_stations.json`
- `contract/map_data.md`
- `backend/app/read/stations.py` (stub, C's)
- `backend/tests/read/test_me_stations.py` (empty, C's)

**Modify:**

- `contract/api.md`
- `OWNERSHIP.toml`
- `backend/tests/core/test_ownership.py`
- `backend/app/read/router.py`: exactly one added line, plus its import
- `CONTEXT.md` (append)
- the three planning files, already replaced on disk; commit them as they are

**Seam, only if step 6 finds it's needed:** a copy of the example into `ios/TDex/API/Mocks/`.

**Must not touch:** anything else, and no real implementation. C8 writes the real endpoint.

## Part 4 — Implementation and decisions

1. **`GET /me/stations` in `api.md`.** Auth required; 401 with the standard error shape otherwise. 200 body:

   ```json
   {
     "stations": [
       {
         "station_id": "<parent station id>",
         "catches": 3,
         "cars_discovered": 2,
         "last_catch_at": "2026-11-21T22:10:00Z"
       }
     ]
   }
   ```

   Rules:

   - Only parent stations where the caller has at least one accepted catch appear.
   - Rows are sorted by `last_catch_at` descending.
   - An empty list is valid.
   - `station_id` is the same parent ID `catches.station_id` holds.

2. **`me_stations.json`.** Two rows, using parent station IDs copied from production, such as Park Street and Downtown Crossing. Query the `stations` table however A stored parents; see `context/A.md`. Never type an ID from memory. Paste the query and its output into the report.

3. **`map_data.md`.** The bundled file's schema. C7's export writes it and C9 reads it:

   ```json
   {
     "generated_at": "ISO 8601 UTC",
     "source": "MBTA V3 /stops and /shapes",
     "stations": [
       {
         "id": "<parent station id>",
         "name": "Park Street",
         "lines": ["<Line>", "<Line>"],
         "lat": 42.35639,
         "lon": -71.0624
       }
     ],
     "lines": [
       {
         "line": "<Line>",
         "paths": [[[42.39, -71.14], [42.39, -71.13]]]
       }
     ]
   }
   ```

   State these in the doc:

   - `<Line>` uses exactly the raw values `api.md` already uses for `Line`. Copy them; don't restate them differently.
   - `paths` are `[lat, lon]` pairs rounded to 5 decimals.
   - Every station has at least one line, and every line has at least one path.
   - Green is one line, covering branches B through E. Mattapan is excluded.
   - Station IDs must be the same parent IDs the backend stores.
   - The file is generated, never hand-edited.

4. **Ownership carve-out.**
   - In `OWNERSHIP.toml`, add `backend/app/read/stations.py` and `backend/tests/read/test_me_stations.py` to `wl/c-ios-catch`, and exclude both from `wl/d-collection`, using the same exclusion mechanism C's row already uses for `Collection/`.
   - Add four cases to `test_ownership.py`:
     - `wl/c-ios-catch` touching `backend/app/read/stations.py` passes.
     - `wl/c-ios-catch` touching `backend/app/read/router.py` fails.
     - `wl/d-collection` touching `backend/app/read/stations.py` fails.
     - `wl/d-collection` touching `backend/app/read/queries.py` still passes.
   - *Red-proof:* remove the D exclusion and the third case fails. Restore it.

5. **Stub router and hook.**
   - `stations.py` defines `router = APIRouter()` with `GET /me/stations`. It depends on `current_user` and serves `contract/examples/me_stations.json` from disk, the same way B1's stubs did.
   - In D's `read/router.py`, add the import and exactly one `router.include_router(stations_router)` line. Nothing else in that file changes.
   - `curl /me/stations` with a dev token must return the example byte for byte. Without a token, it must return 401.

6. **Check whether the iOS seam is needed.** If `ContractTests.swift` requires a mock copy of every contract example, copy `me_stations.json` into `ios/TDex/API/Mocks/`. Add no Swift code. Say in the report whether you did it and why.

7. **Tell D's human.** `read/router.py` gained one line D must keep. `read/stations.py` and `tests/read/test_me_stations.py` are now C's.

## Part 5 — Tests

- The four new ownership cases from step 4, including the red-proof.
- If `test_stubs_match_contract` covers the new stub, change one byte of the example and confirm it fails, then restore it.
- Run `make test` and the iOS test suite.

## Part 6 — Live verification

1. The station-ID query output proves both example IDs exist in production.
2. `curl` with and without a token gives the example and a 401.
3. `make test` and the iOS test summary pass.
4. `git diff --stat HEAD~1` lists only the Part 3 files, and `router.py` shows exactly the import and the one-line hook.

## Part 7 — Commit and log

1. Commit as `E0: stations map contract and C carve-out`. Body: the new endpoint, the bundle schema, the carve-out, the seams added, and the station-ID query result.
2. Append to `CONTEXT.md` under Key decisions: "Post-M1: C owns the stations map (C7 export, C8 /me/stations in read/stations.py, C9 map, C10 sheet). Stations and lines bundled from MBTA; IDs checked against the stations table."
3. Stop. Don't push.
4. Tell your human that C and D must rebase onto `main` before their next commit.

## Part 8 — Report back

- Commit: hash and message
- The station-ID query and its output
- The `router.py` diff, verbatim
- Ownership test output, including the red-proof
- Seams added, or none, and why
- The test summaries
- Concerns
