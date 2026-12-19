"""Unit tests for aws/lambda_function.py using simulated API Gateway HTTP API v2 events."""

from __future__ import annotations

import json
import sys
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from aws import lambda_function
from backend.weather_service import (
    CityNotFoundError,
    CityValidationError,
    UpstreamWeatherError,
)


def _http_v2_event(
    method: str = "GET",
    path: str = "/weather",
    query: dict[str, str] | None = None,
    origin: str = "http://127.0.0.1:5500",
) -> dict:
    return {
        "version": "2.0",
        "rawPath": path,
        "headers": {"origin": origin} if origin else {},
        "queryStringParameters": query,
        "requestContext": {
            "http": {
                "method": method,
                "path": path,
            }
        },
    }


def _assert_common_json_cors(response: dict, expected_origin: str = "http://127.0.0.1:5500") -> None:
    headers = response["headers"]
    assert headers["Content-Type"].startswith("application/json")
    assert headers["Access-Control-Allow-Origin"] == expected_origin
    assert "GET" in headers["Access-Control-Allow-Methods"]
    assert "OPTIONS" in headers["Access-Control-Allow-Methods"]
    assert headers["Vary"] == "Origin"


def test_lambda_valid_city_bhopal():
    sample_report = {
        "city": "Bhopal",
        "temperature": 16.5,
        "fog_risk": "LOW",
        "fog_score": 1,
        "cold_risk": "LOW",
        "condition_key": "overcast",
    }
    event = _http_v2_event(query={"city": "Bhopal"})

    with patch.object(lambda_function, "fetch_weather_report", return_value=sample_report) as mock_fetch:
        response = lambda_function.lambda_handler(event, None)

    mock_fetch.assert_called_once_with("Bhopal")
    assert response["statusCode"] == 200
    _assert_common_json_cors(response)
    body = json.loads(response["body"])
    assert body == sample_report


def test_lambda_invalid_city_returns_404():
    event = _http_v2_event(query={"city": "InvalidCityXYZ"})

    with patch.object(
        lambda_function,
        "fetch_weather_report",
        side_effect=CityNotFoundError("City not found. Please enter a valid Indian city name."),
    ):
        response = lambda_function.lambda_handler(event, None)

    assert response["statusCode"] == 404
    _assert_common_json_cors(response)
    assert json.loads(response["body"])["detail"] == "City not found. Please enter a valid Indian city name."


def test_lambda_missing_city_query_param_returns_400():
    # Case 1: queryStringParameters is None
    resp_none = lambda_function.lambda_handler(_http_v2_event(query=None), None)
    assert resp_none["statusCode"] == 400
    _assert_common_json_cors(resp_none)
    assert "city" in json.loads(resp_none["body"])["detail"].lower()

    # Case 2: queryStringParameters exists but lacks 'city'
    resp_empty = lambda_function.lambda_handler(_http_v2_event(query={"foo": "bar"}), None)
    assert resp_empty["statusCode"] == 400
    _assert_common_json_cors(resp_empty)

    # Case 3: blank city string triggers backend CityValidationError -> 400
    with patch.object(
        lambda_function,
        "fetch_weather_report",
        side_effect=CityValidationError("Please enter a city name."),
    ):
        resp_blank = lambda_function.lambda_handler(_http_v2_event(query={"city": "   "}), None)
    assert resp_blank["statusCode"] == 400
    _assert_common_json_cors(resp_blank)
    assert json.loads(resp_blank["body"])["detail"] == "Please enter a city name."


def test_lambda_upstream_api_failure_returns_503():
    event = _http_v2_event(query={"city": "Bhopal"})

    with patch.object(
        lambda_function,
        "fetch_weather_report",
        side_effect=UpstreamWeatherError("Weather service temporarily unavailable."),
    ):
        response = lambda_function.lambda_handler(event, None)

    assert response["statusCode"] == 503
    _assert_common_json_cors(response)
    assert json.loads(response["body"])["detail"] == "Weather service temporarily unavailable."


def test_lambda_unhandled_error_returns_500_without_leaking_details():
    event = _http_v2_event(query={"city": "Bhopal"})

    with patch.object(lambda_function, "fetch_weather_report", side_effect=RuntimeError("boom secret")):
        response = lambda_function.lambda_handler(event, None)

    assert response["statusCode"] == 500
    _assert_common_json_cors(response)
    body = json.loads(response["body"])
    assert body == {"detail": "Internal server error"}
    assert "secret" not in response["body"]


def test_lambda_cors_preflight_home_health_and_errors():
    preflight = lambda_function.lambda_handler(_http_v2_event(method="OPTIONS", path="/weather"), None)
    assert preflight["statusCode"] == 204
    assert preflight["headers"]["Access-Control-Allow-Origin"] == "http://127.0.0.1:5500"

    home = lambda_function.lambda_handler(_http_v2_event(path="/"), None)
    assert home["statusCode"] == 200
    assert json.loads(home["body"]) == {"message": "Welcome to MausamGuard"}

    health = lambda_function.lambda_handler(_http_v2_event(path="/health"), None)
    assert health["statusCode"] == 200
    assert json.loads(health["body"])["runtime"] == "aws-lambda"

    not_found = lambda_function.lambda_handler(_http_v2_event(path="/unknown"), None)
    assert not_found["statusCode"] == 404

    method_err = lambda_function.lambda_handler(_http_v2_event(method="POST", path="/weather"), None)
    assert method_err["statusCode"] == 405
