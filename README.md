<div align="center">

# MausamGuard

**Weather & Travel Safety Intelligence**  
*Know the weather. Anticipate the risk. Travel safer.*

<p>
  <a href="https://warm-tartufo-cbe16c.netlify.app/"><strong>Live App</strong></a> ·
  <a href="https://github.com/namo1508/mausamguard"><strong>GitHub Repository</strong></a> ·
  <a href="https://youtu.be/4gCsPBkXmRA"><strong>Demo Video</strong></a> ·
  <a href="docs/architecture.md"><strong>Architecture Docs</strong></a> ·
  <a href="aws/README.md"><strong>AWS SAM Guide</strong></a>
</p>

<p>
  <img src="https://img.shields.io/badge/Python-3.12%20%7C%203.13-3776AB?logo=python&logoColor=white" alt="Python" />
  <img src="https://img.shields.io/badge/FastAPI-0.168-009688?logo=fastapi&logoColor=white" alt="FastAPI" />
  <img src="https://img.shields.io/badge/Chart.js-4.4.7-FF6384?logo=chartdotjs&logoColor=white" alt="Chart.js" />
  <img src="https://img.shields.io/badge/AWS%20SAM-Local%20Validated-FF9900?logo=amazonaws&logoColor=white" alt="AWS SAM (Local Validated)" />
  <img src="https://img.shields.io/badge/Tests-61%20Passed-2EA043?logo=pytest&logoColor=white" alt="61 Tests Passed" />
</p>

</div>

---

## Watch the Official Demo

