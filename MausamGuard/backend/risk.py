"""Transparent, heuristic weather-risk and travel-advisory calculations.

NOTE: All risk levels and advisories produced by this module are rule-based
heuristic estimates derived from weather forecast inputs. They are NOT
official IMD warnings, certified forecasts, or guarantees of travel safety.
"""

from __future__ import annotations

import math
from typing import Any


FOG_MAX_SCORE = 10

ADVISORY_DISCLAIMER = (
    "These precautions are rule-based estimates derived from forecast data, "
    "not official IMD warnings or a guarantee of safe travel."
)

WINDOW_DISCLAIMER = (
    "A comparatively lower estimated fog-risk window is not a guarantee of "
    "safe road conditions. Local fog, traffic, and road visibility can change rapidly."
)


def _as_finite_float(value: Any) -> float | None:
    """Return a finite float for numeric inputs, otherwise None."""
    if value is None or isinstance(value, bool):
        return None
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if math.isfinite(number) else None


def calculate_fog_risk(
    temperature: Any,
    dew_point: Any,
    humidity: Any,
    wind_speed: Any,
    visibility: Any,
) -> dict[str, Any]:
    """Estimate fog risk using the existing MausamGuard heuristic thresholds.

    Thresholds preserved identically:
      - Dew-point spread (temperature - dew_point):
          <= 1.0 °C -> +3 ("Very small dew-point spread")
          <= 2.5 °C -> +2 ("Small dew-point spread")
      - Relative humidity:
          >= 95%    -> +2 ("Very high humidity")
          >= 90%    -> +1 ("High humidity")
      - Wind speed (km/h):
          <= 5      -> +2 ("Low wind speed")
          <= 10     -> +1 ("Moderate wind speed")
      - Visibility (metres):
          < 1000    -> +3 ("Very low visibility")
          < 2000    -> +1 ("Reduced visibility")

    Classification preserved identically:
      - score >= 7 -> HIGH
      - score >= 4 -> MODERATE
      - score < 4  -> LOW

    If one or more inputs are missing/null, available factors are still scored
    without fabricating values for missing inputs; missing factors are reported
    explicitly. If no inputs can be evaluated, risk is "UNAVAILABLE".
    """
    temp_val = _as_finite_float(temperature)
    dew_val = _as_finite_float(dew_point)
    humidity_val = _as_finite_float(humidity)
    wind_val = _as_finite_float(wind_speed)
    visibility_val = _as_finite_float(visibility)

    score = 0
    reasons: list[str] = []
    missing_factors: list[str] = []
    factors: list[dict[str, Any]] = []

    # 1. Dew-point spread
    dew_spread: float | None = None
    if temp_val is not None and dew_val is not None:
        dew_spread = round(temp_val - dew_val, 1)
        raw_spread = temp_val - dew_val
        points = 0
        note = "Wide dew-point spread"
        if raw_spread <= 1:
            points = 3
            note = "Very small dew-point spread"
            reasons.append(note)
        elif raw_spread <= 2.5:
            points = 2
            note = "Small dew-point spread"
            reasons.append(note)
        score += points
        factors.append({
            "key": "dew_point_spread",
            "label": "Dew-point spread",
            "value": dew_spread,
            "unit": "°C",
            "points": points,
            "max_points": 3,
            "available": True,
            "summary": note,
        })
    else:
        missing_factors.append("dew-point spread")
        factors.append({
            "key": "dew_point_spread",
            "label": "Dew-point spread",
            "value": None,
            "unit": "°C",
            "points": None,
            "max_points": 3,
            "available": False,
            "summary": "Unavailable",
        })

    # 2. Relative humidity
    if humidity_val is not None:
        points = 0
        note = "Humidity below elevated fog threshold"
        if humidity_val >= 95:
            points = 2
            note = "Very high humidity"
            reasons.append(note)
        elif humidity_val >= 90:
            points = 1
            note = "High humidity"
            reasons.append(note)
        score += points
        factors.append({
            "key": "humidity",
            "label": "Relative humidity",
            "value": round(humidity_val, 1),
            "unit": "%",
            "points": points,
            "max_points": 2,
            "available": True,
            "summary": note,
        })
    else:
        missing_factors.append("humidity")
        factors.append({
            "key": "humidity",
            "label": "Relative humidity",
            "value": None,
            "unit": "%",
            "points": None,
            "max_points": 2,
            "available": False,
            "summary": "Unavailable",
        })

    # 3. Wind speed
    if wind_val is not None:
        points = 0
        note = "Stronger wind reduces fog buildup"
        if wind_val <= 5:
            points = 2
            note = "Low wind speed"
            reasons.append(note)
        elif wind_val <= 10:
            points = 1
            note = "Moderate wind speed"
            reasons.append(note)
        score += points
        factors.append({
            "key": "wind_speed",
            "label": "Wind speed",
            "value": round(wind_val, 1),
            "unit": "km/h",
            "points": points,
            "max_points": 2,
            "available": True,
            "summary": note,
        })
    else:
        missing_factors.append("wind speed")
        factors.append({
            "key": "wind_speed",
            "label": "Wind speed",
            "value": None,
            "unit": "km/h",
            "points": None,
            "max_points": 2,
            "available": False,
            "summary": "Unavailable",
        })

    # 4. Visibility (metres)
    if visibility_val is not None:
        points = 0
        note = "Visibility above reduced-visibility threshold"
        if visibility_val < 1000:
            points = 3
            note = "Very low visibility"
            reasons.append(note)
        elif visibility_val < 2000:
            points = 1
            note = "Reduced visibility"
            reasons.append(note)
        score += points
        factors.append({
            "key": "visibility",
            "label": "Visibility",
            "value": round(visibility_val, 0),
            "unit": "m",
            "points": points,
            "max_points": 3,
            "available": True,
            "summary": note,
        })
    else:
        missing_factors.append("visibility")
        factors.append({
            "key": "visibility",
            "label": "Visibility",
            "value": None,
            "unit": "m",
            "points": None,
            "max_points": 3,
            "available": False,
            "summary": "Unavailable",
        })

    available_count = sum(1 for item in factors if item["available"])
    data_complete = len(missing_factors) == 0

    if available_count == 0:
        return {
            "risk": "UNAVAILABLE",
            "score": None,
            "max_score": FOG_MAX_SCORE,
            "dew_point_spread": None,
            "reason": "Insufficient weather data to estimate fog risk.",
            "data_complete": False,
            "missing_factors": missing_factors,
            "factors": factors,
        }

    if score >= 7:
        risk = "HIGH"
    elif score >= 4:
        risk = "MODERATE"
    else:
        risk = "LOW"

    reason = (
        ", ".join(reasons)
        if reasons
        else "No major fog-supporting indicators detected."
    )

    if not data_complete:
        missing_text = ", ".join(missing_factors)
        reason = (
            f"{reason} (Incomplete data: {missing_text} unavailable; "
            "estimate based on available metrics.)"
        )

    return {
        "risk": risk,
        "score": score,
        "max_score": FOG_MAX_SCORE,
        "dew_point_spread": dew_spread,
        "reason": reason,
        "data_complete": data_complete,
        "missing_factors": missing_factors,
        "factors": factors,
    }


