"""Tests for export_map.py. Standard library only, canned JSON, no network.

python3 -m unittest ios/tools/test_export_map.py
"""

from __future__ import annotations

import json
import sys
import unittest
from datetime import UTC, datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import export_map as em


def parent(stop_id, name, lat, lon):
    return {
        "id": stop_id,
        "type": "stop",
        "attributes": {
            "location_type": 1,
            "name": name,
            "latitude": lat,
            "longitude": lon,
        },
        "relationships": {"parent_station": {"data": None}},
    }


def platform(stop_id, parent_id):
    return {
        "id": stop_id,
        "type": "stop",
        "attributes": {
            "location_type": 0,
            "name": "platform",
            "latitude": 0,
            "longitude": 0,
        },
        "relationships": {
            "parent_station": {"data": {"id": parent_id, "type": "stop"}}
        },
    }


PARK = parent("place-pktrm", "Park Street", 42.356395, -71.062424)
DTX = parent("place-dwnxg", "Downtown Crossing", 42.355518, -71.060225)
GOV = parent("place-gover", "Government Center", 42.359705, -71.059215)
STATE = parent("place-state", "State", 42.358978, -71.057598)

# Park Street comes back under Red and under two Green branches.
STOPS = {
    "Red": {"data": [PARK, DTX]},
    "Orange": {"data": [DTX, STATE]},
    "Blue": {"data": [STATE, GOV]},
    "Green-B": {"data": [PARK, GOV]},
    "Green-C": {"data": [PARK]},
    "Green-D": {"data": []},
    "Green-E": {"data": []},
}

GOOGLE = "_p~iF~ps|U_ulLnnqC_mqNvxq`@"


def encode(points):
    """Reference encoder, only for building canned shapes."""
    out, plat, plon = [], 0, 0
    for lat, lon in points:
        ilat, ilon = round(lat * 1e5), round(lon * 1e5)
        for v in (ilat - plat, ilon - plon):
            v = ~(v << 1) if v < 0 else v << 1
            while v >= 0x20:
                out.append(chr((0x20 | (v & 0x1F)) + 63))
                v >>= 5
            out.append(chr(v + 63))
        plat, plon = ilat, ilon
    return "".join(out)


def shapes(*encoded):
    return {
        "data": [
            {"id": f"s{i}", "attributes": {"polyline": e}}
            for i, e in enumerate(encoded)
        ]
    }


def all_shapes():
    path = encode([(42.35, -71.06), (42.36, -71.05), (42.37, -71.04)])
    return {route: shapes(path) for route in em.ROUTES}


NOW = datetime(2026, 11, 21, 22, 0, 0, 123456, tzinfo=UTC)


class Stations(unittest.TestCase):
    def test_park_street_once_with_red_and_green(self):
        stations = em.build_stations(STOPS)
        park = [s for s in stations if s["id"] == "place-pktrm"]
        self.assertEqual(len(park), 1)
        self.assertEqual(park[0]["lines"], ["red", "green"])
        self.assertEqual(park[0]["name"], "Park Street")

    def test_each_station_once(self):
        ids = [s["id"] for s in em.build_stations(STOPS)]
        self.assertEqual(sorted(ids), sorted(set(ids)))
        self.assertEqual(len(ids), 4)

    def test_platform_resolves_to_parent(self):
        doc = {"data": [platform("70075", "place-pktrm")], "included": [PARK]}
        stations = em.build_stations({"Red": doc})
        self.assertEqual([s["id"] for s in stations], ["place-pktrm"])

    def test_platform_without_parent_refuses(self):
        doc = {"data": [platform("70075", "place-pktrm")], "included": []}
        with self.assertRaises(em.ExportError):
            em.build_stations({"Red": doc})

    def test_coordinates_rounded(self):
        park = next(s for s in em.build_stations(STOPS) if s["id"] == "place-pktrm")
        self.assertEqual((park["lat"], park["lon"]), (42.35639, -71.06242))

    def test_no_mattapan(self):
        self.assertNotIn("Mattapan", em.ROUTES)
        self.assertNotIn("mattapan", em.ROUTES.values())


