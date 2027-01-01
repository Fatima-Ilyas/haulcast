"""TomTom (truck routing, geocoding) and Open-Meteo (hourly forecast)."""
import hashlib, math, os
import threading
import time
from datetime import timezone
from urllib.parse import quote
import requests
from django.core.cache import cache

TRUCK_EMPTY_LB = 35000  # assumption: tractor + empty trailer
REQUEST_BUDGET = 100     # seconds for one plan; the Vercel proxy gives up at 120
_request = threading.local()

class RateLimited(ValueError):
    """Open-Meteo's per-minute limit. Worth retrying after `retry_after` seconds."""
    retry_after = 60

def start_clock():
    _request.deadline = time.monotonic() + REQUEST_BUDGET

def time_left():
    return getattr(_request, "deadline", math.inf) - time.monotonic()

def get_json(url, params, keep=900):
    # Hashed because the URL and params hold the API key, and Django can print cache keys in warnings.
    key = hashlib.sha256((url + str(sorted(params.items()))).encode()).hexdigest()
    data = cache.get(key)
    if data is None:
        for wait in (1, 3, 6, None):
            left = time_left()
            if left <= 0:
                raise ValueError("Planning took too long. Try again.")
            res = requests.get(url, params=params, timeout=min(60, left))
            # Open-Meteo's minute, hour and day limits won't clear within a few seconds.
            if res.status_code != 429 or "API request limit exceeded" in res.text \
                    or wait is None or wait >= time_left():
                break
            time.sleep(wait)
        if res.status_code == 429 and "Minutely API request limit" in res.text:
            raise RateLimited("The weather service's per-minute limit was reached.")
        if not res.ok:
            host = url.split("/")[2]
            # This message reaches the browser. Remove the API key before truncating,
            # in case the service echoes the request back.
            detail = res.text.replace(params["key"], "***") if params.get("key") else res.text
            raise ValueError(f"{host} returned {res.status_code}: {detail[:200]}")
        data = res.json()
        if keep:
            cache.set(key, data, keep)
    return data

def geocode(text):
    data = get_json(f"https://api.tomtom.com/search/2/geocode/{quote(text, safe='')}.json",
                    {"key": os.environ["TOMTOM_KEY"], "limit": 1})
    if not data["results"]:
        raise ValueError(f"Couldn't find “{text}”. Try adding a state.")
    pos = data["results"][0]["position"]
    return pos["lat"], pos["lon"]

def haversine(a, b):
    lat1, lon1, lat2, lon2 = map(math.radians, (*a, *b))
    h = math.sin((lat2-lat1)/2)**2 + math.cos(lat1)*math.cos(lat2)*math.sin((lon2-lon1)/2)**2
    return 7917.6 * math.asin(math.sqrt(h))

def tomtom(locations, load_lb, alternatives):
    path = ":".join(f"{a},{b}" for a, b in locations)
    data = get_json(f"https://api.tomtom.com/routing/1/calculateRoute/{path}/json", {
        "key": os.environ["TOMTOM_KEY"], "travelMode": "truck", "vehicleCommercial": "true",
        "vehicleWeight": int((TRUCK_EMPTY_LB + load_lb) * .453592),
        "maxAlternatives": alternatives})
    return [{"coords": [(p["latitude"], p["longitude"]) for leg in r["legs"] for p in leg["points"]],
             "miles": r["summary"]["lengthInMeters"] / 1609.34,
             "hours": r["summary"]["travelTimeInSeconds"] / 3600} for r in data["routes"]]

def three_routes(a, b, load_lb):
    routes = tomtom([a, b], load_lb, 2)[:3]
    # Too few alternatives: force detours through a point beside the midpoint.
    for offset in (.12, -.12, .25, -.25):
        if len(routes) >= 3:
            break
        via = ((a[0]+b[0])/2 - (b[1]-a[1])*offset, (a[1]+b[1])/2 + (b[0]-a[0])*offset)
        try:
            extra = tomtom([a, via, b], load_lb, 0)[0]
        except ValueError:
            continue
        if all(abs(extra["miles"] - r["miles"]) > r["miles"] * .01 for r in routes):
            routes.append(extra)
    return routes