def calculate_cold_risk(minimum_temperature: Any) -> dict[str, Any]:
    """Estimate cold risk using the existing MausamGuard threshold rule.

    Thresholds preserved identically:
      - minimum_temperature < 5 °C   -> HIGH
      - minimum_temperature <= 10 °C -> MODERATE
      - otherwise                    -> LOW
    """
    min_temp = _as_finite_float(minimum_temperature)

    if min_temp is None:
        return {
            "risk": "UNAVAILABLE",
            "reason": "Minimum temperature unavailable; cold risk cannot be estimated.",
            "threshold_context": "Rule thresholds: <5°C HIGH, 5–10°C MODERATE, >10°C LOW.",
        }

    if min_temp < 5:
        risk = "HIGH"
        reason = "Low minimum temperature detected."
    elif min_temp <= 10:
        risk = "MODERATE"
        reason = "Cool conditions expected."
    else:
        risk = "LOW"
        reason = "No significant cold risk by our rule."

    return {
        "risk": risk,
        "reason": reason,
        "threshold_context": "Rule thresholds: <5°C HIGH, 5–10°C MODERATE, >10°C LOW.",
    }


def build_travel_advisory(
    current: dict[str, Any],
    fog_result: dict[str, Any],
    cold_result: dict[str, Any],
) -> dict[str, Any]:
    """Build transparent, rule-based winter travel precautions from actual data."""
    items: list[dict[str, str]] = []

    visibility = _as_finite_float(current.get("visibility"))
    wind_speed = _as_finite_float(current.get("wind_speed"))
    feels_like = _as_finite_float(current.get("feels_like"))
    humidity = _as_finite_float(current.get("humidity"))
    fog_risk = fog_result.get("risk")
    cold_risk = cold_result.get("risk")

    # Visibility guidance
    if visibility is not None and visibility < 1000:
        vis_km = visibility / 1000
        items.append({
            "category": "visibility",
            "severity": "high",
            "title": "Very low visibility precaution",
            "detail": (
                f"Current visibility is estimated around {vis_km:.1f} km. "
                "Reduce speed, use appropriate low-beam or fog lamps where legal, "
                "increase following distance, and postpone non-essential highway travel if possible."
            ),
        })
    elif visibility is not None and visibility < 2000:
        vis_km = visibility / 1000
        items.append({
            "category": "visibility",
            "severity": "moderate",
            "title": "Reduced visibility",
            "detail": (
                f"Current visibility is estimated around {vis_km:.1f} km. "
                "Drive cautiously, avoid sudden overtaking, and watch for slower vehicles and pedestrians."
            ),
        })

    # Fog-risk guidance
    if fog_risk == "HIGH":
        items.append({
            "category": "fog",
            "severity": "high",
            "title": "Elevated fog risk",
            "detail": (
                "Current indicators strongly favour fog formation. Expect rapidly changing visibility, "
                "especially near open highways, water bodies, and early morning stretches."
            ),
        })
    elif fog_risk == "MODERATE":
        items.append({
            "category": "fog",
            "severity": "moderate",
            "title": "Stay alert for patchy fog",
            "detail": (
                "Conditions partially favour mist or patchy fog. Check conditions before departure "
                "and remain alert for sudden dips in visibility."
            ),
        })
    elif fog_risk == "UNAVAILABLE":
        items.append({
            "category": "fog",
            "severity": "info",
            "title": "Fog estimate unavailable",
            "detail": (
                "Key atmospheric variables were missing from the weather response. "
                "Verify local visibility and official advisories before setting out."
            ),
        })

    # Cold-risk guidance
    if cold_risk == "HIGH":
        items.append({
            "category": "cold",
            "severity": "high",
            "title": "Cold-weather protection",
            "detail": (
                "Forecast minimum temperature is below 5°C. Wear layered warm clothing, "
                "protect extremities during early-morning or night travel, and limit prolonged outdoor exposure."
            ),
        })
    elif cold_risk == "MODERATE":
        items.append({
            "category": "cold",
            "severity": "moderate",
            "title": "Cool winter conditions",
            "detail": (
                "Forecast minimum temperature is between 5°C and 10°C. Carry warm outer layers, "
                "particularly for two-wheeler riders and early-morning commuters."
            ),
        })

    # Feels-like chill check (distinct from minimum temperature rule)
    if feels_like is not None and feels_like <= 10 and cold_risk == "LOW":
        items.append({
            "category": "cold",
            "severity": "info",
            "title": "Noticeable current chill",
            "detail": (
                f"Feels-like temperature is {feels_like:.1f}°C right now. "
                "Light warm layers are recommended if travelling soon."
            ),
        })

    # Wind / dampness nuance
    if wind_speed is not None and wind_speed >= 25:
        items.append({
            "category": "wind",
            "severity": "moderate",
            "title": "Gusty surface winds",
            "detail": (
                f"Wind speed is {wind_speed:.1f} km/h. Two-wheeler riders and high-profile vehicles "
                "should maintain extra control on exposed roads."
            ),
        })
    elif humidity is not None and humidity >= 90 and fog_risk == "LOW":
        items.append({
            "category": "fog",
            "severity": "info",
            "title": "High surface humidity",
            "detail": (
                f"Humidity is {humidity:.0f}%. Even though current fog risk scores LOW, "
                "keep an eye on dew or localized mist near fields and rivers."
            ),
        })

    if not items:
        items.append({
            "category": "general",
            "severity": "low",
            "title": "No elevated winter flags detected",
            "detail": (
                "Current forecast values do not trigger elevated fog, visibility, or cold rules. "
                "Still follow standard road-safety precautions and monitor live conditions."
            ),
        })

    return {
        "items": items,
        "disclaimer": ADVISORY_DISCLAIMER,
    }


