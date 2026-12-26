from __future__ import annotations

import unittest

from quake_lab.research.crossmatch import generate_crossmatch_candidates


def row(source: str, event_id: str, *, seconds: int = 0,
        latitude: float = 35.0, longitude: float = 139.0,
        depth: float = 10.0, magnitude: float = 4.0) -> dict:
    return {
        "source": source,
        "event_id": event_id,
        "time_utc": f"2026-12-26T00:00:{seconds:02d}Z",
        "latitude": latitude,
        "longitude": longitude,
        "depth_km": depth,
        "magnitude": magnitude,
        "magnitude_type": "Mj" if source == "JMA" else "mb",
        "place": "test location",
        "event_url": f"https://example.invalid/{source}/{event_id}",
    }


class CrossmatchCandidateTests(unittest.TestCase):
    def test_exact_spatiotemporal_pair_is_candidate_not_merged(self) -> None:
        result = generate_crossmatch_candidates([
            row("JMA", "jma-1"),
            row("USGS", "usgs-1", seconds=5, latitude=35.01, longitude=139.01),
        ])
        self.assertEqual(result["candidate_pair_count"], 1)
        pair = result["candidates"][0]
        self.assertEqual(pair["jma_event_id"], "jma-1")
        self.assertEqual(pair["usgs_event_id"], "usgs-1")
        self.assertTrue(pair["mutual_best_candidate"])
        self.assertTrue(pair["review_only"])
        self.assertEqual(result["automatic_merges_performed"], 0)

    def test_time_gate_excludes_distant_in_time_pair(self) -> None:
        result = generate_crossmatch_candidates([
            row("JMA", "jma-1"),
            row("USGS", "usgs-1", seconds=30),
        ], max_time_difference_seconds=10)
        self.assertEqual(result["candidate_pair_count"], 0)

    def test_distance_gate_excludes_distant_epicenters(self) -> None:
        result = generate_crossmatch_candidates([
            row("JMA", "jma-1"),
            row("USGS", "usgs-1", latitude=37.0),
        ], max_distance_km=20)
        self.assertEqual(result["candidate_pair_count"], 0)

    def test_magnitude_and_depth_are_descriptive_not_gates(self) -> None:
        result = generate_crossmatch_candidates([
            row("JMA", "jma-1", depth=5, magnitude=2.0),
            row("USGS", "usgs-1", depth=300, magnitude=6.0),
        ])
        self.assertEqual(result["candidate_pair_count"], 1)
        self.assertEqual(result["candidates"][0]["magnitude_difference"], 4.0)
        self.assertEqual(result["candidates"][0]["depth_difference_km"], 295.0)

    def test_ambiguous_candidates_are_flagged(self) -> None:
        result = generate_crossmatch_candidates([
            row("JMA", "jma-1"),
            row("USGS", "usgs-1", seconds=1),
            row("USGS", "usgs-2", seconds=2, latitude=35.001),
        ])
        self.assertEqual(result["candidate_pair_count"], 2)
        self.assertTrue(all(pair["ambiguous_jma"] for pair in result["candidates"]))
        self.assertEqual(result["jma_records_with_candidates"], 1)
        self.assertEqual(result["usgs_records_with_candidates"], 2)

    def test_invalid_rows_are_counted_and_not_matched(self) -> None:
        result = generate_crossmatch_candidates([
            row("JMA", "bad-time") | {"time_utc": "not-a-time"},
            row("USGS", "bad-coordinate") | {"latitude": 95},
            row("Other", "unknown"),
            row("JMA", "missing-id") | {"event_id": ""},
        ])
        self.assertEqual(result["candidate_pair_count"], 0)
        self.assertEqual(result["skipped_rows"], {
            "unknown_source": 1, "invalid_identity": 1,
            "invalid_time": 1, "invalid_coordinates": 1
        })

    def test_invalid_thresholds_are_rejected(self) -> None:
        with self.assertRaises(ValueError):
            generate_crossmatch_candidates([], max_time_difference_seconds=0)
        with self.assertRaises(ValueError):
            generate_crossmatch_candidates([], max_distance_km=float("inf"))

    def test_results_are_sorted_by_review_score(self) -> None:
        result = generate_crossmatch_candidates([
            row("JMA", "jma-1"),
            row("USGS", "farther", seconds=30, latitude=35.1),
            row("USGS", "closer", seconds=1, latitude=35.001),
        ])
        self.assertEqual(
            [p["usgs_event_id"] for p in result["candidates"]],
            ["closer", "farther"],
        )


if __name__ == "__main__":
    unittest.main()
