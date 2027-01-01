"""Django settings, URLs and views. Run: python config.py runserver"""
import json, logging, math, os, sys, traceback
from datetime import datetime, timedelta, timezone
from pathlib import Path
import django
from django.conf import settings

DIST = Path(__file__).resolve().parent.parent / "frontend" / "dist"
settings.configure(
    DEBUG=os.getenv("DEBUG") == "1", ROOT_URLCONF=__name__,
    SECRET_KEY=os.getenv("SECRET_KEY", "dev-only"), ALLOWED_HOSTS=["*"],
    MIDDLEWARE=["whitenoise.middleware.WhiteNoiseMiddleware"],
    WHITENOISE_ROOT=DIST, WHITENOISE_INDEX_FILE=True)
django.setup()

from django.core.wsgi import get_wsgi_application
from django.http import JsonResponse
from django.urls import path
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_POST
import requests
import risk, services

def build_plan(body):
    load, every = float(body["load"]), int(body["interval"])
    depart = datetime.fromisoformat(body["departure"].replace("Z", "+00:00"))
    now = datetime.now(timezone.utc)
    if every not in (10, 25, 50) or not 0 <= load <= 80000:
        raise ValueError("Use a 10, 25 or 50 mile interval and a load of 0–80,000 lb.")
    if depart < now - timedelta(hours=1):
        raise ValueError("Departure is in the past.")
    services.start_clock()
    a, b = services.geocode(body["origin"]), services.geocode(body["destination"])
    routes = services.three_routes(a, b, load)
    start = depart.replace(minute=0, second=0, microsecond=0)
    end = depart + timedelta(hours=max(49, max(r["hours"] for r in routes) + 2))
    hour = lambda t: math.ceil((t - start).total_seconds() / 3600)

    # Checkpoints of all routes and the heatmap are fetched together, so they can share forecasts.
    samples = [services.sample(r["coords"], r["miles"], every) for r in routes]
    # Heatmap: route points plus both sides, deduplicated on a 0.4° grid.
    heat_points = sorted({(round((lat+d)*2.5)/2.5, round((lon+d2)*2.5)/2.5)
        for r in routes for _, (lat, lon) in services.sample(r["coords"], r["miles"], 50)
        for d in (-.4, 0, .4) for d2 in (-.4, 0, .4)})
    cells, heat_cells = services.share_cells([c for s in samples for _, c in s], heat_points)
    data = services.forecasts(cells + heat_cells, start, end)
    series_for = iter(data[:len(cells)])

    for n, route in enumerate(routes):
        points = []
        for (mile, (lat, lon)), series in zip(samples[n], series_for):
            eta = depart + timedelta(hours=route["hours"] * mile / route["miles"])
            wind, rain, snow = series[hour(eta)]
            points.append({"lat": lat, "lon": lon, "mile": round(mile, 1), "eta": eta.isoformat(),
                           "wind": wind, "rain": round(rain, 2), "snow": snow,
                           "risk": risk.classify(wind, rain, snow, load)})
        route.update(risk.summarize(points, route["miles"]), id=n, checkpoints=points,
                     miles=round(route["miles"], 1), hours=round(route["hours"], 2),
                     coords=route["coords"][::max(1, len(route["coords"]) // 1500)] + [route["coords"][-1]])
    routes.sort(key=risk.rank_key)

    first = hour(depart)
    heat = [{"lat": c[0], "lon": c[1], "wx": series[first:first+49],
             "risk": [risk.score(*v, load) for v in series[first:first+49]]}
            for c, series in zip(heat_points, data[len(cells):])]
    return {"routes": routes, "heat": heat, "departure": depart.isoformat()}

@csrf_exempt
@require_POST
def plan(request):
    try:
        return JsonResponse(build_plan(json.loads(request.body)))
    except (KeyError, TypeError):
        return JsonResponse({"error": "A field is missing, or TOMTOM_KEY isn't set."}, status=400)
    except services.RateLimited as e:
        return JsonResponse({"error": str(e), "retry_after": e.retry_after}, status=429)
    except ValueError as e:
        return JsonResponse({"error": str(e)}, status=400)
    except requests.RequestException as e:
        host = e.request.url.split("/")[2] if e.request else "a service"
        return JsonResponse({"error": f"{type(e).__name__} from {host}. Try again."}, status=502)
    except Exception:
        # Without this, DEBUG=1 would send a traceback page whose local variables hold the API key.
        # The traceback can quote a request URL, so the key is removed before logging.
        trace, key = traceback.format_exc(), os.getenv("TOMTOM_KEY")
        logging.getLogger(__name__).error("Planning failed\n%s", trace.replace(key, "***") if key else trace)
        return JsonResponse({"error": "Something went wrong. Try again."}, status=500)

urlpatterns = [path("api/plan", plan)]
application = get_wsgi_application()

if __name__ == "__main__":
    from django.core.management import execute_from_command_line
    execute_from_command_line(sys.argv)
