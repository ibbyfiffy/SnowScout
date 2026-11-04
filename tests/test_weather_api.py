from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from backend.app.main import create_app
from backend.app.weather_service import WeatherServiceError, get_weather_service


class SuccessfulWeatherService:
    def get_point_forecast(self, *, lat: float, lon: float, hours: int) -> dict:
        return {
            "requested_coordinates": {"latitude": lat, "longitude": lon},
            "resolved_coordinates": {"latitude": lat, "longitude": lon},
            "forecast_window": {
                "hours_requested": hours,
                "start_time": "2026-11-04T00:00",
                "end_time": "2026-11-05T23:00",
                "timezone": "America/New_York",
                "utc_offset_seconds": -18000,
            },
            "source": "Open-Meteo Forecast API",
            "source_url": "https://api.open-meteo.com/v1/forecast",
            "timezone_note": "Hourly timestamps are returned exactly as provided by Open-Meteo using the response timezone and utc_offset_seconds values.",
            "units": {
                "temperature": "°F",
                "wind_speed": "mph",
                "wind_direction": "°",
                "wind_gust": "mph",
                "snowfall": "inch",
                "snowfall_source": "inch",
                "time": "iso8601",
            },
            "hourly": [
                {
                    "time": "2026-11-04T00:00",
                    "temperature_2m": 28.0,
                    "snowfall": 1.25,
                    "wind_speed_10m": 12.5,
                    "wind_direction_10m": 220.0,
                    "wind_gusts_10m": 20.0,
                }
            ],
            "total_forecast_snowfall": 1.25,
            "peak_hourly_wind_speed": 12.5,
            "peak_hourly_wind_gust": 20.0,
            "temperature_summary": {
                "minimum": 28.0,
                "maximum": 28.0,
                "average": 28.0,
            },
        }


class FailingWeatherService:
    def get_point_forecast(self, *, lat: float, lon: float, hours: int) -> dict:
        raise WeatherServiceError("Open-Meteo request timed out.", status_code=504)


@pytest.mark.parametrize("hours", [24, 48, 72])
def test_weather_point_endpoint_accepts_allowed_hours(hours: int) -> None:
    app = create_app()
    app.dependency_overrides[get_weather_service] = SuccessfulWeatherService
    client = TestClient(app)

    response = client.get(f"/api/weather/point?lat=44.42&lon=-72.85&hours={hours}")

    assert response.status_code == 200
    payload = response.json()
    assert payload["requested_coordinates"] == {"latitude": 44.42, "longitude": -72.85}
    assert payload["forecast_window"]["hours_requested"] == hours
    assert payload["total_forecast_snowfall"] == 1.25


def test_weather_point_endpoint_rejects_invalid_hours_value() -> None:
    client = TestClient(create_app())

    response = client.get("/api/weather/point?lat=44.42&lon=-72.85&hours=36")

    assert response.status_code == 422
    assert response.json()["detail"] == "hours must be exactly one of 24, 48, or 72."


def test_weather_point_endpoint_rejects_non_integer_hours_value() -> None:
    client = TestClient(create_app())

    response = client.get("/api/weather/point?lat=44.42&lon=-72.85&hours=abc")

    assert response.status_code == 422
    assert response.json()["detail"]


def test_weather_point_endpoint_rejects_invalid_coordinate_parameters() -> None:
    client = TestClient(create_app())

    response = client.get("/api/weather/point?lat=95&lon=-72.85&hours=24")

    assert response.status_code == 422
    assert response.json()["detail"]


def test_weather_point_endpoint_handles_upstream_errors() -> None:
    app = create_app()
    app.dependency_overrides[get_weather_service] = FailingWeatherService
    client = TestClient(app)

    response = client.get("/api/weather/point?lat=44.42&lon=-72.85&hours=24")

    assert response.status_code == 504
    assert response.json()["detail"] == "Open-Meteo request timed out."
