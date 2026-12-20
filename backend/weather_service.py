"""Framework-agnostic weather fetching and intelligence assembly service.

Shared by both the local FastAPI backend (backend/main.py) and the AWS Lambda
handler (aws/lambda_function.py).
"""

from __future__ import annotations

from collections import OrderedDict
import copy
import logging
import threading
import time
from typing import Any

import requests

logger = logging.getLogger(__name__)

try:
    from .conditions import classify_weather_condition
    from .met_norway import fetch_met_norway_report
    from .risk import (
        build_travel_advisory,
        calculate_cold_risk,
        calculate_fog_risk,
        find_best_travel_window,
    )
except ImportError:  # pragma: no cover - direct script / Lambda module layout
    from conditions import classify_weather_condition
    from met_norway import fetch_met_norway_report
    from risk import (
        build_travel_advisory,
        calculate_cold_risk,
        calculate_fog_risk,
        find_best_travel_window,
    )


GEOCODING_URL = "https://geocoding-api.open-meteo.com/v1/search"
FORECAST_URL = "https://api.open-meteo.com/v1/forecast"
REQUEST_TIMEOUT_SECONDS = 8
MAX_CITY_LENGTH = 100
CACHE_TTL_SECONDS = 600
MAX_CACHE_ENTRIES = 256

_DEFAULT_SESSION = requests.Session()
_CACHE_LOCK = threading.Lock()
_WEATHER_CACHE: OrderedDict[str, tuple[float, dict[str, Any]]] = OrderedDict()
_INFLIGHT_LOCKS: dict[str, list[Any]] = {}  # key -> [threading.Lock(), refcount]


def clear_weather_cache() -> None:
    """Clear all cached weather reports (intended for tests and maintenance)."""
    with _CACHE_LOCK:
        _WEATHER_CACHE.clear()


def _get_cached_report(cache_key: str) -> dict[str, Any] | None:
    now = time.monotonic()
    with _CACHE_LOCK:
        entry = _WEATHER_CACHE.get(cache_key)
        if entry is None:
            return None
        expires_at, report = entry
        if now >= expires_at:
            _WEATHER_CACHE.pop(cache_key, None)
            return None
        _WEATHER_CACHE.move_to_end(cache_key)
        return copy.deepcopy(report)


def _is_cacheable_report(report: dict[str, Any]) -> bool:
    if not isinstance(report, dict):
        return False
    # Never store fallback provider responses in the strict 10-minute Open-Meteo cache.
    if report.get("data_source") != "Open-Meteo":
        return False
    if not report.get("city"):
        return False
    if report.get("weather_updated_at") is None:
        return False
    if report.get("fog_data_complete") is not True:
        return False
    if report.get("cold_risk") == "UNAVAILABLE":
        return False
    hourly = report.get("hourly_forecast")
    if not isinstance(hourly, list) or not hourly:
        return False
    return all(
        isinstance(item, dict) and item.get("fog_data_complete") is True
        for item in hourly
    )


def _store_cached_report(cache_key: str, report: dict[str, Any]) -> None:
    if not _is_cacheable_report(report):
        return
    expires_at = time.monotonic() + CACHE_TTL_SECONDS
    with _CACHE_LOCK:
        _WEATHER_CACHE[cache_key] = (expires_at, copy.deepcopy(report))
        _WEATHER_CACHE.move_to_end(cache_key)
        while len(_WEATHER_CACHE) > MAX_CACHE_ENTRIES:
            _WEATHER_CACHE.popitem(last=False)


def _acquire_inflight_lock(cache_key: str) -> threading.Lock:
    with _CACHE_LOCK:
        entry = _INFLIGHT_LOCKS.get(cache_key)
        if entry is None:
            entry = [threading.Lock(), 0]
            _INFLIGHT_LOCKS[cache_key] = entry
        entry[1] += 1
        lock: threading.Lock = entry[0]
    lock.acquire()
    return lock


def _release_inflight_lock(cache_key: str, lock: threading.Lock) -> None:
    lock.release()
    with _CACHE_LOCK:
        entry = _INFLIGHT_LOCKS.get(cache_key)
        if entry is not None:
            entry[1] -= 1
            if entry[1] <= 0:
                _INFLIGHT_LOCKS.pop(cache_key, None)


class WeatherServiceError(Exception):
    """Base error mapped directly to HTTP status codes by API adapters."""

    def __init__(self, status_code: int, detail: str) -> None:
        super().__init__(detail)
        self.status_code = status_code
        self.detail = detail


