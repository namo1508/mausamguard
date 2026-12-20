"""Unit tests for MET Norway fallback weather provider integration."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest
import requests

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from backend import weather_service as ws
from backend.met_norway import MET_NORWAY_URL, map_met_symbol_code
from backend.weather_service import (
    CityNotFoundError,
    CityValidationError,
    UpstreamWeatherError,
    clear_weather_cache,
    fetch_weather_report,
)


@pytest.fixture(autouse=True)
def _reset_cache():
    clear_weather_cache()
    yield
    clear_weather_cache()


class _FakeResponse:
    def __init__(self, payload, status_error: Exception | None = None, status_code: int = 200, text: str = ""):
        self._payload = payload
        self._status_error = status_error
        self.status_code = status_code
        self.text = text

    def raise_for_status(self) -> None:
        if self._status_error:
            raise self._status_error

    def json(self):
        return self._payload


def _geo_payload(city: str = "Bhopal"):
    return {
        "results": [
            {
                "name": city,
                "country": "India",
                "country_code": "IN",
                "admin1": "Madhya Pradesh",
                "latitude": 23.2599,
                "longitude": 77.4126,
                "population": 1798218,
            }
        ]
    }


def _open_meteo_forecast():
    return {
        "current": {
            "time": "2026-12-20T12:00",
            "temperature_2m": 22.0,
            "relative_humidity_2m": 50,
            "apparent_temperature": 21.0,
            "wind_speed_10m": 7.0,
            "dew_point_2m": 11.0,
            "visibility": 10000,
            "weather_code": 0,
            "is_day": 1,
            "cloud_cover": 5,
            "precipitation": 0.0,
            "rain": 0.0,
            "showers": 0.0,
            "snowfall": 0.0,
            "interval": 900,
        },
        "current_units": {"precipitation": "mm", "snowfall": "cm"},
        "daily": {"temperature_2m_min": [12.0], "temperature_2m_max": [25.0]},
        "hourly": {
            "time": ["2026-12-20T12:00"],
            "temperature_2m": [22.0],
            "relative_humidity_2m": [50],
            "dew_point_2m": [11.0],
            "visibility": [10000],
            "wind_speed_10m": [7.0],
            "weather_code": [0],
            "is_day": [1],
            "cloud_cover": [5],
            "precipitation": [0.0],
        },
        "hourly_units": {"precipitation": "mm"},
    }


def _met_norway_payload():
    timeseries = []
    for i in range(26):
        day = 20 if (10 + i) < 24 else 21
        hour = (10 + i) % 24
        temp = 8.0 + (i % 10)  # min=8.0 (MODERATE cold), max=17.0
        timeseries.append({
            "time": f"2026-12-{day:02d}T{hour:02d}:00:00Z",
            "data": {
                "instant": {
                    "details": {
                        "air_temperature": temp,
                        "relative_humidity": 96.0 if i == 0 else 65.0,
                        "wind_speed": 2.0,  # 7.2 km/h
                        "cloud_area_fraction": 82.0,
                    }
                },
                "next_1_hours": {
                    "summary": {"symbol_code": "partlycloudy_day" if i == 0 else "clearsky_night"},
                    "details": {"precipitation_amount": 0.4 if i == 0 else 0.0},
                },
            },
        })
    return {"properties": {"timeseries": timeseries}}


class _RoutingSession:
    def __init__(self, handler):
        self._handler = handler
        self.calls = []

    def get(self, url, params=None, headers=None, timeout=None):
        self.calls.append({"url": url, "params": params, "headers": headers or {}})
        return self._handler(url, params, headers or {})


def test_primary_open_meteo_success_does_not_call_backup():
    def handler(url, params, headers):
        if "geocoding" in url:
            return _FakeResponse(_geo_payload())
        if "api.open-meteo.com" in url:
            return _FakeResponse(_open_meteo_forecast())
        raise AssertionError(f"Unexpected backup call to {url}")

    session = _RoutingSession(handler)
    report = fetch_weather_report("Bhopal", session=session, use_cache=False)

    assert report["data_source"] == "Open-Meteo"
    assert report["fog_risk"] == "LOW"
    assert report["fog_data_complete"] is True
    assert not any(MET_NORWAY_URL in c["url"] for c in session.calls)


def test_primary_429_falls_back_to_met_norway_without_fabricating_fog():
    def handler(url, params, headers):
        if "geocoding" in url:
            return _FakeResponse(_geo_payload())
        if "api.open-meteo.com" in url:
            resp = _FakeResponse({}, status_error=requests.HTTPError("429 Client Error"))
            raise requests.HTTPError("429 Client Error", response=resp)
        if MET_NORWAY_URL in url:
            assert "MausamGuard/" in headers.get("User-Agent", "")
            return _FakeResponse(_met_norway_payload())
        raise AssertionError(f"Unexpected URL: {url}")

    session = _RoutingSession(handler)
    report = fetch_weather_report("Bhopal", session=session, use_cache=True)

    assert report["city"] == "Bhopal"
    assert report["data_source"] == "MET Norway (fallback)"
    assert report["temperature"] == 8.0
    assert report["humidity"] == 96.0
    assert report["wind_speed"] == 7.2  # 2.0 m/s * 3.6
    assert report["cloud_cover"] == 82.0
    assert report["precipitation"] == 0.4
    assert report["precipitation_interval_seconds"] == 3600
    assert report["weather_updated_at"] == "2026-12-20T15:30"  # 10:00Z -> IST
    assert report["condition_key"] == "partly-cloudy"
    assert report["is_day"] is True
    assert len(report["hourly_forecast"]) == 24

    # Unavailable fields must remain strictly None (never invented)
    assert report["dew_point"] is None
    assert report["dew_point_spread"] is None
    assert report["visibility"] is None
    assert report["feels_like"] is None
    assert report["weather_code"] is None

    # Fog intelligence must be explicitly UNAVAILABLE (never partial/fabricated)
    assert report["fog_risk"] == "UNAVAILABLE"
    assert report["fog_score"] is None
    assert report["fog_data_complete"] is False
    assert "dew-point spread" in report["fog_missing_factors"]
    assert "visibility" in report["fog_missing_factors"]
    assert all(h["fog_risk"] == "UNAVAILABLE" and h["fog_score"] is None for h in report["hourly_forecast"])

    # Cold risk uses 24h min temp honestly (8.0 -> MODERATE)
    assert report["minimum_temperature"] == 8.0
    assert report["maximum_temperature"] == 17.0
    assert report["cold_risk"] == "MODERATE"
    assert report["best_travel_window"]["available"] is False
    assert any(item["title"] == "Fog estimate unavailable" for item in report["travel_advisory"]["items"])

    # Fallback report must NOT be stored inside the strict 10-min primary cache
    assert "bhopal" not in ws._WEATHER_CACHE


def test_both_providers_failing_raises_503():
    def handler(url, params, headers):
        if "geocoding" in url:
            return _FakeResponse(_geo_payload())
        if "api.open-meteo.com" in url:
            raise requests.HTTPError("429 Too Many Requests")
        raise requests.ConnectionError("MET Norway unreachable")

    session = _RoutingSession(handler)
    with pytest.raises(UpstreamWeatherError) as exc:
        fetch_weather_report("Bhopal", session=session, use_cache=False)
    assert exc.value.status_code == 503
    assert any(MET_NORWAY_URL in c["url"] for c in session.calls)


def test_validation_and_404_do_not_call_backup():
    session = _RoutingSession(lambda url, params, headers: _FakeResponse({"results": []}))

    with pytest.raises(CityValidationError):
        fetch_weather_report("   ", session=session, use_cache=False)
    assert session.calls == []

    with pytest.raises(CityNotFoundError):
        fetch_weather_report("InvalidCityXYZ", session=session, use_cache=False)
    assert not any(MET_NORWAY_URL in c["url"] for c in session.calls)


def test_map_met_symbol_code_variants():
    assert map_met_symbol_code("clearsky_day")["condition_key"] == "clear"
    assert map_met_symbol_code("clearsky_day")["is_day"] is True
    assert map_met_symbol_code("clearsky_night")["is_day"] is False
    assert map_met_symbol_code("partlycloudy_day")["condition_key"] == "partly-cloudy"
    assert map_met_symbol_code("cloudy")["condition_key"] == "overcast"
    assert map_met_symbol_code("fog")["condition_key"] == "fog"
    assert map_met_symbol_code("lightrain")["condition_key"] == "rain-light"
    assert map_met_symbol_code("rain")["condition_key"] == "rain-moderate"
    assert map_met_symbol_code("heavyrain")["condition_key"] == "rain-heavy"
    assert map_met_symbol_code("rainandthunder")["condition_key"] == "thunderstorm"
    assert map_met_symbol_code("snow")["condition_key"] == "snow"
    assert map_met_symbol_code("unknown_xyz")["condition_key"] == "fallback"
    assert map_met_symbol_code(None)["condition_key"] == "fallback"
