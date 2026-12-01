from __future__ import annotations

import json
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from backend.app.investigation_service import OpenAIInvestigationAgent
from backend.app.main import create_app
from backend.app.weather_models import MountainComparisonResponse, MountainForecastResult
from backend.app.investigation_service import get_investigation_agent


class FakeTerrainService:
    def __init__(self):
        self.calls: list[tuple[float, float]] = []

    def analyze_area(self, *, center_latitude: float, center_longitude: float):
        self.calls.append((center_latitude, center_longitude))
        base = round(center_latitude - 10, 2)
        slopes = [[base - 10, base], [base + 5, base + 10]]
        return SimpleNamespace(
            study_area=SimpleNamespace(
                width_m=5000.0, height_m=5000.0,
                analysis_resolution_m=2500.0, rows=2, columns=2,
            ),
            slope_degrees=slopes,
            summary=SimpleNamespace(
                mean_slope_degrees=sum(value for row in slopes for value in row) / 4,
                max_slope_degrees=max(value for row in slopes for value in row),
            ),
        )


class FakeWeatherService:
    def __init__(self):
        self.calls = []

    def compare_mountain_forecasts(self, **kwargs):
        self.calls.append(kwargs)
        mountains = kwargs.get("mountains") or []
        forecasts = [MountainForecastResult(
            mountain_id=item.id, name=item.name, state=item.state,
            latitude=item.latitude, longitude=item.longitude,
            requested_start_date=kwargs["start_date"].isoformat(),
            requested_end_date=kwargs["end_date"].isoformat(),
            actual_start_time=None, actual_end_time=None, timezone="America/New_York",
            snowfall_total_inches=float(index + 1), peak_wind_mph=10.0 + index,
            peak_gust_mph=15.0 + index, temperature_min_f=20.0, temperature_max_f=30.0,
            source="Open-Meteo Forecast API", model=None, limitations=[],
            provenance=item.provenance, elevation_m=item.elevation_m,
            destination_type=item.destination_type, coordinate_type=item.coordinate_type,
        ) for index, item in enumerate(mountains)]
        return MountainComparisonResponse(
            requested_start_date=kwargs["start_date"].isoformat(),
            requested_end_date=kwargs["end_date"].isoformat(),
            date_semantics="Inclusive mountain-local dates.", rankings=forecasts, failures=[],
        )


def _compare_call():
    args = {
        "mountain_ids": None, "state": None, "name": None, "region": None,
        "radius_miles": None, "start_date": None, "end_date": None,
        "metric": None, "sort_direction": None, "top_n": None,
        "include_terrain": True, "terrain_threshold_degrees": None, "terrain_metric": None,
    }
    return {"type": "function_call", "name": "compare_mountain_weather", "call_id": "conditions", "arguments": json.dumps(args)}


def _endpoint(monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "test-key")
    weather = FakeWeatherService()
    terrain = FakeTerrainService()
    agent = OpenAIInvestigationAgent(weather, terrain_service=terrain)
    choices = []

    def fake_openai(self, api_key, instructions, input_items, **kwargs):
        choices.append(kwargs["tool_choice"])
        if kwargs["tool_choice"] == "none":
            return {"output_text": "Investigation complete."}
        return {"output": [_compare_call()]}

    monkeypatch.setattr(OpenAIInvestigationAgent, "_create_response", fake_openai)
    app = create_app()
    app.dependency_overrides[get_investigation_agent] = lambda: agent
    return TestClient(app), weather, terrain, choices


@pytest.mark.parametrize(("prompt", "name", "state", "threshold", "metric"), [
    ("Analyze the terrain around Mount Washington, NH.", "Mount Washington", "NH", 30, None),
    ("What percentage of terrain around Killington exceeds 30 degrees?", "Killington", "VT", 30, "threshold_percent"),
])
def test_named_terrain_requests_use_existing_engine_and_return_slope_statistics(
    monkeypatch, prompt, name, state, threshold, metric,
):
    client, weather, terrain, choices = _endpoint(monkeypatch)
    response = client.post("/api/investigate", json={"message": prompt})
    assert response.status_code == 200, response.text
    body = response.json()
    assert len(body["locations"]) == 1
    result = body["locations"][0]
    assert result["name"].startswith(name)
    assert result["state"] == state
    assert result["terrain_analysis_status"] == "complete"
    assert result["terrain_threshold_degrees"] == threshold
    assert result["terrain_average_slope_degrees"] is not None
    assert result["terrain_maximum_slope_degrees"] is not None
    assert result["terrain_valid_area_km2"] == 25
    assert result["terrain_study_area_km2"] == 25
    assert result["terrain_threshold_area_km2"] is not None
    assert result["terrain_threshold_percent"] is not None
    assert result["terrain_rank_metric"] == metric
    assert terrain.calls == [(result["latitude"], result["longitude"])]
    assert not weather.calls
    assert choices[0] == {"type": "function", "name": "compare_mountain_weather"}


