"""Secondary weather provider adapter:
  1. MET Norway Locationforecast 2.0 (complete) — free, no API key, returns
     temperature, apparent temperature (feels like), dew point temperature,
     relative humidity, wind speed, cloud cover, precipitation, and symbol code.
  2. NOAA/NWS AviationWeather.gov METAR API — free, no API key, returns real
     airport visibility observations for nearby Indian stations (<= 60 km,
     <= 3 hours old).

Integrity rules:
  - Uses ONLY genuine measurements/forecasts returned by these providers.
  - Never fabricates visibility or assigns arbitrary fog scores.
  - Dew point is directly supplied by MET Norway `complete` (never guessed).
  - Current fog risk is computed using the existing `calculate_fog_risk()`
    only when visibility (from a nearby fresh Indian METAR) AND dew point
    are both genuinely available. Otherwise current fog risk stays UNAVAILABLE.
  - Future hourly entries NEVER copy current METAR visibility, so hourly
    fog risk stays strictly UNAVAILABLE during Open-Meteo outages.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
import logging
import math
import re
import time
from typing import Any

import requests

try:
    from .risk import (
        FOG_MAX_SCORE,
        build_travel_advisory,
        calculate_cold_risk,
        calculate_fog_risk,
        find_best_travel_window,
    )
except ImportError:  # pragma: no cover - direct script / Lambda module layout
    from risk import (
        FOG_MAX_SCORE,
        build_travel_advisory,
        calculate_cold_risk,
        calculate_fog_risk,
        find_best_travel_window,
    )


MET_NORWAY_URL = "https://api.met.no/weatherapi/locationforecast/2.0/complete"
MET_NORWAY_USER_AGENT = "MausamGuard/1.1 (https://github.com/namo1508/mausamguard)"
AVIATION_METAR_URL = "https://aviationweather.gov/api/data/metar"
AVIATION_TAF_URL = "https://aviationweather.gov/api/data/taf"
METAR_BBOX_HALF_DEG = 0.6
METAR_MAX_DISTANCE_KM = 60.0
METAR_MAX_AGE_SECONDS = 3 * 3600
METERS_PER_STATUTE_MILE = 1609.344
MIN_TAF_WINDOW_HOURS = 3

IST_TZ = timezone(timedelta(hours=5, minutes=30))
DATA_SOURCE_MET_ONLY = "MET Norway (fallback)"
DATA_SOURCE_MET_AND_METAR = "MET Norway + NOAA METAR (fallback)"
DATA_SOURCE_MET_METAR_TAF = "MET Norway + NOAA METAR/TAF (fallback)"

_PREVAILING_TAF_CHANGES = {"", "FM", "BECMG"}

logger = logging.getLogger(__name__)

_METAR_TIME_RE = re.compile(r"^\d{6}Z$")
_METAR_WIND_RE = re.compile(r"^(?:\d{3}|VRB)\d{2,3}(?:G\d{2,3})?(?:KT|MPS)$")

_FOG_UNAVAILABLE_NO_VIS_REASON = (
    "Fog risk unavailable from backup provider (no fresh nearby airport visibility "
    "observation available)."
)
_FOG_UNAVAILABLE_HOURLY_REASON = (
    "Hourly fog risk unavailable during Open-Meteo outage (backup providers do not "
    "forecast future hourly visibility)."
)


def _as_finite_number(value: Any) -> float | None:
    if value is None or isinstance(value, bool):
        return None
    try:
        num = float(value)
    except (TypeError, ValueError):
        return None
    return num if math.isfinite(num) else None


def _haversine_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    r = 6371.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp = math.radians(lat2 - lat1)
    dl = math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.asin(min(1.0, math.sqrt(a)))


def _is_indian_metar_station(station: dict[str, Any]) -> bool:
    icao = station.get("icaoId")
    name = station.get("name")
    if isinstance(name, str) and name.strip().upper().endswith(", IN"):
        return True
    if isinstance(icao, str) and icao.strip().upper().startswith("V") and len(icao.strip()) == 4:
        return True
    return False


def _parse_metar_visibility_m(station: dict[str, Any]) -> float | None:
    """Extract genuine visibility in metres from raw METAR (preferred) or `visib` (statute miles)."""
    raw_ob = station.get("rawOb")
    if isinstance(raw_ob, str) and raw_ob.strip():
        tokens = raw_ob.strip().upper().split()
        # Scan after wind token (ends with KT/MPS) or report timestamp (ends with Z)
        start_idx = 0
        for idx, tok in enumerate(tokens):
            if _METAR_WIND_RE.match(tok) or _METAR_TIME_RE.match(tok):
                start_idx = idx + 1
        for tok in tokens[start_idx:]:
            if tok == "CAVOK":
                return 10000.0
            if re.fullmatch(r"\d{4}", tok):
                metres = int(tok)
                if 0 <= metres <= 9999:
                    # ICAO convention: 9999 means >= 10 km
                    return 10000.0 if metres == 9999 else float(metres)
                break
            # Stop once we reach weather/cloud/temp tokens
            if tok.startswith(("FEW", "SCT", "BKN", "OVC", "NSC", "NCD", "SKC")) or "/" in tok:
                break

    visib = station.get("visib")
    if isinstance(visib, str):
        cleaned = visib.strip().upper()
        if cleaned in {"10+", "P6SM"}:
            return 10000.0
        visib_num = _as_finite_number(cleaned.rstrip("+"))
    else:
        visib_num = _as_finite_number(visib)

    if visib_num is None or visib_num < 0:
        return None
    return round(visib_num * METERS_PER_STATUTE_MILE, 0)


def fetch_metar_visibility(
    location: dict[str, Any],
    session: requests.Session,
    timeout: float,
    now_ts: float | None = None,
) -> dict[str, Any] | None:
    """Fetch observed visibility from the nearest fresh Indian METAR station (<= 60 km)."""
    lat = _as_finite_number(location.get("latitude"))
    lon = _as_finite_number(location.get("longitude"))
    if lat is None or lon is None:
        return None

    bbox = (
        f"{lat - METAR_BBOX_HALF_DEG:.2f},{lon - METAR_BBOX_HALF_DEG:.2f},"
        f"{lat + METAR_BBOX_HALF_DEG:.2f},{lon + METAR_BBOX_HALF_DEG:.2f}"
    )

    try:
        response = session.get(
            AVIATION_METAR_URL,
            params={"bbox": bbox, "format": "json"},
            headers={"User-Agent": MET_NORWAY_USER_AGENT},
            timeout=timeout,
        )
        if response.status_code == 204 or not (response.text or "").strip():
            return None
        response.raise_for_status()
        stations = response.json()
    except (requests.RequestException, ValueError) as exc:
        logger.warning("NOAA METAR visibility fetch failed error=%s", type(exc).__name__)
        return None

    if not isinstance(stations, list) or not stations:
        return None

    reference_time = time.time() if now_ts is None else now_ts
    candidates: list[tuple[float, dict[str, Any]]] = []

    for station in stations:
        if not isinstance(station, dict) or not _is_indian_metar_station(station):
            continue
        s_lat = _as_finite_number(station.get("lat"))
        s_lon = _as_finite_number(station.get("lon"))
        if s_lat is None or s_lon is None:
            continue
        dist_km = _haversine_km(lat, lon, s_lat, s_lon)
        if dist_km > METAR_MAX_DISTANCE_KM:
            continue
        obs_time = _as_finite_number(station.get("obsTime"))
        if obs_time is None or (reference_time - obs_time) > METAR_MAX_AGE_SECONDS:
            continue
        visibility_m = _parse_metar_visibility_m(station)
        if visibility_m is None:
            continue
        candidates.append((
            dist_km,
            {
                "visibility_m": visibility_m,
                "station_id": str(station.get("icaoId") or "METAR").strip().upper(),
                "station_name": station.get("name"),
                "distance_km": round(dist_km, 1),
                "obs_time": int(obs_time) if obs_time is not None else None,
                "wx_string": station.get("wxString") if isinstance(station.get("wxString"), str) else None,
            },
        ))

    if not candidates:
        return None

    candidates.sort(key=lambda item: item[0])
    return candidates[0][1]


def _unavailable_fog_result(
    dew_point: float | None,
    temperature: float | None,
    humidity: float | None,
    wind_kmh: float | None,
    visibility_m: float | None,
    reason: str,
) -> dict[str, Any]:
    missing: list[str] = []
    dew_spread: float | None = None
    if temperature is not None and dew_point is not None:
        dew_spread = round(temperature - dew_point, 1)
    else:
        missing.append("dew-point spread")
    if humidity is None:
        missing.append("humidity")
    if wind_kmh is None:
        missing.append("wind speed")
    if visibility_m is None:
        missing.append("visibility")

    return {
        "risk": "UNAVAILABLE",
        "score": None,
        "max_score": FOG_MAX_SCORE,
        "dew_point_spread": dew_spread,
        "reason": reason,
        "data_complete": False,
        "missing_factors": missing,
        "factors": [
            {
                "key": "dew_point_spread",
                "label": "Dew-point spread",
                "value": dew_spread,
                "unit": "°C",
                "points": None,
                "max_points": 3,
                "available": dew_spread is not None,
                "summary": (
                    "Reported by MET Norway; fog score not computed without visibility"
                    if dew_spread is not None
                    else "Unavailable from backup provider"
                ),
            },
            {
                "key": "humidity",
                "label": "Relative humidity",
                "value": round(humidity, 1) if humidity is not None else None,
                "unit": "%",
                "points": None,
                "max_points": 2,
                "available": humidity is not None,
                "summary": (
                    "Reported by MET Norway; fog score not computed without visibility"
                    if humidity is not None
                    else "Unavailable from backup provider"
                ),
            },
            {
                "key": "wind_speed",
                "label": "Wind speed",
                "value": round(wind_kmh, 1) if wind_kmh is not None else None,
                "unit": "km/h",
                "points": None,
                "max_points": 2,
                "available": wind_kmh is not None,
                "summary": (
                    "Reported by MET Norway; fog score not computed without visibility"
                    if wind_kmh is not None
                    else "Unavailable from backup provider"
                ),
            },
            {
                "key": "visibility",
                "label": "Visibility",
                "value": round(visibility_m, 0) if visibility_m is not None else None,
                "unit": "m",
                "points": None,
                "max_points": 3,
                "available": visibility_m is not None,
                "summary": (
                    "Observed by nearby airport METAR"
                    if visibility_m is not None
                    else "Unavailable from backup provider"
                ),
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
    num = _as_finite_number(value)
    return round(num * 3.6, 1) if num is not None else None


def _extract_symbol_and_precip(entry_data: dict[str, Any]) -> tuple[str | None, float | None, int | None]:
    for block_key, interval in (("next_1_hours", 3600), ("next_6_hours", 21600), ("next_12_hours", 43200)):
        block = entry_data.get(block_key)
        if not isinstance(block, dict):
            continue
        summary = block.get("summary") if isinstance(block.get("summary"), dict) else {}
        details = block.get("details") if isinstance(block.get("details"), dict) else {}
        symbol = summary.get("symbol_code") if isinstance(summary.get("symbol_code"), str) else None
        precip_val = _as_finite_number(details.get("precipitation_amount"))
        if symbol is not None or precip_val is not None:
            return symbol, precip_val, interval
    return None, None, None


def _get_with_single_retry(
    url: str,
    params: dict[str, Any],
    headers: dict[str, str],
    timeout: float,
    session: requests.Session,
    label: str,
) -> requests.Response:
    """GET with at most one bounded fresh-connection retry on ConnectionError."""
    try:
        return session.get(url, params=params, headers=headers, timeout=timeout)
    except requests.ConnectionError as exc:
        logger.warning(
            "%s connection error (%s); retrying once with a fresh connection.",
            label,
            type(exc).__name__,
        )
        retry_headers = {**headers, "Connection": "close"}
        if not isinstance(session, requests.Session):
            return session.get(url, params=params, headers=retry_headers, timeout=timeout)
        with requests.Session() as fresh_session:
            return fresh_session.get(url, params=params, headers=retry_headers, timeout=timeout)


def _fetch_met_norway_response(
    params: dict[str, Any],
    headers: dict[str, str],
    timeout: float,
    session: requests.Session,
) -> requests.Response:
    """Fetch MET Norway response with one bounded fresh-connection retry on ConnectionError."""
    return _get_with_single_retry(MET_NORWAY_URL, params, headers, timeout, session, "MET Norway")


def _parse_taf_visibility_m(segment: dict[str, Any]) -> float | None:
    """Convert TAF segment visibility (statute miles or unlimited token) to metres."""
    visib = segment.get("visib")
    if isinstance(visib, str):
        cleaned = visib.strip().upper()
        if cleaned in {"10+", "P6SM", "6+", "CAVOK"}:
            return 10000.0
        visib_num = _as_finite_number(cleaned.rstrip("+"))
    else:
        visib_num = _as_finite_number(visib)

    if visib_num is None or visib_num < 0:
        return None
    if visib_num >= 6.0 and isinstance(visib, str) and visib.strip().endswith("+"):
        return 10000.0
    return round(visib_num * METERS_PER_STATUTE_MILE, 0)


def _is_prevailing_taf_segment(segment: dict[str, Any]) -> bool:
    """Return True only for base, FM, and BECMG prevailing forecast segments."""
    if segment.get("probability") is not None:
        return False
    fcst_change = segment.get("fcstChange")
    if fcst_change is None:
        return True
    if not isinstance(fcst_change, str):
        return False
    return fcst_change.strip().upper() in _PREVAILING_TAF_CHANGES


def fetch_taf_forecast(
    station_id: str,
    session: requests.Session,
    timeout: float,
) -> dict[str, Any] | None:
    """Fetch official NOAA AviationWeather TAF for the matched Indian airport ICAO."""
    if not isinstance(station_id, str) or not station_id.strip():
        return None
    icao = station_id.strip().upper()

    try:
        response = _get_with_single_retry(
            AVIATION_TAF_URL,
            params={"ids": icao, "format": "json"},
            headers={"User-Agent": MET_NORWAY_USER_AGENT},
            timeout=timeout,
            session=session,
            label="NOAA TAF",
        )
        if response.status_code == 204 or not (response.text or "").strip():
            return None
        response.raise_for_status()
        payload = response.json()
    except (requests.RequestException, ValueError) as exc:
        logger.warning("NOAA TAF fetch failed station=%s error=%s", icao, type(exc).__name__)
        return None

    if not isinstance(payload, list) or not payload:
        return None
    doc = payload[0]
    if not isinstance(doc, dict) or not isinstance(doc.get("fcsts"), list) or not doc["fcsts"]:
        return None
    return doc


def match_taf_visibility_m(hour_epoch: float | None, taf_doc: dict[str, Any] | None) -> float | None:
    """Match an hourly UTC epoch strictly to a prevailing TAF segment within validity.

    Excludes TEMPO, PROB30, PROB40, and any probabilistic segments.
    Never extrapolates before validTimeFrom or at/after validTimeTo.
    """
    if hour_epoch is None or not isinstance(taf_doc, dict):
        return None

    valid_from = _as_finite_number(taf_doc.get("validTimeFrom"))
    valid_to = _as_finite_number(taf_doc.get("validTimeTo"))
    if valid_from is not None and hour_epoch < valid_from:
        return None
    if valid_to is not None and hour_epoch >= valid_to:
        return None

    fcsts = taf_doc.get("fcsts")
    if not isinstance(fcsts, list):
        return None

    best_match: tuple[float, float] | None = None  # (timeFrom, visibility_m)
    for seg in fcsts:
        if not isinstance(seg, dict) or not _is_prevailing_taf_segment(seg):
            continue
        seg_from = _as_finite_number(seg.get("timeFrom"))
        seg_to = _as_finite_number(seg.get("timeTo"))
        if seg_from is None or seg_to is None:
            continue
        if not (seg_from <= hour_epoch < seg_to):
            continue
        vis_m = _parse_taf_visibility_m(seg)
        if vis_m is None:
            continue
        if best_match is None or seg_from >= best_match[0]:
            best_match = (seg_from, vis_m)

    return best_match[1] if best_match is not None else None


def _utc_iso_to_epoch(utc_iso: Any) -> float | None:
    if not isinstance(utc_iso, str) or not utc_iso:
        return None
    try:
        dt = datetime.fromisoformat(utc_iso.replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.timestamp()
    except ValueError:
        return None


def _longest_contiguous_supported(hourly_forecast: list[dict[str, Any]]) -> int:
    best = 0
    current = 0
    for item in hourly_forecast:
        if item.get("fog_score") is not None and item.get("fog_risk") != "UNAVAILABLE":
            current += 1
            if current > best:
                best = current
        else:
            current = 0
    return best


def fetch_met_norway_report(
    location: dict[str, Any],
    session: requests.Session,
    timeout: float,
    include_metar: bool = True,
) -> dict[str, Any]:
    """Fetch fallback weather from MET Norway `complete` + optional NOAA METAR visibility."""
    latitude = location["latitude"]
    longitude = location["longitude"]

    response = _fetch_met_norway_response(
        params={"lat": round(float(latitude), 4), "lon": round(float(longitude), 4)},
        headers={"User-Agent": MET_NORWAY_USER_AGENT},
        timeout=timeout,
        session=session,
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

    # Fetch real airport visibility from NOAA AviationWeather.gov METAR first
    # (also gives us the nearest verified Indian airport ICAO for TAF reuse).
    metar_obs = fetch_metar_visibility(location, session, timeout) if include_metar else None
    taf_doc = (
        fetch_taf_forecast(metar_obs["station_id"], session, timeout)
        if (include_metar and metar_obs is not None)
        else None
    )
    hourly_visibility_source: str | None = None
    taf_matched_hours = 0
    if metar_obs is not None and taf_doc is not None:
        taf_source_label = (
            f"NOAA TAF ({metar_obs['station_id']}, {metar_obs['distance_km']:.1f} km)"
        )
    else:
        taf_source_label = None

    hourly_forecast: list[dict[str, Any]] = []
    hourly_temps: list[float] = []

    for entry in selected:
        entry_data = entry.get("data") if isinstance(entry.get("data"), dict) else {}
        instant = entry_data.get("instant") if isinstance(entry_data.get("instant"), dict) else {}
        details = instant.get("details") if isinstance(instant.get("details"), dict) else {}

        h_temp = _as_finite_number(details.get("air_temperature"))
        if h_temp is not None:
            hourly_temps.append(h_temp)

        h_hum = _as_finite_number(details.get("relative_humidity"))
        h_dew = _as_finite_number(details.get("dew_point_temperature"))
        h_wind = _ms_to_kmh(details.get("wind_speed"))
        h_cloud = _as_finite_number(details.get("cloud_area_fraction"))
        h_spread = round(h_temp - h_dew, 1) if (h_temp is not None and h_dew is not None) else None

        symbol, h_precip, _interval = _extract_symbol_and_precip(entry_data)
        cond = map_met_symbol_code(symbol)

        hour_epoch = _utc_iso_to_epoch(entry.get("time"))
        h_vis = match_taf_visibility_m(hour_epoch, taf_doc) if taf_doc is not None else None

        if (
            h_vis is not None
            and h_temp is not None
            and h_dew is not None
            and h_hum is not None
            and h_wind is not None
        ):
            taf_matched_hours += 1
            h_fog = calculate_fog_risk(h_temp, h_dew, h_hum, h_wind, h_vis)
            h_fog_risk = h_fog["risk"]
            h_fog_score = h_fog["score"]
            h_fog_complete = h_fog["data_complete"]
            h_fog_reason = (
                f"{h_fog['reason']} "
                f"(Period-based airport forecast proxy: {metar_obs['station_id']} TAF, "
                f"{metar_obs['distance_km']:.1f} km away.)"
            )
            h_vis_source = taf_source_label
        else:
            h_vis = None if h_vis is None else h_vis
            h_fog_risk = "UNAVAILABLE"
            h_fog_score = None
            h_fog_complete = False
            h_fog_reason = _FOG_UNAVAILABLE_HOURLY_REASON
            h_vis_source = taf_source_label if h_vis is not None else None

        hourly_forecast.append({
            "time": _to_ist_iso(entry.get("time")) or entry.get("time"),
            "temperature": h_temp,
            "humidity": h_hum,
            "dew_point": h_dew,
            "visibility": h_vis,
            "visibility_source": h_vis_source,
            "wind_speed": h_wind,
            "dew_point_spread": h_spread,
            "fog_risk": h_fog_risk,
            "fog_score": h_fog_score,
            "fog_reason": h_fog_reason,
            "fog_data_complete": h_fog_complete,
            "weather_code": None,
            "condition_key": cond["condition_key"],
            "condition_label": cond["condition_label"],
            "is_day": cond["is_day"],
            "cloud_cover": h_cloud,
            "precipitation": h_precip,
            "precipitation_unit": "mm",
        })

    if taf_matched_hours > 0 and metar_obs is not None:
        hourly_visibility_source = (
            f"NOAA TAF ({metar_obs['station_id']}, {metar_obs['distance_km']:.1f} km) "
            "— period-based airport forecast proxy, not city-wide visibility"
        )

    first_entry = selected[0]
    first_data = first_entry.get("data") if isinstance(first_entry.get("data"), dict) else {}
    first_instant = first_data.get("instant") if isinstance(first_data.get("instant"), dict) else {}
    first_details = first_instant.get("details") if isinstance(first_instant.get("details"), dict) else {}
    first_symbol, first_precip, first_interval = _extract_symbol_and_precip(first_data)
    current_cond = map_met_symbol_code(first_symbol)
    current_hour = hourly_forecast[0]

    feels_like = _as_finite_number(first_details.get("apparent_air_temperature"))
    current_temp = current_hour["temperature"]
    current_dew = current_hour["dew_point"]
    current_hum = current_hour["humidity"]
    current_wind = current_hour["wind_speed"]

    current_visibility = metar_obs["visibility_m"] if metar_obs is not None else None
    visibility_source = (
        f"NOAA METAR ({metar_obs['station_id']}, {metar_obs['distance_km']:.1f} km)"
        if metar_obs is not None
        else None
    )
    if metar_obs is not None and taf_matched_hours > 0:
        data_source = DATA_SOURCE_MET_METAR_TAF
    elif metar_obs is not None:
        data_source = DATA_SOURCE_MET_AND_METAR
    else:
        data_source = DATA_SOURCE_MET_ONLY
    dew_point_status = "forecast" if current_dew is not None else "unavailable"

    # Compute current fog risk via existing risk.py ONLY when both visibility and dew point exist
    if (
        current_visibility is not None
        and current_temp is not None
        and current_dew is not None
        and current_hum is not None
        and current_wind is not None
    ):
        fog_result = calculate_fog_risk(
            current_temp,
            current_dew,
            current_hum,
            current_wind,
            current_visibility,
        )
        fog_result = {
            **fog_result,
            "reason": (
                f"{fog_result['reason']} "
                f"(Visibility observed at {metar_obs['station_id']} airport, "
                f"{metar_obs['distance_km']:.1f} km away.)"
            ),
        }
    else:
        reason = (
            _FOG_UNAVAILABLE_NO_VIS_REASON
            if current_visibility is None
            else "Fog risk unavailable from backup provider (required atmospheric inputs incomplete)."
        )
        fog_result = _unavailable_fog_result(
            dew_point=current_dew,
            temperature=current_temp,
            humidity=current_hum,
            wind_kmh=current_wind,
            visibility_m=current_visibility,
            reason=reason,
        )

    # Conservative dry low-visibility haze cue only if real METAR reported HZ or dry low vis
    if (
        metar_obs is not None
        and current_cond["condition_key"] in {"clear", "partly-cloudy", "overcast"}
        and current_visibility is not None
        and current_visibility < 5000.0
        and current_hum is not None
        and current_hum < 75.0
        and fog_result["risk"] == "LOW"
    ):
        wx = (metar_obs.get("wx_string") or "").upper()
        if "HZ" in wx:
            current_cond = {
                **current_cond,
                "condition_key": "haze",
                "condition_label": "Haze (observed)",
                "condition_basis": (
                    f"Observed HZ (haze) and {current_visibility:.0f} m visibility at "
                    f"{metar_obs['station_id']} airport METAR ({metar_obs['distance_km']:.1f} km away)."
                ),
            }

    minimum_temp = round(min(hourly_temps), 1) if hourly_temps else None
    maximum_temp = round(max(hourly_temps), 1) if hourly_temps else None
    cold_result = calculate_cold_risk(minimum_temp)

    travel_advisory = build_travel_advisory(
        current={
            "temperature": current_temp,
            "humidity": current_hum,
            "feels_like": feels_like,
            "wind_speed": current_wind,
            "dew_point": current_dew,
            "visibility": current_visibility,
        },
        fog_result=fog_result,
        cold_result=cold_result,
    )
    longest_supported = _longest_contiguous_supported(hourly_forecast)
    if longest_supported >= MIN_TAF_WINDOW_HOURS and taf_matched_hours > 0 and metar_obs is not None:
        raw_window = find_best_travel_window(hourly_forecast)
        if raw_window.get("available"):
            best_travel_window = {
                **raw_window,
                "note": (
                    f"{raw_window['note']} "
                    f"Airport-TAF-based estimate using MET Norway hourly forecast + "
                    f"{metar_obs['station_id']} TAF period visibility proxy "
                    f"({metar_obs['distance_km']:.1f} km away, {taf_matched_hours}/24 hours covered)."
                ),
                "disclaimer": (
                    f"{raw_window['disclaimer']} Derived from period-based airport TAF forecast "
                    "visibility (not independent hourly city-wide observations)."
                ),
            }
        else:
            best_travel_window = raw_window
    else:
        unavailable_note = (
            f"Insufficient contiguous airport TAF visibility coverage "
            f"(max {longest_supported} consecutive "
            f"{'hour' if longest_supported == 1 else 'hours'}; minimum {MIN_TAF_WINDOW_HOURS} required) "
            "to estimate a travel window."
            if taf_matched_hours > 0
            else "Hourly TAF visibility forecast unavailable; cannot estimate a travel window."
        )
        best_travel_window = {
            **find_best_travel_window([]),
            "note": unavailable_note,
        }

    return {
        "city": location["name"],
        "temperature": current_temp,
        "humidity": current_hum,
        "feels_like": feels_like,
        "wind_speed": current_wind,
        "dew_point": current_dew,
        "visibility": current_visibility,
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
        "dew_point_spread": fog_result["dew_point_spread"],
        "fog_data_complete": fog_result["data_complete"],
        "fog_missing_factors": fog_result["missing_factors"],
        "fog_factors": fog_result["factors"],
        "cold_threshold_context": cold_result["threshold_context"],
        "travel_advisory": travel_advisory,
        "best_travel_window": best_travel_window,
        "data_source": data_source,
        "visibility_source": visibility_source,
        "hourly_visibility_source": hourly_visibility_source,
        "dew_point_status": dew_point_status,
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
