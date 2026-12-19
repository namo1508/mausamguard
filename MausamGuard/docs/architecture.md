# MausamGuard — Architecture Documentation

> **Deployment Status:** The **local architecture** (FastAPI + static frontend) is active and verified. The **AWS serverless architecture** (`template.yaml`, `Makefile`, `aws/lambda_function.py`) is prepared and unit-tested locally, **not yet deployed**.

---

## 1. High-Level System Architecture

MausamGuard separates **HTTP transport adapters** from **framework-agnostic weather and risk logic**. Both the local FastAPI server and the AWS Lambda handler import the exact same Python modules under `backend/` so calculations never drift between local development and cloud execution.

```mermaid
flowchart TB
    subgraph Client["Frontend (frontend/) — Zero Build Step"]
        UI["index.html + styles.css<br/>(Frosted Glass UI)"]
        App["js/app.js<br/>(Safe DOM, AbortController, State)"]
        Scene["js/weather-scene.js + atmosphere.css<br/>(8 Local Backdrops + Canvas Particles)"]
        Charts["js/charts.js + vendor/chart.umd.min.js<br/>(24h Interactive Chart.js 4.4.7)"]
        Preview["js/test-scenes.js<br/>(Dev-only ?preview= Fixtures)"]
        UI --> App
        App --> Scene
        App --> Charts
        Preview -. "Only when ?preview= is set" .-> App
    end

    subgraph Shared["Shared Python Core (backend/)"]
        WS["weather_service.py<br/>(Open-Meteo Client & Assembler)"]
        Risk["risk.py<br/>(Fog/Cold Risk, Advisory, Window)"]
        Cond["conditions.py<br/>(WMO Code & Haze Mapper)"]
        WS --> Risk
        WS --> Cond
    end

    subgraph Local["Active Local Runtime"]
        FastAPI["backend/main.py<br/>FastAPI + Uvicorn (:8001)"]
        FastAPI --> WS
    end

    subgraph AWS["Planned AWS Serverless Runtime (Prepared, NOT Deployed)"]
        APIGW["Amazon API Gateway<br/>HTTP API v2 + CORS"]
        Lambda["aws/lambda_function.py<br/>AWS Lambda (Python 3.12, 256 MB, 15s)"]
        CW["CloudWatch Logs<br/>(7-day retention)"]
        APIGW --> Lambda
        Lambda --> CW
        Lambda -. "Packaged by Makefile" .-> WS
    end

    subgraph External["External Public APIs"]
        Geo["Open-Meteo Geocoding API<br/>geocoding-api.open-meteo.com"]
        Fcst["Open-Meteo Forecast API<br/>api.open-meteo.com"]
    end

    App -- "HTTPS/HTTP GET /weather?city=..." --> FastAPI
    App -. "Optional remote MAUSAMGUARD_API_BASE" .-> APIGW
    WS -- "GET /v1/search (timeout=8s)" --> Geo
    WS -- "GET /v1/forecast (timeout=8s)" --> Fcst
```

---

## 2. Active Local Architecture

| Component | Location | Responsibility |
| :--- | :--- | :--- |
| **Static Frontend Server** | `frontend/` (e.g., `127.0.0.1:5500`) | Serves HTML, CSS, ES6 JS, Chart.js 4.4.7 bundle, and 8 optimized local sky JPEGs (`assets/weather/`). |
| **FastAPI Backend** | `backend/main.py` (`127.0.0.1:8001`) | Thin HTTP adapter providing `GET /`, `GET /health`, and `GET /weather`. Configures CORS (`GET`, `OPTIONS`) via `MAUSAMGUARD_CORS_ORIGINS` (defaults to local ports `5500`, `8000`, `3000`). Maps `WeatherServiceError` to FastAPI `HTTPException`. |
| **Shared Weather Service** | `backend/weather_service.py` | Validates `city` (`1–100` chars), reuses a `requests.Session()`, resolves exact Indian city matches (highest-population tie-breaker), fetches `current`, `daily`, and 24-hour `hourly` forecast data in `Asia/Kolkata`, handles missing/short arrays and malformed JSON safely, and assembles the JSON response. |
| **Shared Risk Engine** | `backend/risk.py` | Pure functions with finite-float/`null` guards: `calculate_fog_risk`, `calculate_cold_risk`, `build_travel_advisory`, and `find_best_travel_window`. |
| **Shared Condition Mapper** | `backend/conditions.py` | Maps Open-Meteo WMO codes (`0–99`) and `is_day` flags to visual scene descriptors, labels, precipitation intensity tiers, and conservative dry low-visibility haze refinement. |

### Local Request Flow (`GET /weather?city=Bhopal`)

```mermaid
sequenceDiagram
    participant Browser as Frontend (app.js)
    participant API as FastAPI / Lambda
    participant WS as weather_service.py
    participant Geo as Open-Meteo Geocoding
    participant Fcst as Open-Meteo Forecast

    Browser->>Browser: Cancel previous request, show skeleton
    Browser->>API: GET /weather?city=Bhopal
    API->>WS: fetch_weather_report("Bhopal")
    WS->>WS: Validate non-empty, length <= 100
    WS->>Geo: GET /v1/search?name=Bhopal&count=10&language=en
    Geo-->>WS: Geocoding results (filter exact IN match, max population)
    WS->>Fcst: GET /v1/forecast (current, daily, hourly 24h, Asia/Kolkata)
    Fcst-->>WS: JSON payload + current_units + hourly_units + interval
    WS->>WS: risk.py (fog, cold, advisory, window) + conditions.py (WMO)
    WS-->>API: Structured JSON report
    API-->>Browser: 200 OK (application/json + CORS)
    Browser->>Browser: Cross-fade atmospheric backdrop, render glass UI & Chart.js
```

