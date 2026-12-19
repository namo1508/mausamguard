# MausamGuard — Requirements Specification

This document describes the **implemented** functional, non-functional, data, risk-calculation, and error-handling requirements for MausamGuard, alongside honest limitations and potential future scope.

---

## 1. Functional Requirements

| ID | Requirement | Status | Implementation Reference |
| :--- | :--- | :--- | :--- |
| **FR-1** | Accept an Indian city name via search form (button click, Enter key) or quick-pick city chips. | Implemented | `frontend/index.html`, `frontend/js/app.js` |
| **FR-2** | Validate city names strictly against Indian locations (`country_code == "IN"`, exact case-insensitive name match), selecting the highest-population match on duplicates. | Implemented | `backend/weather_service.py` (`_resolve_indian_city`) |
| **FR-3** | Display current weather overview: city, state/country, coordinates, temperature, feels-like, daily min/max, humidity, wind speed, visibility, dew point, dew-point spread, cloud cover, precipitation sum + interval, and IST update timestamp. | Implemented | `backend/weather_service.py`, `frontend/js/app.js` |
| **FR-4** | Calculate and display fog risk (`LOW`, `MODERATE`, `HIGH`, `UNAVAILABLE`), score (`0–10`), completeness status, factor-by-factor breakdown, and plain-English explanation. | Implemented | `backend/risk.py`, `frontend/js/app.js` |
| **FR-5** | Calculate and display cold risk (`LOW`, `MODERATE`, `HIGH`, `UNAVAILABLE`) based on daily minimum temperature, threshold ruler, and active tier reference rows. | Implemented | `backend/risk.py`, `frontend/index.html` |
| **FR-6** | Display a 24-hour hourly forecast with an interactive Chart.js chart (*Temp & Dew*, *Visibility*, *Fog Score*) and horizontally scrollable timeline cards showing condition label, humidity, wind, visibility, fog score, and fog reason. | Implemented | `frontend/js/charts.js`, `frontend/js/app.js` |
| **FR-7** | Generate rule-based Winter Travel Advisory precautions derived strictly from actual weather data, accompanied by a non-guarantee disclaimer. | Implemented | `backend/risk.py` (`build_travel_advisory`) |
| **FR-8** | Identify the longest contiguous lower estimated fog-risk window in the next 24 hours, display a 24-hour fog-risk ribbon, and clearly state it is not a guarantee of safe travel. | Implemented | `backend/risk.py` (`find_best_travel_window`) |
| **FR-9** | Adapt the full-screen atmospheric background and weather emblem to actual Open-Meteo WMO weather codes and day/night indicators with smooth cross-fades. | Implemented | `backend/conditions.py`, `frontend/js/weather-scene.js`, `frontend/css/atmosphere.css` |
| **FR-10** | Provide a development-only `?preview=<key>` mode with a prominent `SIMULATED TEST FIXTURE` banner that never overrides live weather during normal browsing. | Implemented | `frontend/js/test-scenes.js`, `frontend/js/app.js` |
| **FR-11** | Provide responsive desktop, tablet, and mobile layouts with a collapsible mobile navigation drawer and active desktop scroll highlighting. | Implemented | `frontend/css/styles.css`, `frontend/js/app.js` |
| **FR-12** | Expose `GET /`, `GET /health`, and `GET /weather` via local FastAPI and prepare an equivalent AWS Lambda + API Gateway HTTP API v2 adapter via AWS SAM. | Local active; AWS prepared (not deployed) | `backend/main.py`, `aws/lambda_function.py`, `template.yaml` |

---

## 2. Non-Functional Requirements

- **Reliability & Fault Tolerance:**
  - External Open-Meteo requests enforce an `8 s` timeout per call; frontend fetches enforce a `12 s` `AbortController` timeout and cancel superseded requests to prevent race conditions.
  - Missing, `null`, non-numeric, boolean, or non-finite values never trigger unhandled `500` errors or get coerced to fabricated zeros.
  - Stale weather data from a prior city is **strictly cleared** when a subsequent search fails.
- **Security:**
  - Frontend uses safe DOM APIs (`textContent`, `createElement`, `createElementNS`) — no `innerHTML` interpolation of API data.
  - CORS restricts methods to `GET` and `OPTIONS` and headers to `Accept` and `Content-Type` with configurable allowed origins.
  - Unhandled Lambda errors return a generic `500 {"detail": "Internal server error"}` without exposing stack traces or internal details.
  - No API keys or AWS secrets are stored in source files; `.gitignore` blocks `.env*`, `*.pem`, `*.key`, `.aws-sam/`, and `samconfig.toml`.
