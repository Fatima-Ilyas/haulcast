# Haulcast: weather-aware truck routing (React + Django)

Enter an origin, destination, departure time and load weight. Haulcast compares up to 3 truck routes using the
forecast at each checkpoint's estimated arrival time, and ranks them by risk, then time.

## Links
- Live app: https://truck-routing-chi.vercel.app
- Video walkthrough: YOUR_LOOM_LINK

## Tech stack
React, Vite and Leaflet · Django · TomTom (geocoding and truck routing) · Open-Meteo (weather)

## Run locally
Get a free key at developer.tomtom.com. Open-Meteo needs none.

    cd backend && pip install -r requirements.txt
    TOMTOM_KEY=xxx DEBUG=1 python config.py runserver
    cd frontend && npm install && npm run dev     # second terminal

In Windows PowerShell, set the variables first: `$env:TOMTOM_KEY="xxx"; $env:DEBUG="1"; python config.py runserver`

Tests: `cd backend && python -m unittest`. Frontend build: `cd frontend && npm run build`.

## Deploy to Vercel
Create two Vercel projects from this repository. Deploy the backend first, because the frontend needs its address.

### 1. Backend (Django)
- **Root Directory:** `backend`
- **Environment variables:** `TOMTOM_KEY` and `SECRET_KEY` (any long random string). Don't set `DEBUG`.
  Redeploy after changing a variable.
- No build settings are needed. Vercel installs `requirements.txt` and serves the WSGI `application` from
  `wsgi.py`, which imports it from `config.py`.

Don't add a `pyproject.toml` just to name the entry point: Vercel would then read dependencies from it instead of
`requirements.txt`.

### 2. Frontend (Vite)
- In `frontend/vercel.json`, replace `YOUR-BACKEND-PROJECT.vercel.app` with the backend's production domain, then
  commit that change. Use the production domain: deployment protection can block other deployment URLs.
- **Root Directory:** `frontend` (framework preset: Vite). No environment variables are needed.

The browser calls `/api/plan` on the frontend's domain and Vercel forwards it to the backend, so no CORS setup is
needed. The TomTom key stays on the backend.

### Limits to know about
- A forwarded request must finish within 120 seconds.
- A response can be at most 4.5 MB.
- The in-memory caches belong to each running instance, so they are often empty after a quiet period.

## What the app shows
- A card per route (recommended label, worst risk, distance, duration, average risk, miles at each risk level)
  and a "Why Route 1?" box. It puts Route 1 beside every other route (No Travel, Severe and High miles, average risk,
  driving time), gives a short reason for each comparison and highlights the first measure that differs. With only one
  route it shows that route's values and says there is nothing to compare.
- A checkpoint table for the selected route (mile, ETA, wind, risk).
- A map with every route and its checkpoints: the selected route is solid, the others dashed. Hover a route for its
  summary; hover or click a checkpoint for risk, ETA, wind, rain and snow.
- A corridor risk heatmap with a 0–48 h slider, Play/Pause, a legend and the corridor's highest wind, rain and snow.
  The slider only restyles the existing map layers; it doesn't call the API.
- All times are in the viewer's time zone, which is named in the header.

## How routes are ranked
Routes are compared on these in order. The first one that differs decides, and lower is better:

1. Miles at No Travel
2. Miles at Severe
3. Miles at High
4. Average risk (0 = Low to 4 = No Travel, weighted by distance)
5. Driving time

**Time only breaks ties.** It counts only when all four risk measures are equal, so a route with slightly fewer
High miles wins over a much faster one (if their No Travel and Severe miles are equal). Miles are compared to 0.1
and average risk to 0.001.

## Arrival times ignore rest breaks
Each checkpoint's ETA is the departure time plus its share of TomTom's driving time, in proportion to distance.
**Rest breaks, hours-of-service limits, fuel stops and loading are not included.** On long trips the truck will
really arrive later, so later checkpoints may be assessed against the forecast for the wrong hours.

## Weather grid and caching
- Forecasts come from a shared **0.2° grid** (roughly 14 miles north–south). Each checkpoint and heatmap point is
  rounded to the nearest grid point, and nearby points and routes share one Open-Meteo forecast.
- Heatmap points are the routes sampled every 50 miles, plus points 0.4° to each side, deduplicated at 0.4° spacing.
- Grid forecasts are cached in memory for 1 hour, at most 5,000 entries (oldest dropped first). Geocoding and
  routing responses are cached for 15 minutes. Caches are per server process or instance and empty on restart.

## Decisions and assumptions
- TomTom gives truck-mode routing. If it returns under 3 routes, detours are forced through a via point; a detour is
  kept only if its length differs by more than 1% from the others, so fewer than 3 routes are possible.
- Checkpoints are every 10, 25 or 50 miles, plus origin and destination. Each one covers the road halfway to its
  neighbours.
- Forecast uses sustained 10 m wind (not gusts), for the first full hour at or after the ETA.
- Shared table boundaries go to the higher level, except exactly 1.00 in rain (Severe) and 3.0 in snow (Severe).
- Vehicle weight = 35,000 lb empty truck + load. Load rules use the load alone.
- The heatmap shows risk level (not one weather variable), 0–48 h from departure.
