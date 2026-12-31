import unittest
from risk import classify, rank_key

LOW, MODERATE, HIGH, SEVERE, NO_TRAVEL = range(5)

class RiskRules(unittest.TestCase):
    def check(self, cases):
        """cases: (wind mph, rain in/hr, snow in/hr, load lb, expected level)"""
        for wind, rain, snow, load, level in cases:
            with self.subTest(wind=wind, rain=rain, snow=snow, load=load):
                self.assertEqual(classify(wind, rain, snow, load), level)

    def test_wind_boundaries(self):
        self.check((wind, 0, 0, 0, level) for wind, level in [
            (0, LOW), (24.9, LOW), (25, MODERATE), (34.9, MODERATE), (35, HIGH),
            (44.9, HIGH), (45, SEVERE), (54.9, SEVERE), (55, NO_TRAVEL)])

    def test_rain_boundaries(self):
        self.check((0, rain, 0, 0, level) for rain, level in [
            (0, LOW), (0.09, LOW), (0.10, MODERATE), (0.24, MODERATE), (0.25, HIGH),
            (0.49, HIGH), (0.50, SEVERE), (1.00, SEVERE), (1.01, NO_TRAVEL)])

    def test_snow_boundaries(self):
        self.check((0, 0, snow, 0, level) for snow, level in [
            (0, LOW), (0.49, LOW), (0.5, MODERATE), (0.99, MODERATE), (1.0, HIGH),
            (1.99, HIGH), (2.0, SEVERE), (3.0, SEVERE), (3.01, NO_TRAVEL)])

    def test_wind_55_is_no_travel_for_any_load(self):
        self.check((55, 0, 0, load, NO_TRAVEL) for load in (0, 30000, 40001, 80000))

    def test_wind_45_to_54_with_load_over_30000(self):
        self.check((wind, 0, 0, load, level) for wind in (45, 54.9) for load, level in [
            (0, SEVERE), (30000, SEVERE), (30001, NO_TRAVEL), (80000, NO_TRAVEL)])
        self.check([(44.9, 0, 0, 30001, HIGH)])

    def test_wind_35_to_44_with_load_over_40000(self):
        self.check((wind, 0, 0, load, level) for wind in (35, 44.9) for load, level in [
            (30001, HIGH), (40000, HIGH), (40001, SEVERE), (80000, SEVERE)])
        self.check([(34.9, 0, 0, 80000, MODERATE)])

    def test_worst_condition_wins(self):
        self.check([(25, 0.5, 0, 0, SEVERE), (45, 0, 0.5, 0, SEVERE), (0, 0.1, 1.0, 0, HIGH),
                    (35, 1.01, 0, 40001, NO_TRAVEL), (35, 0, 3.01, 40001, NO_TRAVEL)])

class Ranking(unittest.TestCase):
    def route(self, no_travel=0, severe=0, high=0, avg=1.0, hours=5):
        return {"risk_miles": [0, 0, high, severe, no_travel], "avg_risk": avg, "hours": hours}

    def test_each_measure_outranks_the_ones_after_it(self):
        worse_later = dict(avg=4, hours=99)
        for better, worse in [
                (self.route(severe=90, high=90, **worse_later), self.route(no_travel=0.1)),
                (self.route(high=90, **worse_later), self.route(severe=0.1)),
                (self.route(**worse_later), self.route(high=0.1)),
                (self.route(avg=1.0, hours=99), self.route(avg=1.001))]:
            self.assertLess(rank_key(better), rank_key(worse))

    def test_time_only_breaks_ties(self):
        self.assertLess(rank_key(self.route(hours=4)), rank_key(self.route(hours=5)))

if __name__ == "__main__":
    unittest.main()
