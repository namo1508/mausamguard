"""Local FastAPI adapter for MausamGuard.

Uses the shared weather_service and risk modules so local development and
AWS Lambda execute identical weather-fetching and risk-estimation logic.
"""

from __future__ import annotations

import os

from fastapi import FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware

try:
    from .risk import calculate_cold_risk, calculate_fog_risk
    from .weather_service import WeatherServiceError, fetch_weather_report
except ImportError:  # pragma: no cover - running directly inside backend/
    from risk import calculate_cold_risk, calculate_fog_risk
    from weather_service import WeatherServiceError, fetch_weather_report


DEFAULT_CORS_ORIGINS = [
    "http://127.0.0.1:5500",
    "http://localhost:5500",
    "http://127.0.0.1:8000",
    "http://localhost:8000",
    "http://127.0.0.1:3000",
    "http://localhost:3000",
]


def _get_cors_origins() -> list[str]:
    env_origins = os.getenv("MAUSAMGUARD_CORS_ORIGINS", "").strip()
    if not env_origins:
        return DEFAULT_CORS_ORIGINS
    return [origin.strip() for origin in env_origins.split(",") if origin.strip()]


app = FastAPI(
    title="MausamGuard API",
    description="Weather & Travel Safety Intelligence API powered by Open-Meteo.",
    version="1.1.0",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=_get_cors_origins(),
    allow_methods=["GET", "OPTIONS"],
    allow_headers=["Accept", "Content-Type"],
)


@app.get("/")
def home():
    return {"message": "Welcome to MausamGuard"}


@app.get("/health")
def health():
    return {
        "status": "ok",
        "service": "MausamGuard API",
        "data_source": "Open-Meteo",
    }


@app.get("/weather")
def get_weather(city: str = Query(default="Bhopal", description="Indian city name")):
    try:
        return fetch_weather_report(city)
    except WeatherServiceError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.detail) from exc


__all__ = ["app", "calculate_fog_risk", "calculate_cold_risk", "get_weather"]
