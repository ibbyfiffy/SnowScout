from datetime import date

import pytest

from backend.app.mountain_registry import MOUNTAINS, search_mountains
from backend.app.mountain_registry import Mountain
from backend.app.weather_service import (
    OpenMeteoWeatherService,
    WeatherServiceError,
    summarize_mountain_forecast,
)


def test_registry_ids_coordinates_and_search_are_deterministic() -> None:
    assert 10 <= len(MOUNTAINS) <= 15
    assert len({item.id for item in MOUNTAINS}) == len(MOUNTAINS)
    assert all(item.state == "NH" and item.provenance for item in MOUNTAINS)
    assert all(-90 <= item.latitude <= 90 and -180 <= item.longitude <= 180 for item in MOUNTAINS)
    assert [item.id for item in search_mountains(name="mount washington", state="nh")] == ["nh-mount-washington"]


def test_date_comparison_sums_inclusive_local_dates_and_context() -> None:
    mountain = MOUNTAINS[0]
    result = summarize_mountain_forecast(
        mountain=mountain,
        start_date=date(2026, 1, 2), end_date=date(2026, 1, 3),
        payload={
            "timezone": "America/New_York", "model": "test-model",
            "hourly_units": {"snowfall": "cm"},
            "hourly": {
                "time": ["2026-01-01T23:00", "2026-01-02T00:00", "2026-01-03T23:00", "2026-01-04T00:00"],
                "snowfall": [99, 2.54, 2.54, 99], "temperature_2m": [0, 20, 30, 0],
                "wind_speed_10m": [0, 15, 25, 0], "wind_gusts_10m": [0, 20, 30, 0],
            },
        },
    )
    assert result.snowfall_total_inches == 2.0
    assert result.peak_wind_mph == 25
    assert result.temperature_min_f == 20
    assert result.model == "test-model"
    assert result.actual_start_time == "2026-01-02T00:00"


def test_missing_snowfall_is_unrankable_not_zero() -> None:
    result = summarize_mountain_forecast(
        mountain=MOUNTAINS[0], start_date=date(2026, 1, 2), end_date=date(2026, 1, 2),
        payload={"hourly": {"time": ["2026-01-02T00:00"], "snowfall": [None]}},
    )
    assert result.snowfall_total_inches is None
    assert result.limitations


def test_date_range_validation_rejects_order_past_and_beyond_horizon() -> None:
    service = OpenMeteoWeatherService()
    with pytest.raises(WeatherServiceError, match="on or before"):
        service.compare_mountain_forecasts(start_date=date(2026, 1, 3), end_date=date(2026, 1, 2))
    with pytest.raises(WeatherServiceError, match="Past"):
        service.compare_mountain_forecasts(start_date=date(2000, 1, 1), end_date=date(2000, 1, 1))
    future = date.today().fromordinal(date.today().toordinal() + 16)
    with pytest.raises(WeatherServiceError, match="16 calendar days"):
        service.compare_mountain_forecasts(start_date=date.today(), end_date=future)


def test_comparison_ranks_complete_forecasts_and_reports_upstream_failures(monkeypatch) -> None:
    today = date.today()
    service = OpenMeteoWeatherService()

    def fetch(self, *, mountain):
        if mountain.id == MOUNTAINS[1].id:
            raise WeatherServiceError("upstream unavailable", status_code=502)
        return {
            "timezone": "America/New_York",
            "hourly": {
                "time": [today.isoformat() + "T12:00"], "snowfall": [1.0],
                "temperature_2m": [25], "wind_speed_10m": [10], "wind_gusts_10m": [20],
            },
        }

    monkeypatch.setattr(OpenMeteoWeatherService, "_fetch_date_forecast_payload", fetch)
    result = service.compare_mountain_forecasts(
        start_date=today, end_date=today, state="NH", limit=2
    )
    assert len(result.rankings) == 1
    assert result.rankings[0].snowfall_total_inches == 1.0
    assert result.failures == [{"mountain_id": MOUNTAINS[1].id, "error": "upstream unavailable"}]