- **Performance & Offline Resilience:**
  - Atmospheric backdrop assets are locally bundled and compressed (`115–190 KB` each, `1.27 MB` total).
  - Chart.js `4.4.7` is bundled locally (`201 KB`) so charts work without CDN dependency.
  - CSS sky/cloud/fog animations use GPU-composited `transform` and `opacity` only; canvas particles cap `devicePixelRatio` at `2`, reduce particle counts on mobile (`< 640 px`), and stop `requestAnimationFrame` when the tab is hidden.
- **Accessibility:**
  - Skip-to-content link, semantic landmarks, `aria-live="polite"` status banner, `role="tablist"` chart tabs, `role="progressbar"` fog score bar, keyboard Escape support for mobile nav, focus styling, and readable dark-glass scrims.
  - Full `prefers-reduced-motion: reduce` compliance stops drifting backdrops, cloud/fog veils, lightning pulses, and canvas particles.
- **Maintainability:**
  - Shared `backend/` modules (`weather_service.py`, `risk.py`, `conditions.py`) eliminate duplicated business logic between FastAPI and AWS Lambda.
  - Verified by `34` pytest unit/adapter tests (`0.19 s`).

---

## 3. Data Requirements

### External API Inputs (Open-Meteo, `timezone=Asia/Kolkata`, `forecast_hours=24`)

- **Geocoding (`GET /v1/search`):** `name`, `count=10`, `language=en` → uses `name`, `country_code`, `country`, `admin1`, `latitude`, `longitude`, `population`.
- **Forecast (`GET /v1/forecast`):**
  - `current`: `temperature_2m`, `relative_humidity_2m`, `apparent_temperature`, `wind_speed_10m`, `dew_point_2m`, `visibility`, `weather_code`, `is_day`, `cloud_cover`, `precipitation`, `rain`, `showers`, `snowfall` (plus `current_units` and `current.interval`).
  - `daily`: `temperature_2m_min`, `temperature_2m_max`.
  - `hourly`: `temperature_2m`, `relative_humidity_2m`, `dew_point_2m`, `visibility`, `wind_speed_10m`, `weather_code`, `is_day`, `cloud_cover`, `precipitation` (plus `hourly_units`).

### Precipitation Unit & Semantics Requirement
- `current.precipitation` (`mm`), `rain` (`mm`), `showers` (`mm`), and `snowfall` (`cm`) are **accumulated sums over the preceding `current.interval` seconds** (typically `900 s` = 15 minutes). They **must never** be presented as instantaneous `mm/h` rainfall rates.
- `hourly.precipitation` (`mm`) represents the preceding 1-hour sum.
- Visual rain/drizzle/snow/thunderstorm intensity tiers come strictly from WMO weather-code definitions.

---

## 4. Risk Calculation Rules (Exact Preserved Thresholds)

### 4.1 Fog Risk Heuristic (`backend/risk.py`)

| Factor | Threshold | Points | Reported Factor Note |
| :--- | :--- | :---: | :--- |
| Dew-point spread (`temperature - dew_point`) | `<= 1.0 °C` | `+3` | `"Very small dew-point spread"` |
| Dew-point spread | `<= 2.5 °C` | `+2` | `"Small dew-point spread"` |
| Relative humidity | `>= 95%` | `+2` | `"Very high humidity"` |
| Relative humidity | `>= 90%` | `+1` | `"High humidity"` |
| Wind speed (10 m) | `<= 5 km/h` | `+2` | `"Low wind speed"` |
| Wind speed (10 m) | `<= 10 km/h` | `+1` | `"Moderate wind speed"` |
| Visibility | `< 1000 m` | `+3` | `"Very low visibility"` |
| Visibility | `< 2000 m` | `+1` | `"Reduced visibility"` |

- **Total Score:** `0–10`
- **Classification:** `score >= 7` → `HIGH` · `score >= 4` → `MODERATE` · `score < 4` → `LOW`
- **Fallback:** If zero factors are evaluable → `risk = "UNAVAILABLE"`, `score = null`.

### 4.2 Cold Risk Heuristic (`backend/risk.py`)

| Daily Minimum Temperature | Risk | Reported Reason |
| :--- | :---: | :--- |
| `< 5 °C` | `HIGH` | `"Low minimum temperature detected."` |
| `5 – 10 °C` (inclusive) | `MODERATE` | `"Cool conditions expected."` |
| `> 10 °C` | `LOW` | `"No significant cold risk by our rule."` |
| Missing / non-numeric | `UNAVAILABLE` | `"Minimum temperature unavailable; cold risk cannot be estimated."` |

