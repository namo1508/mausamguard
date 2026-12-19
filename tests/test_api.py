"""Tests for backend/weather_service.py and backend/main.py FastAPI routes."""

from __future__ import annotations

import sys
from pathlib import Path
from unittest.mock import patch

import pytest
import requests
from fastapi import HTTPException

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from backend import main
from backend.weather_service import (
    CityNotFoundError,
    CityValidationError,
    UpstreamWeatherError,
    fetch_weather_report,
)


class _FakeResponse:
    def __init__(self, payload, status_error: Exception | None = None, json_error: Exception | None = None):
        self._payload = payload
        self._status_error = status_error
        self._json_error = json_error

    def raise_for_status(self) -> None:
        if self._status_error:
            raise self._status_error

    def json(self):
        if self._json_error:
            raise self._json_error
        return self._payload


class _FakeSession:
    def __init__(self, responses):
        self._responses = list(responses)
        self.calls = []

    def get(self, url, params=None, timeout=None):
        self.calls.append((url, params, timeout))
        item = self._responses.pop(0)
        if isinstance(item, Exception):
            raise item
        return item


def _bhopal_geo_payload():
    return {
        "results": [
            {
                "name": "Bhopal",
                "country": "India",
                "country_code": "IN",
                "admin1": "Madhya Pradesh",
                "latitude": 23.2599,
                "longitude": 77.4126,
                "population": 1798218,
            }
        ]
    }


def _sample_forecast_payload(null_some: bool = False):
    return {
        "current": {
            "time": "2026-12-20T06:30",
            "temperature_2m": 9.0,
            "relative_humidity_2m": None if null_some else 96,
            "apparent_temperature": 7.5,
            "wind_speed_10m": 4.0,
            "dew_point_2m": 8.4,
            "visibility": None if null_some else 800,
        },
        "daily": {
            "temperature_2m_min": [None] if null_some else [6.5],
            "temperature_2m_max": [22.0],
        },
        "hourly": {
            "time": ["2026-12-20T06:00", "2026-12-20T07:00", "2026-12-20T08:00"],
            "temperature_2m": [8.5, 11.0, 15.0],
            "relative_humidity_2m": [97, 88, 65],
            "dew_point_2m": [8.0, 8.5, 7.0],
            "visibility": [700, 3500] if null_some else [700, 3500, 9000],
            "wind_speed_10m": [3.0, 8.0, 14.0],
        },
    }


def test_fetch_weather_report_bhopal_preserves_contract():
    session = _FakeSession([
        _FakeResponse(_bhopal_geo_payload()),
        _FakeResponse(_sample_forecast_payload()),
    ])

    report = fetch_weather_report("Bhopal", session=session)

    # Preserved existing keys
    assert report["city"] == "Bhopal"
    assert report["temperature"] == 9.0
    assert report["humidity"] == 96
    assert report["feels_like"] == 7.5
    assert report["wind_speed"] == 4.0
    assert report["dew_point"] == 8.4
    assert report["visibility"] == 800
    assert report["minimum_temperature"] == 6.5
    assert report["maximum_temperature"] == 22.0
    assert report["fog_risk"] == "HIGH"
    assert report["fog_score"] == 10
    assert report["cold_risk"] == "MODERATE"
    assert report["weather_updated_at"] == "2026-12-20T06:30"
    assert len(report["hourly_forecast"]) == 3

    # Additive intelligence fields
    assert report["state"] == "Madhya Pradesh"
    assert report["fog_max_score"] == 10
    assert report["dew_point_spread"] == 0.6
    assert report["fog_data_complete"] is True
    assert len(report["fog_factors"]) == 4
    assert report["best_travel_window"]["available"] is True
    assert report["best_travel_window"]["risk_level"] == "LOW"
    assert report["travel_advisory"]["items"]


