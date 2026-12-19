"""Lightweight AWS Lambda adapter for MausamGuard (API Gateway HTTP API v2).

Reuses the existing tested modules in backend/ without duplicating any
weather-fetching, WMO-classification, or risk-scoring logic.
"""

from __future__ import annotations

import json
import logging
import os
from typing import Any

try:
    from backend.weather_service import WeatherServiceError, fetch_weather_report
except ImportError:  # pragma: no cover - Lambda zip layout when flattened
    from weather_service import WeatherServiceError, fetch_weather_report


logger = logging.getLogger(__name__)
logger.setLevel(logging.INFO)

DEFAULT_ALLOWED_ORIGINS = (
    "http://127.0.0.1:5500",
    "http://localhost:5500",
    "http://127.0.0.1:8000",
    "http://localhost:8000",
    "http://127.0.0.1:3000",
    "http://localhost:3000",
)


def _get_allowed_origins() -> list[str]:
    raw = os.getenv("MAUSAMGUARD_CORS_ORIGINS", "").strip()
    if not raw:
        return list(DEFAULT_ALLOWED_ORIGINS)
    return [origin.strip().rstrip("/") for origin in raw.split(",") if origin.strip()]


def _get_request_origin(event: dict[str, Any]) -> str | None:
    headers = event.get("headers")
    if not isinstance(headers, dict):
        return None
    for key, value in headers.items():
        if isinstance(key, str) and key.lower() == "origin" and isinstance(value, str):
            return value.strip().rstrip("/")
    return None


def _build_cors_headers(event: dict[str, Any]) -> dict[str, str]:
    allowed = _get_allowed_origins()
    req_origin = _get_request_origin(event)

    headers: dict[str, str] = {
        "Access-Control-Allow-Methods": "GET,OPTIONS",
        "Access-Control-Allow-Headers": "Accept,Content-Type",
        "Vary": "Origin",
    }

    if "*" in allowed:
        headers["Access-Control-Allow-Origin"] = "*"
    elif req_origin and req_origin in allowed:
        headers["Access-Control-Allow-Origin"] = req_origin
    elif allowed:
        headers["Access-Control-Allow-Origin"] = allowed[0]

    return headers


def _json_response(
    event: dict[str, Any],
    status_code: int,
    payload: dict[str, Any],
) -> dict[str, Any]:
    headers = {
        "Content-Type": "application/json; charset=utf-8",
        "Cache-Control": "no-store",
        **_build_cors_headers(event),
    }
    return {
        "statusCode": status_code,
        "headers": headers,
        "body": json.dumps(payload, ensure_ascii=False),
    }


def _extract_method(event: dict[str, Any]) -> str:
    req_ctx = event.get("requestContext")
    if isinstance(req_ctx, dict):
        http_ctx = req_ctx.get("http")
        if isinstance(http_ctx, dict) and isinstance(http_ctx.get("method"), str):
            return http_ctx["method"].upper()
    if isinstance(event.get("httpMethod"), str):
        return event["httpMethod"].upper()
    return "GET"


def _extract_path(event: dict[str, Any]) -> str:
    path = event.get("rawPath") or event.get("path") or "/"
    if not isinstance(path, str):
        return "/"
    normalized = path.rstrip("/")
    return normalized if normalized else "/"


def _extract_city_param(event: dict[str, Any]) -> str | None:
    params = event.get("queryStringParameters")
    if not isinstance(params, dict):
        return None
    for key, value in params.items():
        if isinstance(key, str) and key.lower() == "city":
            if value is None:
                return ""
            return str(value)
    return None


def lambda_handler(event: dict[str, Any] | None, _context: Any = None) -> dict[str, Any]:
    """AWS Lambda entry point for API Gateway HTTP API v2 proxy events."""
    safe_event = event if isinstance(event, dict) else {}
    method = _extract_method(safe_event)
    path = _extract_path(safe_event)

    if method == "OPTIONS":
        return {
            "statusCode": 204,
            "headers": _build_cors_headers(safe_event),
            "body": "",
        }

    if method != "GET":
        return _json_response(
            safe_event,
            405,
            {"detail": "Method not allowed"},
        )

    if path == "/":
        return _json_response(
            safe_event,
            200,
            {"message": "Welcome to MausamGuard"},
        )

    if path == "/health":
        return _json_response(
            safe_event,
            200,
            {
                "status": "ok",
                "service": "MausamGuard API",
                "runtime": "aws-lambda",
                "data_source": "Open-Meteo",
            },
        )

    if path == "/weather":
        city = _extract_city_param(safe_event)
        if city is None:
            return _json_response(
                safe_event,
                400,
                {"detail": "Missing required query parameter: city"},
            )

        try:
            report = fetch_weather_report(city)
            return _json_response(safe_event, 200, report)
        except WeatherServiceError as exc:
            logger.info("Weather request rejected status=%s detail=%s", exc.status_code, exc.detail)
            return _json_response(safe_event, exc.status_code, {"detail": exc.detail})
        except Exception:
            logger.exception("Unhandled error while handling /weather request")
            return _json_response(safe_event, 500, {"detail": "Internal server error"})

    return _json_response(
        safe_event,
        404,
        {"detail": "Route not found"},
    )
