"""Secondary weather provider adapter using MET Norway Locationforecast 2.0 (compact).

Used only when Open-Meteo's forecast API fails (e.g., HTTP 429 daily quota).
Free, requires no API key, and requires an identifying User-Agent header.

Safety rules:
  - Maps ONLY measurements genuinely returned by MET Norway.
  - Never fabricates dew point, visibility, or feels-like temperature (all None).
  - Explicitly marks fog risk and hourly fog scores as UNAVAILABLE because
    dew-point spread and visibility (6 of 10 heuristic points) are missing.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
import logging
from typing import Any

import requests

try:
    from .risk import (
        FOG_MAX_SCORE,
        build_travel_advisory,
        calculate_cold_risk,
        find_best_travel_window,
    )
except ImportError:  # pragma: no cover - direct script / Lambda module layout
    from risk import (
        FOG_MAX_SCORE,
        build_travel_advisory,
        calculate_cold_risk,
        find_best_travel_window,
    )


MET_NORWAY_URL = "https://api.met.no/weatherapi/locationforecast/2.0/compact"
MET_NORWAY_USER_AGENT = "MausamGuard/1.1 (https://github.com/namo1508/mausamguard)"
IST_TZ = timezone(timedelta(hours=5, minutes=30))
DATA_SOURCE_LABEL = "MET Norway (fallback)"

logger = logging.getLogger(__name__)

_FOG_UNAVAILABLE_REASON = (
    "Fog risk unavailable from backup provider (MET Norway does not supply "
    "dew point or visibility)."
)


def _unavailable_fog_result(humidity: float | None, wind_kmh: float | None) -> dict[str, Any]:
    return {
        "risk": "UNAVAILABLE",
        "score": None,
        "max_score": FOG_MAX_SCORE,
        "dew_point_spread": None,
        "reason": _FOG_UNAVAILABLE_REASON,
        "data_complete": False,
        "missing_factors": ["dew-point spread", "visibility"],
        "factors": [
            {
                "key": "dew_point_spread",
                "label": "Dew-point spread",
                "value": None,
                "unit": "°C",
                "points": None,
                "max_points": 3,
                "available": False,
                "summary": "Unavailable from backup provider",
            },
            {
                "key": "humidity",
                "label": "Relative humidity",
                "value": round(humidity, 1) if isinstance(humidity, (int, float)) else None,
                "unit": "%",
                "points": None,
                "max_points": 2,
                "available": isinstance(humidity, (int, float)),
                "summary": "Reported by backup provider; fog score not computed without dew point & visibility",
            },
            {
                "key": "wind_speed",
                "label": "Wind speed",
                "value": round(wind_kmh, 1) if isinstance(wind_kmh, (int, float)) else None,
                "unit": "km/h",
                "points": None,
                "max_points": 2,
                "available": isinstance(wind_kmh, (int, float)),
                "summary": "Reported by backup provider; fog score not computed without dew point & visibility",
            },
            {
                "key": "visibility",
                "label": "Visibility",
                "value": None,
                "unit": "m",
                "points": None,
                "max_points": 3,
                "available": False,
                "summary": "Unavailable from backup provider",
            },
        ],
    }


def map_met_symbol_code(symbol_code: str | None) -> dict[str, Any]:
    """Map a MET Norway symbol_code string to MausamGuard scene descriptors."""
    if not isinstance(symbol_code, str) or not symbol_code.strip():
        return {
            "condition_key": "fallback",
            "condition_label": "Conditions unavailable",
            "rain_intensity": "none",
            "is_day": None,
            "condition_basis": "Backup provider symbol code missing.",
        }

    raw = symbol_code.strip().lower()
    is_day: bool | None = None
    base = raw
    if raw.endswith("_day"):
        is_day = True
        base = raw[:-4]
    elif raw.endswith("_night"):
        is_day = False
        base = raw[:-6]
    elif raw.endswith("_polartwilight"):
        is_day = False
        base = raw[:-14]

    if "thunder" in base:
        key, label, intensity = "thunderstorm", "Thunderstorm", "heavy" if "heavy" in base else "moderate"
    elif base == "fog":
        key, label, intensity = "fog", "Fog", "none"
    elif "snow" in base or "sleet" in base:
        intensity = "heavy" if "heavy" in base else "light" if "light" in base else "moderate"
        key, label = "snow", f"{intensity.capitalize()} snow" if intensity != "moderate" else "Snow"
    elif "rain" in base:
        if "heavy" in base:
            key, label, intensity = "rain-heavy", "Heavy rain", "heavy"
        elif "light" in base:
            key, label, intensity = "rain-light", "Light rain", "light"
        else:
            key, label, intensity = "rain-moderate", "Rain", "moderate"
    elif base == "cloudy":
        key, label, intensity = "overcast", "Overcast", "none"
    elif base in {"fair", "partlycloudy"}:
        key, label, intensity = "partly-cloudy", "Partly cloudy" if base == "partlycloudy" else "Fair", "none"
    elif base == "clearsky":
        key, label, intensity = "clear", "Clear sky", "none"
    else:
        key, label, intensity = "fallback", "Conditions unavailable", "none"

    return {
        "condition_key": key,
        "condition_label": label,
        "rain_intensity": intensity,
        "is_day": is_day,
        "condition_basis": f"MET Norway backup symbol code: {raw}.",
    }


def _to_ist_iso(utc_iso: Any) -> str | None:
    if not isinstance(utc_iso, str) or not utc_iso:
        return None
    try:
        dt = datetime.fromisoformat(utc_iso.replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.astimezone(IST_TZ).strftime("%Y-%m-%dT%H:%M")
    except ValueError:
        return None


def _ms_to_kmh(value: Any) -> float | None:
    if value is None or isinstance(value, bool):
        return None
    try:
        return round(float(value) * 3.6, 1)
    except (TypeError, ValueError):
        return None


def _extract_symbol_and_precip(entry_data: dict[str, Any]) -> tuple[str | None, float | None, int | None]:
    for block_key, interval in (("next_1_hours", 3600), ("next_6_hours", 21600), ("next_12_hours", 43200)):
        block = entry_data.get(block_key)
        if not isinstance(block, dict):
            continue
        summary = block.get("summary") if isinstance(block.get("summary"), dict) else {}
        details = block.get("details") if isinstance(block.get("details"), dict) else {}
        symbol = summary.get("symbol_code") if isinstance(summary.get("symbol_code"), str) else None
        precip = details.get("precipitation_amount")
        precip_val = float(precip) if isinstance(precip, (int, float)) and not isinstance(precip, bool) else None
        if symbol is not None or precip_val is not None:
            return symbol, precip_val, interval
    return None, None, None


def fetch_met_norway_report(
    location: dict[str, Any],
    session: requests.Session,
    timeout: float,
) -> dict[str, Any]:
    """Fetch fallback weather data from MET Norway and map to MausamGuard schema."""
    latitude = location["latitude"]
    longitude = location["longitude"]

    response = session.get(
        MET_NORWAY_URL,
        params={"lat": round(float(latitude), 4), "lon": round(float(longitude), 4)},
        headers={"User-Agent": MET_NORWAY_USER_AGENT},
        timeout=timeout,
    )
    response.raise_for_status()
    payload = response.json()

    if not isinstance(payload, dict):
        raise ValueError("MET Norway returned non-object payload")

    properties = payload.get("properties")
    timeseries = properties.get("timeseries") if isinstance(properties, dict) else None
    if not isinstance(timeseries, list) or not timeseries:
        raise ValueError("MET Norway timeseries missing or empty")

    selected = [item for item in timeseries[:24] if isinstance(item, dict)]
    if not selected:
        raise ValueError("MET Norway timeseries contains no valid entries")

    hourly_forecast: list[dict[str, Any]] = []
    hourly_temps: list[float] = []

    for entry in selected:
        entry_data = entry.get("data") if isinstance(entry.get("data"), dict) else {}
        instant = entry_data.get("instant") if isinstance(entry_data.get("instant"), dict) else {}
        details = instant.get("details") if isinstance(instant.get("details"), dict) else {}

        h_temp = details.get("air_temperature")
        if isinstance(h_temp, (int, float)) and not isinstance(h_temp, bool):
            hourly_temps.append(float(h_temp))
        else:
            h_temp = None

        h_hum = details.get("relative_humidity")
        if not isinstance(h_hum, (int, float)) or isinstance(h_hum, bool):
            h_hum = None

        h_wind = _ms_to_kmh(details.get("wind_speed"))
        h_cloud = details.get("cloud_area_fraction")
        if not isinstance(h_cloud, (int, float)) or isinstance(h_cloud, bool):
            h_cloud = None

        symbol, h_precip, _interval = _extract_symbol_and_precip(entry_data)
        cond = map_met_symbol_code(symbol)

        hourly_forecast.append({
            "time": _to_ist_iso(entry.get("time")) or entry.get("time"),
            "temperature": h_temp,
            "humidity": h_hum,
            "dew_point": None,
            "visibility": None,
            "wind_speed": h_wind,
            "dew_point_spread": None,
            "fog_risk": "UNAVAILABLE",
            "fog_score": None,
            "fog_reason": _FOG_UNAVAILABLE_REASON,
            "fog_data_complete": False,
            "weather_code": None,
            "condition_key": cond["condition_key"],
            "condition_label": cond["condition_label"],
            "is_day": cond["is_day"],
            "cloud_cover": h_cloud,
            "precipitation": h_precip,
            "precipitation_unit": "mm",
        })

    first_entry = selected[0]
    first_data = first_entry.get("data") if isinstance(first_entry.get("data"), dict) else {}
    first_symbol, first_precip, first_interval = _extract_symbol_and_precip(first_data)
    current_cond = map_met_symbol_code(first_symbol)
    current_hour = hourly_forecast[0]

    minimum_temp = round(min(hourly_temps), 1) if hourly_temps else None
    maximum_temp = round(max(hourly_temps), 1) if hourly_temps else None

    fog_result = _unavailable_fog_result(current_hour["humidity"], current_hour["wind_speed"])
    cold_result = calculate_cold_risk(minimum_temp)

    travel_advisory = build_travel_advisory(
        current={
            "temperature": current_hour["temperature"],
            "humidity": current_hour["humidity"],
            "feels_like": None,
            "wind_speed": current_hour["wind_speed"],
            "dew_point": None,
            "visibility": None,
        },
        fog_result=fog_result,
        cold_result=cold_result,
    )
    best_travel_window = find_best_travel_window(hourly_forecast)

    return {
        "city": location["name"],
        "temperature": current_hour["temperature"],
        "humidity": current_hour["humidity"],
        "feels_like": None,
        "wind_speed": current_hour["wind_speed"],
        "dew_point": None,
        "visibility": None,
        "minimum_temperature": minimum_temp,
        "maximum_temperature": maximum_temp,
        "fog_risk": fog_result["risk"],
        "fog_score": fog_result["score"],
        "fog_reason": fog_result["reason"],
        "cold_risk": cold_result["risk"],
        "cold_reason": cold_result["reason"],
        "weather_updated_at": current_hour["time"],
        "hourly_forecast": hourly_forecast,
        "state": location.get("admin1"),
        "country": location.get("country", "India"),
        "latitude": latitude,
        "longitude": longitude,
        "fog_max_score": fog_result["max_score"],
        "dew_point_spread": None,
        "fog_data_complete": False,
        "fog_missing_factors": fog_result["missing_factors"],
        "fog_factors": fog_result["factors"],
        "cold_threshold_context": cold_result["threshold_context"],
        "travel_advisory": travel_advisory,
        "best_travel_window": best_travel_window,
        "data_source": DATA_SOURCE_LABEL,
        "timezone": "Asia/Kolkata",
        "weather_code": None,
        "condition_key": current_cond["condition_key"],
        "condition_label": current_cond["condition_label"],
        "condition_basis": current_cond["condition_basis"],
        "rain_intensity": current_cond["rain_intensity"],
        "is_day": current_cond["is_day"],
        "cloud_cover": current_hour["cloud_cover"],
        "precipitation": first_precip,
        "rain": None,
        "showers": None,
        "snowfall": None,
        "precipitation_interval_seconds": first_interval,
        "precipitation_unit": "mm",
        "snowfall_unit": "cm",
    }
