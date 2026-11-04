from __future__ import annotations

import json
import socket
from urllib import error

import pytest

from backend.app.weather_service import OpenMeteoWeatherService, WeatherServiceError


class MockHttpResponse:
    def __init__(self, payload: dict) -> None:
        self.payload = payload

    def __enter__(self) -> "MockHttpResponse":
        return self

    def __exit__(self, exc_type, exc, tb) -> None:
        return None

    def read(self) -> bytes:
        return json.dumps(self.payload).encode("utf-8")


def build_open_meteo_payload() -> dict:
    return {
        "latitude": 44.42,
        "longitude": -72.85,
        "timezone": "America/New_York",
        "utc_offset_seconds": -18000,
        "hourly_units": {
            "time": "iso8601",
            "snowfall": "inch",
            "temperature_2m": "°F",
            "wind_speed_10m": "mph",
            "wind_direction_10m": "°",
            "wind_gusts_10m": "mph",
        },
        "hourly": {
            "time": [
                "2026-11-04T00:00",
                "2026-11-04T01:00",
                "2026-11-04T02:00",
            ],
            "snowfall": [1.25, 0.5, 0.0],
            "temperature_2m": [28.0, 26.5, 24.0],
            "wind_speed_10m": [12.5, 18.0, 16.0],
            "wind_direction_10m": [220, 225, 230],
            "wind_gusts_10m": [20.0, 27.0, 24.0],
        },
    }


def test_fetch_forecast_aggregates_hourly_values(monkeypatch: pytest.MonkeyPatch) -> None:
    service = OpenMeteoWeatherService()

    monkeypatch.setattr(
        "backend.app.weather_service.request.urlopen",
        lambda *_args, **_kwargs: MockHttpResponse(build_open_meteo_payload()),
    )

    response = service.get_point_forecast(lat=44.42, lon=-72.85, hours=24)

    assert response.requested_coordinates.latitude == 44.42
    assert response.requested_coordinates.longitude == -72.85
    assert response.forecast_window.hours_requested == 24
    assert response.forecast_window.start_time == "2026-11-04T00:00"
    assert response.forecast_window.end_time == "2026-11-04T02:00"
    assert response.units.snowfall == "inch"
    assert response.units.snowfall_source == "inch"
    assert response.total_forecast_snowfall == 1.75
    assert response.peak_hourly_wind_speed == 18.0
    assert response.peak_hourly_wind_gust == 27.0
    assert response.temperature_summary.minimum == 24.0
    assert response.temperature_summary.maximum == 28.0
    assert response.temperature_summary.average == 26.167
    assert len(response.hourly) == 3


def test_fetch_forecast_handles_upstream_timeout(monkeypatch: pytest.MonkeyPatch) -> None:
    service = OpenMeteoWeatherService()

    def raise_timeout(*_args, **_kwargs):
        raise error.URLError(socket.timeout("timed out"))

    monkeypatch.setattr("backend.app.weather_service.request.urlopen", raise_timeout)

    with pytest.raises(WeatherServiceError, match="timed out") as exc_info:
        service.get_point_forecast(lat=44.42, lon=-72.85, hours=24)

    assert exc_info.value.status_code == 504


def test_build_response_rejects_malformed_payload() -> None:
    service = OpenMeteoWeatherService()

    with pytest.raises(WeatherServiceError, match="missing the 'hourly' object"):
        service._build_response(
            payload={"hourly_units": {}},
            requested_lat=44.42,
            requested_lon=-72.85,
            hours=24,
        )
