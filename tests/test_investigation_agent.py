from datetime import date, datetime, timedelta
import json
from zoneinfo import ZoneInfo

import pytest
from fastapi.testclient import TestClient

from backend.app.investigation_models import InvestigationContext
from backend.app.investigation_service import (
    InvestigationError,
    OpenAIInvestigationAgent,
    rank_results,
)
from backend.app.main import create_app
from backend.app.mountain_registry import MOUNTAINS
from backend.app.weather_models import MountainComparisonResponse, MountainForecastResult
from backend.app.weather_service import WeatherServiceError


def forecast(mountain, *, wind: float | None = 10.0, snow: float | None = 2.0):
    return MountainForecastResult(
        mountain_id=mountain.id, name=mountain.name, state=mountain.state,
        latitude=mountain.latitude, longitude=mountain.longitude,
        requested_start_date="2026-11-18", requested_end_date="2026-11-18",
        actual_start_time="2026-11-18T00:00", actual_end_time="2026-11-18T23:00",
        timezone="America/New_York", snowfall_total_inches=snow,
        peak_wind_mph=wind, peak_gust_mph=15.0, temperature_min_f=20.0,
        temperature_max_f=30.0, source="Open-Meteo Forecast API", model=None, limitations=[],
    )


class FakeWeatherService:
    def __init__(self, *, fail: bool = False, results=None) -> None:
        self.fail = fail
        self.calls = []
        self.results = results

    def compare_mountain_forecasts(self, **kwargs):
        self.calls.append(kwargs)
        if self.fail:
            raise WeatherServiceError("Open-Meteo unavailable", status_code=502)
        rankings = self.results or [forecast(MOUNTAINS[0], wind=10.0), forecast(MOUNTAINS[1], wind=10.0), forecast(MOUNTAINS[2], wind=None)]
        wanted = kwargs.get("mountain_ids")
        if wanted is not None:
            rankings = [item for item in rankings if item.mountain_id in wanted]
        rankings = [item.copy(update={
            "requested_start_date": kwargs["start_date"].isoformat(),
            "requested_end_date": kwargs["end_date"].isoformat(),
        }) for item in rankings]
        return MountainComparisonResponse(
            requested_start_date=kwargs["start_date"].isoformat(),
            requested_end_date=kwargs["end_date"].isoformat(),
            date_semantics="Inclusive mountain-local calendar dates.",
            rankings=rankings,
            failures=[],
        )


def compare_call(*, ids=None, start=None, end=None, metric="snowfall", direction=None, top_n=15):
    args = {
        "mountain_ids": ids, "state": None, "name": None,
        "start_date": start, "end_date": end, "metric": metric,
        "sort_direction": direction, "top_n": top_n,
    }
    return {
        "type": "function_call", "name": "compare_mountain_weather",
        "call_id": "call-1", "arguments": json.dumps(args),
    }


def test_normal_investigation_uses_tool_data_and_returns_structured_locations(monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "test-key")
    weather = FakeWeatherService()
    agent = OpenAIInvestigationAgent(weather)
    outputs = [
        {"output": [compare_call(ids=[MOUNTAINS[0].id, MOUNTAINS[1].id], metric="wind_speed")]},
        {"output_text": "Both mountains have the same forecast sustained wind."},
    ]
    monkeypatch.setattr(OpenAIInvestigationAgent, "_create_response", lambda *args: outputs.pop(0))
    response = agent.investigate(message="Which has lower wind?", context=InvestigationContext())
    assert response.answer.startswith("Open-Meteo forecast comparison")
    assert len(response.locations) == 2
    assert [item.rank for item in response.locations] == [1, 1]
    assert response.locations[0].ranked_value == 10.0
    assert weather.calls[0]["start_date"] <= weather.calls[0]["end_date"]
    assert weather.calls[0]["mountain_ids"] == [MOUNTAINS[0].id, MOUNTAINS[1].id]


