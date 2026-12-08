from __future__ import annotations

import json
import socket
from urllib import error

import pytest

from backend.app.weather_models import (
    ForecastWindow,
    RequestedCoordinates,
    ResolvedCoordinates,
    TemperatureSummary,
    WeatherPointResponse,
    WeatherUnits,
)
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
            "precipitation": "inch",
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
            "precipitation": [0.2, 0.1, 0.0],
            "temperature_2m": [28.0, 26.5, 24.0],
            "wind_speed_10m": [12.5, 18.0, 16.0],
            "wind_direction_10m": [220, 225, 230],
            "wind_gusts_10m": [20.0, 27.0, 24.0],
        },
    }


def build_point_forecast(*, latitude: float, longitude: float, hours: int) -> WeatherPointResponse:
    return WeatherPointResponse(
        requested_coordinates=RequestedCoordinates(latitude=latitude, longitude=longitude),
        resolved_coordinates=ResolvedCoordinates(
            latitude=round(latitude + 0.01, 3),
            longitude=round(longitude + 0.01, 3),
        ),
        forecast_window=ForecastWindow(
            hours_requested=hours,
            start_time="2026-11-04T00:00",
            end_time="2026-11-05T23:00",
            timezone="America/New_York",
            utc_offset_seconds=-18000,
        ),
        source="Open-Meteo Forecast API",
        source_url="https://api.open-meteo.com/v1/forecast",
        timezone_note=(
            "Hourly timestamps are returned exactly as provided by Open-Meteo using the "
            "response timezone and utc_offset_seconds values."
        ),
        units=WeatherUnits(
            temperature="°F",
            wind_speed="mph",
            wind_direction="°",
            wind_gust="mph",
            snowfall="inch",
            snowfall_source="inch",
            time="iso8601",
        ),
        hourly=[],
        total_forecast_snowfall=round(abs(latitude) + abs(longitude) / 100, 3),
        peak_hourly_wind_speed=round(10 + abs(latitude - longitude), 3),
        peak_hourly_wind_gust=round(15 + abs(latitude - longitude), 3),
        temperature_summary=TemperatureSummary(
            minimum=20.0,
            maximum=30.0,
            average=25.0,
        ),
    )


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
    assert response.hourly[0].precipitation == 0.2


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


def test_grid_forecast_preserves_predictable_ordering(monkeypatch: pytest.MonkeyPatch) -> None:
    service = OpenMeteoWeatherService()

    def fake_get_point_forecast(
        self: OpenMeteoWeatherService, *, lat: float, lon: float, hours: int
    ) -> WeatherPointResponse:
        return build_point_forecast(latitude=lat, longitude=lon, hours=hours)

    monkeypatch.setattr(OpenMeteoWeatherService, "get_point_forecast", fake_get_point_forecast)

    response = service.get_grid_forecast(
        north=44.0,
        south=43.0,
        east=-72.0,
        west=-73.0,
        hours=24,
        resolution=2,
    )

    assert response.type == "FeatureCollection"
    assert response.metadata.sampling_dimensions.rows == 2
    assert response.metadata.sampling_dimensions.columns == 2
    assert response.metadata.sampling_dimensions.total_requested_points == 4
    assert [feature.geometry.coordinates for feature in response.features] == [
        (-73.0, 44.0),
        (-72.0, 44.0),
        (-73.0, 43.0),
        (-72.0, 43.0),
    ]


def test_grid_forecast_reports_partial_failures(monkeypatch: pytest.MonkeyPatch) -> None:
    service = OpenMeteoWeatherService()

    def fake_get_point_forecast(
        self: OpenMeteoWeatherService, *, lat: float, lon: float, hours: int
    ) -> WeatherPointResponse:
        if lat == 43.0 and lon == -72.0:
            raise WeatherServiceError("Open-Meteo request timed out.", status_code=504)
        return build_point_forecast(latitude=lat, longitude=lon, hours=hours)

    monkeypatch.setattr(OpenMeteoWeatherService, "get_point_forecast", fake_get_point_forecast)

    response = service.get_grid_forecast(
        north=44.0,
        south=43.0,
        east=-72.0,
        west=-73.0,
        hours=48,
        resolution=2,
    )

    assert len(response.features) == 3
    assert response.metadata.successful_points == 3
    assert response.metadata.failed_points_count == 1
    assert response.metadata.failed_points[0].requested_latitude == 43.0
    assert response.metadata.failed_points[0].requested_longitude == -72.0
    assert response.metadata.failed_points[0].status_code == 504


def test_grid_forecast_raises_when_all_samples_fail(monkeypatch: pytest.MonkeyPatch) -> None:
    service = OpenMeteoWeatherService()

    def fake_get_point_forecast(
        self: OpenMeteoWeatherService, *, lat: float, lon: float, hours: int
    ) -> WeatherPointResponse:
        raise WeatherServiceError("Open-Meteo request timed out.", status_code=504)

    monkeypatch.setattr(OpenMeteoWeatherService, "get_point_forecast", fake_get_point_forecast)

    with pytest.raises(WeatherServiceError, match="All grid weather samples failed") as exc_info:
        service.get_grid_forecast(
            north=44.0,
            south=43.0,
            east=-72.0,
            west=-73.0,
            hours=72,
            resolution=2,
        )

    assert exc_info.value.status_code == 504


def test_grid_forecast_supports_maximum_grid_size(monkeypatch: pytest.MonkeyPatch) -> None:
    service = OpenMeteoWeatherService()

    def fake_get_point_forecast(
        self: OpenMeteoWeatherService, *, lat: float, lon: float, hours: int
    ) -> WeatherPointResponse:
        return build_point_forecast(latitude=lat, longitude=lon, hours=hours)

    monkeypatch.setattr(OpenMeteoWeatherService, "get_point_forecast", fake_get_point_forecast)

    response = service.get_grid_forecast(
        north=44.8,
        south=44.0,
        east=-72.0,
        west=-72.8,
        hours=24,
        resolution=5,
    )

    assert len(response.features) == 25
    assert response.metadata.sampling_dimensions.total_requested_points == 25



def test_fetch_forecast_requests_precipitation_series(monkeypatch: pytest.MonkeyPatch) -> None:
    service = OpenMeteoWeatherService()
    captured = {}

    def fake_urlopen(request_object, timeout=None):
        captured['url'] = request_object.full_url
        return MockHttpResponse(build_open_meteo_payload())

    monkeypatch.setattr('backend.app.weather_service.request.urlopen', fake_urlopen)
    service.get_point_forecast(lat=44.42, lon=-72.85, hours=48)
    assert 'hourly=snowfall%2Cprecipitation%2Ctemperature_2m%2Cwind_speed_10m%2Cwind_direction_10m%2Cwind_gusts_10m' in captured['url']
