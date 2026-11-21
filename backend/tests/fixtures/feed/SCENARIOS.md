# Feed fixture scenarios

- **File:** `obs_20261121_21.jsonl.gz` (format `tdex-obs-v1`)
- **Window (UTC, half-open):** `[2026-11-21T21:02:00Z, 2026-11-21T21:42:00Z)`, 40 minutes
- **Weekday:** no. It's Saturday afternoon (16:02–16:42 ET). The Sunday-morning deadline didn't allow waiting for a weekday hour, so weekday headways and crowding aren't represented.
- **Source:** the local dev DB, recorded by the A1 logger, with no gap over 3 s.
- **Rows:** 23958 · **Size:** 225984 bytes
- **SHA-256:** `823b4435a3c8dee82472be45e3822362cbdf8d84b64bf10285debbaf7e295eed`

| route | distinct cars | rows |
|---|---|---|
| Blue | 42 | 3738 |
| Green-B | 23 | 3143 |
| Green-C | 19 | 1893 |
| Green-D | 33 | 4550 |
| Green-E | 23 | 2921 |
| Mattapan | 2 | 663 |
| Orange | 54 | 3312 |
| Red | 78 | 3738 |

Every fact below is asserted by `tests/feed/test_fixture.py`. If you change one, the test fails.

## Facts (source of truth)

```json
[
  {
    "id": "orange-1406-masta",
    "kind": "two_stations",
    "car_label": "1406",
    "vehicle_id": "O-548CC30F",
    "trip_id": "79808011",
    "route_id": "Orange",
    "stop_id": "70013",
    "parent_station_id": "place-masta",
    "parent_station_name": "Massachusetts Avenue",
    "ts": "2026-11-21T21:14:28+00:00",
    "current_status": "STOPPED_AT",
    "lat": 42.34086,
    "lon": -71.0841,
    "note": "First of a pair: a catch of 1406 near Massachusetts Avenue at this time is accepted, and the same fix used ~10 min later tests STALE_LOCATION / TOO_FAR."
  },
  {
    "id": "orange-1406-state",
    "kind": "two_stations",
    "car_label": "1406",
    "vehicle_id": "O-548CC30F",
    "trip_id": "79808011",
    "route_id": "Orange",
    "stop_id": "70023",
    "parent_station_id": "place-state",
    "parent_station_name": "State",
    "ts": "2026-11-21T21:24:19+00:00",
    "current_status": "STOPPED_AT",
    "lat": 42.35881,
    "lon": -71.05775,
    "note": "Second of the pair, 9 min 51 s later on the same trip at another station: B's travel-speed check (TOO_FAST) uses the distance and time between the two."
  },
  {
    "id": "orange-1448-state",
    "kind": "same_train",
    "car_label": "1448",
    "vehicle_id": "O-548CC845",
    "trip_id": "79807200",
    "route_id": "Orange",
    "stop_id": "70022",
    "parent_station_id": "place-state",
    "parent_station_name": "State",
    "ts": "2026-11-21T21:31:11+00:00",
    "current_status": "STOPPED_AT",
    "lat": 42.35881,
    "lon": -71.05782,
    "note": "Catch 1448 at State; a second catch of 1550 (same vehicle, trip and ts) by the same player is SAME_TRAIN."
  },
  {
    "id": "orange-1550-state",
    "kind": "same_train",
    "car_label": "1550",
    "vehicle_id": "O-548CC845",
    "trip_id": "79807200",
    "route_id": "Orange",
    "stop_id": "70022",
    "parent_station_id": "place-state",
    "parent_station_name": "State",
    "ts": "2026-11-21T21:31:11+00:00",
    "current_status": "STOPPED_AT",
    "lat": 42.35881,
    "lon": -71.05782,
    "note": "A different car on the same train at the same moment as orange-1448-state: the SAME_TRAIN partner."
  },
  {
    "id": "green-d-3606-reservoir",
    "kind": "green",
    "car_label": "3606",
    "vehicle_id": "G-10036",
    "trip_id": "77656349",
    "route_id": "Green-D",
    "stop_id": "70175",
    "parent_station_id": "place-rsmnl",
    "parent_station_name": "Reservoir",
    "ts": "2026-11-21T21:21:29+00:00",
    "current_status": "STOPPED_AT",
    "lat": 42.33521,
    "lon": -71.14819,
    "note": "A Green Line car (route Green-D, line green): an accepted catch at Reservoir checks the Green-* route to line mapping."
  }
]
```

## Facts (readable copy of the block above)

| id | kind | car | vehicle | trip | route | stop → parent | ts (UTC) | lat, lon |
|---|---|---|---|---|---|---|---|---|
| orange-1406-masta | two_stations | 1406 | O-548CC30F | 79808011 | Orange | 70013 → place-masta (Massachusetts Avenue) | 21:14:28 | 42.34086, -71.0841 |
| orange-1406-state | two_stations | 1406 | O-548CC30F | 79808011 | Orange | 70023 → place-state (State) | 21:24:19 | 42.35881, -71.05775 |
| orange-1448-state | same_train | 1448 | O-548CC845 | 79807200 | Orange | 70022 → place-state (State) | 21:31:11 | 42.35881, -71.05782 |
| orange-1550-state | same_train | 1550 | O-548CC845 | 79807200 | Orange | 70022 → place-state (State) | 21:31:11 | 42.35881, -71.05782 |
| green-d-3606-reservoir | green | 3606 | G-10036 | 77656349 | Green-D | 70175 → place-rsmnl (Reservoir) | 21:21:29 | 42.33521, -71.14819 |

All five are `STOPPED_AT`, on trains seen for 36–40 minutes of the window. Both pairs have non-null trips.

## What B6 can rely on

- `FixtureFeed(path, at)` answers like `LiveFeed`. `trains_with_car` returns the whole train's observations, matched on `(vehicle_id, trip_id)` (`None` matches `None`), with `ts >= since`, sorted by `(ts, vehicle_id)`, and sorted `car_labels`.
- It never returns an observation with `ts > at`.
- `now()` is frozen at `at`, `snapshot_age_s()` is `0.0`, and `is_replay()` is `True`. A7 adds a moving clock.
- The parent station ids above come from the MBTA V3 `/stops` API (`MBTA-Version 2026-11-06`). A4's `parent_of()` must agree with them.
