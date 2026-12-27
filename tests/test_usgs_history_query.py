from __future__ import annotations

import unittest
from datetime import datetime, timezone
from urllib.parse import parse_qs, urlsplit

from quake_lab.collectors.usgs import build_query_url, build_query_url_range


class HistoricalQueryTests(unittest.TestCase):
    def test_builds_explicit_japan_history_query(self) -> None:
        url = build_query_url_range(
            start=datetime(1973, 1, 1, tzinfo=timezone.utc),
            end=datetime(2026, 12, 27, tzinfo=timezone.utc),
            region="japan",
            min_magnitude=4.0,
        )
        params = parse_qs(urlsplit(url).query)
        self.assertEqual(params["starttime"], ["1973-01-01T00:00:00Z"])
        self.assertEqual(params["endtime"], ["2026-12-27T00:00:00Z"])
        self.assertEqual(params["minmagnitude"], ["4.0"])
        self.assertEqual(params["minlatitude"], ["20"])
        self.assertEqual(params["maxlongitude"], ["155"])

    def test_rejects_naive_or_reversed_interval(self) -> None:
        with self.assertRaises(ValueError):
            build_query_url_range(
                start=datetime(1973, 1, 1),
                end=datetime(2026, 1, 1, tzinfo=timezone.utc),
            )
        with self.assertRaises(ValueError):
            build_query_url_range(
                start=datetime(2026, 1, 2, tzinfo=timezone.utc),
                end=datetime(2026, 1, 1, tzinfo=timezone.utc),
            )

    def test_rolling_query_keeps_prior_contract(self) -> None:
        url = build_query_url(
            days=7,
            end=datetime(2026, 12, 27, tzinfo=timezone.utc),
        )
        params = parse_qs(urlsplit(url).query)
        self.assertEqual(params["starttime"], ["2026-12-20T00:00:00Z"])
        self.assertEqual(params["endtime"], ["2026-12-27T00:00:00Z"])


if __name__ == "__main__":
    unittest.main()
