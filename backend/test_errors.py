"""The TomTom key must not reach the browser or the logs. Makes no network calls."""
import json, os, unittest, warnings
from unittest import mock
import requests
import config
import services

KEY = "SECRETKEY123"
URL = f"https://api.tomtom.com/x?key={KEY}"
BODY = json.dumps({"origin": "a", "destination": "b", "load": 1, "interval": 25,
                   "departure": "2999-01-01T00:00:00Z"})

def reply(text, status):
    res = requests.Response()
    res.status_code, res._content = status, text.encode()
    return res

class KeyNeverReachesBrowser(unittest.TestCase):
    def error_for(self, **get):
        from django.core.cache import cache
        from django.test import RequestFactory
        cache.clear()
        with mock.patch.dict(os.environ, {"TOMTOM_KEY": KEY}), mock.patch("requests.get", **get):
            res = config.plan(RequestFactory().post("/api/plan", BODY, content_type="application/json"))
        self.assertGreaterEqual(res.status_code, 400)
        self.assertNotIn(KEY[:6], res.content.decode())  # not even part of it
        return json.loads(res.content)["error"]

    def test_service_echoes_the_request(self):
        self.assertIn("403", self.error_for(return_value=reply(f"Bad key: {URL}", 403)))

    def test_key_straddles_the_truncation_point(self):
        self.error_for(return_value=reply("x" * 190 + KEY, 400))

    def test_reply_is_not_json(self):
        self.error_for(return_value=reply(URL, 200))

    def test_network_failure(self):
        error = requests.ConnectionError(URL, request=requests.Request("GET", URL).prepare())
        self.error_for(side_effect=error)

    def test_unexpected_crash(self):
        with self.assertLogs("config", "ERROR") as logs:
            self.error_for(side_effect=RuntimeError(URL))
        output = "\n".join(logs.output)
        self.assertIn("RuntimeError", output)  # still useful for debugging
        self.assertNotIn(KEY, output)

class KeyNeverReachesLogs(unittest.TestCase):
    def test_cache_key_is_hashed(self):
        from django.core.cache import cache
        cache.clear()
        url = "https://api.tomtom.com/search/2/geocode/Denver.json"
        with warnings.catch_warnings(record=True) as caught, \
                mock.patch.object(cache, "set", wraps=cache.set) as stored, \
                mock.patch("requests.get", return_value=reply('{"results": []}', 200)) as get:
            warnings.simplefilter("always")
            for _ in range(2):
                services.get_json(url, {"key": KEY, "limit": 1})
        self.assertEqual(get.call_count, 1)  # the second call still comes from the cache
        self.assertRegex(stored.call_args.args[0], r"^[0-9a-f]{64}$")
        self.assertEqual([str(w.message) for w in caught], [])

if __name__ == "__main__":
    unittest.main()
