"""Unit tests for NOAA AviationWeather TAF hourly visibility integration."""

from __future__ import annotations

from datetime import datetime, timezone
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
    _parse_taf_visibility_m,
    match_taf_visibility_m,
)
from backend.weather_service import clear_weather_cache, fetch_weather_report


@pytest.fixture(autouse=True)
def _reset_cache():
    clear_weather_cache()
    yield
    clear_weather_cache()


def _epoch(iso_utc: str) -> int:
    return int(datetime.fromisoformat(iso_utc.replace("Z", "+00:00")).timestamp())


class _FakeResponse:
    def __init__(self, payload, status_code: int = 200, text: str = "json"):
        self._payload = payload
        self.status_code = status_code
        self.text = text

    def raise_for_status(self) -> None:
        if self.status_code >= 400:
            raise requests.HTTPError(f"HTTP {self.status_code}", response=self)

    def json(self):
        return self._payload


class _RoutingSession:
    def __init__(self, handler):
        self._handler = handler
        self.calls = []

    def get(self, url, params=None, headers=None, timeout=None):
        self.calls.append({"url": url, "params": params or {}, "headers": headers or {}})
        return self._handler(url, params or {}, headers or {})


def _geo(city: str, lat: float, lon: float, state: str = "India"):
    return {
        "results": [
            {
                "name": city,
                "country": "India",
                "country_code": "IN",
                "admin1": state,
                "latitude": lat,
                "longitude": lon,
                "population": 1500000,
            }
        ]
    }


def _metar(icao: str, lat: float, lon: float, raw_ob: str, visib: float = 3.11):
    return {
        "icaoId": icao,
        "name": f"{icao} Airport, IN",
        "lat": lat,
        "lon": lon,
        "rawOb": raw_ob,
        "visib": visib,
        "wxString": "HZ",
        "obsTime": int(time.time()) - 300,
    }


def _met_norway_24h(start_iso: str = "2026-12-20T12:00:00Z", temp: float = 10.0, dew: float = 9.5, hum: float = 96.0, wind_ms: float = 1.0):
    base = datetime.fromisoformat(start_iso.replace("Z", "+00:00"))
    timeseries = []
    for i in range(24):
        dt = datetime.fromtimestamp(base.timestamp() + i * 3600, tz=timezone.utc)
        timeseries.append({
            "time": dt.strftime("%Y-%m-%dT%H:%M:%SZ"),
            "data": {
                "instant": {
                    "details": {
                        "air_temperature": temp,
                        "apparent_air_temperature": temp - 1.0,
                        "dew_point_temperature": dew,
                        "relative_humidity": hum,
                        "wind_speed": wind_ms,
                        "cloud_area_fraction": 60.0,
                    }
                },
                "next_1_hours": {
                    "summary": {"symbol_code": "partlycloudy_day"},
                    "details": {"precipitation_amount": 0.0},
                },
            },
        })
    return {"properties": {"timeseries": timeseries}}


def _build_session(city, lat, lon, metar_list, taf_payload, taf_status=200, met_kwargs=None):
    met_kwargs = met_kwargs or {}

    def handler(url, params, headers):
        if "geocoding" in url:
            return _FakeResponse(_geo(city, lat, lon))
        if "api.open-meteo.com" in url:
            raise requests.HTTPError("429 Too Many Requests")
        if MET_NORWAY_URL in url:
            return _FakeResponse(_met_norway_24h(**met_kwargs))
        if AVIATION_METAR_URL in url:
            return _FakeResponse(metar_list, status_code=200 if metar_list else 204, text="json" if metar_list else "")
        if AVIATION_TAF_URL in url:
            return _FakeResponse(taf_payload, status_code=taf_status, text="json" if taf_status == 200 else "")
        raise AssertionError(f"Unexpected URL: {url}")

    return _RoutingSession(handler)


