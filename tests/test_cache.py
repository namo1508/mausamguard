"""Unit tests for the in-memory TTL cache in backend/weather_service.py."""

from __future__ import annotations

import sys
import threading
import time
from pathlib import Path
from unittest.mock import patch

import pytest
import requests

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from backend import weather_service as ws
from backend.weather_service import (
    CACHE_TTL_SECONDS,
    CityNotFoundError,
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
    def __init__(self, payload, status_error: Exception | None = None):
        self._payload = payload
        self._status_error = status_error

    def raise_for_status(self) -> None:
        if self._status_error:
            raise self._status_error

    def json(self):
        return self._payload


def _geo_payload(city: str, lat: float = 23.2599, lon: float = 77.4126, state: str = "Madhya Pradesh"):
    return {
        "results": [
            {
                "name": city,
                "country": "India",
                "country_code": "IN",
                "admin1": state,
                "latitude": lat,
                "longitude": lon,
                "population": 1798218,
            }
        ]
    }


def _forecast_payload(
    temperature: float = 20.0,
    null_current_vis: bool = False,
    null_hourly_vis: bool = False,
    null_min_temp: bool = False,
):
    return {
        "current": {
            "time": "2026-12-20T12:00",
            "temperature_2m": temperature,
            "relative_humidity_2m": 55,
            "apparent_temperature": temperature - 1.0,
            "wind_speed_10m": 8.0,
            "dew_point_2m": 10.0,
            "visibility": None if null_current_vis else 9000,
            "weather_code": 1,
            "is_day": 1,
            "cloud_cover": 20,
            "precipitation": 0.0,
            "rain": 0.0,
            "showers": 0.0,
            "snowfall": 0.0,
            "interval": 900,
        },
        "current_units": {"precipitation": "mm", "snowfall": "cm"},
        "daily": {
            "temperature_2m_min": [None] if null_min_temp else [11.5],
            "temperature_2m_max": [24.0],
        },
        "hourly": {
            "time": ["2026-12-20T12:00", "2026-12-20T13:00"],
            "temperature_2m": [20.0, 21.0],
            "relative_humidity_2m": [55, 50],
            "dew_point_2m": [10.0, 9.5],
            "visibility": [9000, None] if null_hourly_vis else [9000, 10000],
            "wind_speed_10m": [8.0, 9.0],
            "weather_code": [1, 0],
            "is_day": [1, 1],
            "cloud_cover": [20, 5],
            "precipitation": [0.0, 0.0],
        },
        "hourly_units": {"precipitation": "mm"},
    }


class _CountingSession:
    def __init__(self, handler):
        self._handler = handler
        self._lock = threading.Lock()
        self.call_count = 0

    def get(self, url, params=None, timeout=None):
        with self._lock:
            self.call_count += 1
        return self._handler(url, params)


def test_cache_hit_normalizes_city_and_returns_deepcopy():
    session = _CountingSession(
        lambda url, params: _FakeResponse(
            _geo_payload("Bhopal") if "geocoding" in url else _forecast_payload(21.5)
        )
    )

    first = fetch_weather_report("Bhopal", session=session, use_cache=True)
    second = fetch_weather_report("  bhopal  ", session=session, use_cache=True)
    third = fetch_weather_report("BHOPAL", session=session, use_cache=True)

    assert session.call_count == 2  # 1 geocoding + 1 forecast only
    assert first == second == third
    assert first["temperature"] == 21.5

    # Mutating a returned report must not mutate the cache
    first["temperature"] = -999.0
    first["hourly_forecast"][0]["temperature"] = -999.0
    fourth = fetch_weather_report("Bhopal", session=session, use_cache=True)
    assert fourth["temperature"] == 21.5
    assert fourth["hourly_forecast"][0]["temperature"] == 20.0


def test_cache_expires_after_ttl():
    clock = [1000.0]
    temps = [18.0, 22.0]

    def handler(url, params):
        if "geocoding" in url:
            return _FakeResponse(_geo_payload("Bhopal"))
        return _FakeResponse(_forecast_payload(temps.pop(0)))

    session = _CountingSession(handler)

    with patch.object(ws.time, "monotonic", side_effect=lambda: clock[0]):
        r1 = fetch_weather_report("Bhopal", session=session, use_cache=True)
        assert r1["temperature"] == 18.0
        assert session.call_count == 2

        # Still inside 10-minute TTL
        clock[0] += CACHE_TTL_SECONDS - 1
        r2 = fetch_weather_report("Bhopal", session=session, use_cache=True)
        assert r2["temperature"] == 18.0
        assert session.call_count == 2

        # At exact TTL expiration boundary -> refetch
        clock[0] += 1
        r3 = fetch_weather_report("Bhopal", session=session, use_cache=True)
        assert r3["temperature"] == 22.0
        assert session.call_count == 4


def test_different_cities_cached_independently():
    def handler(url, params):
        if "geocoding" in url:
            name = params["name"]
            if name.lower() == "delhi":
                return _FakeResponse(_geo_payload("Delhi", 28.65, 77.23, "Delhi"))
            return _FakeResponse(_geo_payload("Bhopal"))
        temp = 13.0 if params["latitude"] == 28.65 else 24.0
        return _FakeResponse(_forecast_payload(temp))

    session = _CountingSession(handler)

    bhopal = fetch_weather_report("Bhopal", session=session, use_cache=True)
    delhi = fetch_weather_report("Delhi", session=session, use_cache=True)
    bhopal_cached = fetch_weather_report("bhopal", session=session, use_cache=True)

    assert bhopal["city"] == "Bhopal" and bhopal["temperature"] == 24.0
    assert delhi["city"] == "Delhi" and delhi["temperature"] == 13.0
    assert bhopal_cached["temperature"] == 24.0
    assert session.call_count == 4  # 2 calls per distinct city


def test_failed_requests_are_never_cached():
    should_fail = [True]

    def handler(url, params):
        if should_fail[0]:
            if "geocoding" in url:
                return _FakeResponse(_geo_payload("Bhopal"))
            return _FakeResponse({}, status_error=requests.HTTPError("429 Too Many Requests"))
        if "geocoding" in url:
            return _FakeResponse(_geo_payload("Bhopal"))
        return _FakeResponse(_forecast_payload(19.0))

    session = _CountingSession(handler)

    with pytest.raises(UpstreamWeatherError):
        fetch_weather_report("Bhopal", session=session, use_cache=True)
    assert session.call_count == 2

    # Subsequent call must retry upstream rather than serving a cached error
    should_fail[0] = False
    ok = fetch_weather_report("Bhopal", session=session, use_cache=True)
    assert ok["temperature"] == 19.0
    assert session.call_count == 4

    # 404 CityNotFoundError must not be cached either
    empty_session = _CountingSession(lambda url, params: _FakeResponse({"results": []}))
    with pytest.raises(CityNotFoundError):
        fetch_weather_report("InvalidCityXYZ", session=empty_session, use_cache=True)
    with pytest.raises(CityNotFoundError):
        fetch_weather_report("InvalidCityXYZ", session=empty_session, use_cache=True)
    assert empty_session.call_count == 2


@pytest.mark.parametrize(
    "kwargs",
    [
        {"null_current_vis": True},
        {"null_hourly_vis": True},
        {"null_min_temp": True},
    ],
)
def test_incomplete_responses_are_never_cached(kwargs):
    session = _CountingSession(
        lambda url, params: _FakeResponse(
            _geo_payload("Bhopal") if "geocoding" in url else _forecast_payload(**kwargs)
        )
    )

    fetch_weather_report("Bhopal", session=session, use_cache=True)
    fetch_weather_report("Bhopal", session=session, use_cache=True)

    # Second call hit upstream again because incomplete report was not cached
    assert session.call_count == 4


def test_concurrent_same_city_requests_coalesce_to_single_upstream_fetch():
    def handler(url, params):
        if "geocoding" in url:
            time.sleep(0.05)
            return _FakeResponse(_geo_payload("Bhopal"))
        time.sleep(0.05)
        return _FakeResponse(_forecast_payload(20.5))

    session = _CountingSession(handler)
    barrier = threading.Barrier(5)
    results = []
    errors = []

    def worker(city_variant: str):
        try:
            barrier.wait()
            results.append(fetch_weather_report(city_variant, session=session, use_cache=True))
        except Exception as exc:  # pragma: no cover
            errors.append(exc)

    variants = ["Bhopal", "bhopal", " BHOPAL ", "Bhopal", "bhopal"]
    threads = [threading.Thread(target=worker, args=(v,)) for v in variants]
    for t in threads:
        t.start()
    for t in threads:
        t.join()

    assert not errors
    assert len(results) == 5
    assert all(r["temperature"] == 20.5 for r in results)
    assert session.call_count == 2  # Exactly 1 geocoding + 1 forecast across 5 threads
    assert ws._INFLIGHT_LOCKS == {}  # Cleanly released with zero lock leak


def test_cache_respects_max_entries_eviction():
    with patch.object(ws, "MAX_CACHE_ENTRIES", 2):
        def handler(url, params):
            if "geocoding" in url:
                return _FakeResponse(_geo_payload(params["name"]))
            return _FakeResponse(_forecast_payload(20.0))

        session = _CountingSession(handler)
        fetch_weather_report("Bhopal", session=session, use_cache=True)
        fetch_weather_report("Delhi", session=session, use_cache=True)
        fetch_weather_report("Jaipur", session=session, use_cache=True)

        assert len(ws._WEATHER_CACHE) == 2
        assert "bhopal" not in ws._WEATHER_CACHE
        assert "delhi" in ws._WEATHER_CACHE
        assert "jaipur" in ws._WEATHER_CACHE
