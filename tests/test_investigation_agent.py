from datetime import date, datetime, timedelta
import json
from zoneinfo import ZoneInfo

import pytest
from fastapi.testclient import TestClient

from backend.app.investigation_models import InvestigationContext
from backend.app.investigation_service import (
    InvestigationError,
    OpenAIInvestigationAgent,
    extract_explicit_destinations,
    infer_relative_date_range,
    infer_state_code,
    infer_explicit_count,
    is_contextual_followup,
    rank_results,
)
from backend.app.main import create_app
from backend.app.mountain_registry import MOUNTAINS
from backend.app.mountain_registry import Mountain
from backend.app.mountain_discovery import MountainDiscoveryService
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
        provenance=mountain.provenance, elevation_m=mountain.elevation_m,
        destination_type=mountain.destination_type, coordinate_type=mountain.coordinate_type,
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
    monkeypatch.setattr(OpenAIInvestigationAgent, "_create_response", lambda *args, **kwargs: outputs.pop(0))
    response = agent.investigate(message="Which has lower wind?", context=InvestigationContext())
    assert "## Weather" in response.answer
    assert "peak sustained wind" in response.answer
    assert len(response.locations) == 2
    assert [item.rank for item in response.locations] == [1, 1]
    assert response.locations[0].ranked_value == 10.0
    assert weather.calls[0]["start_date"] <= weather.calls[0]["end_date"]
    assert weather.calls[0]["mountain_ids"] == [MOUNTAINS[0].id, MOUNTAINS[1].id]


