"""Open-Meteo WMO weather-code mapping for MausamGuard atmospheric scenes.

Grounds all visual scene selections strictly in meteorological fields returned
by Open-Meteo. Never infers rain, thunderstorms, or dust storms from temperature.
Accumulated precipitation values are NOT treated as instantaneous rainfall rates;
precipitation intensity tiers come directly from WMO weather-code definitions.
"""

from __future__ import annotations

from typing import Any


# (condition_key, condition_label, precipitation_intensity)
WMO_CODE_MAP: dict[int, tuple[str, str, str]] = {
    0: ("clear", "Clear sky", "none"),
    1: ("partly-cloudy", "Mainly clear", "none"),
    2: ("partly-cloudy", "Partly cloudy", "none"),
    3: ("overcast", "Overcast", "none"),
    45: ("fog", "Fog", "none"),
    48: ("fog", "Depositing rime fog", "none"),
    51: ("drizzle", "Light drizzle", "light"),
    53: ("drizzle", "Moderate drizzle", "moderate"),
    55: ("drizzle", "Dense drizzle", "heavy"),
    56: ("drizzle", "Light freezing drizzle", "light"),
    57: ("drizzle", "Dense freezing drizzle", "heavy"),
    61: ("rain-light", "Slight rain", "light"),
    63: ("rain-moderate", "Moderate rain", "moderate"),
    65: ("rain-heavy", "Heavy rain", "heavy"),
    66: ("rain-light", "Light freezing rain", "light"),
    67: ("rain-heavy", "Heavy freezing rain", "heavy"),
    71: ("snow", "Slight snowfall", "light"),
    73: ("snow", "Moderate snowfall", "moderate"),
    75: ("snow", "Heavy snowfall", "heavy"),
    77: ("snow", "Snow grains", "light"),
    80: ("rain-light", "Slight rain showers", "light"),
    81: ("rain-moderate", "Moderate rain showers", "moderate"),
    82: ("rain-heavy", "Violent rain showers", "heavy"),
    85: ("snow", "Slight snow showers", "light"),
    86: ("snow", "Heavy snow showers", "heavy"),
    95: ("thunderstorm", "Thunderstorm", "moderate"),
    96: ("thunderstorm", "Thunderstorm with slight hail", "heavy"),
    99: ("thunderstorm", "Thunderstorm with heavy hail", "heavy"),
}

DRY_CODES = {0, 1, 2, 3}
REDUCED_VIS_METRES = 5000.0
DRY_HUMIDITY_CEILING = 75.0


def _as_int_code(value: Any) -> int | None:
    if value is None or isinstance(value, bool):
        return None
    try:
        num = float(value)
    except (TypeError, ValueError):
        return None
    if not num.is_integer():
        return None
    return int(num)


def _as_is_day(value: Any) -> bool | None:
    if value is None or isinstance(value, bool):
        return bool(value) if isinstance(value, bool) else None
    try:
        num = int(value)
    except (TypeError, ValueError):
        return None
    if num == 1:
        return True
    if num == 0:
        return False
    return None


def _as_float(value: Any) -> float | None:
    if value is None or isinstance(value, bool):
        return None
    try:
        num = float(value)
    except (TypeError, ValueError):
        return None
    return num if num == num and num not in (float("inf"), float("-inf")) else None


def classify_weather_condition(
    weather_code: Any,
    is_day: Any = None,
    visibility: Any = None,
    humidity: Any = None,
    fog_risk: str | None = None,
) -> dict[str, Any]:
    """Map actual Open-Meteo WMO code and dry visibility signals to a scene descriptor.

    Rules:
      - Unrecognized or missing weather_code -> fallback ("Conditions unavailable").
      - Rain/drizzle/snow/thunderstorm intensity comes strictly from WMO code definitions,
        never from accumulated interval precipitation treated as mm/h.
      - A dry sky code (0–3) with visibility < 5000 m, humidity < 75%, and LOW fog_risk
        maps conservatively to "haze" labeled "Reduced visibility (possible haze)".
        It never claims a confirmed dust storm or AQI event.
    """
    code = _as_int_code(weather_code)
    day_flag = _as_is_day(is_day)
    vis = _as_float(visibility)
    hum = _as_float(humidity)

    if code is None or code not in WMO_CODE_MAP:
        return {
            "weather_code": code,
            "condition_key": "fallback",
            "condition_label": "Conditions unavailable",
            "rain_intensity": "none",
            "is_day": day_flag,
            "condition_basis": (
                "Weather code missing from API response."
                if code is None
                else f"Unrecognized WMO weather code ({code})."
            ),
        }

    key, label, intensity = WMO_CODE_MAP[code]
    basis = f"Open-Meteo WMO code {code} ({label.lower()})."

    # Conservative dry low-visibility refinement (never claims confirmed dust storm/haze).
    if (
        code in DRY_CODES
        and vis is not None
        and vis < REDUCED_VIS_METRES
        and hum is not None
        and hum < DRY_HUMIDITY_CEILING
        and str(fog_risk or "").upper() == "LOW"
    ):
        key = "haze"
        label = "Reduced visibility (possible haze)"
        basis = (
            f"Dry WMO code {code} combined with reduced visibility ({vis:.0f} m), "
            f"moderate-to-low humidity ({hum:.0f}%), and LOW fog risk. "
            "Conservative label — not a confirmed dust storm or air-quality reading."
        )

    return {
        "weather_code": code,
        "condition_key": key,
        "condition_label": label,
        "rain_intensity": intensity,
        "is_day": day_flag,
        "condition_basis": basis,
    }
