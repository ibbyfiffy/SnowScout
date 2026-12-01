from datetime import date
from urllib.parse import parse_qs, urlsplit

from backend.app.mountain_registry import Mountain
from backend.app.weather_service import OpenMeteoWeatherService


def test_comparison_batches_minimum_metric_data_and_details_only_top_three(monkeypatch):
    today = date.today().isoformat()
    mountains = [Mountain(f"peak-{index}", f"Peak {index}", 40 + index, -105, "CO", "test") for index in range(5)]
    rank_calls = []
    detail_calls = []

    def ranking_payload(latitude):
        amount = int(float(latitude) - 39)
        return {
            "timezone": "America/Denver",
            "hourly_units": {"time": "iso8601", "snowfall": "inch"},
            "hourly": {"time": [f"{today}T{hour:02}:00" for hour in range(24)], "snowfall": [amount] * 24},
        }

    def fake_request(_service, query):
        params = parse_qs(urlsplit(f"https://example.test/?{query}").query)
        if "," in params["latitude"][0]:
            rank_calls.append(params)
            return [ranking_payload(latitude) for latitude in params["latitude"][0].split(",")]
        rank_calls.append(params)
        return ranking_payload(params["latitude"][0])

    def full_payload(_service, *, mountain):
        detail_calls.append(mountain.id)
        return {
            "timezone": "America/Denver", "model": "mock",
            "hourly_units": {"time": "iso8601", "snowfall": "inch"},
            "hourly": {
                "time": [f"{today}T{hour:02}:00" for hour in range(24)],
                "snowfall": [1] * 24, "temperature_2m": [20] * 24,
                "wind_speed_10m": [5] * 24, "wind_gusts_10m": [8] * 24,
            },
        }

    service = OpenMeteoWeatherService()
    monkeypatch.setattr(OpenMeteoWeatherService, "_request_payload", fake_request)
    monkeypatch.setattr(OpenMeteoWeatherService, "_fetch_date_forecast_payload", full_payload)
    result = service.compare_mountain_forecasts(
        start_date=date.fromisoformat(today), end_date=date.fromisoformat(today),
        mountains=mountains, metric="snowfall", direction="descending", detailed_limit=3,
    )

    assert len(rank_calls) == 1  # one batched ranking request
    assert len(detail_calls) == 3
    assert len(result.rankings) == 5
    assert sum(item.weather_details_loaded for item in result.rankings) == 3