def sample(coords, total_miles, every):
    """Points every `every` miles along the line, plus origin and destination."""
    lengths = [haversine(p, q) for p, q in zip(coords, coords[1:])]
    scale = total_miles / (sum(lengths) or 1)
    out, travelled, target = [(0.0, coords[0])], 0.0, every
    for p, q, d in zip(coords, coords[1:], lengths):
        d *= scale
        while d and travelled + d >= target and target < total_miles:
            f = (target - travelled) / d
            out.append((target, (p[0] + (q[0]-p[0])*f, p[1] + (q[1]-p[1])*f)))
            target += every
        travelled += d
    out.append((total_miles, coords[-1]))
    return out

CELL_TTL = 3600     # seconds before a cell is fetched again
CELL_LIMIT = 5000   # most cells kept; the oldest are dropped first
_cells = {}         # key -> (fetched_at, rows), oldest first
_cells_lock = threading.Lock()

def cached_cells(keys):
    """Return {key: rows} for the keys fetched less than CELL_TTL ago."""
    oldest = time.monotonic() - CELL_TTL
    with _cells_lock:
        return {k: _cells[k][1] for k in keys if k in _cells and _cells[k][0] > oldest}

def store_cells(entries):
    now = time.monotonic()
    with _cells_lock:
        for key, rows in entries.items():
            _cells.pop(key, None)  # re-insert at the newest end
            _cells[key] = (now, rows)
        while _cells:
            first = next(iter(_cells))
            if len(_cells) <= CELL_LIMIT and _cells[first][0] > now - CELL_TTL:
                break
            del _cells[first]

MAX_LOCATIONS = 550  # per plan; Open-Meteo's free tier allows 600 a minute

def grids():
    """(checkpoint grid, heatmap grid, reuse distance) in degrees, finest first."""
    yield from [(.2, .4, 0), (.2, .4, .2), (.2, .8, .4), (.2, 1.2, .6),
                (.3, 1.2, .6), (.4, 1.6, .8)]
    step = .4
    while True:  # very long trips: keep coarsening until the plan fits
        step *= 1.5
        yield step, step * 4, step * 2

def snap(point, step):
    return tuple(round(round(v / step) * step, 2) for v in point)

def share_cells(points, heat_points):
    """Choose where to fetch weather for each checkpoint and heatmap point.

    A heatmap point uses a checkpoint's cell if one is within `reach`, otherwise a cell
    on its own coarser grid. Returns (checkpoint cells, heatmap cells) in input order,
    from the finest grids needing at most MAX_LOCATIONS different cells.
    """
    for step, heat_step, reach in grids():
        cells = [snap(p, step) for p in points]
        used = list(dict.fromkeys(cells))
        heat = []
        for lat, lon in heat_points:
            if reach:
                gap, near = min((max(abs(c[0] - lat), abs(c[1] - lon)), c) for c in used)
                if gap <= reach + 1e-9:
                    heat.append(near)
                    continue
            heat.append(snap((lat, lon), heat_step))
        if len(set(cells + heat)) <= MAX_LOCATIONS:
            return cells, heat

def forecasts(coords, start, end):
    """Hourly [wind, rain, snow] per coordinate. Repeated coordinates are fetched once."""
    fmt = lambda t: t.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:00")
    span = (fmt(start), fmt(end))
    keys = [(round(c[0], 2), round(c[1], 2), *span) for c in coords]
    # Results are held locally, so eviction can't remove a cell this request still needs.
    found = cached_cells(keys)
    missing = [k for k in dict.fromkeys(keys) if k not in found]
    for i in range(0, len(missing), 100):
        chunk = missing[i:i+100]
        data = get_json("https://api.open-meteo.com/v1/forecast", {
            "latitude": ",".join(str(k[0]) for k in chunk),
            "longitude": ",".join(str(k[1]) for k in chunk),
            "hourly": "wind_speed_10m,rain,showers,snowfall",
            "wind_speed_unit": "mph", "precipitation_unit": "inch",
            "start_hour": span[0], "end_hour": span[1]},
            keep=0)  # cells are cached below; a second cache would delay the hourly refresh
        fresh = {}
        for k, loc in zip(chunk, data if isinstance(data, list) else [data]):
            h = loc["hourly"]
            rows = list(zip(h["wind_speed_10m"], h["rain"], h["showers"], h["snowfall"]))
            if any(v is None for row in rows for v in row):
                raise ValueError("The forecast doesn't reach that far. Choose an earlier departure.")
            fresh[k] = [(w, r + s, snow) for w, r, s, snow in rows]
        store_cells(fresh)
        found.update(fresh)
    return [found[k] for k in keys]