def test_bhopal_taf_period_matching_and_becmg_transitions():
    taf_doc = [{
        "icaoId": "VABP",
        "validTimeFrom": _epoch("2026-12-20T12:00:00Z"),
        "validTimeTo": _epoch("2026-12-21T18:00:00Z"),
        "fcsts": [
            {"timeFrom": _epoch("2026-12-20T12:00:00Z"), "timeTo": _epoch("2026-12-20T17:00:00Z"), "fcstChange": None, "probability": None, "visib": 3.11},
            {"timeFrom": _epoch("2026-12-20T17:00:00Z"), "timeTo": _epoch("2026-12-21T01:00:00Z"), "timeBec": _epoch("2026-12-20T19:00:00Z"), "fcstChange": "BECMG", "probability": None, "visib": 2.49},
            {"timeFrom": _epoch("2026-12-21T01:00:00Z"), "timeTo": _epoch("2026-12-21T04:00:00Z"), "fcstChange": "BECMG", "probability": None, "visib": 1.55},
            {"timeFrom": _epoch("2026-12-21T04:00:00Z"), "timeTo": _epoch("2026-12-21T12:00:00Z"), "fcstChange": "BECMG", "probability": None, "visib": 3.73},
        ],
    }]

    session = _build_session(
        "Bhopal", 23.2599, 77.4126,
        [_metar("VABP", 23.288, 77.337, "METAR VABP 201100Z 32006KT 5000 HZ")],
        taf_doc,
        met_kwargs={"temp": 20.0, "dew": 10.0, "hum": 50.0, "wind_ms": 3.5},
    )
    report = fetch_weather_report("Bhopal", session=session, use_cache=True)

    # Hour 0 (12Z): 3.11 mi -> 5005 m; Hour 5 (17Z): 2.49 mi -> 4007 m; Hour 13 (01Z): 1.55 mi -> 2494 m
    assert report["hourly_forecast"][0]["visibility"] == 5005.0
    assert report["hourly_forecast"][5]["visibility"] == 4007.0
    assert report["hourly_forecast"][13]["visibility"] == 2494.0
    assert report["hourly_forecast"][0]["fog_risk"] == "LOW"
    assert report["hourly_forecast"][0]["fog_score"] == 0
    assert "NOAA TAF (VABP" in report["hourly_visibility_source"]
    assert "proxy" in report["hourly_visibility_source"].lower()
    assert report["visibility_source"].startswith("NOAA METAR (VABP,")
    assert report["data_source"] == "MET Norway + NOAA METAR/TAF (fallback)"
    assert report["best_travel_window"]["available"] is True
    assert "TAF" in report["best_travel_window"]["note"]
    # Even full 24h TAF coverage must NOT pollute the strict 10-min Open-Meteo cache
    assert "bhopal" not in ws._WEATHER_CACHE


