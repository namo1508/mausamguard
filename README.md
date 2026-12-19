[README.md](https://github.com/user-attachments/files/36597221/README.md)[Uploading R# MausamGuard

**Weather & Travel Safety Intelligence**  
*Know the weather. Anticipate the risk. Travel safer.*

> **Deployment Status:** Local FastAPI backend and frontend are working and verified. **AWS Lambda + Amazon API Gateway (HTTP API v2) integration is prepared and unit-tested locally via AWS SAM, but has NOT been deployed to AWS yet.**

---

## Problem Statement

Most consumer weather apps display raw numbers — temperature, humidity, and wind speed — without translating those atmospheric readings into practical, understandable travel-safety context. During Indian winters, sudden fog banks, sharp visibility drops, and low morning temperatures create real road-travel hazards that simple temperature cards fail to highlight.

## What MausamGuard Does

MausamGuard converts live forecast data from [Open-Meteo](https://open-meteo.com/) into **transparent, explainable weather-risk intelligence** focused on Indian winter conditions:

- Shows *why* a fog-risk or cold-risk level was assigned with exact factor scores and readings — never opaque scores or fabricated alerts.
- Translates actual atmospheric readings into rule-based winter travel precautions.
- Identifies the longest contiguous lower estimated fog-risk window in the next 24 hours.
- Adapts a full-screen dynamic atmospheric backdrop to real Open-Meteo WMO weather codes and day/night indicators behind translucent frosted-glass panels.

---

## Implemented Features

### Weather Intelligence & Safety
- **Exact Indian city lookup** via Open-Meteo Geocoding API (`country_code == "IN"`), deterministically selecting the highest-population match when multiple Indian locations share an exact name.
- **Current atmospheric overview:** Temperature, feels-like temperature, daily minimum/maximum, relative humidity, wind speed (10 m), visibility, dew point, dew-point spread, cloud cover, and precipitation sum with exact interval metadata (e.g., preceding 15-minute sum — not mislabeled as an instantaneous rainfall rate).
- **Fog-risk heuristic (0–10):** Evaluates dew-point spread, relative humidity, wind speed, and visibility using transparent thresholds, returning risk level (`LOW`, `MODERATE`, `HIGH`, or `UNAVAILABLE`), score, per-factor breakdown, completeness flag, and plain-English explanation.
- **Cold-risk heuristic:** Evaluates forecast daily minimum temperature (`< 5°C` HIGH, `5–10°C` MODERATE, `> 10°C` LOW, or `UNAVAILABLE` when missing) with an interactive threshold ruler and active tier highlights.
- **24-hour hourly forecast:** Local Chart.js 4.4.7 interactive chart with three toggleable views (*Temp & Dew*, *Visibility* with 1 km / 2 km lines, and *Fog Score* bar chart with threshold lines) plus a horizontally scrollable 24-hour timeline showing per-hour condition labels, humidity, wind, visibility, fog score, and risk badges.
- **Winter Travel Advisory:** Rule-based precautions triggered strictly by actual visibility, fog risk, cold risk, feels-like chill, wind speed, and humidity values.
- **Best Estimated Travel Window:** Finds the longest contiguous lower estimated fog-risk stretch in the next 24 hours, rendered alongside a colour-coded 24-hour fog-risk ribbon and explicit safety disclaimer.

### Immersive Weather-Responsive UI
- **Dynamic full-screen atmospheric stage:** Double-buffered cross-fading local backdrops (`clear-day`, `clear-night`, `partly-cloudy`, `overcast`, `fog`, `rain`, `thunderstorm`, `haze` — 1.27 MB total), GPU-composited cloud/fog drift veils, subtle solar/lunar glow, non-strobing distant lightning glow, and an adaptive HTML5 `<canvas>` particle layer (stars, wind-slanted rain/drizzle, snow, faint haze motes).
- **Frosted glassmorphism UI:** Translucent panels with crisp readability scrims, open-sky hero typography, custom SVG weather emblems, quick-pick Indian city chips, Enter-key search, loading skeletons, active navigation scroll-tracking, and responsive mobile drawer navigation.
- **Reliability & accessibility:** Safe DOM rendering (`textContent` / `createElement` / `createElementNS`, no `innerHTML` with API strings), `AbortController` request cancellation + 12 s timeout, strict stale-data clearing on failed searches, IST-safe timestamp formatting, and full `prefers-reduced-motion` support.
- **Development-only scene preview (`?preview=<key>`):** Strictly gated behind the URL query parameter for visual verification (`clear-day`, `clear-night`, `overcast`, `fog`, `rain-heavy`, `thunderstorm`, `haze`). Always displays a prominent **`SIMULATED TEST FIXTURE`** banner and never overrides live weather during normal browsing.

### Serverless Readiness (Not Yet Deployed)
- Framework-agnostic shared modules (`backend/weather_service.py`, `backend/risk.py`, `backend/conditions.py`) reused identically by both local FastAPI and `aws/lambda_function.py`.
- AWS SAM `template.yaml` and `Makefile` configured for Python 3.12, 256 MB memory, 15 s timeout, API Gateway HTTP API v2, CORS, and 7-day CloudWatch Logs retention.

---

## Technology Stack

| Layer | Technology |
| :--- | :--- |
| **Local Backend** | Python 3.13.5, FastAPI `0.168.3`, Uvicorn `0.58.0`, Requests `2.34.2` |
| **Serverless Adapter (Prepared)** | AWS Lambda (Python 3.12), Amazon API Gateway (HTTP API v2), AWS SAM, CloudWatch Logs |
| **Frontend** | HTML5, modular CSS3 (custom properties, frosted glass, animations), ES6 JavaScript (zero build step) |
| **Data Visualisation** | Chart.js `4.4.7` (bundled locally in `frontend/js/vendor/chart.umd.min.js`) |
| **Testing** | pytest `9.2.0` (unit & adapter tests with mocked Open-Meteo responses) |
| **External Weather Data** | Open-Meteo Geocoding API & Forecast API (no API key required) |

---

## Architecture Overview

See [docs/architecture.md](file:///Users/namomaravi/MausamGuard/docs/architecture.md) for detailed component documentation and Mermaid diagrams covering both the **active local architecture** and the **planned AWS serverless architecture**.

```text
MausamGuard/
├── README.md
├── Makefile                     # AWS SAM custom build target (minimal Lambda package)
├── template.yaml                # AWS SAM template (HTTP API v2 + Lambda + 7d logs)
├── .gitignore
├── backend/
│   ├── main.py                  # Local FastAPI adapter (/, /health, /weather)
│   ├── weather_service.py       # Shared Open-Meteo client & report assembler
│   ├── risk.py                  # Shared fog/cold risk, advisory & travel-window rules
│   ├── conditions.py            # Shared WMO weather-code & dry low-visibility mapper
│   └── requirements.txt         # Local backend dependencies
├── aws/
│   ├── lambda_function.py       # AWS Lambda HTTP API v2 handler (reuses backend/)
│   ├── requirements.txt         # Lambda runtime dependency (requests==2.34.2)
│   └── README.md                # IAM, costs, validation, deploy & teardown guide
├── frontend/
│   ├── index.html               # Semantic dashboard shell & atmospheric stage
│   ├── assets/weather/*.jpg     # 8 optimized local sky backdrops (1.27 MB total)
│   ├── css/
│   │   ├── atmosphere.css       # Dynamic sky cross-fade, cloud/fog veils, motion rules
│   │   └── styles.css           # Glassmorphism design system & responsive layouts
│   └── js/
│       ├── config.js            # API base URL, timeout, quick-pick cities, disclaimers
│       ├── weather-scene.js     # Backdrop switcher & canvas particle engine
│       ├── test-scenes.js       # Dev-only ?preview= simulated fixtures
│       ├── charts.js            # Local Chart.js 24h forecast views
│       ├── app.js               # Safe DOM rendering, fetch lifecycle & state management
│       └── vendor/chart.umd.min.js
├── tests/
│   ├── test_risk.py             # Risk thresholds, null guards, advisory & window tests
│   ├── test_conditions.py       # WMO mapping & conservative haze rule tests
│   ├── test_api.py              # Weather service & FastAPI adapter tests
│   └── test_lambda.py           # Lambda HTTP API v2 event & CORS tests
├── docs/
│   ├── architecture.md
│   └── requirements.md
├── main.py                      # Legacy Bhopal-only FastAPI prototype (kept untouched)
└── cold_risk.py                 # Legacy setup command snippet (kept untouched)
```

---

## Local Setup & Run Instructions

### 1. Start the FastAPI Backend (Port `8001`)

```bash
cd backend
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
uvicorn main:app --host 127.0.0.1 --port 8001
```

> Note: The frontend defaults to `http://127.0.0.1:8001` (configured in `frontend/js/config.js`). Running Uvicorn without `--port 8001` starts on port `8000` instead.

### 2. Serve the Frontend (Port `5500`)

In a second terminal from the `MausamGuard/` project root:

```bash
python3 -m http.server 5500 --bind 127.0.0.1 --directory frontend
```

Open `http://127.0.0.1:5500/` in your browser.

### 3. Optional Preview Mode (Visual Scene Testing Only)

To inspect individual atmospheric environments using clearly badged synthetic fixtures (never live data):

```text
http://127.0.0.1:5500/?preview=clear-day
http://127.0.0.1:5500/?preview=clear-night
http://127.0.0.1:5500/?preview=overcast
http://127.0.0.1:5500/?preview=fog
http://127.0.0.1:5500/?preview=rain-heavy
http://127.0.0.1:5500/?preview=thunderstorm
http://127.0.0.1:5500/?preview=haze
```

---

## API Endpoints

| Method | Path | Purpose | Status Codes |
| :--- | :--- | :--- | :--- |
| `GET` | `/` | Welcome message | `200` |
| `GET` | `/health` | Service health & data-source check | `200` |
| `GET` | `/weather?city=<name>` | Live weather, risk estimates, advisory, 24h forecast & best window | `200`, `400`, `404`, `503` *(Lambda also `500` on unhandled errors)* |

> **Note:** On local FastAPI, `city` defaults to `"Bhopal"` when omitted. On the AWS Lambda handler (`aws/lambda_function.py`), a missing `city` query parameter explicitly returns `400 Bad Request` (`{"detail": "Missing required query parameter: city"}`).

### Example Requests

```bash
curl http://127.0.0.1:8001/health
curl "http://127.0.0.1:8001/weather?city=Bhopal"
curl "http://127.0.0.1:8001/weather?city=Delhi"
curl -i "http://127.0.0.1:8001/weather?city=InvalidCityXYZ"   # 404
curl -i "http://127.0.0.1:8001/weather?city="                  # 400
```

### Key Response Fields (`GET /weather`)

- **Core weather (preserved contract):** `city`, `temperature`, `humidity`, `feels_like`, `wind_speed`, `dew_point`, `visibility`, `minimum_temperature`, `maximum_temperature`, `fog_risk`, `fog_score`, `fog_reason`, `cold_risk`, `cold_reason`, `weather_updated_at`, `hourly_forecast[]`.
- **Explainability & metadata (additive):** `state`, `country`, `latitude`, `longitude`, `fog_max_score`, `dew_point_spread`, `fog_data_complete`, `fog_missing_factors`, `fog_factors[]`, `cold_threshold_context`, `travel_advisory`, `best_travel_window`, `data_source`, `timezone`.
- **Atmospheric condition metadata (additive):** `weather_code`, `condition_key`, `condition_label`, `condition_basis`, `rain_intensity`, `is_day`, `cloud_cover`, `precipitation`, `rain`, `showers`, `snowfall`, `precipitation_interval_seconds`, `precipitation_unit`, `snowfall_unit`.

---

## Testing Instructions & Verified Results

### Automated Backend & Lambda Tests

```bash
cd /Users/namomaravi/MausamGuard
backend/.venv/bin/pytest -v tests
```

Latest verified result: **`34 passed in 0.19s`**
- `tests/test_api.py` (8 tests): Bhopal contract preservation, partial `null` & short hourly array handling, duplicate Indian city population tie-breaker, empty/too-long city validation (`400`), non-Indian/invalid city (`404`), timeout/HTTP error/malformed JSON (`503`), missing `current` object (`503`), FastAPI route & error mapping.
- `tests/test_conditions.py` (7 tests): clear day/night, partly cloudy/overcast, fog codes, drizzle/rain intensity strictly from WMO codes, snow/thunderstorm, conservative haze boundaries, missing/unknown WMO fallback.
- `tests/test_lambda.py` (6 tests): valid city (`200`), invalid city (`404`), missing/blank `city` (`400`), upstream failure (`503`), unhandled exception (`500` without leaking details), CORS preflight (`204`), `/`, `/health`, unknown route (`404`), unsupported method (`405`).
- `tests/test_risk.py` (13 tests): exact fog score boundaries (`0`, `3`, `4`, `6`, `7`, `10`), partial/all-null & non-numeric/boolean handling, cold thresholds (`4.9`, `5.0`, `10.0`, `10.1`, `None`, `True`), travel advisory generation, best travel window selection & fallbacks.

### Additional Checks Run
- **JavaScript syntax (`node --check`):** Passed for `config.js`, `weather-scene.js`, `test-scenes.js`, `charts.js`, and `app.js`.
- **Live Open-Meteo smoke test:** Verified `fetch_weather_report("Bhopal")` returned real current, daily, hourly, WMO `weather_code`, `is_day`, `cloud_cover`, and `precipitation_interval_seconds: 900` fields.
- **Browser QA (`http://127.0.0.1:5500/` → `:8001`):** Verified live Bhopal load, Lucknow (Enter) & Delhi (chip) searches, invalid city (`InvalidCityXYZ`) stale-data clearing and recovery, Chart.js 4.4.7 tab switching (*Temp & Dew*, *Visibility*, *Fog Score*), all 7 simulated `?preview=<key>` scenes with the visible `SIMULATED TEST FIXTURE` banner, Exit Preview return to live data, `390×844` mobile layout without horizontal overflow, HTTP `200` for all loaded `/assets/weather/*.jpg` files, and `0` console errors.
- **`sam validate`:** **Not run** — AWS SAM CLI is not currently installed on this machine.

---

## Weather Data Source & Attribution

Weather forecasts and geocoding are provided by **[Open-Meteo](https://open-meteo.com/)** (`geocoding-api.open-meteo.com` and `api.open-meteo.com`), requested in the `Asia/Kolkata` timezone. No API key is required for the public non-commercial tier.

---

## Risk-Score Methodology & Limitations

### Fog Risk Heuristic (Preserved Thresholds, Max Score = 10)

| Factor | Condition | Points |
| :--- | :--- | :---: |
| **Dew-point spread** (`T - Td`) | `<= 1.0 °C` | `+3` |
| | `<= 2.5 °C` | `+2` |
| **Relative humidity** | `>= 95%` | `+2` |
| | `>= 90%` | `+1` |
| **Wind speed (10 m)** | `<= 5 km/h` | `+2` |
| | `<= 10 km/h` | `+1` |
| **Visibility** | `< 1000 m` | `+3` |
| | `< 2000 m` | `+1` |

Classification: **`7–10` → HIGH** · **`4–6` → MODERATE** · **`0–3` → LOW** · all inputs missing → **`UNAVAILABLE`**.  
If only a subset of variables is available, scoring uses only available metrics without fabricating zeros, and `fog_data_complete: false` lists the missing factors.

### Cold Risk Heuristic (Preserved Thresholds)

| Daily Minimum Temperature | Risk Level |
| :--- | :---: |
| `< 5 °C` | `HIGH` |
| `5 – 10 °C` | `MODERATE` |
| `> 10 °C` | `LOW` |
| Missing / non-numeric | `UNAVAILABLE` |

### Limitations & Disclaimer
- MausamGuard uses **rule-based heuristic estimates** — it does **not** use machine learning, predict traffic accidents, or guarantee safe travel.
- Estimates are **not official IMD (India Meteorological Department) warnings** or certified meteorological forecasts.
- Standard Open-Meteo WMO codes do not directly identify dust storms or air-quality events. Dry reduced-visibility scenes are labeled conservatively as *"Reduced visibility (possible haze)"* only when a dry WMO code (`0–3`), visibility `< 5000 m`, humidity `< 75%`, and `LOW` fog risk coincide.
- Precipitation values returned by Open-Meteo (`current.precipitation`, `hourly.precipitation`) are **accumulated interval sums** (e.g., preceding 15 minutes for `current`), not instantaneous `mm/h` rates. Rain-scene intensity tiers come strictly from WMO weather codes.
- City lookup requires an **exact case-insensitive Indian city name** matching Open-Meteo's geocoding database.
- A lower estimated fog-risk travel window is a relative forecast comparison, **not a guarantee of safe road conditions**.

---

## AWS Integration (Prepared, Not Yet Deployed)

AWS serverless files are ready in `template.yaml`, `Makefile`, `aws/lambda_function.py`, `aws/requirements.txt`, and `aws/README.md`, with **no AWS resources currently deployed**.  
See [aws/README.md](file:///Users/namomaravi/MausamGuard/aws/README.md) for IAM permissions, Free Tier cost breakdown, validation, deployment, verification, and teardown steps.

---

## Screenshots

No screenshot image files are committed inside the repository yet. To add them for hackathon submission, capture and store desktop/mobile views (e.g., `docs/screenshots/`) and link them here.

*(Legacy files `main.py` and `cold_risk.py` remain at the repository root untouched.)*
EADME.md…]()