def test_exact_snowfall_question_overrides_incorrect_model_metric_and_direction(monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "test-key")
    today = datetime.now(ZoneInfo("America/New_York")).date()
    days_until_saturday = (5 - today.weekday()) % 7
    saturday = today + timedelta(days=days_until_saturday)
    sunday = saturday + timedelta(days=1)
    ids = [item.id for item in MOUNTAINS[:5]]
    values = [1.5, 4.0, 0.0, 2.0, 3.0]
    weather = FakeWeatherService(results=[
        forecast(mountain, snow=snow, wind=10 + index)
        for index, (mountain, snow) in enumerate(zip(MOUNTAINS[:5], values))
    ])
    agent = OpenAIInvestigationAgent(weather)
    outputs = [
        {"output": [compare_call(
            ids=ids, start=saturday.isoformat(), end=sunday.isoformat(),
            metric="temperature_min", direction="ascending", top_n=15,
        )]},
        {"output_text": "Snowfall forecast comparison."},
    ]
    model_inputs = []

    def fake_openai(self, api_key, instructions, input_items):
        model_inputs.append(input_items)
        return outputs.pop(0)

    monkeypatch.setattr(OpenAIInvestigationAgent, "_create_response", fake_openai)
    response = agent.investigate(
        message="Which five New Hampshire mountains are forecast to receive the most snowfall this weekend?",
        context=None,
    )
    assert response.context.comparison_metric == "snowfall"
    assert response.context.sort_direction == "descending"
    assert response.context.top_n == 5
    assert response.context.start_date == saturday.isoformat()
    assert response.context.end_date == sunday.isoformat()
    assert len(response.locations) == 5
    assert all(item.ranked_metric == "snowfall" for item in response.locations)
    assert [item.ranked_value for item in response.locations] == [4.0, 3.0, 2.0, 1.5, 0.0]
    assert [item.mountain_id for item in response.locations] == [ids[1], ids[4], ids[3], ids[0], ids[2]]
    assert weather.calls[0]["mountain_ids"] == ids
    assert "snowfall" in response.answer.casefold()
    function_output = next(item for item in model_inputs[1] if item.get("type") == "function_call_output")
    tool_result = json.loads(function_output["output"])
    assert tool_result["metric"] == "snowfall"
    assert tool_result["sort_direction"] == "descending"
    assert [item["ranked_metric"] for item in tool_result["results"]] == ["snowfall"] * 5
    assert [item["ranked_value"] for item in tool_result["results"]] == [4.0, 3.0, 2.0, 1.5, 0.0]


def test_follow_up_reuses_mountains_and_metric_while_updating_dates(monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "test-key")
    weather = FakeWeatherService()
    agent = OpenAIInvestigationAgent(weather)
    today = date.today()
    old_context = InvestigationContext(
        selected_mountain_ids=[MOUNTAINS[0].id, MOUNTAINS[1].id],
        state_filter="NH", start_date=today.isoformat(), end_date=today.isoformat(),
        comparison_metric="wind_speed", previous_tool_results=[{"old": "snapshot"}],
    )
    start, end = (today + timedelta(days=2)).isoformat(), (today + timedelta(days=3)).isoformat()
    outputs = [
        {"output": [compare_call(ids=None, start=start, end=end, metric=None, top_n=3)]},
        {"output_text": "Here is the refreshed forecast for those dates."},
    ]
    monkeypatch.setattr(OpenAIInvestigationAgent, "_create_response", lambda *args: outputs.pop(0))
    response = agent.investigate(message="What about those dates? Show the top three instead.", context=old_context)
    assert response.context.selected_mountain_ids == [MOUNTAINS[0].id, MOUNTAINS[1].id]
    assert response.context.comparison_metric == "wind_speed"
    assert response.context.start_date == start and response.context.end_date == end
    assert response.context.top_n == 3
    assert weather.calls[0]["start_date"].isoformat() == start


def test_ranking_ties_are_deterministic_and_missing_metrics_are_unranked():
    ranked = rank_results(
        [forecast(MOUNTAINS[2], wind=None), forecast(MOUNTAINS[1]), forecast(MOUNTAINS[0])],
        metric="wind_speed", direction="ascending",
    )
    assert [item.mountain_id for item in ranked] == [MOUNTAINS[1].id, MOUNTAINS[0].id, MOUNTAINS[2].id]
    assert [item.rank for item in ranked] == [1, 1, None]
    assert ranked[-1].ranked_metric == "wind_speed"
    assert ranked[-1].ranked_value is None