def _summarize_window(segment: list[dict[str, Any]], tier: str) -> dict[str, Any]:
    scores = [
        _as_finite_float(item.get("fog_score"))
        for item in segment
    ]
    valid_scores = [s for s in scores if s is not None]

    visibilities = [
        _as_finite_float(item.get("visibility"))
        for item in segment
    ]
    valid_vis = [v for v in visibilities if v is not None]

    avg_score = round(sum(valid_scores) / len(valid_scores), 1) if valid_scores else None
    max_score = int(max(valid_scores)) if valid_scores else None
    min_score = int(min(valid_scores)) if valid_scores else None
    avg_vis_km = round((sum(valid_vis) / len(valid_vis)) / 1000, 1) if valid_vis else None

    return {
        "available": True,
        "start_time": segment[0]["time"],
        "end_time": segment[-1]["time"],
        "duration_hours": len(segment),
        "risk_level": tier,
        "average_fog_score": avg_score,
        "min_fog_score": min_score,
        "max_fog_score": max_score,
        "average_visibility_km": avg_vis_km,
        "note": (
            f"Lowest estimated fog-risk stretch in the next 24 hours ({len(segment)} "
            f"{'hour' if len(segment) == 1 else 'hours'} at {tier} estimated fog risk"
            + (f", avg score {avg_score}/{FOG_MAX_SCORE}" if avg_score is not None else "")
            + ")."
        ),
        "disclaimer": WINDOW_DISCLAIMER,
    }


