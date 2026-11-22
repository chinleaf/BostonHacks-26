# Stations map bundle: `tdex_map.json`

Added after M1 (E0). The iOS stations map draws from one bundled file,
`ios/TDex/Map/Data/tdex_map.json`. C7's export (`ios/tools/export_map.py`) writes it and C9
reads it. **The file is generated, never hand-edited**: to change it, rerun the export.

## Schema

```json
{
  "generated_at": "2026-11-21T22:00:00Z",
  "source": "MBTA V3 /stops and /shapes",
  "stations": [
    {
      "id": "place-pktrm",
      "name": "Park Street",
      "lines": ["red", "green"],
      "lat": 42.35639,
      "lon": -71.0624
    }
  ],
  "lines": [
    {
      "line": "red",
      "paths": [[[42.39, -71.14], [42.39, -71.13]]]
    }
  ]
}
```

| Field | Type | Rule |
| --- | --- | --- |
| `generated_at` | string | ISO 8601 UTC, `Z` suffix, no fractional seconds (as in `api.md`) |
| `source` | string | `"MBTA V3 /stops and /shapes"` |
| `stations[].id` | string | Parent station ID, exactly as the backend stores it in `stations` and `catches.station_id` (`place-…`) |
| `stations[].name` | string | MBTA parent station name |
| `stations[].lines` | array of string | `Line` values, at least one |
| `stations[].lat`, `lon` | number | Parent station coordinates |
| `lines[].line` | string | A `Line` value, each at most once |
| `lines[].paths` | array of paths | At least one path; a path is an array of `[lat, lon]` pairs |

## Rules

- **`Line` values** are exactly the raw values `api.md` uses for `Line`: `red`, `orange`,
  `blue`, `green`, `mattapan`.
- **Green is one line.** Routes Green-B, Green-C, Green-D and Green-E all map to `green`.
- **Mattapan is excluded**: no `mattapan` line and no Mattapan-only stations in this file.
- **Coordinates** in `paths` are `[lat, lon]` pairs rounded to 5 decimals.
- **Every station has at least one line, and every line has at least one path.** The export
  refuses to write a file that breaks either rule.
- **Station IDs must be the parent IDs the backend stores**, so that `GET /me/stations` rows
  (`station_id`) match a bundled station. A bundled ID missing from the backend's `stations`
  table means visits there never light up.