---

## 3. Planned AWS Serverless Architecture (Prepared, Not Deployed)

Defined in [template.yaml](file:///Users/namomaravi/MausamGuard/template.yaml) and built via [Makefile](file:///Users/namomaravi/MausamGuard/Makefile):

| AWS Resource | Configuration | Purpose |
| :--- | :--- | :--- |
| **Amazon API Gateway (`MausamGuardHttpApi`)** | HTTP API v2, routes `GET /`, `GET /health`, `GET /weather`, `CorsConfiguration` via `CorsAllowOrigins` parameter | HTTPS entry point with low cost and native CORS preflight handling. |
| **AWS Lambda (`MausamGuardWeatherFunction`)** | Python `3.12`, `x86_64`, `256 MB` memory, `15 s` timeout, handler `lambda_function.lambda_handler` | Executes `aws/lambda_function.py`, reusing `backend/weather_service.py`, `backend/risk.py`, and `backend/conditions.py`. |
| **CloudWatch Logs (`MausamGuardLogGroup`)** | `/aws/lambda/${AWS::StackName}-weather-api`, **`RetentionInDays: 7`** | Bounded log storage for observability without unlimited retention cost. |
| **Custom SAM Build (`Makefile`)** | `BuildMethod: makefile`, `aws/requirements.txt` (`requests==2.34.2`) | Produces a minimal Lambda artifact containing only the handler, shared `backend/` modules, and `requests` (excludes `frontend/`, `tests/`, `backend/.venv/`, FastAPI, Uvicorn, and pytest). |

### Key Differences: Local vs. Planned AWS

| Aspect | Local (Active) | Planned AWS (Not Deployed) |
| :--- | :--- | :--- |
| **HTTP Layer** | FastAPI + Uvicorn (`127.0.0.1:8001`) | API Gateway HTTP API v2 + Lambda proxy v2.0 |
| **Python Runtime** | Local Python `3.13.5` virtualenv | AWS Lambda Python `3.12` |
| **Missing `?city=` param** | Defaults to `"Bhopal"` | Returns `400 Bad Request` (`Missing required query parameter: city`) |
| **Dependencies** | `fastapi`, `uvicorn`, `requests`, `pytest` | `requests==2.34.2` only |
| **CORS Origin Config** | `MAUSAMGUARD_CORS_ORIGINS` env var or localhost defaults | SAM `CorsAllowOrigins` parameter |
| **Logging** | Uvicorn stdout | CloudWatch Logs (`7`-day retention) |
| **Frontend Switch** | Default `http://127.0.0.1:8001` in `config.js` | Set `window.MAUSAMGUARD_API_BASE` before loading `config.js` |

### AWS Cost & Security Posture
- **Free Tier fit:** Designed to operate within AWS Free Tier limits for hackathon traffic (no NAT Gateway, VPC, RDS, DynamoDB, or paid APIs).
- **Least privilege:** Runtime role needs only `AWSLambdaBasicExecutionRole` (no secrets required because Open-Meteo is public).
- **Credentials safety:** `.gitignore` blocks `.env*`, `*.pem`, `*.key`, `.aws-sam/`, and `samconfig.toml`.

---

## 4. Frontend Architecture

- **Visual Stage (`#weatherStage`):** Fixed full-screen container behind `.app-shell` with double-buffered backdrop slots (`stageBackdropA` / `stageBackdropB`) cross-fading over `1.15 s`, slow GPU-composited `transform` drift, parallax cloud/fog/haze veils, solar/lunar glow, non-strobing thunderstorm cloud flash, single adaptive `<canvas>` particle layer (`devicePixelRatio` capped at `2`), and dynamic readability scrim.
- **State & Safety (`js/app.js`):**
  - Strictly uses `document.createElement`, `textContent`, and `document.createElementNS` (no `innerHTML` interpolation of API data).
  - Cancels superseded fetches with `AbortController` and enforces a `12 s` timeout.
  - Clears `#dashboard`, destroys Chart.js instance, and resets backdrop to `fallback` on any failed search so stale city weather is never shown under a new query.
  - Parses Open-Meteo local IST ISO strings directly (`YYYY-MM-DDTHH:MM`) to prevent browser timezone drift.
  - Pauses canvas `requestAnimationFrame` when the tab is hidden or `prefers-reduced-motion: reduce` is enabled.
- **Charting (`js/charts.js`):** Local pinned Chart.js `4.4.7` (`js/vendor/chart.umd.min.js`) supporting *Temp & Dew*, *Visibility*, and *Fog Score* views with an inline horizontal threshold-line plugin and `spanGaps: false` for missing data.
- **Isolated Preview Mode (`js/test-scenes.js`):** Inactive during normal usage; activates only when `?preview=<key>` matches a known fixture key, shows an unmissable **`SIMULATED TEST FIXTURE`** banner, and exits cleanly back to live data upon clicking *Exit Preview (Live Data)* or searching any city.

---

## 5. Legacy Root Files (Retained Untouched)

- [main.py](file:///Users/namomaravi/MausamGuard/main.py) — Earlier standalone Bhopal-only FastAPI prototype without CORS, risk logic, or error handling.
- [cold_risk.py](file:///Users/namomaravi/MausamGuard/cold_risk.py) — Contains 4 shell commands for creating a virtualenv rather than Python code.