class Polyline(unittest.TestCase):
    def test_google_example(self):
        self.assertEqual(
            em.decode_polyline(GOOGLE),
            [(38.5, -120.2), (40.7, -120.95), (43.252, -126.453)],
        )

    def test_reference_encoder_round_trips(self):
        pts = [(42.35639, -71.0624), (42.39, -71.14)]
        self.assertEqual(em.decode_polyline(encode(pts)), pts)


class Simplify(unittest.TestCase):
    def test_keeps_first_and_last(self):
        pts = [(42.35 + i * 1e-4, -71.06 + (i % 3) * 1e-6) for i in range(200)]
        out = em.simplify(pts)
        self.assertEqual(out[0], pts[0])
        self.assertEqual(out[-1], pts[-1])
        self.assertLess(len(out), len(pts))

    def test_keeps_a_real_corner(self):
        # An L of two ~1 km legs: the corner is ~700 m off the chord, far over 10 m.
        corner = (42.36, -71.06)
        pts = [
            (42.35, -71.06),
            (42.355, -71.06),
            corner,
            (42.36, -71.054),
            (42.36, -71.048),
        ]
        self.assertIn(corner, em.simplify(pts))

    def test_drops_points_within_tolerance(self):
        # The middle point is ~1 m off a straight line.
        pts = [(42.35, -71.06), (42.355, -71.06001), (42.36, -71.06)]
        self.assertEqual(em.simplify(pts), [pts[0], pts[-1]])

    def test_short_paths_untouched(self):
        self.assertEqual(
            em.simplify([(1.0, 2.0), (3.0, 4.0)]), [(1.0, 2.0), (3.0, 4.0)]
        )


class Lines(unittest.TestCase):
    def test_duplicates_dropped_and_green_merged(self):
        lines = {ln["line"]: ln["paths"] for ln in em.build_lines(all_shapes())}
        self.assertEqual(list(lines), ["red", "orange", "blue", "green"])
        # Four Green branches served the same shape: one path survives.
        self.assertEqual(len(lines["green"]), 1)

    def test_reversed_duplicate_dropped(self):
        pts = [(42.35, -71.06), (42.36, -71.05), (42.37, -71.04)]
        lines = em.build_lines({"Red": shapes(encode(pts), encode(pts[::-1]))})
        self.assertEqual(len(lines[0]["paths"]), 1)

    def test_rounded_to_five_decimals(self):
        for ln in em.build_lines(all_shapes()):
            for path in ln["paths"]:
                for lat, lon in path:
                    self.assertEqual(lat, round(lat, 5))
                    self.assertEqual(lon, round(lon, 5))


class Bundle(unittest.TestCase):
    def test_matches_contract_schema(self):
        b = json.loads(em.dumps(em.build_bundle(STOPS, all_shapes(), NOW)))
        self.assertEqual(set(b), {"generated_at", "source", "stations", "lines"})
        self.assertEqual(b["generated_at"], "2026-11-21T22:00:00Z")
        self.assertEqual(b["source"], "MBTA V3 /stops and /shapes")
        for s in b["stations"]:
            self.assertEqual(set(s), {"id", "name", "lines", "lat", "lon"})
            self.assertTrue(s["id"].startswith("place-"))
        for ln in b["lines"]:
            self.assertEqual(set(ln), {"line", "paths"})

    def test_refuses_line_without_paths(self):
        sh = all_shapes()
        sh["Blue"] = {"data": []}
        with self.assertRaises(em.ExportError):
            em.build_bundle(STOPS, sh, NOW)

    def test_refuses_station_without_lines(self):
        bundle = {
            "stations": [
                {"id": "place-x", "name": "X", "lines": [], "lat": 0, "lon": 0}
            ],
            "lines": [{"line": "red", "paths": [[[0, 0], [1, 1]]]}],
        }
        with self.assertRaises(em.ExportError):
            em.validate(bundle)

    def test_main_writes_nothing_on_refusal(self):
        import tempfile
        from unittest import mock

        sh = all_shapes()
        sh["Orange"] = {"data": []}
        with tempfile.TemporaryDirectory() as d:
            out = Path(d) / "tdex_map.json"
            with (
                mock.patch.object(em, "fetch_all", return_value=(STOPS, sh)),
                mock.patch("sys.stderr"),
            ):
                self.assertEqual(em.main(["--out", str(out)]), 1)
            self.assertFalse(out.exists())


if __name__ == "__main__":
    unittest.main()