def test_delhi_and_lucknow_fog_forecast_examples():
    # Delhi VIDP: 0800 MIFG (0.50 mi ~ 805 m) -> spread 0.5 (+3) + hum 96 (+2) + wind 3.6 (+2) + vis < 1000 (+3) = 10 HIGH
    vidp_taf = [{
        "icaoId": "VIDP",
        "validTimeFrom": _epoch("2026-12-20T12:00:00Z"),
        "validTimeTo": _epoch("2026-12-21T12:00:00Z"),
        "fcsts": [
            {"timeFrom": _epoch("2026-12-20T12:00:00Z"), "timeTo": _epoch("2026-12-21T01:00:00Z"), "fcstChange": None, "probability": None, "visib": 1.55},
            {"timeFrom": _epoch("2026-12-21T01:00:00Z"), "timeTo": _epoch("2026-12-21T12:00:00Z"), "fcstChange": "BECMG", "probability": None, "visib": 0.50},
        ],
    }]
    delhi_sess = _build_session("Delhi", 28.6519, 77.2315, [_metar("VIDP", 28.56, 77.10, "METAR VIDP 201100Z 34004KT 2500 HZ", 1.55)], vidp_taf)
    delhi = fetch_weather_report("Delhi", session=delhi_sess, use_cache=False)
    assert delhi["hourly_forecast"][13]["visibility"] == 805.0
    assert delhi["hourly_forecast"][13]["fog_risk"] == "HIGH"
    assert delhi["hourly_forecast"][13]["fog_score"] == 10

    # Lucknow VILK: 0200 FG (0.12 mi ~ 193 m)
    vilk_taf = [{
        "icaoId": "VILK",
        "validTimeFrom": _epoch("2026-12-20T12:00:00Z"),
        "validTimeTo": _epoch("2026-12-21T12:00:00Z"),
        "fcsts": [
            {"timeFrom": _epoch("2026-12-20T12:00:00Z"), "timeTo": _epoch("2026-12-21T01:00:00Z"), "fcstChange": None, "probability": None, "visib": 1.55},
            {"timeFrom": _epoch("2026-12-21T01:00:00Z"), "timeTo": _epoch("2026-12-21T04:00:00Z"), "fcstChange": "BECMG", "probability": None, "visib": 0.12},
            {"timeFrom": _epoch("2026-12-21T04:00:00Z"), "timeTo": _epoch("2026-12-21T12:00:00Z"), "fcstChange": "BECMG", "probability": None, "visib": 1.55},
        ],
    }]
    lucknow_sess = _build_session("Lucknow", 26.8393, 80.9231, [_metar("VILK", 26.76, 80.89, "METAR VILK 201100Z 32004KT 2500 BR HZ", 1.55)], vilk_taf)
    lucknow = fetch_weather_report("Lucknow", session=lucknow_sess, use_cache=False)
    assert lucknow["hourly_forecast"][13]["visibility"] == 193.0
    assert lucknow["hourly_forecast"][13]["fog_risk"] == "HIGH"
    assert lucknow["hourly_forecast"][13]["fog_score"] == 10


def test_fm_tempo_and_prob_segment_rules():
    taf_doc = {
        "validTimeFrom": _epoch("2026-12-20T12:00:00Z"),
        "validTimeTo": _epoch("2026-12-20T20:00:00Z"),
        "fcsts": [
            {"timeFrom": _epoch("2026-12-20T12:00:00Z"), "timeTo": _epoch("2026-12-20T15:00:00Z"), "fcstChange": None, "probability": None, "visib": 3.11},
            {"timeFrom": _epoch("2026-12-20T15:00:00Z"), "timeTo": _epoch("2026-12-20T20:00:00Z"), "fcstChange": "FM", "probability": None, "visib": 5.0},
            # Must be ignored even though later in list / overlapping:
            {"timeFrom": _epoch("2026-12-20T15:00:00Z"), "timeTo": _epoch("2026-12-20T18:00:00Z"), "fcstChange": "TEMPO", "probability": None, "visib": 0.25},
            {"timeFrom": _epoch("2026-12-20T15:00:00Z"), "timeTo": _epoch("2026-12-20T18:00:00Z"), "fcstChange": "PROB30", "probability": 30, "visib": 0.1},
            {"timeFrom": _epoch("2026-12-20T15:00:00Z"), "timeTo": _epoch("2026-12-20T18:00:00Z"), "fcstChange": "PROB40", "probability": 40, "visib": 0.1},
        ],
    }
    assert match_taf_visibility_m(_epoch("2026-12-20T14:00:00Z"), taf_doc) == 5005.0
    assert match_taf_visibility_m(_epoch("2026-12-20T15:00:00Z"), taf_doc) == 8047.0
    assert match_taf_visibility_m(_epoch("2026-12-20T16:00:00Z"), taf_doc) == 8047.0  # TEMPO/PROB ignored
    assert match_taf_visibility_m(_epoch("2026-12-20T20:00:00Z"), taf_doc) is None   # Never extrapolate at validTimeTo
    assert match_taf_visibility_m(_epoch("2026-12-20T11:00:00Z"), taf_doc) is None   # Never extrapolate before validTimeFrom


