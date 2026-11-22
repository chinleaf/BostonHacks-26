# T-Dex API contract

Frozen at M0. Changed only at a merge point, by the merge captain, with everyone's agreement.
Every response below has an example file in `contract/examples/`. Backend stubs and the iOS
mock transports serve those files byte for byte.

## Rules

- **JSON is snake_case.**
- **Timestamps** in responses are ISO 8601 UTC with a `Z` suffix and **no fractional
  seconds**: `2026-11-21T17:02:14Z`. iOS decodes with `.iso8601`, which rejects fractions.
  Requests may send any ISO 8601 timestamp with an offset.
- **Auth** is `Authorization: Bearer <token>` on every endpoint except `/auth/*` and
  `/health`. A missing or invalid token returns 401 with `error.json`.
- **One error shape** for every error: `{"error": {"code": "...", "message": "..."}}`.

  | Code | Status | Example |
  | --- | --- | --- |
  | `UNAUTHORIZED` | 401 | `error.json` |
  | `NOT_FOUND` | 404 | `error_not_found.json` |
  | `METHOD_NOT_ALLOWED` | 405 | — |
  | `VALIDATION_ERROR` | 422 | `error_validation.json` (documentation only; real 422s may carry a more specific message) |
  | `FEED_STALE` | 503 | `catch_rejected_FEED_STALE.json` |

- **Example files** use 2-space indent, the key order shown, UTF-8, LF line endings and
  exactly one trailing newline.

## Endpoints

| Endpoint | Request | Success | Other responses |
| --- | --- | --- | --- |
| `POST /auth/apple` | `{"identity_token": str}` | 200 `auth_token.json` | 401 `error.json` |
| `POST /auth/dev` | `{"handle": str}`, 3–20 chars of `[a-z0-9_]` | 200 `auth_token.json` | 404 `error_not_found.json` when `DEV_AUTH≠1` (not enforced by the stub), 422 |
| `POST /catch` | `catch_request.json` (see below) | 200 `catch_accepted.json`, or 200 `catch_rejected_<CODE>.json` for the 7 stored codes | 503 `catch_rejected_FEED_STALE.json` (error shape, nothing stored), 401, 422 |
| `GET /me` | — | 200 `me.json` | 401 |
| `GET /me/stations` | — | 200 `me_stations.json` | 401 |
| `GET /dex?line=` | `line` ∈ `red`, `orange`, `blue`, `green`, `mattapan`, required | 200 `dex_red.json` | 401, 422 |
| `GET /cars/{label}` | — | 200 `car_detail.json` | 401, 404 `error_not_found.json` |
| `GET /leaderboard?window=&metric=` | `window` ∈ `day`, `week`, `all`; `metric` ∈ `coins`, `cars`; both required | 200 `leaderboard_day_coins.json` | 401, 422 |
| `GET /health` | — | 200 `health.json` | — |

### `POST /auth/apple`, `POST /auth/dev`

Both return `auth_token.json`: our own HS256 token (30-day expiry), its `expires_at`, and
the user. `/auth/dev` exists in the contract either way; whether production enables it is a
human decision (`DEV_AUTH=1`).

### `POST /catch`

Request body, example `catch_request.json`:

| Field | Type | Rule |
| --- | --- | --- |
| `car_label` | string | `^[0-9]{1,4}$` |
| `lat`, `lon` | number | |
| `accuracy_m` | number | `> 0` |
| `fix_ts` | string | ISO 8601 with offset |
| `idempotency_key` | string | UUID |
| `is_simulated` | bool | optional, default `false` |

Responses:

- Accepted: `catch_accepted.json`.
- Rejected (stored): one file per stored reason code, in check order:
  `catch_rejected_UNKNOWN_CAR.json`, `catch_rejected_NOT_RUNNING.json`,
  `catch_rejected_STALE_LOCATION.json`, `catch_rejected_TOO_FAR.json`,
  `catch_rejected_SAME_TRAIN.json`, `catch_rejected_DUPLICATE.json`,
  `catch_rejected_TOO_FAST.json`.
- Feed stale (not stored): 503 `catch_rejected_FEED_STALE.json`, in the error shape.