def test_fetch_weather_report_handles_nulls_and_short_hourly_arrays():
    session = _FakeSession([
        _FakeResponse(_bhopal_geo_payload()),
        _FakeResponse(_sample_forecast_payload(null_some=True)),
    ])

    report = fetch_weather_report("Bhopal", session=session)
    assert report["fog_data_complete"] is False
    assert "humidity" in report["fog_missing_factors"]
    assert "visibility" in report["fog_missing_factors"]
    assert report["cold_risk"] == "UNAVAILABLE"
    assert report["hourly_forecast"][2]["visibility"] is None
    assert report["hourly_forecast"][2]["fog_data_complete"] is False


def test_duplicate_indian_city_picks_highest_population():
    geo = {
        "results": [
            {
                "name": "Jaipur",
                "country_code": "IN",
                "admin1": "Assam",
                "latitude": 27.27,
                "longitude": 95.39,
                "population": 10000,
            },
            {
                "name": "Jaipur",
                "country_code": "IN",
                "admin1": "Rajasthan",
                "latitude": 26.91,
                "longitude": 75.79,
                "population": 3046163,
            },
        ]
    }
    session = _FakeSession([_FakeResponse(geo), _FakeResponse(_sample_forecast_payload())])
    report = fetch_weather_report("jaipur", session=session)
    assert report["state"] == "Rajasthan"


def test_empty_and_too_long_city_rejected_without_http_call():
    session = _FakeSession([])
    with pytest.raises(CityValidationError):
        fetch_weather_report("   ", session=session)
    with pytest.raises(CityValidationError):
        fetch_weather_report("a" * 101, session=session)
    assert session.calls == []


def test_invalid_or_non_indian_city_returns_404():
    non_indian = {
        "results": [
            {"name": "London", "country_code": "GB", "latitude": 51.5, "longitude": -0.12}
        ]
    }
    session = _FakeSession([_FakeResponse(non_indian)])
    with pytest.raises(CityNotFoundError) as exc:
        fetch_weather_report("London", session=session)
    assert exc.value.status_code == 404

    empty_session = _FakeSession([_FakeResponse({})])
    with pytest.raises(CityNotFoundError):
        fetch_weather_report("InvalidCityXYZ", session=empty_session)


def test_upstream_timeout_http_error_and_malformed_json():
    timeout_session = _FakeSession([requests.Timeout("slow")])
    with pytest.raises(UpstreamWeatherError) as exc:
        fetch_weather_report("Bhopal", session=timeout_session)
    assert exc.value.status_code == 503
    assert "timed out" in exc.value.detail.lower()

    http_err_session = _FakeSession([
        _FakeResponse({}, status_error=requests.HTTPError("500"))
    ])
    with pytest.raises(UpstreamWeatherError):
        fetch_weather_report("Bhopal", session=http_err_session)

    bad_json_session = _FakeSession([
        _FakeResponse(None, json_error=ValueError("invalid json"))
    ])
    with pytest.raises(UpstreamWeatherError):
        fetch_weather_report("Bhopal", session=bad_json_session)


def test_missing_current_object_raises_503():
    session = _FakeSession([_FakeResponse(_bhopal_geo_payload()), _FakeResponse({})])
    with pytest.raises(UpstreamWeatherError):
        fetch_weather_report("Bhopal", session=session)


def test_fastapi_routes_and_error_mapping():
    assert main.home() == {"message": "Welcome to MausamGuard"}
    assert main.health()["status"] == "ok"

    route_paths = {route.path for route in main.app.routes}
    assert {"/", "/health", "/weather"}.issubset(route_paths)

    with patch.object(main, "fetch_weather_report", side_effect=CityNotFoundError("City not found")):
        with pytest.raises(HTTPException) as exc:
            main.get_weather("UnknownCity")
        assert exc.value.status_code == 404
        assert exc.value.detail == "City not found"

    with patch.object(main, "fetch_weather_report", return_value={"city": "Bhopal"}):
        assert main.get_weather("Bhopal") == {"city": "Bhopal"}