def test_unspecified_count_returns_three_even_if_tool_requests_fifteen(monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "test-key")
    ids = [item.id for item in MOUNTAINS[:5]]
    weather = FakeWeatherService(results=[forecast(item, snow=float(index)) for index, item in enumerate(MOUNTAINS[:5])])
    agent = OpenAIInvestigationAgent(weather)
    outputs = [
        {"output": [compare_call(ids=ids, top_n=15)]},
        {"output_text": "The three leading mountains are shown."},
    ]
    monkeypatch.setattr(OpenAIInvestigationAgent, "_create_response", lambda *args, **kwargs: outputs.pop(0))
    response = agent.investigate(message="Compare selected mountain snowfall", context=None)
    assert len(response.locations) == 3
    assert response.context.top_n == 3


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

    def fake_openai(self, api_key, instructions, input_items, **kwargs):
        model_inputs.append(input_items)
        return outputs.pop(0)

    monkeypatch.setattr(OpenAIInvestigationAgent, "_create_response", fake_openai)
    response = agent.investigate(
        message="Find five requested mountains with the most snowfall this weekend.",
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
    monkeypatch.setattr(OpenAIInvestigationAgent, "_create_response", lambda *args, **kwargs: outputs.pop(0))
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


@pytest.mark.parametrize(("message", "count"), [
    ("compare five mountains", 5), ("show 10 mountains", 10),
    ("return 15 results", 15), ("find 20 peaks", 20),
    ("find 100 mountains", 100),
])
def test_explicit_result_count_is_parsed_before_backend_cap(message, count):
    assert infer_explicit_count(message) == count


def test_additional_results_append_without_duplicates_and_stop_at_fifteen(monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "test-key")
    candidates = list(MOUNTAINS[:5])
    previous_ranked = rank_results([forecast(item, snow=float(index)) for index, item in enumerate(candidates)], metric="snowfall", direction="descending")
    context = InvestigationContext(
        selected_mountain_ids=[item.id for item in candidates], state_filter="NH",
        start_date=date.today().isoformat(), end_date=date.today().isoformat(),
        comparison_metric="snowfall", sort_direction="descending", top_n=3,
        displayed_mountain_ids=[item.mountain_id for item in previous_ranked[:3]],
        previous_tool_results=[item.model_dump() for item in previous_ranked],
    )
    agent = OpenAIInvestigationAgent(FakeWeatherService(results=[forecast(item, snow=float(index)) for index, item in enumerate(candidates)]))
    outputs = [
        {"output": [compare_call(ids=None, metric="snowfall", top_n=15)]},
        {"output_text": "Here are the additional mountains."},
    ]
    monkeypatch.setattr(OpenAIInvestigationAgent, "_create_response", lambda *args, **kwargs: outputs.pop(0))
    response = agent.investigate(message="Show next two mountains", context=context)
    result_ids = [item.mountain_id for item in response.locations]
    assert len(result_ids) == 5
    assert len(set(result_ids)) == 5
    assert result_ids[:3] == [item.mountain_id for item in previous_ranked[:3]]
    assert response.context.displayed_mountain_ids == result_ids


def test_zero_snowfall_is_reported_as_a_tie():
    zero_results = [forecast(MOUNTAINS[0], snow=0), forecast(MOUNTAINS[1], snow=0)]
    ranked = rank_results(zero_results, metric="snowfall", direction="descending")
    answer = OpenAIInvestigationAgent._compose_answer("", ranked, [])
    assert all(item.rank == 1 for item in ranked)
    assert "tied at **0 in** forecast snowfall" in answer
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
    monkeypatch.setattr(OpenAIInvestigationAgent, "_create_response", lambda *args, **kwargs: outputs.pop(0))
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


@pytest.mark.parametrize(
    ("prompt", "state", "metric", "direction"),
    [
        ("Find mountains in Vermont with the most snowfall this weekend.", "VT", "snowfall", "descending"),
        ("Find 10 mountains in Colorado with the lowest wind speeds tomorrow.", "CO", "wind_speed", "ascending"),
    ],
)
def test_weather_prompts_force_complete_gnis_comparison_at_endpoint(
    monkeypatch, prompt, state, metric, direction,
):
    from backend.app.investigation_service import get_investigation_agent

    monkeypatch.setenv("OPENAI_API_KEY", "test-key")

    class RegionWeatherService(FakeWeatherService):
        def compare_mountain_forecasts(self, **kwargs):
            self.calls.append(kwargs)
            mountains = kwargs.get("mountains") or []
            forecasts = [forecast(item, wind=float(index + 1), snow=float(index + 1)) for index, item in enumerate(mountains)]
            return MountainComparisonResponse(
                requested_start_date=kwargs["start_date"].isoformat(),
                requested_end_date=kwargs["end_date"].isoformat(),
                date_semantics="Inclusive mountain-local calendar dates.",
                rankings=[item.copy(update={
                    "requested_start_date": kwargs["start_date"].isoformat(),
                    "requested_end_date": kwargs["end_date"].isoformat(),
                }) for item in forecasts], failures=[],
            )

    weather = RegionWeatherService()
    agent = OpenAIInvestigationAgent(weather)
    selected_args = []
    tool_call = {
        "type": "function_call", "name": "compare_mountain_weather", "call_id": "cmp-live-shape",
        "arguments": json.dumps({
            "mountain_ids": None, "state": state, "name": None, "region": None,
            "radius_miles": None, "start_date": "2026-11-29", "end_date": "2026-11-30",
            "metric": "snowfall", "sort_direction": "descending", "top_n": 15,
        }),
    }

    def fake_openai(self, api_key, instructions, input_items, **kwargs):
        selected_args.append((kwargs["tools"], kwargs["tool_choice"]))
        if len(selected_args) == 1:
            return {"output": [tool_call]}
        return {"output_text": "Forecast comparison completed."}

    monkeypatch.setattr(OpenAIInvestigationAgent, "_create_response", fake_openai)
    app = create_app()
    app.dependency_overrides[get_investigation_agent] = lambda: agent
    response = TestClient(app).post("/api/investigate", json={"message": prompt})
    assert response.status_code == 200, response.text
    body = response.json()
    assert selected_args[0][1] == {"type": "function", "name": "compare_mountain_weather"}
    assert [tool["name"] for tool in selected_args[0][0]] == ["compare_mountain_weather"]
    assert selected_args[1][1] == "none"
    assert [tool["name"] for tool in selected_args[1][0]] == ["compare_mountain_weather"]
    assert weather.calls and weather.calls[0]["mountains"]
    assert len(weather.calls[0]["mountains"]) <= 15
    assert len(body["locations"]) == (10 if state == "CO" else 3)
    assert all(item["ranked_metric"] == metric for item in body["locations"])
    assert all(item["ranked_value"] is not None for item in body["locations"])
    values = [item["ranked_value"] for item in body["locations"]]
    assert values == sorted(values, reverse=direction == "descending")
    assert all(item["state"] == state for item in body["locations"])
    coordinates = {item.id: (item.latitude, item.longitude) for item in weather.calls[0]["mountains"]}
    assert all((item["latitude"], item["longitude"]) == coordinates[item["mountain_id"]] for item in body["locations"])
    assert all(item["weather_details_loaded"] for item in body["locations"][:3])


def test_discovery_only_answer_uses_gnis_terminology():
    location = OpenAIInvestigationAgent(FakeWeatherService())._run_tool(
        "discover_mountains", {"state": "NH", "limit": 3}, InvestigationContext(),
    )[1]
    answer = OpenAIInvestigationAgent._compose_answer("", location, [])
    assert answer.startswith("## Matches")
    assert "ski resort" in answer
    assert "Curated registry" not in answer


def test_candidate_selection_spreads_elevation_unknown_records_geographically():
    candidates = [
        Mountain("gnis-a", "Alpha", 44.0, -73.0, "VT", "GNIS"),
        Mountain("gnis-b", "Beta", 44.1, -73.0, "VT", "GNIS"),
        Mountain("gnis-c", "Central", 44.5, -72.7, "VT", "GNIS"),
        Mountain("gnis-d", "Delta", 45.0, -72.5, "VT", "GNIS"),
        Mountain("gnis-e", "Epsilon", 45.1, -72.5, "VT", "GNIS"),
    ]
    selected = OpenAIInvestigationAgent._select_candidates(candidates, 3)
    assert [item.id for item in selected] != [item.id for item in candidates[:3]]
    assert len({item.id for item in selected}) == 3
    assert min(
        MountainDiscoveryService._distance_miles(a.latitude, a.longitude, b.latitude, b.longitude)
        for index, a in enumerate(selected) for b in selected[index + 1:]
    ) >= 25


@pytest.mark.parametrize(("prompt", "expected"), [
    ("Compare Stowe, Killington and Jay Peak for snowfall this weekend.", ["Stowe", "Killington", "Jay Peak"]),
    ("Compare Mount Washington and Mount Mansfield for snowfall tomorrow.", ["Mount Washington", "Mount Mansfield"]),
])
def test_named_destination_extraction_keeps_only_explicit_places(prompt, expected):
    assert extract_explicit_destinations(prompt) == expected


@pytest.mark.parametrize(("prompt", "state"), [
    ("Find mountains in Vermont", "VT"), ("Find mountains in VT", "VT"),
    ("Find mountains in Colorado", "CO"),
])
def test_full_and_abbreviated_state_resolution(prompt, state):
    assert infer_state_code(prompt) == state


def test_mountain_name_mount_washington_is_not_misread_as_washington_state():
    assert infer_state_code("Compare Mount Washington and Mount Mansfield for snowfall tomorrow.") is None
    assert extract_explicit_destinations("Find Stowe for snowfall tomorrow") == ["Stowe"]


@pytest.mark.parametrize(("prompt", "count"), [
    ("Find the five ski resorts in Colorado", 5), ("Find 10 mountains in Colorado", 10),
    ("Show me five more", 5),
])
def test_written_counts_and_additional_count(prompt, count):
    assert infer_explicit_count(prompt) == count


def test_standalone_state_search_resets_old_context_but_relative_followup_retains_it():
    prior = InvestigationContext(
        state_filter="CO", radius_miles=80, selection_mode="ski_resort", top_n=10,
        comparison_metric="wind_speed", start_date="2026-11-28", end_date="2026-11-29",
    )
    assert not is_contextual_followup("Find mountains in Vermont with the most snowfall this weekend.", prior)
    assert is_contextual_followup("What about next weekend?", prior)
    assert extract_explicit_destinations("Show me five more.") == []


def test_relative_weekend_dates_are_recomputed_from_current_location_date():
    today = date(2026, 11, 30)
    assert infer_relative_date_range("What about next weekend?", today=today) == (date(2026, 12, 12), date(2026, 12, 13))


def test_local_named_destination_resolution_prefers_resorts_and_honors_summit_mode():
    agent = OpenAIInvestigationAgent(FakeWeatherService())
    stowe = agent._resolve_named_destination("Stowe", state="VT", summit_only=False)
    washington = agent._resolve_named_destination("Mt. Washington", state=None, summit_only=True)
    mansfield = agent._resolve_named_destination("Mt Mansfield", state="VT", summit_only=True)
    assert stowe.destination_type == "ski_resort"
    assert stowe.name.casefold().startswith("stowe")
    assert washington.state == "NH" and "washington" in washington.name.casefold()
    assert mansfield.state == "VT" and "mansfield" in mansfield.name.casefold()


def test_ambiguous_named_summit_requests_clarification_instead_of_substitution():
    agent = OpenAIInvestigationAgent(FakeWeatherService())
    with pytest.raises(InvestigationError, match="Which state"):
        agent._resolve_named_destination("Mount Adams", state=None, summit_only=True)


def test_state_discovery_is_boundary_filtered_and_prioritizes_at_most_five_resorts():
    agent = OpenAIInvestigationAgent(FakeWeatherService())
    colorado = agent._discover_candidates(
        state="CO", name=None, region="Colorado", radius_miles=None,
        user_message="Find the five ski resorts in Colorado", selection_mode="ski_resort",
    )
    vermont = agent._discover_candidates(
        state="VT", name=None, region="Vermont", radius_miles=None,
        user_message="Find mountains in VT", selection_mode="general",
    )
    assert len(colorado) == 15 and all(item.state == "CO" for item in colorado)
    assert sum(item.destination_type == "ski_resort" for item in colorado) <= 15
    assert all(item.destination_type == "ski_resort" for item in colorado[:5])
    assert vermont and all(item.state == "VT" for item in vermont)
    assert sum(item.destination_type == "ski_resort" for item in vermont) <= 5


def test_named_destinations_compare_exact_resorts_and_summits_at_endpoint(monkeypatch):
    from backend.app.investigation_service import get_investigation_agent

    monkeypatch.setenv("OPENAI_API_KEY", "test-key")

    class DestinationWeather(FakeWeatherService):
        def compare_mountain_forecasts(self, **kwargs):
            self.calls.append(kwargs)
            mountains = kwargs["mountains"]
            rankings = [forecast(item, snow=float(len(mountains) - index)) for index, item in enumerate(mountains)]
            return MountainComparisonResponse(
                requested_start_date=kwargs["start_date"].isoformat(),
                requested_end_date=kwargs["end_date"].isoformat(),
                date_semantics="inclusive local dates", rankings=rankings, failures=[],
            )

    weather = DestinationWeather()
    agent = OpenAIInvestigationAgent(weather)
    final_answer = {"output_text": "Comparison ready."}

    def fake_openai(self, api_key, instructions, input_items, **kwargs):
        if kwargs["tool_choice"] == "none":
            return final_answer
        return {"output": [compare_call(ids=None, metric="snowfall", top_n=15)]}

    monkeypatch.setattr(OpenAIInvestigationAgent, "_create_response", fake_openai)
    app = create_app()
    app.dependency_overrides[get_investigation_agent] = lambda: agent
    client = TestClient(app)

    resorts = client.post("/api/investigate", json={
        "message": "Compare Stowe, Killington and Jay Peak for snowfall this weekend.",
    })
    assert resorts.status_code == 200, resorts.text
    resort_body = resorts.json()
    assert len(resort_body["locations"]) == 3
    assert all(item["destination_type"] == "ski_resort" for item in resort_body["locations"])
    assert {item["name"].split()[0] for item in resort_body["locations"]} == {"Stowe", "Killington", "Jay"}

    summits = client.post("/api/investigate", json={
        "message": "Compare Mount Washington and Mount Mansfield for snowfall tomorrow.",
    })
    assert summits.status_code == 200, summits.text
    summit_body = summits.json()
    assert len(summit_body["locations"]) == 2
    assert all(item["destination_type"] == "mountain_summit" for item in summit_body["locations"])
    assert {item["state"] for item in summit_body["locations"]} == {"NH", "VT"}
    assert len(weather.calls[0]["mountains"]) == 3
    assert len(weather.calls[1]["mountains"]) == 2


def test_endpoint_context_resets_new_state_then_preserves_followups_and_appends_unique_results(monkeypatch):
    from backend.app.investigation_service import get_investigation_agent

    monkeypatch.setenv("OPENAI_API_KEY", "test-key")

    class DynamicWeather(FakeWeatherService):
        def compare_mountain_forecasts(self, **kwargs):
            self.calls.append(kwargs)
            mountains = kwargs.get("mountains") or []
            rankings = [forecast(item, wind=20.0 - index, snow=float(index)) for index, item in enumerate(mountains)]
            return MountainComparisonResponse(
                requested_start_date=kwargs["start_date"].isoformat(),
                requested_end_date=kwargs["end_date"].isoformat(),
                date_semantics="inclusive local dates", rankings=rankings, failures=[],
            )

    weather = DynamicWeather()
    agent = OpenAIInvestigationAgent(weather)
    choices = []

    def fake_openai(self, api_key, instructions, input_items, **kwargs):
        choices.append(kwargs["tool_choice"])
        if kwargs["tool_choice"] == "none":
            return {"output_text": "Forecast comparison ready."}
        if kwargs["tool_choice"] == {"type": "function", "name": "discover_mountains"}:
            call = {"type": "function_call", "name": "discover_mountains", "call_id": "discovery",
                    "arguments": json.dumps({"name": None, "state": None, "region": None, "radius_miles": None, "limit": 15})}
        else:
            call = compare_call(ids=None, metric="snowfall", top_n=15)
        return {"output": [call]}

    monkeypatch.setattr(OpenAIInvestigationAgent, "_create_response", fake_openai)
    app = create_app()
    app.dependency_overrides[get_investigation_agent] = lambda: agent
    client = TestClient(app)

    colorado = client.post("/api/investigate", json={
        "message": "Find the five ski resorts in Colorado with the most snowfall this weekend.",
    })
    assert colorado.status_code == 200, colorado.text
    colorado_body = colorado.json()
    assert len(colorado_body["locations"]) == 5
    assert all(item["state"] == "CO" and item["destination_type"] == "ski_resort" for item in colorado_body["locations"])
    assert len(weather.calls[0]["mountains"]) <= 15
    assert all(item.destination_type == "ski_resort" for item in weather.calls[0]["mountains"][:5])

    vermont = client.post("/api/investigate", json={
        "message": "Find mountains in Vermont with the most snowfall this weekend.",
        "context": colorado_body["context"],
    })
    assert vermont.status_code == 200, vermont.text
    vt_body = vermont.json()
    assert len(vt_body["locations"]) == 3
    assert all(item["state"] == "VT" for item in vt_body["locations"])
    assert vt_body["context"]["selection_mode"] == "general"
    assert vt_body["context"]["top_n"] == 3
    assert sum(item.destination_type == "ski_resort" for item in weather.calls[1]["mountains"]) <= 5

    next_weekend = client.post("/api/investigate", json={
        "message": "What about next weekend?", "context": vt_body["context"],
    })
    assert next_weekend.status_code == 200, next_weekend.text
    next_body = next_weekend.json()
    assert next_body["context"]["state_filter"] == "VT"
    assert next_body["context"]["comparison_metric"] == "snowfall"
    assert next_body["context"]["start_date"] != vt_body["context"]["start_date"]

    more = client.post("/api/investigate", json={
        "message": "Show me five more.", "context": next_body["context"],
    })
    assert more.status_code == 200, more.text
    more_body = more.json()
    ids = [item["mountain_id"] for item in more_body["locations"]]
    assert len(ids) == 8 and len(set(ids)) == 8, more_body["context"]
    assert all(item["state"] == "VT" for item in more_body["locations"])
    assert all(len(call["mountains"]) <= 15 for call in weather.calls)
    assert choices.count("none") == 4


def test_discovery_only_state_prompt_skips_weather_comparison(monkeypatch):
    from backend.app.investigation_service import get_investigation_agent

    monkeypatch.setenv("OPENAI_API_KEY", "test-key")
    weather = FakeWeatherService()
    agent = OpenAIInvestigationAgent(weather)
    choices = []

    def fake_openai(self, api_key, instructions, input_items, **kwargs):
        choices.append(kwargs["tool_choice"])
        if kwargs["tool_choice"] == "none":
            return {"output_text": "These are local mountain locations."}
        return {"output": [{"type": "function_call", "name": "discover_mountains", "call_id": "discover-vt",
                            "arguments": json.dumps({"name": None, "state": None, "region": None, "radius_miles": None, "limit": 15})}]}

    monkeypatch.setattr(OpenAIInvestigationAgent, "_create_response", fake_openai)
    app = create_app()
    app.dependency_overrides[get_investigation_agent] = lambda: agent
    response = TestClient(app).post("/api/investigate", json={"message": "Find mountains in VT."})
    assert response.status_code == 200, response.text
    body = response.json()
    assert len(body["locations"]) == 3
    assert all(item["state"] == "VT" for item in body["locations"])
    assert not weather.calls
    assert choices[0] == {"type": "function", "name": "discover_mountains"}


def test_tool_failure_is_explained_and_returned_as_structured_failure(monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "test-key")
    agent = OpenAIInvestigationAgent(FakeWeatherService(fail=True))
    outputs = [
        {"output": [compare_call(ids=[MOUNTAINS[0].id])]},
        {"output_text": "The forecast provider did not return data, so I cannot rank this mountain."},
    ]
    monkeypatch.setattr(OpenAIInvestigationAgent, "_create_response", lambda *args, **kwargs: outputs.pop(0))
    response = agent.investigate(message="Compare snow")
    assert "Open-Meteo unavailable" in response.answer
    assert response.locations == []
    assert response.failures == [{"error": "Open-Meteo unavailable"}]