Reason codes, in check order (first failure wins): `UNKNOWN_CAR`, `FEED_STALE`,
`NOT_RUNNING`, `STALE_LOCATION`, `TOO_FAR`, `SAME_TRAIN`, `DUPLICATE`, `TOO_FAST`.

Behaviour:

- A rejected catch is a **200**, not an error. It is a stored outcome.
- Every catch response (accepted or rejected) has the same keys. Rejects carry `null` for
  `line`, `tier`, `tier_provisional`, `station_id` and `station_name`, plus
  `coins_awarded: 0` and `is_discovery: false`.
- Responses never reveal `min_distance_m`; that would hand cheaters an oracle.
- Every `POST /catch` response includes `replay: bool`.
- Repeating an `idempotency_key` returns the stored verdict.

Optional fields (added after M1 in E1, for the T-Dex iOS design). They are **absent until
B8 ships**, and clients must work without them:

- **Accepted:** `station_id` is already a required key of every catch response (above): on
  an accepted catch it is the parent station nearest the player's fix when the fix is
  within the match radius and that station serves the car's line, else the matched train's
  station, as in `catch_accepted.json`. `station_name` is looked up at response time, not
  stored. E1 adds nothing new here; see
  `variants/catch_accepted_with_station.json`.
- **Rejected with reason `UNKNOWN_CAR`, `NOT_RUNNING` or `TOO_FAR`**, when the fix is valid:
  - `nearest_station_id` (string): the parent station nearest the player's fix.
  - `train_here` (bool): whether any train is stopped at or approaching that station or its
    neighbors within the check window.

  Examples: `variants/catch_rejected_TOO_FAR_train_here.json` and
  `variants/catch_rejected_TOO_FAR_no_train.json`.
- **Client rule:** `train_here == false` → "No T nearby". Otherwise, including when the
  fields are absent → "Car invalid".
- Other reasons never carry these two fields.

Variant examples live in `contract/examples/variants/`, outside the top-level files that
the stubs, mocks and byte-match tests walk.

### `GET /me` — `me.json`

`coins` is the ledger sum; `cars_discovered` counts distinct accepted cars; `times_ridden`
counts accepted catches. `rank_day`, `rank_week` and `rank_all` are nullable.

### `GET /me/stations` — `me_stations.json`

Added after M1 (E0) for the stations map. Auth required; a missing or invalid token returns
401 `error.json`.

- One row per **parent station** where the caller has at least one **accepted** catch.
  `station_id` is the same parent ID `catches.station_id` holds (for example `place-pktrm`).
- `catches` counts those accepted catches, `cars_discovered` counts their distinct
  `car_label`s, and `last_catch_at` is the latest one's `server_ts`.
- Rows are sorted by `last_catch_at` descending. An empty `stations` list is valid.
- The stations map's bundled geometry is a separate, generated file: see
  `contract/map_data.md`.

### `GET /dex?line=` — `dex_red.json`

Lists every known car on the line, sorted by series then label. Uncaught cars keep their
tier but have `times_ridden: null`. `tier` is null until ranked.

Optional (added for C11; absent until D ships it): `last_ridden_at` (string or null), the
`server_ts` of the caller's most recent accepted catch of that car, ISO 8601 UTC with `Z` and
no fractional seconds, as elsewhere. `null` for uncaught cars. Row order stays series then
label. Clients must work without it. Example: `variants/dex_red_with_last_ridden.json`.

### `GET /cars/{label}` — `car_detail.json`

`first_catch` is null if this user never caught the car. Unknown labels return 404
`error_not_found.json`.

### `GET /leaderboard?window=&metric=` — `leaderboard_day_coins.json`

`window_start` is the service-day start (`day`) or service-week start (`week`) in UTC, and
null for `all`. Service days run 03:00–03:00 America/New_York; weeks start Monday 03:00.
`me` is always present; `me.rank` is null when the caller's score is 0.

Optional (added after M1 in E1; absent until D8 ships): `players` (int), the number of users
with points in the window. Clients must work without it.

### `GET /health` — `health.json`

`snapshot_age_s`, `last_event_at` (nullable), `cars_in_snapshot`, `observations_last_5m`
(counted from the DB), `replay`. No auth.