class CityValidationError(WeatherServiceError):
    def __init__(self, detail: str) -> None:
        super().__init__(400, detail)


class CityNotFoundError(WeatherServiceError):
    def __init__(self, detail: str) -> None:
        super().__init__(404, detail)


class UpstreamWeatherError(WeatherServiceError):
    def __init__(self, detail: str = "Weather service temporarily unavailable") -> None:
        super().__init__(503, detail)


def _safe_list_item(values: Any, index: int) -> Any:
    if not isinstance(values, list) or index < 0 or index >= len(values):
        return None
    return values[index]


def _validate_city_name(city: str | None) -> str:
    if city is None:
        raise CityValidationError("Please enter a city name.")

    cleaned = str(city).strip()
    if not cleaned:
        raise CityValidationError("Please enter a city name.")

    if len(cleaned) > MAX_CITY_LENGTH:
        raise CityValidationError(
            f"City name must be {MAX_CITY_LENGTH} characters or fewer."
        )

    return cleaned


def _fetch_json(
    url: str,
    params: dict[str, Any],
    session: requests.Session,
    timeout: float,
) -> dict[str, Any]:
    try:
        response = session.get(url, params=params, timeout=timeout)
        response.raise_for_status()
        payload = response.json()
    except requests.Timeout as exc:
        raise UpstreamWeatherError(
            "Weather service timed out. Please try again shortly."
        ) from exc
    except requests.RequestException as exc:
        status = exc.response.status_code if exc.response is not None else None
        body_preview = (
            exc.response.text[:200]
            if exc.response is not None and exc.response.text
            else ""
        )
        logger.warning(
            "Open-Meteo request failed url=%s error=%s status=%s body=%r",
            url,
            type(exc).__name__,
            status,
            body_preview,
        )
        raise UpstreamWeatherError(
            "Weather service temporarily unavailable."
        ) from exc
    except ValueError as exc:
        raise UpstreamWeatherError(
            "Received an invalid response from the weather service."
        ) from exc

    if not isinstance(payload, dict):
        raise UpstreamWeatherError(
            "Received an unexpected payload from the weather service."
        )

    return payload


def _resolve_indian_city(
    cleaned_city: str,
    session: requests.Session,
    timeout: float,
) -> dict[str, Any]:
    geo_data = _fetch_json(
        GEOCODING_URL,
        params={
            "name": cleaned_city,
            "count": 10,
            "language": "en",
        },
        session=session,
        timeout=timeout,
    )

    results = geo_data.get("results")
    if not isinstance(results, list) or not results:
        raise CityNotFoundError("City not found. Please enter a valid Indian city name.")

    target = cleaned_city.casefold()
    matches = [
        item
        for item in results
        if isinstance(item, dict)
        and isinstance(item.get("name"), str)
        and item["name"].strip().casefold() == target
        and item.get("country_code") == "IN"
        and item.get("latitude") is not None
        and item.get("longitude") is not None
    ]

    if not matches:
        raise CityNotFoundError(
            "City not found. Please enter the complete name of an Indian city."
        )

    # Prefer highest population deterministically when multiple Indian locations share a name.
    def population_key(item: dict[str, Any]) -> float:
        pop = item.get("population")
        return float(pop) if isinstance(pop, (int, float)) else -1.0

    return max(matches, key=population_key)


def fetch_weather_report(
    city: str | None = "Bhopal",
    session: requests.Session | None = None,
    timeout: float = REQUEST_TIMEOUT_SECONDS,
    use_cache: bool | None = None,
) -> dict[str, Any]:
    """Fetch Open-Meteo weather data and compute MausamGuard risk intelligence.

    Successful, complete reports are cached in memory by normalized city name
    for CACHE_TTL_SECONDS (10 minutes). Concurrent requests for the same city
    are coalesced via a per-city lock so only one upstream fetch runs.
    """
    cleaned_city = _validate_city_name(city)
    http = session if session is not None else _DEFAULT_SESSION
    cache_enabled = (session is None) if use_cache is None else use_cache
    cache_key = cleaned_city.casefold()

    if not cache_enabled:
        return _fetch_uncached_report(cleaned_city, http, timeout)

    cached = _get_cached_report(cache_key)
    if cached is not None:
        logger.debug("Weather cache hit city=%s", cache_key)
        return cached

    inflight_lock = _acquire_inflight_lock(cache_key)
    try:
        cached = _get_cached_report(cache_key)
        if cached is not None:
            logger.debug("Weather cache hit after wait city=%s", cache_key)
            return cached

        report = _fetch_uncached_report(cleaned_city, http, timeout)
        _store_cached_report(cache_key, report)
        return copy.deepcopy(report)
    finally:
        _release_inflight_lock(cache_key, inflight_lock)