def test_terrain_comparison_ranks_explicit_destinations_by_requested_slope_metric(monkeypatch):
    client, weather, terrain, _ = _endpoint(monkeypatch)
    response = client.post("/api/investigate", json={
        "message": "Compare Mount Washington and Mount Mansfield based on average slope.",
    })
    assert response.status_code == 200, response.text
    results = response.json()["locations"]
    assert len(results) == 2
    assert {item["name"] for item in results} == {"Mount Washington", "Mount Mansfield"}
    assert all(item["terrain_rank_metric"] == "average_slope" for item in results)
    assert [item["terrain_average_slope_degrees"] for item in results] == sorted(
        (item["terrain_average_slope_degrees"] for item in results), reverse=True
    )
    assert [item["rank"] for item in results] == [1, 2]
    assert not weather.calls
    assert len(terrain.calls) == 2


def test_combined_weather_terrain_and_terrain_followup_analyze_at_most_three(monkeypatch):
    client, weather, terrain, _ = _endpoint(monkeypatch)
    initial = client.post("/api/investigate", json={
        "message": "Find three mountains in Vermont with the most snowfall this weekend and compare their terrain.",
    })
    assert initial.status_code == 200, initial.text
    body = initial.json()
    assert len(body["locations"]) == 3
    assert all(item["state"] == "VT" for item in body["locations"])
    assert all(item["terrain_analysis_status"] == "complete" for item in body["locations"])
    assert len(weather.calls) == 1
    assert len(weather.calls[0]["mountains"]) <= 15
    assert len(terrain.calls) == 3

    follow_up = client.post("/api/investigate", json={
        "message": "Which of these mountains has the most terrain steeper than 35 degrees?",
        "context": body["context"],
    })
    assert follow_up.status_code == 200, follow_up.text
    follow_up_body = follow_up.json()
    assert len(follow_up_body["locations"]) == 3
    assert all(item["terrain_threshold_degrees"] == 35 for item in follow_up_body["locations"])
    assert all(item["terrain_rank_metric"] == "threshold_area" for item in follow_up_body["locations"])
    assert len(terrain.calls) == 6
    assert len(weather.calls) == 1


def test_weather_only_investigation_does_not_run_terrain_analysis(monkeypatch):
    client, weather, terrain, _ = _endpoint(monkeypatch)
    response = client.post("/api/investigate", json={
        "message": "Find three mountains in Vermont with the most snowfall this weekend.",
    })
    assert response.status_code == 200, response.text
    assert weather.calls
    assert terrain.calls == []
    assert all(item["terrain_analysis_status"] == "not_requested" for item in response.json()["locations"])


def test_existing_terrain_statistics_helper_reports_partial_coverage_without_fabrication():
    from backend.app.terrain_service import calculate_analysis_slope_statistics

    result = SimpleNamespace(
        slope_degrees=[[10.0, 30.0], [35.0, float("nan")]],
        study_area=SimpleNamespace(width_m=5000.0, height_m=5000.0, analysis_resolution_m=2500.0, rows=2, columns=2),
        summary=SimpleNamespace(mean_slope_degrees=25.0, max_slope_degrees=35.0),
    )
    stats = calculate_analysis_slope_statistics(result, 30)
    assert stats["average_slope_degrees"] == 25
    assert stats["maximum_slope_degrees"] == 35
    assert stats["valid_area_km2"] == 18.75
    assert stats["threshold_area_km2"] == 12.5
    assert stats["threshold_percent"] == pytest.approx(200 / 3)
    assert stats["coverage_percent"] == 75


def test_incomplete_terrain_coverage_is_marked_and_unavailable_data_stays_null(monkeypatch):
    from backend.app.terrain_service import TerrainServiceError

    class PartialTerrain(FakeTerrainService):
        def analyze_area(self, *, center_latitude, center_longitude):
            self.calls.append((center_latitude, center_longitude))
            slopes = [[10.0, 30.0], [35.0, float("nan")]]
            return SimpleNamespace(
                study_area=SimpleNamespace(width_m=5000.0, height_m=5000.0, analysis_resolution_m=2500.0, rows=2, columns=2),
                slope_degrees=slopes,
                summary=SimpleNamespace(mean_slope_degrees=25.0, max_slope_degrees=35.0),
            )

    class UnavailableTerrain(FakeTerrainService):
        def analyze_area(self, *, center_latitude, center_longitude):
            self.calls.append((center_latitude, center_longitude))
            raise TerrainServiceError("DEM data is unavailable.")

    client, _, partial, _ = _endpoint(monkeypatch)
    partial_agent = OpenAIInvestigationAgent(FakeWeatherService(), terrain_service=PartialTerrain())
    app = create_app()
    app.dependency_overrides[get_investigation_agent] = lambda: partial_agent
    result = TestClient(app).post("/api/investigate", json={"message": "Analyze terrain around Mount Washington, NH."}).json()["locations"][0]
    assert result["terrain_analysis_status"] == "incomplete"
    assert result["terrain_coverage_percent"] == 75
    assert result["terrain_average_slope_degrees"] == 25

    unavailable_agent = OpenAIInvestigationAgent(FakeWeatherService(), terrain_service=UnavailableTerrain())
    app.dependency_overrides[get_investigation_agent] = lambda: unavailable_agent
    unavailable = TestClient(app).post("/api/investigate", json={"message": "Analyze terrain around Mount Washington, NH."}).json()["locations"][0]
    assert unavailable["terrain_analysis_status"] == "unavailable"
    assert unavailable["terrain_analysis_error"] == "DEM data is unavailable."
    assert unavailable["terrain_average_slope_degrees"] is None