def test_zero_snowfall_is_reported_as_a_tie():
    zero_results = [forecast(MOUNTAINS[0], snow=0), forecast(MOUNTAINS[1], snow=0)]
    ranked = rank_results(zero_results, metric="snowfall", direction="descending")
    answer = OpenAIInvestigationAgent._compose_answer("", ranked, [])
    assert all(item.rank == 1 for item in ranked)
    assert "tied at 0 inches" in answer
    assert "1. " not in answer and "2. " not in answer


@pytest.mark.parametrize(
    ("metric", "expected"),
    [
        ("snowfall", "descending"), ("wind_speed", "ascending"),
        ("wind_gust", "ascending"), ("temperature_min", "ascending"),
    ],
)
def test_metric_default_directions(metric, expected):
    from backend.app.investigation_service import default_direction

    assert default_direction(metric) == expected


def test_follow_up_explicitly_changes_metric_and_preserves_other_dimensions(monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "test-key")
    today = date.today()
    context = InvestigationContext(
        selected_mountain_ids=[MOUNTAINS[0].id, MOUNTAINS[1].id],
        state_filter="NH", start_date=today.isoformat(), end_date=today.isoformat(),
        comparison_metric="snowfall", sort_direction="descending", top_n=2,
        previous_tool_results=[{"old": "snapshot"}],
    )
    weather = FakeWeatherService(results=[
        forecast(MOUNTAINS[0], snow=5, wind=20), forecast(MOUNTAINS[1], snow=2, wind=5),
    ])
    agent = OpenAIInvestigationAgent(weather)
    outputs = [
        {"output": [compare_call(ids=None, metric="snowfall", top_n=15)]},
        {"output_text": "Wind comparison."},
    ]
    monkeypatch.setattr(OpenAIInvestigationAgent, "_create_response", lambda *args: outputs.pop(0))
    response = agent.investigate(message="Which has the lowest sustained wind speed?", context=context)
    assert response.context.comparison_metric == "wind_speed"
    assert response.context.sort_direction == "ascending"
    assert response.context.top_n == 2
    assert response.context.start_date == today.isoformat()
    assert response.context.end_date == today.isoformat()
    assert response.context.selected_mountain_ids == [MOUNTAINS[0].id, MOUNTAINS[1].id]
    assert [item.ranked_metric for item in response.locations] == ["wind_speed", "wind_speed"]
    assert [item.ranked_value for item in response.locations] == [5, 20]
    assert [item.mountain_id for item in response.locations] == [MOUNTAINS[1].id, MOUNTAINS[0].id]


def test_missing_api_key_is_reported_without_request(monkeypatch):
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    with pytest.raises(InvestigationError, match="OPENAI_API_KEY") as exc_info:
        OpenAIInvestigationAgent(FakeWeatherService()).investigate(message="forecast please")
    assert exc_info.value.status_code == 503


def test_endpoint_reports_missing_api_key(monkeypatch):
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    response = TestClient(create_app()).post("/api/investigate", json={"message": "Forecast this weekend"})
    assert response.status_code == 503
    assert "OPENAI_API_KEY" in response.json()["detail"]


def test_tool_failure_is_explained_and_returned_as_structured_failure(monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "test-key")
    agent = OpenAIInvestigationAgent(FakeWeatherService(fail=True))
    outputs = [
        {"output": [compare_call(ids=[MOUNTAINS[0].id])]},
        {"output_text": "The forecast provider did not return data, so I cannot rank this mountain."},
    ]
    monkeypatch.setattr(OpenAIInvestigationAgent, "_create_response", lambda *args: outputs.pop(0))
    response = agent.investigate(message="Compare snow")
    assert "Open-Meteo unavailable" in response.answer
    assert response.locations == []
    assert response.failures == [{"error": "Open-Meteo unavailable"}]