def find_best_travel_window(hourly_forecast: list[dict[str, Any]]) -> dict[str, Any]:
    """Identify the best contiguous lower estimated fog-risk period in the 24h forecast.

    Selection strategy (transparent & deterministic):
      1. Prefer the longest contiguous block of LOW fog-risk hours; break ties by
         lowest average fog score, then highest average visibility, then earliest time.
      2. If no LOW hours exist, do the same for MODERATE hours.
      3. If only HIGH hours exist, pick the lowest-scoring contiguous window matching
         the minimum available score.
      4. If no valid hourly risk scores exist, return available=False.
    """
    if not hourly_forecast:
        return {
            "available": False,
            "start_time": None,
            "end_time": None,
            "duration_hours": 0,
            "risk_level": "UNAVAILABLE",
            "average_fog_score": None,
            "min_fog_score": None,
            "max_fog_score": None,
            "average_visibility_km": None,
            "note": "Hourly forecast data unavailable; cannot estimate a travel window.",
            "disclaimer": WINDOW_DISCLAIMER,
        }

    def best_contiguous(target_risk: str) -> list[dict[str, Any]] | None:
        segments: list[list[dict[str, Any]]] = []
        current_seg: list[dict[str, Any]] = []

        for hour in hourly_forecast:
            if hour.get("fog_risk") == target_risk:
                current_seg.append(hour)
            else:
                if current_seg:
                    segments.append(current_seg)
                    current_seg = []
        if current_seg:
            segments.append(current_seg)

        if not segments:
            return None

        def rank_key(seg: list[dict[str, Any]]) -> tuple[float, float, float]:
            scores = [_as_finite_float(h.get("fog_score")) for h in seg]
            valid_scores = [s for s in scores if s is not None]
            avg_score = sum(valid_scores) / len(valid_scores) if valid_scores else float("inf")
            vis_vals = [_as_finite_float(h.get("visibility")) for h in seg]
            valid_vis = [v for v in vis_vals if v is not None]
            avg_vis = sum(valid_vis) / len(valid_vis) if valid_vis else -1.0
            # Longer duration first, then lower avg score, then higher avg visibility
            return (-len(seg), avg_score, -avg_vis)

        return min(segments, key=rank_key)

    for tier in ("LOW", "MODERATE"):
        chosen = best_contiguous(tier)
        if chosen:
            return _summarize_window(chosen, tier)

    # Fallback: all remaining evaluable hours are HIGH
    scored_hours = [
        (h, _as_finite_float(h.get("fog_score")))
        for h in hourly_forecast
        if h.get("fog_risk") == "HIGH" and _as_finite_float(h.get("fog_score")) is not None
    ]
    if not scored_hours:
        return {
            "available": False,
            "start_time": None,
            "end_time": None,
            "duration_hours": 0,
            "risk_level": "UNAVAILABLE",
            "average_fog_score": None,
            "min_fog_score": None,
            "max_fog_score": None,
            "average_visibility_km": None,
            "note": "No valid hourly fog-risk scores available to compare travel windows.",
            "disclaimer": WINDOW_DISCLAIMER,
        }

    min_score = min(score for _, score in scored_hours if score is not None)
    segments: list[list[dict[str, Any]]] = []
    current_seg: list[dict[str, Any]] = []
    for hour in hourly_forecast:
        h_score = _as_finite_float(hour.get("fog_score"))
        if hour.get("fog_risk") == "HIGH" and h_score == min_score:
            current_seg.append(hour)
        else:
            if current_seg:
                segments.append(current_seg)
                current_seg = []
    if current_seg:
        segments.append(current_seg)

    chosen = max(segments, key=len)
    summary = _summarize_window(chosen, "HIGH")
    summary["note"] = (
        f"All forecast hours show HIGH estimated fog risk. The lowest relative score "
        f"occurs during this {len(chosen)}-hour stretch "
        f"(score {int(min_score)}/{FOG_MAX_SCORE}). Exercise extreme caution."
    )
    return summary
