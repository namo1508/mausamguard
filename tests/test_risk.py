"""Unit tests for backend/risk.py heuristic calculations."""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from backend.risk import (
    build_travel_advisory,
    calculate_cold_risk,
    calculate_fog_risk,
    find_best_travel_window,
)


def test_fog_risk_low_zero_score():
    result = calculate_fog_risk(
        temperature=24.0,
        dew_point=12.0,
        humidity=45,
        wind_speed=16,
        visibility=10000,
    )
    assert result["risk"] == "LOW"
    assert result["score"] == 0
    assert result["max_score"] == 10
    assert result["dew_point_spread"] == 12.0
    assert result["data_complete"] is True
    assert result["missing_factors"] == []
    assert result["reason"] == "No major fog-supporting indicators detected."


def test_fog_risk_low_max_boundary_score_3():
    # dew_spread=1.0 (+3), others 0 -> score 3 -> LOW
    result = calculate_fog_risk(
        temperature=12.0,
        dew_point=11.0,
        humidity=70,
        wind_speed=15,
        visibility=5000,
    )
    assert result["score"] == 3
    assert result["risk"] == "LOW"


def test_fog_risk_moderate_boundaries_4_and_6():
    # dew_spread=2.5 (+2), humidity=90 (+1), wind=10 (+1), vis=2500 (0) -> 4
    mod_low = calculate_fog_risk(
        temperature=12.5,
        dew_point=10.0,
        humidity=90,
        wind_speed=10,
        visibility=2500,
    )
    assert mod_low["score"] == 4
    assert mod_low["risk"] == "MODERATE"

    # dew_spread=1.0 (+3), humidity=92 (+1), wind=10 (+1), vis=1500 (+1) -> 6
    mod_high = calculate_fog_risk(
        temperature=11.0,
        dew_point=10.0,
        humidity=92,
        wind_speed=10,
        visibility=1500,
    )
    assert mod_high["score"] == 6
    assert mod_high["risk"] == "MODERATE"


def test_fog_risk_high_boundaries_7_and_10():
    # dew_spread=0.5 (+3), humidity=95 (+2), wind=5 (+2), vis=5000 (0) -> 7
    high_min = calculate_fog_risk(
        temperature=8.5,
        dew_point=8.0,
        humidity=95,
        wind_speed=5,
        visibility=5000,
    )
    assert high_min["score"] == 7
    assert high_min["risk"] == "HIGH"

    # All worst-case factors -> 3 + 2 + 2 + 3 = 10
    high_max = calculate_fog_risk(
        temperature=6.0,
        dew_point=5.5,
        humidity=99,
        wind_speed=2,
        visibility=300,
    )
    assert high_max["score"] == 10
    assert high_max["risk"] == "HIGH"
    assert len(high_max["factors"]) == 4


def test_fog_risk_handles_partial_null_values():
    result = calculate_fog_risk(
        temperature=10.0,
        dew_point=None,
        humidity=96,
        wind_speed=4,
        visibility=None,
    )
    assert result["score"] == 4  # humidity (+2) + wind (+2)
    assert result["risk"] == "MODERATE"
    assert result["data_complete"] is False
    assert "dew-point spread" in result["missing_factors"]
    assert "visibility" in result["missing_factors"]
    assert "Incomplete data" in result["reason"]


def test_fog_risk_handles_all_null_values():
    result = calculate_fog_risk(None, None, None, None, None)
    assert result["risk"] == "UNAVAILABLE"
    assert result["score"] is None
    assert result["data_complete"] is False
    assert len(result["missing_factors"]) == 4


def test_fog_risk_handles_non_numeric_and_bool():
    result = calculate_fog_risk("bad", False, float("nan"), None, float("inf"))
    assert result["risk"] == "UNAVAILABLE"
    assert result["score"] is None


def test_cold_risk_thresholds_and_null():
    assert calculate_cold_risk(4.9)["risk"] == "HIGH"
    assert calculate_cold_risk(5.0)["risk"] == "MODERATE"
    assert calculate_cold_risk(10.0)["risk"] == "MODERATE"
    assert calculate_cold_risk(10.1)["risk"] == "LOW"
    assert calculate_cold_risk(None)["risk"] == "UNAVAILABLE"
    assert calculate_cold_risk(True)["risk"] == "UNAVAILABLE"


def test_travel_advisory_high_fog_and_cold():
    current = {
        "visibility": 600,
        "wind_speed": 3,
        "feels_like": 4.0,
        "humidity": 98,
    }
    fog = calculate_fog_risk(5.5, 5.2, 98, 3, 600)
    cold = calculate_cold_risk(4.2)
    advisory = build_travel_advisory(current, fog, cold)

    categories = {item["category"] for item in advisory["items"]}
    assert {"visibility", "fog", "cold"}.issubset(categories)
    assert "not official IMD warnings" in advisory["disclaimer"]


def test_travel_advisory_mild_conditions():
    current = {
        "visibility": 10000,
        "wind_speed": 12,
        "feels_like": 22.0,
        "humidity": 50,
    }
    fog = calculate_fog_risk(24.0, 12.0, 50, 12, 10000)
    cold = calculate_cold_risk(15.0)
    advisory = build_travel_advisory(current, fog, cold)
    assert len(advisory["items"]) == 1
    assert advisory["items"][0]["severity"] == "low"


def test_best_travel_window_prefers_longest_low_segment():
    hourly = [
        {"time": "2026-12-20T00:00", "fog_risk": "HIGH", "fog_score": 8, "visibility": 400},
        {"time": "2026-12-20T01:00", "fog_risk": "LOW", "fog_score": 2, "visibility": 6000},
        {"time": "2026-12-20T02:00", "fog_risk": "MODERATE", "fog_score": 5, "visibility": 2500},
        {"time": "2026-12-20T03:00", "fog_risk": "LOW", "fog_score": 1, "visibility": 9000},
        {"time": "2026-12-20T04:00", "fog_risk": "LOW", "fog_score": 2, "visibility": 8000},
        {"time": "2026-12-20T05:00", "fog_risk": "LOW", "fog_score": 1, "visibility": 10000},
    ]
    window = find_best_travel_window(hourly)
    assert window["available"] is True
    assert window["risk_level"] == "LOW"
    assert window["start_time"] == "2026-12-20T03:00"
    assert window["end_time"] == "2026-12-20T05:00"
    assert window["duration_hours"] == 3
    assert window["average_visibility_km"] == 9.0
    assert "not a guarantee" in window["disclaimer"]


def test_best_travel_window_fallback_high_only():
    hourly = [
        {"time": "2026-12-20T00:00", "fog_risk": "HIGH", "fog_score": 9, "visibility": 300},
        {"time": "2026-12-20T01:00", "fog_risk": "HIGH", "fog_score": 7, "visibility": 800},
        {"time": "2026-12-20T02:00", "fog_risk": "HIGH", "fog_score": 7, "visibility": 900},
    ]
    window = find_best_travel_window(hourly)
    assert window["available"] is True
    assert window["risk_level"] == "HIGH"
    assert window["start_time"] == "2026-12-20T01:00"
    assert window["duration_hours"] == 2
    assert "extreme caution" in window["note"].lower()


def test_best_travel_window_unavailable_when_empty_or_null():
    assert find_best_travel_window([])["available"] is False
    unavailable = find_best_travel_window([
        {"time": "2026-12-20T00:00", "fog_risk": "UNAVAILABLE", "fog_score": None, "visibility": None}
    ])
    assert unavailable["available"] is False
    assert unavailable["risk_level"] == "UNAVAILABLE"