def _fetch_uncached_report(
    cleaned_city: str,
    http: requests.Session,
    timeout: float,
) -> dict[str, Any]:

    location = _resolve_indian_city(cleaned_city, http, timeout)
    latitude = location["latitude"]
    longitude = location["longitude"]

    try:
        data = _fetch_json(
            FORECAST_URL,
            params={
                "latitude": latitude,
                "longitude": longitude,
                "current": (
                    "temperature_2m,"
                    "relative_humidity_2m,"
                    "apparent_temperature,"
                    "wind_speed_10m,"
                    "dew_point_2m,"
                    "visibility,"
                    "weather_code,"
                    "is_day,"
                    "cloud_cover,"
                    "precipitation,"
                    "rain,"
                    "showers,"
                    "snowfall"
                ),
                "daily": "temperature_2m_min,temperature_2m_max",
                "hourly": (
                    "temperature_2m,"
                    "relative_humidity_2m,"
                    "dew_point_2m,"
                    "visibility,"
                    "wind_speed_10m,"
                    "weather_code,"
                    "is_day,"
                    "cloud_cover,"
                    "precipitation"
                ),
                "forecast_hours": 24,
                "timezone": "Asia/Kolkata",
            },
            session=http,
            timeout=timeout,
        )
    except UpstreamWeatherError as primary_exc:
        logger.warning(
            "Primary Open-Meteo forecast failed for city=%s (%s); trying MET Norway fallback.",
            cleaned_city,
            primary_exc.detail,
        )
        try:
            return fetch_met_norway_report(location, http, timeout)
        except Exception as fallback_exc:
            logger.warning(
                "MET Norway fallback failed for city=%s error=%s",
                cleaned_city,
                type(fallback_exc).__name__,
            )
            raise primary_exc from fallback_exc

    current = data.get("current")
    if not isinstance(current, dict):
        raise UpstreamWeatherError("Current weather data is missing from the forecast response.")

    daily = data.get("daily") if isinstance(data.get("daily"), dict) else {}
    hourly = data.get("hourly") if isinstance(data.get("hourly"), dict) else {}
    current_units = data.get("current_units") if isinstance(data.get("current_units"), dict) else {}
    hourly_units = data.get("hourly_units") if isinstance(data.get("hourly_units"), dict) else {}

    temperature = current.get("temperature_2m")
    humidity = current.get("relative_humidity_2m")
    feels_like = current.get("apparent_temperature")
    wind_speed = current.get("wind_speed_10m")
    dew_point = current.get("dew_point_2m")
    visibility = current.get("visibility")
    minimum_temp = _safe_list_item(daily.get("temperature_2m_min"), 0)
    maximum_temp = _safe_list_item(daily.get("temperature_2m_max"), 0)

    fog_result = calculate_fog_risk(
        temperature,
        dew_point,
        humidity,
        wind_speed,
        visibility,
    )
    cold_result = calculate_cold_risk(minimum_temp)

    current_condition = classify_weather_condition(
        weather_code=current.get("weather_code"),
        is_day=current.get("is_day"),
        visibility=visibility,
        humidity=humidity,
        fog_risk=fog_result["risk"],
    )

    # Hourly forecast with safe index lookup to survive short or missing arrays
    hourly_times = hourly.get("time") if isinstance(hourly.get("time"), list) else []
    hourly_temps = hourly.get("temperature_2m")
    hourly_humidity = hourly.get("relative_humidity_2m")
    hourly_dew = hourly.get("dew_point_2m")
    hourly_visibility = hourly.get("visibility")
    hourly_wind = hourly.get("wind_speed_10m")
    hourly_codes = hourly.get("weather_code")
    hourly_is_day = hourly.get("is_day")
    hourly_cloud_cover = hourly.get("cloud_cover")
    hourly_precip = hourly.get("precipitation")

    hourly_forecast: list[dict[str, Any]] = []
    for idx, timestamp in enumerate(hourly_times):
        if not timestamp:
            continue

        h_temp = _safe_list_item(hourly_temps, idx)
        h_hum = _safe_list_item(hourly_humidity, idx)
        h_dew = _safe_list_item(hourly_dew, idx)
        h_vis = _safe_list_item(hourly_visibility, idx)
        h_wind = _safe_list_item(hourly_wind, idx)
        h_code = _safe_list_item(hourly_codes, idx)
        h_is_day = _safe_list_item(hourly_is_day, idx)
        h_cloud = _safe_list_item(hourly_cloud_cover, idx)
        h_precip = _safe_list_item(hourly_precip, idx)

        hourly_fog = calculate_fog_risk(h_temp, h_dew, h_hum, h_wind, h_vis)
        hourly_condition = classify_weather_condition(
            weather_code=h_code,
            is_day=h_is_day,
            visibility=h_vis,
            humidity=h_hum,
            fog_risk=hourly_fog["risk"],
        )

        hourly_forecast.append({
            "time": timestamp,
            "temperature": h_temp,
            "humidity": h_hum,
            "dew_point": h_dew,
            "visibility": h_vis,
            "wind_speed": h_wind,
            "dew_point_spread": hourly_fog["dew_point_spread"],
            "fog_risk": hourly_fog["risk"],
            "fog_score": hourly_fog["score"],
            "fog_reason": hourly_fog["reason"],
            "fog_data_complete": hourly_fog["data_complete"],
            "weather_code": hourly_condition["weather_code"],
            "condition_key": hourly_condition["condition_key"],
            "condition_label": hourly_condition["condition_label"],
            "is_day": hourly_condition["is_day"],
            "cloud_cover": h_cloud,
            "precipitation": h_precip,
            "precipitation_unit": hourly_units.get("precipitation", "mm"),
        })

    travel_advisory = build_travel_advisory(
        current={
            "temperature": temperature,
            "humidity": humidity,
            "feels_like": feels_like,
            "wind_speed": wind_speed,
            "dew_point": dew_point,
            "visibility": visibility,
        },
        fog_result=fog_result,
        cold_result=cold_result,
    )

    best_travel_window = find_best_travel_window(hourly_forecast)

    return {
        # Existing backward-compatible contract
        "city": location["name"],
        "temperature": temperature,
        "humidity": humidity,
        "feels_like": feels_like,
        "wind_speed": wind_speed,
        "dew_point": dew_point,
        "visibility": visibility,
        "minimum_temperature": minimum_temp,
        "maximum_temperature": maximum_temp,
        "fog_risk": fog_result["risk"],
        "fog_score": fog_result["score"],
        "fog_reason": fog_result["reason"],
        "cold_risk": cold_result["risk"],
        "cold_reason": cold_result["reason"],
        "weather_updated_at": current.get("time"),
        "hourly_forecast": hourly_forecast,
        # Additive explainability & metadata fields
        "state": location.get("admin1"),
        "country": location.get("country", "India"),
        "latitude": latitude,
        "longitude": longitude,
        "fog_max_score": fog_result["max_score"],
        "dew_point_spread": fog_result["dew_point_spread"],
        "fog_data_complete": fog_result["data_complete"],
        "fog_missing_factors": fog_result["missing_factors"],
        "fog_factors": fog_result["factors"],
        "cold_threshold_context": cold_result["threshold_context"],
        "travel_advisory": travel_advisory,
        "best_travel_window": best_travel_window,
        "data_source": "Open-Meteo",
        "visibility_source": "Open-Meteo" if visibility is not None else None,
        "hourly_visibility_source": "Open-Meteo" if hourly_forecast else None,
        "dew_point_status": "forecast" if dew_point is not None else "unavailable",
        "timezone": "Asia/Kolkata",
        # Additive meteorological condition & precipitation metadata
        "weather_code": current_condition["weather_code"],
        "condition_key": current_condition["condition_key"],
        "condition_label": current_condition["condition_label"],
        "condition_basis": current_condition["condition_basis"],
        "rain_intensity": current_condition["rain_intensity"],
        "is_day": current_condition["is_day"],
        "cloud_cover": current.get("cloud_cover"),
        "precipitation": current.get("precipitation"),
        "rain": current.get("rain"),
        "showers": current.get("showers"),
        "snowfall": current.get("snowfall"),
        "precipitation_interval_seconds": current.get("interval"),
        "precipitation_unit": current_units.get("precipitation", "mm"),
        "snowfall_unit": current_units.get("snowfall", "cm"),
    }
