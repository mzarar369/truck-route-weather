# Weather-Aware Truck Routing

Live demo: https://truck-route-weather-nine.vercel.app

A React + Django web app that helps a truck driver choose the safest route based on weather, load weight and travel time.

## What it does

The driver enters:

- Origin and destination
- Departure date and time
- Load weight

The app then:

- **Generates 3 route options** using a routing API (OSRM).
- **Samples weather every 10, 25 or 50 miles** (the user picks the interval), using the truck's estimated arrival time at each checkpoint (Open-Meteo hourly forecast).
- **Calculates weather risk** at every checkpoint with the risk and load rules below.
- **Recommends the best route**, balancing weather risk and travel time.
- **Shows everything on a map:** all routes, checkpoints coloured by risk, risk levels, ETAs and route summaries.
- **Shows a weather heatmap** along the trip corridor, with a 0–48 hour forecast slider.

## Risk rules

| Condition | Low | Moderate | High | Severe | No Travel |
|---|---|---|---|---|---|
| Wind | < 25 mph | 25–34 | 35–44 | 45–54 | ≥ 55 mph |
| Rain | < 0.10 in/hr | 0.10–0.25 | 0.25–0.50 | 0.50–1.00 | > 1.00 |
| Snow | < 0.5 in/hr | 0.5–1.0 | 1.0–2.0 | 2.0–3.0 | > 3.0 |

Load rules:

- ≥ 55 mph → No Travel for any load
- 45–54 mph and > 30,000 lb → No Travel
- 35–44 mph and > 40,000 lb → Severe

A checkpoint's risk is the worst of wind, rain and snow, after the load rules.

## Route recommendation

Routes are ranked by:

1. Fewest Severe miles
2. Fewest High miles
3. Lowest average risk
4. Shortest travel time

Each checkpoint covers the road halfway to its neighbours, and those miles are added up per risk level for each route. Average risk is the distance-weighted mean of the levels (Low = 0 … No Travel = 4).

## Assumptions

- **Band edges:** each band includes its lower edge (25 mph is Moderate, 0.25 in/hr rain is High). The top bands for rain and snow are "greater than", so exactly 1.00 in/hr rain is still Severe.
- **No Travel miles** are ranked even before Severe miles, since they are worse.
- **Third route:** when OSRM returns fewer than 3 routes, extra options are made by routing through a via point to the side of the fastest route. One is kept only if it is clearly different and not much longer.
- **Truck ETAs:**
  - Speed is capped at 65 mph.
  - Simplified hours-of-service breaks can be switched on: 30 minutes after 8 hours of driving, 10 hours of rest after 11 hours of driving.
- **Wind** uses sustained wind speed; gusts are shown for information.
- **Rain** is rain plus showers.

## Tech stack

- **Backend:** Django (Python), OSRM for routes, Open-Meteo for the forecast, Photon for geocoding. No API keys needed.
- **Frontend:** React, TypeScript, Vite, Leaflet. The heatmap is a canvas image overlay with all 49 hours prepared once, so the slider updates instantly.

## Run locally

Requirements: Python 3.11+ and Node 20.19+.

**Backend:**

```bash
cd backend
python -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\Activate.ps1
pip install -r requirements-dev.txt
python manage.py runserver       # http://127.0.0.1:8000
```

**Frontend**, in a second terminal:

```bash
cd frontend
npm install
npm run dev                      # http://localhost:5173
```

## Tests

```bash
cd backend && pytest
cd frontend && npm test
```

## Deploy

Vercel (used for the live demo): import the repo, keep the defaults, deploy. `vercel.json` builds the React app as static files and runs the Django API as a Python function (`api/index.py`). No environment variables are needed.

Docker: the `Dockerfile` builds the frontend and serves it from Django in one container. `render.yaml` deploys it on Render.