### 4.3 Atmospheric Condition Mapping (`backend/conditions.py`)

- Standard Open-Meteo WMO codes map deterministically (`0` → `clear`, `1–2` → `partly-cloudy`, `3` → `overcast`, `45/48` → `fog`, `51–57` → `drizzle`, `61/66/80` → `rain-light`, `63/81` → `rain-moderate`, `65/67/82` → `rain-heavy`, `71–77/85–86` → `snow`, `95/96/99` → `thunderstorm`).
- Dry codes (`0–3`) with `visibility < 5000 m`, `humidity < 75%`, and `fog_risk == "LOW"` map conservatively to `haze` (*"Reduced visibility (possible haze)"*) — never claiming a confirmed dust storm or AQI event.
- Missing or unrecognized codes map to `fallback` (*"Conditions unavailable"*).

### 4.4 Best Estimated Travel Window (`backend/risk.py`)
1. Longest contiguous `LOW` fog-risk segment (tie-break: lowest avg score, highest avg visibility, earliest start).
2. Else longest contiguous `MODERATE` segment using the same tie-breakers.
3. Else contiguous `HIGH` segment matching the lowest available hourly score.
4. Else `available: false`, `risk_level: "UNAVAILABLE"`.

---

## 5. Error Handling & Missing-Data Behavior

| Scenario | Backend / Lambda Behavior | Frontend Behavior |
| :--- | :--- | :--- |
| Empty or whitespace `city` | `400 Bad Request` (`"Please enter a city name."`) — no external API call | Clears prior dashboard, shows empty-input prompt |
| Missing `?city=` param | FastAPI defaults to `"Bhopal"`; Lambda returns `400 Bad Request` | Frontend always sends `?city=<value>` |
| `city` longer than `100` chars | `400 Bad Request` | `maxlength="100"` on input; shows error if bypassed |
| Invalid or non-Indian city | `404 Not Found` | Clears prior dashboard, displays error card + Retry / Load Bhopal |
| Open-Meteo timeout | `503 Service Unavailable` (`"Weather service timed out..."`) | Clears prior dashboard, displays error state |
| Open-Meteo HTTP error / invalid JSON / missing `current` | `503 Service Unavailable` | Clears prior dashboard, displays error state |
| Partial `null` atmospheric metrics or short hourly arrays | Scores available factors only; sets `fog_data_complete: false` and `fog_missing_factors[]` | Shows `N/A` / `Unavailable` cleanly, Chart.js leaves gaps (`spanGaps: false`), shows partial-data notice bar |
| All fog factors missing | `fog_risk: "UNAVAILABLE"`, `fog_score: null` | Renders neutral slate styling with `—` score |
| Unhandled exception in Lambda | `500 Internal Server Error` (`"Internal server error"`) | Clears prior dashboard, displays error state |
| Chart.js unavailable | N/A | Displays inline chart fallback message; timeline cards remain usable |
| Backdrop image fails to load | N/A | Falls back cleanly to CSS atmospheric gradient |

---

## 6. Current Limitations & Future Scope

### Current Limitations
- **Not deployed to AWS:** AWS CLI and SAM CLI are not installed locally; `sam validate`, `sam build`, and `sam deploy` have not been run yet.
- **No official IMD integration:** Uses Open-Meteo public forecast data and heuristic rules, not official IMD alerts or live road sensors.
- **No air-quality / dust API:** Cannot confirm PM2.5, PM10, or dust-storm conditions.
- **Exact city-name matching only:** Partial spellings, aliases, or regional-script inputs may return `404`.
- **Single-city view:** No route-level or multi-city corridor comparison.
- **No committed screenshots:** Visual screenshots are not yet saved inside the repository for `README.md`.
- **Minor existing wording nuance:** `calculate_fog_risk` retains the existing label `"Moderate wind speed"` for `5 < wind_speed <= 10 km/h` to preserve original backend output.

### Potential Future Scope (Not Implemented)
- Install AWS CLI / SAM CLI, validate, deploy to `ap-south-1`, verify live HTTPS API Gateway endpoints, and optionally host `frontend/` on S3 + CloudFront.
- Optional Open-Meteo Air Quality API integration for genuine PM10/PM2.5/dust detection.
- Route-aware travel corridor checks (e.g., Bhopal → Indore or Delhi → Agra highway segments).
- Fuzzy Indian city autocomplete and state disambiguation dropdown.
- Short-TTL server-side caching to reduce duplicate Open-Meteo requests.
- Automated Playwright/browser regression suite and committed README screenshots.
- Optional archival/cleanup of legacy root `main.py` and `cold_risk.py` (with approval).