def test_amritsar_partial_taf_coverage_never_extrapolates_or_bridges_gaps():
    # Only 9 hours valid (12Z -> 21Z), remaining 15 hours must remain UNAVAILABLE
    viar_taf = [{
        "icaoId": "VIAR",
        "validTimeFrom": _epoch("2026-12-20T12:00:00Z"),
        "validTimeTo": _epoch("2026-12-20T21:00:00Z"),
        "fcsts": [
            {"timeFrom": _epoch("2026-12-20T12:00:00Z"), "timeTo": _epoch("2026-12-20T18:00:00Z"), "fcstChange": None, "probability": None, "visib": 1.55},
            {"timeFrom": _epoch("2026-12-20T18:00:00Z"), "timeTo": _epoch("2026-12-20T21:00:00Z"), "fcstChange": "BECMG", "probability": None, "visib": 0.93},
        ],
    }]
    session = _build_session("Amritsar", 31.6340, 74.8723, [_metar("VIAR", 31.71, 74.80, "METAR VIAR 201100Z VRB02KT 2500 HZ", 1.55)], viar_taf)
    report = fetch_weather_report("Amritsar", session=session, use_cache=False)

    covered = report["hourly_forecast"][:9]
    uncovered = report["hourly_forecast"][9:]
    assert all(h["visibility"] is not None and h["fog_risk"] != "UNAVAILABLE" for h in covered)
    assert all(h["visibility"] is None and h["fog_risk"] == "UNAVAILABLE" and h["fog_score"] is None for h in uncovered)
    assert report["best_travel_window"]["available"] is True
    assert report["best_travel_window"]["duration_hours"] <= 9


def test_short_taf_under_3_consecutive_hours_returns_unavailable_window():
    short_taf = [{
        "icaoId": "VABP",
        "validTimeFrom": _epoch("2026-12-20T12:00:00Z"),
        "validTimeTo": _epoch("2026-12-20T14:00:00Z"),
        "fcsts": [
            {"timeFrom": _epoch("2026-12-20T12:00:00Z"), "timeTo": _epoch("2026-12-20T14:00:00Z"), "fcstChange": None, "probability": None, "visib": 3.11},
        ],
    }]
    session = _build_session("Bhopal", 23.2599, 77.4126, [_metar("VABP", 23.288, 77.337, "METAR VABP 201100Z 32006KT 5000 HZ")], short_taf)
    report = fetch_weather_report("Bhopal", session=session, use_cache=False)

    assert report["best_travel_window"]["available"] is False
    assert "insufficient" in report["best_travel_window"]["note"].lower()


def test_varanasi_missing_metar_and_taf_keeps_all_hourly_unavailable():
    session = _build_session("Varanasi", 25.3176, 82.9739, [], [], taf_status=204)
    report = fetch_weather_report("Varanasi", session=session, use_cache=False)

    assert report["data_source"] == "MET Norway (fallback)"
    assert report["hourly_visibility_source"] is None
    assert report["fog_risk"] == "UNAVAILABLE"
    assert all(h["visibility"] is None and h["fog_risk"] == "UNAVAILABLE" and h["fog_score"] is None for h in report["hourly_forecast"])
    assert report["best_travel_window"]["available"] is False
    # TAF endpoint must never be called without a verified Indian METAR station
    assert not any(AVIATION_TAF_URL in c["url"] for c in session.calls)


def test_parse_taf_visibility_safe_handling():
    assert _parse_taf_visibility_m({"visib": "10+"}) == 10000.0
    assert _parse_taf_visibility_m({"visib": "6+"}) == 10000.0
    assert _parse_taf_visibility_m({"visib": "P6SM"}) == 10000.0
    assert _parse_taf_visibility_m({"visib": "CAVOK"}) == 10000.0
    assert _parse_taf_visibility_m({"visib": 3.11}) == 5005.0
    assert _parse_taf_visibility_m({"visib": -1}) is None
    assert _parse_taf_visibility_m({"visib": "bad"}) is None
    assert _parse_taf_visibility_m({}) is None
