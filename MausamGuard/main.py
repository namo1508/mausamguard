
from fastapi import FastAPI
import requests

app = FastAPI()

@app.get("/")
def home():
    return {"message": "Welcome to MausamGuard"}

@app.get("/weather")
def get_weather():
    url = "https://api.open-meteo.com/v1/forecast"

    params = {
        "latitude": 23.2599,
        "longitude": 77.4126,
        "current": "temperature_2m,relative_humidity_2m,apparent_temperature,wind_speed_10m",
        "daily": "temperature_2m_min,temperature_2m_max",
        "hourly": (
    "temperature_2m,"
    "relative_humidity_2m,"
    "dew_point_2m,"
    "visibility,"
    "wind_speed_10m"
),
"forecast_hours": 24,
        "timezone": "Asia/Kolkata"
    }

    response = requests.get(url, params=params, timeout=10)
    data = response.json()

    return {
        "city": "Bhopal",
        "temperature": data["current"]["temperature_2m"],
        "humidity": data["current"]["relative_humidity_2m"],
        "feels_like": data["current"]["apparent_temperature"],
        "wind_speed": data["current"]["wind_speed_10m"],
        "minimum_temperature": data["daily"]["temperature_2m_min"][0],
        "maximum_temperature": data["daily"]["temperature_2m_max"][0]
    }
