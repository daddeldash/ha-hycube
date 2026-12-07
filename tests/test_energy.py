"""Capacity and efficiency estimation."""

import unittest

from _loader import load

energy = load("energy")


def feed(est, points):
    """points: (soc, measured Wh, opposite Wh); returns how many samples were taken."""
    return sum(est.update(*p) for p in points)


class CapacityEstimatorTest(unittest.TestCase):
    def test_discharge_capacity(self):
        est = energy.CapacityEstimator()
        # 66 Wh per percent while falling from 80 to 50 %.
        points = [(80 - i, i * 66.0, 0.0) for i in range(31)]
        self.assertEqual(feed(est, points), 1)
        self.assertAlmostEqual(est.kwh, 6.6, places=2)

    def test_charge_capacity_ignores_trickle_before_the_stretch(self):
        est = energy.CapacityEstimator(rising=True)
        points = [(13, 0.0, 0.0), (12, 0.0, 5.0)]
        # Hours of standby trickle at 12 % that never raise the SoC.
        points += [(12, wh, 5.0) for wh in (100.0, 300.0, 500.0)]
        # Then 85 Wh per percent from 12 to 28 %: one sample after 10 % rise.
        points += [(12 + i, 500.0 + i * 85.0, 5.0) for i in range(1, 17)]
        feed(est, points)
        self.assertEqual(est.samples, 1)
        self.assertAlmostEqual(est.kwh, 8.5, places=2)

    def test_opposite_flow_discards_the_stretch(self):
        est = energy.CapacityEstimator(rising=True)
        points = [(20 + i, i * 85.0, 0.0) for i in range(8)]
        # 200 Wh discharged in between, then charging continues.
        points += [(28 + i, 680.0 + i * 85.0, 200.0) for i in range(8)]
        self.assertEqual(feed(est, points), 0)

    def test_step_in_the_wrong_direction_discards_the_stretch(self):
        est = energy.CapacityEstimator()
        points = [(80 - i, i * 66.0, 0.0) for i in range(15)]
        points += [(67, 14 * 66.0, 0.0)]
        points += [(66 - i, (15 + i) * 66.0, 0.0) for i in range(15)]
        self.assertEqual(feed(est, points), 0)

    def test_running_mean_and_persistence(self):
        est = energy.CapacityEstimator({"kwh": 6.0, "samples": 4, "last_sample": 6.0})
        feed(est, [(80 - i, i * 70.0, 0.0) for i in range(22)])
        self.assertEqual(est.samples, 5)
        self.assertAlmostEqual(est.kwh, 6.0 * 0.7 + 7.0 * 0.3, places=2)
        self.assertEqual(energy.CapacityEstimator(est.as_dict()).kwh, est.kwh)


class EfficiencyTest(unittest.TestCase):
    def test_needs_enough_samples_on_both_sides(self):
        out = energy.CapacityEstimator({"kwh": 6.6, "samples": 5})
        into = energy.CapacityEstimator({"kwh": 8.5, "samples": 2}, rising=True)
        self.assertIsNone(energy.round_trip_efficiency(out, into, 3))
        into.samples = 3
        self.assertAlmostEqual(energy.round_trip_efficiency(out, into, 3), 0.776, places=3)

    def test_is_clamped(self):
        out = energy.CapacityEstimator({"kwh": 9.0, "samples": 5})
        into = energy.CapacityEstimator({"kwh": 8.0, "samples": 5}, rising=True)
        self.assertEqual(energy.round_trip_efficiency(out, into, 3), 1.0)


class BatteryFlowTest(unittest.TestCase):
    """Battery charge and discharge split by origin and destination."""

    def split(self, **values):
        flows = energy.powers_from_values({k: str(v) for k, v in values.items()})
        return {k: round(v, 3) for k, v in flows.items() if k.startswith("battery_")}

    def test_pv_surplus_charges_the_battery(self):
        flows = self.split(Battery_P=1500, Grid_P=-500, solar_total_P=2500, Home_P=500)
        self.assertEqual(flows["battery_charge_solar"], 1500)
        self.assertEqual(flows["battery_charge_grid"], 0)

    def test_grid_tops_up_what_the_pv_lacks(self):
        flows = self.split(Battery_P=2500, Grid_P=2300, solar_total_P=400, Home_P=200)
        self.assertEqual(flows["battery_charge_solar"], 400)
        self.assertEqual(flows["battery_charge_grid"], 2100)

    def test_external_producer_counts_as_solar(self):
        flows = self.split(Battery_P=1000, Grid_P=0, solar_total_P=300, Meter2_P=900)
        self.assertEqual(flows["battery_charge_solar"], 1000)
        self.assertEqual(flows["battery_charge_grid"], 0)

    def test_discharge_goes_to_the_home(self):
        flows = self.split(Battery_P=-800, Grid_P=50, Home_P=850)
        self.assertEqual(flows["battery_discharge_home"], 800)
        self.assertEqual(flows["battery_discharge_grid"], 0)
        self.assertEqual(flows["battery_charge_solar"], 0)

    def test_discharge_into_the_grid(self):
        flows = self.split(Battery_P=-3000, Grid_P=-2000, Home_P=1000)
        self.assertEqual(flows["battery_discharge_grid"], 2000)
        self.assertEqual(flows["battery_discharge_home"], 1000)

    def test_parts_add_up_over_a_series(self):
        acc = energy.EnergyAccumulator()
        samples = [
            (0, {"Battery_P": 2000, "Grid_P": 1500, "solar_total_P": 600}),
            (60, {"Battery_P": 1000, "Grid_P": -300, "solar_total_P": 1400}),
            (120, {"Battery_P": -1500, "Grid_P": -500, "Home_P": 1000}),
        ]
        acc.add_series(
            [(t, energy.powers_from_values({k: str(v) for k, v in vals.items()}))
             for t, vals in samples]
        )
        t = acc.totals
        self.assertAlmostEqual(
            t["battery_charge_solar"] + t["battery_charge_grid"], t["battery_charge"]
        )
        self.assertAlmostEqual(
            t["battery_discharge_home"] + t["battery_discharge_grid"],
            t["battery_discharge"],
        )
        self.assertGreater(t["battery_charge_grid"], 0)
        self.assertGreater(t["battery_discharge_grid"], 0)

    def test_backfill_buckets_are_split_too(self):
        from datetime import date, timezone

        stats = {
            "Zeitstempel": ["00:05:00"],
            "Batterieaufladung": [1200],
            "Netzbezug": [-1000],
            "solar1": [200],
        }
        _, _, powers = energy.buckets_from_day_stats(stats, date(2026, 12, 1), timezone.utc)[0]
        self.assertEqual(powers["battery_charge_solar"], 200)
        self.assertEqual(powers["battery_charge_grid"], 1000)

    def test_stored_totals_of_older_versions_get_the_new_counters(self):
        acc = energy.EnergyAccumulator({"battery_charge": 5000.0})
        self.assertEqual(acc.totals["battery_charge"], 5000.0)
        self.assertEqual(acc.totals["battery_charge_grid"], 0.0)


if __name__ == "__main__":
    unittest.main()
