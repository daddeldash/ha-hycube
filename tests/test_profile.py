"""Consumption profile edge cases."""

import math
import unittest
from datetime import datetime, timedelta

from _loader import load

profile = load("profile")

NOW = datetime(2026, 12, 7, 12, 30)


def rows(days, kwh=1.0):
    start = (NOW - timedelta(days=days)).replace(minute=0)
    return [(start + timedelta(hours=h), kwh) for h in range(days * 24)]


class ProfileTest(unittest.TestCase):
    def test_bad_hours_are_skipped(self):
        data = rows(2) + [(NOW, None), (NOW, -3.0), (NOW, math.nan)]
        built = profile.ConsumptionProfile.build(data, NOW)
        self.assertTrue(built.ready)
        self.assertEqual(set(built.hourly.values()), {1.0})

    def test_not_ready_without_a_full_day(self):
        empty = profile.ConsumptionProfile()
        self.assertIsNone(empty.forecast(NOW, NOW + timedelta(hours=2)))
        self.assertEqual(empty.hourly_forecast(NOW), [])

    def test_hour_fallback_and_past_end(self):
        built = profile.ConsumptionProfile(hourly={h: 0.5 for h in range(24)})
        self.assertEqual(built.expected(NOW), 0.5)
        self.assertEqual(built.forecast(NOW, NOW - timedelta(hours=1)), 0.0)
        self.assertAlmostEqual(built.forecast(NOW, NOW + timedelta(hours=2)), 1.0)
        self.assertEqual(built.day_profile(0), [0.5] * 24)


if __name__ == "__main__":
    unittest.main()
