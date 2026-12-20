"""Unit tests for MET Norway `complete` + NOAA METAR visibility fallback."""

from __future__ import annotations

import sys
import time
from pathlib import Path

import pytest
import requests

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from backend import weather_service as ws
from backend.met_norway import (
    AVIATION_METAR_URL,
    AVIATION_TAF_URL,
    MET_NORWAY_URL,
    _parse_metar_visibility_m,
    fetch_metar_visibility,
    map_met_symbol_code,
)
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
    def __init__(self, payload, status_error: Exception | None = None, status_code: int = 200, text: str = "json"):
        self._payload = payload
        self._status_error = status_error
        self.status_code = status_code
        self.text = text

    def raise_for_status(self) -> None:
        if self._status_error:
            raise self._status_error

    def json(self):
        return self._payload


def _geo_payload(city: str = "Bhopal", lat: float = 23.2599, lon: float = 77.4126):
    return {
        "results": [
            {
                "name": city,
                "country": "India",
                "country_code": "IN",
                "admin1": "Madhya Pradesh",
                "latitude": lat,
                "longitude": lon,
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


def _met_norway_complete_payload(
    include_dew_point: bool = True,
    temp_first: float = 8.0,
    humidity_first: float = 96.0,
    wind_ms_first: float = 1.0,
    dew_first: float = 7.5,
):
    timeseries = []
    for i in range(26):
        day = 20 if (10 + i) < 24 else 21
        hour = (10 + i) % 24
        temp = temp_first if i == 0 else (10.0 + (i % 8))
        details = {
            "air_temperature": temp,
            "apparent_air_temperature": temp - 1.5,
            "relative_humidity": humidity_first if i == 0 else 65.0,
            "wind_speed": wind_ms_first if i == 0 else 2.0,
            "cloud_area_fraction": 82.0,
        }
        if include_dew_point:
            details["dew_point_temperature"] = dew_first if i == 0 else temp - 4.0
        timeseries.append({
            "time": f"2026-12-{day:02d}T{hour:02d}:00:00Z",
            "data": {
                "instant": {"details": details},
                "next_1_hours": {
                    "summary": {"symbol_code": "partlycloudy_day" if i == 0 else "clearsky_night"},
                    "details": {"precipitation_amount": 0.4 if i == 0 else 0.0},
                },
            },
        })
    return {"properties": {"timeseries": timeseries}}


def _metar_station(
    icao: str = "VABP",
    name: str = "Bhopal/Raja Bhoj Arpt, MP, IN",
    lat: float = 23.288,
    lon: float = 77.337,
    raw_ob: str = "METAR VABP 201100Z 32006KT 0800 FG NSC 08/07 Q1018",
    visib: float = 0.5,
    wx: str | None = "FG",
    age_seconds: int = 600,
):
    return {
        "icaoId": icao,
        "name": name,
        "lat": lat,
        "lon": lon,
        "rawOb": raw_ob,
        "visib": visib,
        "wxString": wx,
        "obsTime": int(time.time()) - age_seconds,
    }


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
    assert report["visibility_source"] == "Open-Meteo"
    assert report["dew_point_status"] == "forecast"
    assert report["fog_risk"] == "LOW"
    assert report["fog_data_complete"] is True
    assert not any(MET_NORWAY_URL in c["url"] or AVIATION_METAR_URL in c["url"] for c in session.calls)


def test_primary_429_restores_current_fog_risk_via_met_norway_complete_and_metar():
    def handler(url, params, headers):
        if "geocoding" in url:
            return _FakeResponse(_geo_payload())
        if "api.open-meteo.com" in url:
            resp = _FakeResponse({}, status_code=429, text='{"error":true,"reason":"Daily limit"}')
            raise requests.HTTPError("429 Client Error", response=resp)
        if MET_NORWAY_URL in url:
            assert "MausamGuard/" in headers.get("User-Agent", "")
            return _FakeResponse(_met_norway_complete_payload())
        if AVIATION_METAR_URL in url:
            return _FakeResponse([_metar_station()])
        if AVIATION_TAF_URL in url:
            return _FakeResponse([], status_code=204, text="")
        raise AssertionError(f"Unexpected URL: {url}")

    session = _RoutingSession(handler)
    report = fetch_weather_report("Bhopal", session=session, use_cache=True)

    assert report["data_source"] == "MET Norway + NOAA METAR (fallback)"
    assert report["visibility_source"].startswith("NOAA METAR (VABP,")
    assert report["dew_point_status"] == "forecast"
    assert report["feels_like"] == 6.5
    assert report["dew_point"] == 7.5
    assert report["dew_point_spread"] == 0.5
    assert report["visibility"] == 800.0
    assert report["wind_speed"] == 3.6  # 1.0 m/s * 3.6
    assert report["weather_updated_at"] == "2026-12-20T15:30"  # 10:00Z -> IST

    # Exact existing calculate_fog_risk() thresholds:
    # spread 0.5 (+3) + humidity 96 (+2) + wind 3.6 (+2) + visibility 800 (+3) = 10 -> HIGH
    assert report["fog_risk"] == "HIGH"
    assert report["fog_score"] == 10
    assert report["fog_data_complete"] is True
    assert "VABP" in report["fog_reason"]

    # Future hourly entries must NOT copy current METAR visibility
    assert len(report["hourly_forecast"]) == 24
    assert all(h["visibility"] is None and h["fog_risk"] == "UNAVAILABLE" for h in report["hourly_forecast"])
    assert report["best_travel_window"]["available"] is False

    # Cold risk uses 24h min temp (8.0 -> MODERATE)
    assert report["cold_risk"] == "MODERATE"

    # Incomplete hourly forecast keeps fallback out of the strict 10-min primary cache
    assert "bhopal" not in ws._WEATHER_CACHE


def test_missing_metar_visibility_keeps_fog_risk_unavailable():
    def handler(url, params, headers):
        if "geocoding" in url:
            return _FakeResponse(_geo_payload())
        if "api.open-meteo.com" in url:
            raise requests.HTTPError("429 Too Many Requests")
        if MET_NORWAY_URL in url:
            return _FakeResponse(_met_norway_complete_payload())
        if AVIATION_METAR_URL in url:
            return _FakeResponse([], status_code=204, text="")
        raise AssertionError(f"Unexpected URL: {url}")

    session = _RoutingSession(handler)
    report = fetch_weather_report("Bhopal", session=session, use_cache=True)

    assert report["data_source"] == "MET Norway (fallback)"
    assert report["dew_point"] == 7.5
    assert report["dew_point_status"] == "forecast"
    assert report["visibility"] is None
    assert report["visibility_source"] is None
    assert report["fog_risk"] == "UNAVAILABLE"
    assert report["fog_score"] is None
    assert report["fog_data_complete"] is False
    assert "visibility" in report["fog_missing_factors"]
    assert any(item["title"] == "Fog estimate unavailable" for item in report["travel_advisory"]["items"])


def test_missing_dew_point_keeps_fog_risk_unavailable_even_with_metar_visibility():
    def handler(url, params, headers):
        if "geocoding" in url:
            return _FakeResponse(_geo_payload())
        if "api.open-meteo.com" in url:
            raise requests.HTTPError("429 Too Many Requests")
        if MET_NORWAY_URL in url:
            return _FakeResponse(_met_norway_complete_payload(include_dew_point=False))
        if AVIATION_METAR_URL in url:
            return _FakeResponse([_metar_station()])
        if AVIATION_TAF_URL in url:
            return _FakeResponse([], status_code=204, text="")
        raise AssertionError(f"Unexpected URL: {url}")

    session = _RoutingSession(handler)
    report = fetch_weather_report("Bhopal", session=session, use_cache=False)

    assert report["visibility"] == 800.0
    assert report["dew_point"] is None
    assert report["dew_point_status"] == "unavailable"
    assert report["fog_risk"] == "UNAVAILABLE"
    assert report["fog_score"] is None
    assert report["fog_data_complete"] is False
    assert "dew-point spread" in report["fog_missing_factors"]


def test_metar_observed_haze_sets_conservative_haze_scene():
    def handler(url, params, headers):
        if "geocoding" in url:
            return _FakeResponse(_geo_payload())
        if "api.open-meteo.com" in url:
            raise requests.HTTPError("429 Too Many Requests")
        if MET_NORWAY_URL in url:
            return _FakeResponse(_met_norway_complete_payload(temp_first=24.0, humidity_first=40.0, wind_ms_first=3.0, dew_first=10.0))
        if AVIATION_METAR_URL in url:
            return _FakeResponse([_metar_station(raw_ob="METAR VABP 201100Z 32006KT 4000 HZ NSC 24/10 Q1018", visib=2.49, wx="HZ")])
        if AVIATION_TAF_URL in url:
            return _FakeResponse([], status_code=204, text="")
        raise AssertionError(f"Unexpected URL: {url}")

    session = _RoutingSession(handler)
    report = fetch_weather_report("Bhopal", session=session, use_cache=False)

    assert report["fog_risk"] == "LOW"
    assert report["condition_key"] == "haze"
    assert report["condition_label"] == "Haze (observed)"
    assert "VABP" in report["condition_basis"]


def test_metar_filters_non_indian_and_stale_stations():
    now_ts = time.time()
    stations = [
        # Foreign station right next to Amritsar -> must be excluded
        {
            "icaoId": "OPLA",
            "name": "Lahore, PK",
            "lat": 31.52,
            "lon": 74.40,
            "rawOb": "METAR OPLA 201100Z 00000KT 2000 HZ",
            "visib": 1.24,
            "obsTime": int(now_ts) - 300,
        },
        # Stale Indian station -> must be excluded
        {
            "icaoId": "VIAR",
            "name": "Amritsar, PB, IN",
            "lat": 31.71,
            "lon": 74.80,
            "rawOb": "METAR VIAR 200500Z 00000KT 1500 BR",
            "visib": 0.93,
            "obsTime": int(now_ts) - (4 * 3600),
        },
    ]
    session = _RoutingSession(lambda url, params, headers: _FakeResponse(stations))
    result = fetch_metar_visibility({"latitude": 31.634, "longitude": 74.872}, session, 5, now_ts=now_ts)
    assert result is None

    # Fresh Indian station should be picked over closer foreign station
    stations[1]["obsTime"] = int(now_ts) - 600
    result = fetch_metar_visibility({"latitude": 31.634, "longitude": 74.872}, session, 5, now_ts=now_ts)
    assert result is not None
    assert result["station_id"] == "VIAR"
    assert result["visibility_m"] == 1500.0

    # Missing or invalid obsTime must be rejected
    stations[1]["obsTime"] = None
    assert fetch_metar_visibility({"latitude": 31.634, "longitude": 74.872}, session, 5, now_ts=now_ts) is None
    stations[1]["obsTime"] = "not-a-timestamp"
    assert fetch_metar_visibility({"latitude": 31.634, "longitude": 74.872}, session, 5, now_ts=now_ts) is None


def test_met_norway_retries_once_on_stale_connection_error():
    met_attempts = []

    def handler(url, params, headers):
        if "geocoding" in url:
            return _FakeResponse(_geo_payload())
        if "api.open-meteo.com" in url:
            raise requests.HTTPError("429 Too Many Requests")
        if MET_NORWAY_URL in url:
            met_attempts.append(dict(headers))
            if len(met_attempts) == 1:
                raise requests.ConnectionError("RemoteDisconnected")
            return _FakeResponse(_met_norway_complete_payload())
        if AVIATION_METAR_URL in url:
            return _FakeResponse([], status_code=204, text="")
        raise AssertionError(f"Unexpected URL: {url}")

    session = _RoutingSession(handler)
    report = fetch_weather_report("Bhopal", session=session, use_cache=False)

    assert len(met_attempts) == 2
    assert "MausamGuard/" in met_attempts[0].get("User-Agent", "")
    assert "MausamGuard/" in met_attempts[1].get("User-Agent", "")
    assert met_attempts[1].get("Connection") == "close"
    assert report["data_source"] == "MET Norway (fallback)"
    assert report["dew_point"] == 7.5


def test_parse_metar_visibility_formats():
    assert _parse_metar_visibility_m({"rawOb": "METAR VABP 201100Z 32006KT 5000 HZ NSC 24/11"}) == 5000.0
    assert _parse_metar_visibility_m({"rawOb": "METAR VIDP 201100Z 27004KT 0800 FG"}) == 800.0
    assert _parse_metar_visibility_m({"rawOb": "METAR VABB 201100Z 24010KT 9999 FEW020"}) == 10000.0
    assert _parse_metar_visibility_m({"rawOb": "METAR VOBL 201100Z 12008KT CAVOK 24/12"}) == 10000.0
    assert _parse_metar_visibility_m({"visib": "10+"}) == 10000.0
    assert _parse_metar_visibility_m({"visib": 3.11}) == 5005.0
    assert _parse_metar_visibility_m({}) is None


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
    assert not any(MET_NORWAY_URL in c["url"] or AVIATION_METAR_URL in c["url"] for c in session.calls)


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
