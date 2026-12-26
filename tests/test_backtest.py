from __future__ import annotations

import math
import tempfile
import unittest
from datetime import date, datetime, timezone
from pathlib import Path

from quake_lab.research.backtest import (
    count_events,
    gamma_poisson_forecast,
    negative_binomial_nll,
    poisson_plugin_nll,
    rolling_origin_backtest,
)


def feature(event_id: str, when: str, magnitude: float, *, lat: float = 35.0, lon: float = 140.0) -> dict:
    stamp = datetime.fromisoformat(when.replace("Z", "+00:00"))
    return {
        "type": "Feature",
        "id": event_id,
        "properties": {"time": stamp.timestamp() * 1000, "mag": magnitude},
        "geometry": {"type": "Point", "coordinates": [lon, lat, 10.0]},
    }


class EventCountingTests(unittest.TestCase):
    def test_half_open_time_window_and_region_filters(self) -> None:
        start = datetime(2026, 1, 1, tzinfo=timezone.utc)
        end = datetime(2026, 1, 2, tzinfo=timezone.utc)
        features = [
            feature("included", "2026-01-01T12:00:00Z", 4.2),
            feature("at-end", "2026-01-02T00:00:00Z", 5.0),
            feature("low-mag", "2026-01-01T13:00:00Z", 3.9),
            feature("outside", "2026-01-01T13:00:00Z", 5.0, lat=10.0),
        ]
        self.assertEqual(
            count_events(
                features,
                start=start,
                end=end,
                min_magnitude=4.0,
                min_latitude=20.0,
                max_latitude=50.0,
                min_longitude=120.0,
                max_longitude=155.0,
            ),
            1,
        )

    def test_reject_naive_datetime_and_bad_window(self) -> None:
        with self.assertRaises(ValueError):
            count_events(
                [],
                start=datetime(2026, 1, 1),
                end=datetime(2026, 1, 2, tzinfo=timezone.utc),
                min_magnitude=4.0,
                min_latitude=20.0,
                max_latitude=50.0,
                min_longitude=120.0,
                max_longitude=155.0,
            )


class GammaPoissonTests(unittest.TestCase):
    def test_forecast_is_finite_and_probability_is_bounded(self) -> None:
        result = gamma_poisson_forecast(
            observed_count=0,
            exposure_days=365,
            horizon_days=7,
        )
        self.assertGreater(result["expected_event_count"], 0)
        self.assertGreater(result["probability_one_or_more_events"], 0)
        self.assertLess(result["probability_one_or_more_events"], 1)
        self.assertTrue(math.isclose(
            result["probability_zero_events"] + result["probability_one_or_more_events"],
            1.0,
        ))

    def test_negative_binomial_score_is_finite(self) -> None:
        forecast = gamma_poisson_forecast(
            observed_count=3,
            exposure_days=365,
            horizon_days=7,
        )
        score = negative_binomial_nll(
            observed_count=2,
            shape=forecast["posterior_shape"],
            probability=forecast["predictive_probability_parameter"],
        )
        self.assertTrue(math.isfinite(score))
        self.assertGreaterEqual(score, 0)

    def test_poisson_plugin_log_score(self) -> None:
        score = poisson_plugin_nll(observed_count=2, expected_count=3.0)
        expected = 3.0 - 2 * math.log(3.0) + math.lgamma(3)
        self.assertTrue(math.isclose(score, expected))
        with self.assertRaises(ValueError):
            poisson_plugin_nll(observed_count=True, expected_count=3.0)
        with self.assertRaises(ValueError):
            poisson_plugin_nll(observed_count=1, expected_count=0.0)

    def test_reject_invalid_model_parameters(self) -> None:
        with self.assertRaises(ValueError):
            gamma_poisson_forecast(observed_count=-1, exposure_days=30, horizon_days=7)
        with self.assertRaises(ValueError):
            gamma_poisson_forecast(observed_count=1, exposure_days=0, horizon_days=7)
        with self.assertRaises(ValueError):
            negative_binomial_nll(observed_count=0, shape=1.0, probability=1.0)


