"""Open-Meteo's rate limit and the 120 s proxy limit. Makes no network calls."""
import json, unittest
from datetime import datetime, timedelta, timezone
from unittest import mock
import requests
import config
import services

MINUTELY = "Minutely API request limit exceeded. Please try again in one minute."
HOURLY = "Hourly API request limit exceeded. Please try again in the next hour."

def reply(text, status):
    res = requests.Response()
    res.status_code, res._content = status, text.encode()
    return res

def straight(a, b, n=2000):
    return [(a[0] + (b[0]-a[0])*i/n, a[1] + (b[1]-a[1])*i/n) for i in range(n + 1)]

def trip(miles):
    """Three routes that stay well apart, the worst case for sharing forecasts."""
    a, b = (34.0, -118.0), (42.0, -88.0)
    routes = []
    for bend in (-4, 0, 4):
        mid = ((a[0]+b[0])/2 + bend, (a[1]+b[1])/2)
        routes.append({"coords": straight(a, mid) + straight(mid, b), "miles": miles, "hours": miles / 55})
    return a, b, routes

def plan(miles, interval):
    """Run build_plan offline. Returns (result, weather locations requested)."""
    a, b, routes = trip(miles)
    requested = []
    def weather(url, params, keep=900):
        lats = params["latitude"].split(",")
        requested.extend(zip(lats, params["longitude"].split(",")))
        calm = {k: [0] * 200 for k in ("wind_speed_10m", "rain", "showers", "snowfall")}
        return [{"hourly": calm} for _ in lats]
    services._cells.clear()
    depart = datetime.now(timezone.utc) + timedelta(hours=1)
    with mock.patch.object(services, "geocode", side_effect=[a, b]), \
            mock.patch.object(services, "three_routes", return_value=routes), \
            mock.patch.object(services, "get_json", side_effect=weather):
        result = config.build_plan({"load": 0, "interval": interval, "origin": "a", "destination": "b",
                                    "departure": depart.isoformat()})
    return result, requested

class LocationBudget(unittest.TestCase):
    def test_long_trips_stay_under_600_and_keep_every_checkpoint(self):
        for miles, interval in [(2000, 10), (2000, 25), (2000, 50), (4000, 10)]:
            with self.subTest(miles=miles, interval=interval):
                result, requested = plan(miles, interval)
                self.assertLess(len(requested), 600)
                self.assertEqual(len(requested), len(set(requested)))  # nothing fetched twice
                for route in result["routes"]:
                    # every `interval` miles before the end, plus origin and destination
                    self.assertEqual(len(route["checkpoints"]), (miles - 1) // interval + 2)

    def test_short_trip_keeps_the_fine_grids(self):
        points, heat = [(39.74, -104.99), (41.14, -104.82)], [(39.6, -104.8), (40.0, -105.2)]
        cells, heat_cells = services.share_cells(points, heat)
        self.assertEqual(cells, [(39.8, -105.0), (41.2, -104.8)])
        self.assertEqual(heat_cells, heat)

    def test_heatmap_reuses_checkpoint_cells_before_checkpoints_coarsen(self):
        points = [(40.0, -100.0)]
        heat = [(40.4, -100.0), (48.0, -100.0)]
        with mock.patch.object(services, "MAX_LOCATIONS", 2):
            cells, heat_cells = services.share_cells(points, heat)
        self.assertEqual(cells, [(40.0, -100.0)])
        self.assertEqual(heat_cells[0], cells[0])

class MinutelyLimit(unittest.TestCase):
    def setUp(self):
        from django.core.cache import cache
        cache.clear()
        services._request.__dict__.clear()

    def call(self, *replies):
        with mock.patch("requests.get", side_effect=replies) as get, mock.patch("time.sleep") as sleep:
            try:
                return services.get_json("https://example.com/x", {}), get, sleep
            except ValueError as e:
                return e, get, sleep

    def test_minutely_429_fails_at_once(self):
        error, get, sleep = self.call(reply(MINUTELY, 429))
        self.assertIsInstance(error, services.RateLimited)
        self.assertEqual(get.call_count, 1)
        sleep.assert_not_called()

    def test_hourly_429_is_not_offered_a_retry(self):
        error, get, _ = self.call(reply(HOURLY, 429))
        self.assertNotIsInstance(error, services.RateLimited)
        self.assertEqual(get.call_count, 1)

    def test_other_429s_still_back_off(self):
        data, get, _ = self.call(reply("Too many", 429), reply('{"ok": 1}', 200))
        self.assertEqual((data, get.call_count), ({"ok": 1}, 2))

    def test_view_tells_the_browser_to_retry(self):
        from django.test import RequestFactory
        with mock.patch.object(config, "build_plan", side_effect=services.RateLimited("Limit reached.")):
            res = config.plan(RequestFactory().post("/api/plan", "{}", content_type="application/json"))
        self.assertEqual(res.status_code, 429)
        self.assertEqual(json.loads(res.content), {"error": "Limit reached.", "retry_after": 60})

class ProxyLimit(unittest.TestCase):
    def setUp(self):
        from django.core.cache import cache
        cache.clear()
        self.addCleanup(services._request.__dict__.clear)

    def test_budget_is_inside_the_proxy_limit(self):
        self.assertLess(services.REQUEST_BUDGET, 120)

    def test_timeout_shrinks_to_the_time_left(self):
        with mock.patch("time.monotonic", return_value=0.0):
            services.start_clock()
        with mock.patch("time.monotonic", return_value=services.REQUEST_BUDGET - 7.0), \
                mock.patch("requests.get", return_value=reply("{}", 200)) as get:
            services.get_json("https://example.com/x", {})
        self.assertEqual(get.call_args.kwargs["timeout"], 7.0)

    def test_no_call_once_time_is_up(self):
        with mock.patch("time.monotonic", return_value=0.0):
            services.start_clock()
        with mock.patch("time.monotonic", return_value=services.REQUEST_BUDGET + 1.0), \
                mock.patch("requests.get") as get, self.assertRaisesRegex(ValueError, "too long"):
            services.get_json("https://example.com/x", {})
        get.assert_not_called()

if __name__ == "__main__":
    unittest.main()
