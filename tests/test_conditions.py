"""Unit tests for backend/conditions.py Open-Meteo WMO mapping."""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from backend.conditions import classify_weather_condition


def test_clear_day_and_night():
    day = classify_weather_condition(0, is_day=1, visibility=10000, humidity=45, fog_risk="LOW")
    assert day["condition_key"] == "clear"
    assert day["condition_label"] == "Clear sky"
    assert day["is_day"] is True
    assert day["rain_intensity"] == "none"

    night = classify_weather_condition(0, is_day=0, visibility=10000, humidity=45, fog_risk="LOW")
    assert night["condition_key"] == "clear"
    assert night["is_day"] is False


def test_partly_cloudy_and_overcast():
    assert classify_weather_condition(1, is_day=1)["condition_key"] == "partly-cloudy"
    assert classify_weather_condition(2, is_day=0)["condition_key"] == "partly-cloudy"
    assert classify_weather_condition(3, is_day=1)["condition_key"] == "overcast"


def test_fog_codes():
    fog = classify_weather_condition(45, is_day=0, visibility=400, humidity=98, fog_risk="HIGH")
    assert fog["condition_key"] == "fog"
    assert fog["condition_label"] == "Fog"

    rime = classify_weather_condition(48, is_day=1)
    assert rime["condition_key"] == "fog"
    assert rime["condition_label"] == "Depositing rime fog"


def test_drizzle_and_rain_intensity_from_wmo_codes_only():
    d_light = classify_weather_condition(51, is_day=1)
    assert d_light["condition_key"] == "drizzle"
    assert d_light["rain_intensity"] == "light"

    r_light = classify_weather_condition(61, is_day=1)
    assert r_light["condition_key"] == "rain-light"
    assert r_light["rain_intensity"] == "light"

    r_mod = classify_weather_condition(63, is_day=1)
    assert r_mod["condition_key"] == "rain-moderate"
    assert r_mod["rain_intensity"] == "moderate"

    r_heavy = classify_weather_condition(65, is_day=0)
    assert r_heavy["condition_key"] == "rain-heavy"
    assert r_heavy["rain_intensity"] == "heavy"

    shower = classify_weather_condition(82, is_day=1)
    assert shower["condition_key"] == "rain-heavy"
    assert shower["rain_intensity"] == "heavy"


def test_snow_and_thunderstorm():
    snow = classify_weather_condition(73, is_day=1)
    assert snow["condition_key"] == "snow"
    assert snow["rain_intensity"] == "moderate"

    storm = classify_weather_condition(95, is_day=0)
    assert storm["condition_key"] == "thunderstorm"
    assert storm["rain_intensity"] == "moderate"

    hail = classify_weather_condition(99, is_day=1)
    assert hail["condition_key"] == "thunderstorm"
    assert hail["rain_intensity"] == "heavy"


def test_conservative_haze_rule_never_overclaims_low_visibility():
    # Dry code + low vis + low humidity + LOW fog risk -> conservative "possible haze"
    haze = classify_weather_condition(1, is_day=1, visibility=3200, humidity=55, fog_risk="LOW")
    assert haze["condition_key"] == "haze"
    assert "possible haze" in haze["condition_label"].lower()
    assert "dust storm" in haze["condition_basis"].lower()

    # Low visibility WITH high humidity must NOT be labeled haze
    humid = classify_weather_condition(2, is_day=1, visibility=3200, humidity=88, fog_risk="LOW")
    assert humid["condition_key"] == "partly-cloudy"

    # Low visibility WITH MODERATE/HIGH fog risk must NOT be labeled haze
    foggy = classify_weather_condition(2, is_day=0, visibility=1500, humidity=70, fog_risk="MODERATE")
    assert foggy["condition_key"] == "partly-cloudy"

    # Low visibility WITH missing humidity must NOT be labeled haze
    missing_hum = classify_weather_condition(0, is_day=1, visibility=2500, humidity=None, fog_risk="LOW")
    assert missing_hum["condition_key"] == "clear"


def test_missing_or_unrecognized_code_returns_fallback():
    missing = classify_weather_condition(None, is_day=None)
    assert missing["condition_key"] == "fallback"
    assert missing["condition_label"] == "Conditions unavailable"
    assert missing["is_day"] is None

    unknown = classify_weather_condition(999, is_day=1)
    assert unknown["condition_key"] == "fallback"
    assert "999" in unknown["condition_basis"]

    boolean_code = classify_weather_condition(True, is_day=1)
    assert boolean_code["condition_key"] == "fallback"