[![Watch the MausamGuard Official Demo](https://img.youtube.com/vi/4gCsPBkXmRA/maxresdefault.jpg)](https://www.youtube.com/watch?v=4gCsPBkXmRA)

Direct link: [https://youtu.be/4gCsPBkXmRA](https://youtu.be/4gCsPBkXmRA)

---

## Overview

**MausamGuard** is a Weather and Travel Safety Intelligence platform that transforms weather information into understandable winter-risk insights. It helps users explore current weather conditions, understand estimated cold and fog risks, view supported hourly forecasts, and access weather-based travel advisories.

### Why MausamGuard?

Most consumer weather apps display raw numbers — temperature, humidity, and wind speed — without translating those readings into practical travel-safety context. During Indian winters, sudden fog banks, sharp visibility drops, and low morning temperatures create real road-travel hazards that simple temperature cards fail to highlight.

MausamGuard bridges that gap by pairing live atmospheric data with **transparent, explainable heuristic rules**, showing *why* each risk level was generated, *where* each measurement or forecast came from, and *when* data is unavailable rather than fabricating scores.

> **Hosting & Deployment Status:**  
> The public application is currently hosted on **[Netlify](https://warm-tartufo-cbe16c.netlify.app/)** (frontend) and **Render** (`https://mausamguard-api.onrender.com`, FastAPI backend).  
> An **AWS Lambda + Amazon API Gateway (HTTP API v2)** backend is packaged, validated, and locally tested with **AWS SAM CLI**, but **has NOT been deployed to AWS**.

---

## Quick Links

| Resource | Link |
| :--- | :--- |
| **Live Application** | [https://warm-tartufo-cbe16c.netlify.app/](https://warm-tartufo-cbe16c.netlify.app/) |
| **GitHub Repository** | [https://github.com/namo1508/mausamguard](https://github.com/namo1508/mausamguard) |
| **Official Demo Video** | [https://youtu.be/4gCsPBkXmRA](https://youtu.be/4gCsPBkXmRA) |
| **Architecture Reference** | [docs/architecture.md](docs/architecture.md) |
| **Requirements & Rules** | [docs/requirements.md](docs/requirements.md) |
| **AWS SAM Guide** | [aws/README.md](aws/README.md) |

---

## Application Screenshots

All screenshots below are captured directly from the live deployed MausamGuard web application (`Bhopal`, `20 Dec, 08:30 PM IST`).

### Main Dashboard & City Search
Search any supported Indian city or jump quickly between major winter-fog cities (`Bhopal`, `Delhi`, `Lucknow`, `Jaipur`, `Amritsar`, `Varanasi`), with live weather status, provenance labels, and summary risk indicators.

![MausamGuard main dashboard with city search and live Bhopal weather overview](docs/screenshots/dashboard-overview.jpg)

### Live Weather Information
Current temperature, feels-like temperature, daily min/max range, humidity, wind speed, visibility (`Airport proxy: NOAA METAR (VABP, 7.7 km)`), dew point (`MET Norway forecast`), cloud cover, and precipitation sum alongside current fog-risk and daily cold-risk cards.

![MausamGuard live weather information showing Bhopal haze observation and current risk summaries](docs/screenshots/live-weather-overview.jpg)

### Cold & Fog Risk Analysis
Explainable factor-by-factor breakdown for the composite heuristic fog-risk score (`0–10`) alongside the daily minimum temperature cold-risk ruler and active threshold tier.

![MausamGuard cold and fog risk breakdown and explainability panels](docs/screenshots/risk-analysis.jpg)

### Hourly Forecast & Trends
Interactive 24-hour forecast chart (toggleable between *Temp & Dew*, *Visibility*, and *Fog Score* with `MOD (4)` and `HIGH (7)` threshold lines) paired with a horizontally scrollable hourly timeline displaying per-hour data provenance.

![MausamGuard 24-hour hourly forecast chart and timeline cards](docs/screenshots/hourly-forecast.jpg)

### Winter Travel Advisory & Best Estimated Travel Window
Rule-based precautions derived from current weather readings alongside the longest contiguous lower estimated fog-risk window, a 24-hour fog-risk ribbon, and explicit safety disclaimers noting airport-TAF proxy coverage.

![MausamGuard winter travel advisory and best estimated travel window](docs/screenshots/travel-advisory-window.jpg)

---

## Features

- **City-based weather search:** Exact case-insensitive Indian city lookup (`country_code == "IN"`) via Open-Meteo Geocoding, with quick-pick city chips, Enter-key submission, and deterministic highest-population selection for duplicate city names.
- **Current weather information:** Temperature, feels-like temperature, daily minimum and maximum, cloud cover, precipitation sum with interval metadata, and IST-formatted update timestamps.
- **Key atmospheric variables:** Temperature, humidity, wind speed (10 m), dew point (with dew-point spread), and visibility — each accompanied by explicit source attribution.
- **Explainable cold-risk assessment:** Rule-based daily cold-risk classification (`LOW`, `MODERATE`, `HIGH`, or `UNAVAILABLE`) derived from forecast minimum temperature with a visual threshold ruler.
- **Explainable fog-risk assessment:** Composite heuristic score (`0–10`) evaluating dew-point spread, relative humidity, wind speed, and visibility, showing exact points per factor and plain-English reasoning.
- **Hourly weather and supported fog-risk forecasts:** Interactive 24-hour Chart.js visualizations (*Temp & Dew*, *Visibility*, *Fog Score*) and a scrollable hourly timeline populated only where genuine inputs exist.
- **Weather-based travel advisory:** Practical winter driving and clothing precautions triggered strictly by transparent threshold rules on current readings.
- **Estimated best travel windows:** Identifies the longest contiguous lower estimated fog-risk stretch in the next 24 hours when sufficient consecutive forecast coverage exists (at least 3 hours for TAF fallback data).
- **Transparent handling of unavailable data:** Missing or unsupported fields are never fabricated or treated as low risk; they are marked `UNAVAILABLE` with explicit provenance labels distinguishing forecast values, observed airport METAR visibility, and period-based airport TAF forecasts.
- **Multi-provider resilience:** Uses Open-Meteo as the primary provider with a bounded 10-minute in-memory TTL cache for successful Open-Meteo responses, and falls back to **MET Norway Locationforecast 2.0 (`/complete`)** + **NOAA Aviation Weather METAR/TAF** when Open-Meteo is unavailable or rate-limited.

---

## Technology Stack

| Layer | Technologies |
| :--- | :--- |
| **Frontend** | HTML5, CSS3 (responsive glassmorphism design system), JavaScript (ES6, zero build step), Chart.js `4.4.7` (bundled locally) |
| **Backend** | Python (`3.12` / `3.13`), FastAPI `0.168.3`, Uvicorn `0.58.0`, Requests `2.34.2` |
| **Weather Data** | Open-Meteo (Geocoding & Forecast APIs), MET Norway Locationforecast 2.0 (`/complete`) |
| **Visibility Data** | NOAA Aviation Weather (`aviationweather.gov`) METAR (observed) & TAF (period forecast) |
| **AWS (Local / Prepared)** | AWS Lambda (`python3.12`), Amazon API Gateway (HTTP API v2), AWS Serverless Application Model (SAM CLI), CloudWatch Logs |
| **Testing** | Pytest `9.2.0` |

---

## Architecture

MausamGuard keeps its weather-fetching, fallback, condition-mapping, and risk-estimation logic in framework-agnostic Python modules under `backend/`. Both the FastAPI app (local and Render) and the AWS Lambda handler reuse the exact same modules without duplicating business logic.

```mermaid
flowchart LR
    User["User Browser"] --> Frontend["Frontend (HTML / CSS / JS / Chart.js)\nHosted on Netlify"]

    Frontend -->|"HTTPS GET /weather?city=..."| FastAPI["FastAPI Backend\nbackend/main.py\n(Local & Render)"]
    Frontend -.->|"Planned / Not Deployed"| APIGW["Amazon API Gateway\nHTTP API v2"]
    APIGW -.-> Lambda["AWS Lambda Handler\naws/lambda_function.py\n(Validated Locally via SAM)"]

    FastAPI --> Shared["Shared Backend Logic\nweather_service.py · met_norway.py\nrisk.py · conditions.py"]
    Lambda -.-> Shared

    Shared -->|"Primary + 10m TTL Cache"| OpenMeteo["Open-Meteo\nGeocoding & Forecast APIs"]
    Shared -->|"Fallback Weather & Dew Point"| MetNorway["MET Norway\nLocationforecast 2.0"]
    Shared -->|"Fallback Visibility Proxy"| NOAA["NOAA Aviation Weather\nMETAR & TAF APIs"]
```

> Dashed arrows indicate the AWS serverless path that is implemented, packaged, and validated locally with AWS SAM CLI, **not currently deployed to AWS**.

### Repository Structure

```text
mausamguard/
├── README.md
├── Makefile                     # AWS SAM custom build target (minimal Lambda package)
├── template.yaml                # AWS SAM template (HTTP API v2 + Lambda + 7d logs)
├── .gitignore
├── backend/
│   ├── main.py                  # FastAPI adapter (/, /health, /weather)
│   ├── weather_service.py       # Primary Open-Meteo client, 10m TTL cache & fallback orchestration
│   ├── met_norway.py            # MET Norway + NOAA METAR/TAF fallback adapter
│   ├── risk.py                  # Heuristic fog/cold risk, travel advisory & best-window rules
│   ├── conditions.py            # WMO weather-code & conservative haze condition mapper
│   └── requirements.txt         # FastAPI, Uvicorn, Requests, Pytest
├── aws/
│   ├── lambda_function.py       # AWS Lambda HTTP API v2 adapter (reuses backend/)
│   ├── requirements.txt         # Minimal Lambda runtime dependency (requests==2.34.2)
│   └── README.md                # IAM, Free Tier costs, validation, deploy & teardown guide
├── frontend/
│   ├── index.html               # Semantic dashboard shell & atmospheric stage
│   ├── assets/weather/          # 8 local atmospheric sky backdrops (1.27 MB total)
│   ├── css/
│   │   ├── atmosphere.css       # Dynamic sky cross-fade, cloud/fog veils & motion rules
│   │   └── styles.css           # Responsive glassmorphism design system
│   └── js/
│       ├── config.js            # API base URL, timeout, quick-pick cities & disclaimers
│       ├── weather-scene.js     # Backdrop switcher & canvas particle engine
│       ├── test-scenes.js       # Dev-only ?preview= simulated fixtures
│       ├── charts.js            # Local Chart.js 24-hour forecast views
│       ├── app.js               # Safe DOM rendering, fetch lifecycle & state management
│       └── vendor/chart.umd.min.js
├── tests/
│   ├── test_api.py              # Weather service & FastAPI endpoint tests
│   ├── test_cache.py            # 10-minute TTL cache & concurrency tests
│   ├── test_conditions.py       # WMO mapping & conservative haze tests
│   ├── test_fallback.py         # MET Norway & NOAA METAR fallback tests
│   ├── test_lambda.py           # Lambda HTTP API v2 handler & CORS tests
│   ├── test_risk.py             # Fog/cold thresholds, advisory & window tests
│   └── test_taf.py              # NOAA TAF segment matching & coverage tests
├── docs/
│   ├── architecture.md          # Detailed system architecture documentation
│   ├── requirements.md          # Functional & non-functional requirements
│   └── screenshots/             # Live application screenshots used in this README
├── main.py                      # Legacy Bhopal-only FastAPI prototype (kept untouched)
└── cold_risk.py                 # Legacy setup snippet (kept untouched)
```

---

## AWS Implementation

MausamGuard includes a complete serverless backend adapter built with **AWS Lambda** and **AWS Serverless Application Model (SAM CLI)** — **not** just documentation or logos:

- **Handler (`aws/lambda_function.py`):** Exposes `/`, `/health`, and `/weather?city=<name>` for API Gateway HTTP API v2 with JSON content types, CORS headers, and structured error codes (`400`, `404`, `405`, `500`, `503`). Directly imports and reuses `backend/weather_service.py`, `backend/met_norway.py`, `backend/risk.py`, and `backend/conditions.py`.
- **Infrastructure template (`template.yaml`):** Defines an HTTP API v2 entry point, a `python3.12` Lambda function (`256 MB` memory, `15 s` timeout, `x86_64`), CORS configuration, and a CloudWatch log group with `7`-day retention.
- **Packaging (`Makefile`):** Installs Linux `manylinux2014_x86_64` `cp312` wheels from `aws/requirements.txt` (`requests==2.34.2`) alongside only the Lambda handler and shared backend modules.
- **Local verification:**
  - `sam validate --lint` passes with zero warnings.
  - `sam build` succeeds locally and produces a Python 3.12 Linux `x86_64` artifact with verified module imports and `/health` handler response.
  - `tests/test_lambda.py` verifies route handling, error responses, missing-parameter validation, and CORS preflight locally.

> **Important:** The live public site currently runs on **Netlify** (frontend) and **Render** (FastAPI backend). **AWS Lambda has NOT been deployed to AWS.** For IAM permissions, expected costs, deployment, and teardown commands, see [aws/README.md](aws/README.md).

---

## Risk Methodology & Disclaimer

All risk levels, scores, advisories, and travel windows are **transparent, rule-based heuristic estimates** derived from available weather measurements and forecasts. They are **not** machine-learning predictions, certified meteorological forecasts, or official warnings.

### Fog Risk Heuristic (`0–10` Scale)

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

**Classification:** `7–10` → **`HIGH`** · `4–6` → **`MODERATE`** · `0–3` → **`LOW`** · Missing required inputs → **`UNAVAILABLE`**.

### Cold Risk Heuristic

| Forecast Daily Minimum Temperature | Risk Level |
| :--- | :---: |
| `< 5 °C` | `HIGH` |
| `5 – 10 °C` | `MODERATE` |
| `> 10 °C` | `LOW` |
| Missing / non-numeric | `UNAVAILABLE` |

### Data Provenance & Important Limitations

- **METAR provides observed airport visibility:** During Open-Meteo outages, current visibility comes from the nearest Indian station in NOAA Aviation Weather METAR within `60 km` and no older than `3 hours`. Observations with missing timestamps or older than 3 hours are rejected.
- **TAF provides period-based airport visibility forecasts:** Hourly fallback visibility matches prevailing TAF segments (`base`, `FM`, `BECMG`) to MET Norway hourly timestamps. Transient `TEMPO` and probabilistic (`PROB30`, `PROB40`) groups are excluded from the main heuristic score, and forecasts are never extrapolated outside TAF validity.
- **Airport visibility is only a proxy, not city-wide visibility:** Microclimates, highways, and local fog pockets can differ substantially from nearby airport conditions.
- **Forecast coverage varies by city:** Some nearest stations issue METAR observations only (without TAF forecasts), or cities may lie more than `60 km` from an eligible reporting station.
- **Unsupported forecast periods are marked unavailable:** Hours lacking genuine visibility or dew-point data keep `visibility: null`, `fog_risk: "UNAVAILABLE"`, and `fog_score: null` — they are never treated as low risk or bridged when estimating travel windows.
- **Precipitation & haze labels:** Open-Meteo precipitation values are accumulated interval sums (not instantaneous `mm/h` rates). Dry reduced-visibility scenes are labeled conservatively when WMO codes do not directly report haze or dust.
- **Official guidance disclaimer:** MausamGuard **does not replace official IMD (India Meteorological Department) warnings** or professional travel-safety guidance. A comparatively lower estimated fog-risk window is **not** a guarantee of safe road conditions.

---

## Installation & Local Development

MausamGuard uses plain HTML, CSS, and JavaScript on the frontend — **no Node.js build process is required**.

### 1. Clone the Repository

```bash
git clone https://github.com/namo1508/mausamguard.git
cd mausamguard
```

### 2. Set Up Python Virtual Environment & Install Backend Dependencies

```bash
cd backend
python3 -m venv .venv
source .venv/bin/activate        # On Windows: .venv\Scripts\activate
pip install -r requirements.txt
```

### 3. Start the FastAPI Backend

From inside the `backend/` directory (with the virtual environment activated):

```bash
uvicorn main:app --host 127.0.0.1 --port 8001
```

Quick check in another terminal:

```bash
curl http://127.0.0.1:8001/health
curl "http://127.0.0.1:8001/weather?city=Bhopal"
```

### 4. Run the Frontend Locally

`frontend/js/config.js` points to the live Render backend (`https://mausamguard-api.onrender.com`) for production. To test against your local FastAPI server on port `8001`, either temporarily set `DEFAULT_API_BASE` in `frontend/js/config.js` to `"http://127.0.0.1:8001"` or define `window.MAUSAMGUARD_API_BASE = "http://127.0.0.1:8001"` before `app.js` loads.

From the repository root:

```bash
python3 -m http.server 5500 --bind 127.0.0.1 --directory frontend
```

Open `http://127.0.0.1:5500/` in your browser.

*(Optional visual QA: append `?preview=clear-day`, `clear-night`, `overcast`, `fog`, `rain-heavy`, `thunderstorm`, or `haze` to inspect clearly badged `SIMULATED TEST FIXTURE` atmospheric scenes without affecting live weather.)*

### 5. Run Automated Tests

From the repository root:

```bash
backend/.venv/bin/pytest -v tests
```

Latest verified test result: **`61 passed`** covering `test_api.py`, `test_cache.py`, `test_conditions.py`, `test_fallback.py`, `test_lambda.py`, `test_risk.py`, and `test_taf.py`.

### 6. Validate and Build the AWS SAM Application (Local Only)

With [AWS SAM CLI](https://docs.aws.amazon.com/serverless-application-model/latest/developerguide/install-sam-cli.html) installed, run from the repository root:

```bash
sam validate --lint
sam build
```

This validates `template.yaml` and builds the Python 3.12 Linux `x86_64` Lambda package into `.aws-sam/build` without deploying anything to AWS.

---

## API Endpoints

| Method | Path | Description | Status Codes |
| :--- | :--- | :--- | :--- |
| `GET` | `/` | Welcome message | `200` |
| `GET` | `/health` | Service health and primary data-source check | `200` |
| `GET` | `/weather?city=<name>` | Weather data, risk scores, advisory, 24h forecast, provenance & best travel window | `200`, `400`, `404`, `503` *(Lambda also `500` on unhandled errors)* |

> On local FastAPI, omitting `city` defaults to `"Bhopal"`. On the AWS Lambda handler, a missing `city` query parameter explicitly returns `400 Bad Request`.

---

## Data Attribution & Notes

- **Open-Meteo:** Geocoding & forecast data (`https://open-meteo.com/`), requested in `Asia/Kolkata`.
- **MET Norway:** Locationforecast 2.0 (`https://api.met.no/`) fallback weather, apparent temperature, humidity, wind, and dew point.
- **NOAA Aviation Weather:** METAR observations and TAF period forecasts (`https://aviationweather.gov/`) used as nearby Indian airport visibility proxies during Open-Meteo outages.
- Legacy root files `main.py` and `cold_risk.py` are preserved untouched for project history.