class RollingBacktestTests(unittest.TestCase):
    def test_uses_as_of_snapshot_and_scores_later_outcomes(self) -> None:
        issue = datetime(2026, 1, 10, tzinfo=timezone.utc)
        training_event = feature("train", "2026-01-08T12:00:00Z", 4.5)
        revised_event_as_of = feature("revised", "2026-01-06T12:00:00Z", 3.2)
        revised_event_latest = feature("revised", "2026-01-06T12:00:00Z", 4.6)
        future_event = feature("future", "2026-01-11T12:00:00Z", 4.2)
        snapshot_calls: list[datetime] = []

        def loader(path: Path, as_of: datetime) -> list[dict]:
            snapshot_calls.append(as_of)
            self.assertEqual(as_of, issue)
            # A source revision published after issue time must not leak into
            # the model input, even though the latest catalog now shows M4.6.
            return [training_event, revised_event_as_of]

        result = rolling_origin_backtest(
            revision_path=Path("unused-revisions.jsonl"),
            start_date=date(2026, 1, 10),
            end_date=date(2026, 1, 10),
            lookback_days=10,
            horizon_days=5,
            step_days=5,
            min_magnitude=4.0,
            minimum_training_events=1,
            data_through=datetime(2026, 1, 16, tzinfo=timezone.utc),
            snapshot_loader=loader,
            actual_features=[training_event, revised_event_latest, future_event],
        )

        self.assertEqual(len(snapshot_calls), 1)
        forecast = result["forecasts"][0]
        self.assertEqual(forecast["training_event_count"], 1)
        self.assertEqual(forecast["actual_event_count"], 1)
        self.assertTrue(forecast["actual_any_event"])
        self.assertGreaterEqual(result["mean_brier_score_any_event"], 0)
        self.assertLessEqual(result["mean_brier_score_any_event"], 1)
        self.assertGreaterEqual(
            result["model_comparison"]["poisson_plugin"]["mean_brier_score_any_event"],
            0,
        )
        self.assertLessEqual(
            result["model_comparison"]["poisson_plugin"]["mean_brier_score_any_event"],
            1,
        )
        self.assertEqual(
            result["model_comparison"]["gamma_poisson"]["mean_absolute_error_expected_count"],
            result["model_comparison"]["poisson_plugin"]["mean_absolute_error_expected_count"],
        )
        self.assertEqual(
            forecast["expected_event_count"],
            forecast["poisson_plugin_expected_event_count"],
        )
        self.assertIn("poisson_plugin_negative_log_predictive_probability", forecast)

    def test_incomplete_target_windows_are_skipped(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            revision_path = Path(directory) / "revisions.jsonl"
            revision_path.write_text("", encoding="utf-8")
            issues = []

            def loader(path: Path, as_of: datetime) -> list[dict]:
                issues.append(as_of)
                return []

            result = rolling_origin_backtest(
                revision_path=revision_path,
                start_date=date(2026, 1, 1),
                end_date=date(2026, 1, 3),
                lookback_days=30,
                horizon_days=2,
                step_days=1,
                minimum_training_events=0,
                data_through=datetime(2026, 1, 4, tzinfo=timezone.utc),
                snapshot_loader=loader,
                actual_features=[],
            )
            self.assertEqual(result["forecast_count"], 2)
            self.assertEqual(result["skipped_incomplete_windows"], 1)

    def test_reject_empty_or_reversed_ranges(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            revision_path = Path(directory) / "revisions.jsonl"
            revision_path.write_text("", encoding="utf-8")
            with self.assertRaises(ValueError):
                rolling_origin_backtest(
                    revision_path=revision_path,
                    start_date=date(2026, 1, 2),
                    end_date=date(2026, 1, 1),
                    data_through=datetime(2026, 2, 1, tzinfo=timezone.utc),
                    actual_features=[],
                    snapshot_loader=lambda *_: [],
                )
            with self.assertRaises(ValueError):
                rolling_origin_backtest(
                    revision_path=revision_path,
                    start_date=date(2026, 1, 1),
                    end_date=date(2026, 1, 1),
                    horizon_days=0,
                    data_through=datetime(2026, 2, 1, tzinfo=timezone.utc),
                    actual_features=[],
                    snapshot_loader=lambda *_: [],
                )


if __name__ == "__main__":
    unittest.main()
