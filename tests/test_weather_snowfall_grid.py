from __future__ import annotations

import pytest

from backend.app.weather_service import (
    MAX_SNOWFALL_GRID_SAMPLES,
    OpenMeteoWeatherService,
    WeatherServiceError,
)


def test_snowfall_grid_keeps_hourly_zero_and_missing_values(monkeypatch: pytest.MonkeyPatch) -> None:
    def fake_hourly(self, *, latitude: float, longitude: float):
        values = [0.0, 0.25, None] + [0.0] * 70
        times = [f"2026-11-18T{hour:02d}:00" for hour in range(73)]
        return times, values, "mock-model"

    monkeypatch.setattr(OpenMeteoWeatherService, "_fetch_snowfall_hourly", fake_hourly)
    response = OpenMeteoWeatherService().get_snowfall_forecast_grid(
        north=44.1, south=44.0, east=-72.8, west=-72.9,
    )

    assert response.metadata.forecast_hours == 73
    assert response.metadata.units == "inch"
    assert response.metadata.model == "mock-model"
    assert response.metadata.effective_spacing_km == pytest.approx(5.0, abs=0.7)
    assert response.metadata.sampled_bounds.north > response.metadata.requested_bounds.north
    assert len(response.samples) == response.metadata.rows * response.metadata.columns
    assert response.samples[0].hourly_snowfall_inches[:3] == [0.0, 0.25, None]
    assert response.samples[0].hourly_times[1] == "2026-11-18T01:00"


def test_snowfall_grid_adapts_spacing_to_sample_cap() -> None:
    bounds = {"north": 49.0, "south": 40.0, "east": -65.0, "west": -78.0}
    rows, columns, effective_spacing = OpenMeteoWeatherService._snowfall_grid_dimensions(
        bounds=bounds, target_spacing_km=5.0, max_samples=MAX_SNOWFALL_GRID_SAMPLES,
    )
    assert rows * columns <= MAX_SNOWFALL_GRID_SAMPLES
    assert effective_spacing > 5.0


def test_snowfall_grid_rejects_excessive_extent() -> None:
    with pytest.raises(WeatherServiceError, match="zoom in") as exc_info:
        OpenMeteoWeatherService().get_snowfall_forecast_grid(
            north=50.0, south=29.0, east=-65.0, west=-78.0,
        )
    assert exc_info.value.status_code == 422


def test_snowfall_grid_reports_upstream_rate_limit_when_all_samples_fail(monkeypatch: pytest.MonkeyPatch) -> None:
    def fail(self, *, latitude: float, longitude: float):
        raise WeatherServiceError("upstream throttled", status_code=502, upstream_status_code=429)

    monkeypatch.setattr(OpenMeteoWeatherService, "_fetch_snowfall_hourly", fail)
    with pytest.raises(WeatherServiceError, match="rate limit") as exc_info:
        OpenMeteoWeatherService().get_snowfall_forecast_grid(
            north=44.01, south=44.0, east=-72.0, west=-72.01, buffer_km=0,
        )
    assert exc_info.value.status_code == 429


def test_snowfall_grid_keeps_partial_point_failures_explicit(monkeypatch: pytest.MonkeyPatch) -> None:
    def sometimes_fails(self, *, latitude: float, longitude: float):
        if latitude < 44.005:
            raise WeatherServiceError("temporary upstream failure", status_code=502)
        return ["2026-11-18T00:00"] * 73, [0.0] * 73, "mock-model"

    monkeypatch.setattr(OpenMeteoWeatherService, "_fetch_snowfall_hourly", sometimes_fails)
    response = OpenMeteoWeatherService().get_snowfall_forecast_grid(
        north=44.01, south=44.0, east=-72.0, west=-72.01, buffer_km=0,
    )

    assert response.metadata.failed_points_count > 0
    failed_samples = [sample for sample in response.samples if sample.hourly_snowfall_inches == [None] * 73]
    assert len(failed_samples) == response.metadata.failed_points_count
    assert response.metadata.successful_points + response.metadata.failed_points_count == len(response.samples)
