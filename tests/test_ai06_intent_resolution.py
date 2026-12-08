from __future__ import annotations

import json
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from backend.app.avalanche_models import AvalancheForecastCollection
from backend.app.investigation_service import (
    OpenAIInvestigationAgent,
    build_structured_intent,
    extract_explicit_destinations,
    get_investigation_agent,
)
from backend.app.main import create_app
from backend.app.mountain_registry import MOUNTAINS
from backend.app.weather_models import MountainComparisonResponse, MountainForecastResult


class FakeTerrainService:
    def __init__(self) -> None:
        self.calls: list[tuple[float, float]] = []

    def analyze_area(self, *, center_latitude: float, center_longitude: float):
        self.calls.append((center_latitude, center_longitude))
        return SimpleNamespace(
            study_area=SimpleNamespace(
                width_m=5000.0,
                height_m=5000.0,
                analysis_resolution_m=2500.0,
                rows=2,
                columns=2,
            ),
            slope_degrees=[[20.0, 25.0], [30.0, 35.0]],
            summary=SimpleNamespace(mean_slope_degrees=27.5, max_slope_degrees=35.0),
        )


class FakeAvalancheService:
    def __init__(self, features: list[dict]) -> None:
        self.calls = 0
        self.collection = AvalancheForecastCollection.model_validate(
            {
                "type": "FeatureCollection",
                "features": features,
                "metadata": {
                    "url": "https://example.test/avalanche",
                    "retrieved_at": "2026-11-10T15:00:00Z",
                },
            }
        )

    def get_forecasts(self):
        self.calls += 1
        return self.collection


class FakeWeatherService:
    def __init__(self) -> None:
        self.calls: list[dict] = []

    def compare_mountain_forecasts(self, **kwargs):
        self.calls.append(kwargs)
        mountains = kwargs.get("mountains") or list(MOUNTAINS[:3])
        forecasts = [
            MountainForecastResult(
                mountain_id=item.id,
                name=item.name,
                state=item.state,
                latitude=item.latitude,
                longitude=item.longitude,
                requested_start_date=kwargs["start_date"].isoformat(),
                requested_end_date=kwargs["end_date"].isoformat(),
                actual_start_time=None,
                actual_end_time=None,
                timezone="America/New_York",
                snowfall_total_inches=float(len(mountains) - index),
                peak_wind_mph=10.0 + index,
                peak_gust_mph=15.0 + index,
                temperature_min_f=20.0,
                temperature_max_f=30.0,
                source="Open-Meteo Forecast API",
                model=None,
                limitations=[],
                provenance=item.provenance,
                elevation_m=item.elevation_m,
                destination_type=item.destination_type,
                coordinate_type=item.coordinate_type,
            )
            for index, item in enumerate(mountains)
        ]
        return MountainComparisonResponse(
            requested_start_date=kwargs["start_date"].isoformat(),
            requested_end_date=kwargs["end_date"].isoformat(),
            date_semantics="Inclusive mountain-local dates.",
            rankings=forecasts,
            failures=[],
        )


def zone_feature(*, zone_name: str, bbox: tuple[float, float, float, float]) -> dict:
    west, south, east, north = bbox
    return {
        "type": "Feature",
        "id": zone_name,
        "geometry": {
            "type": "Polygon",
            "coordinates": [[[west, south], [east, south], [east, north], [west, north], [west, south]]],
        },
        "properties": {
            "zone_name": zone_name,
            "center_name": "MWAC",
            "danger_level": 3,
            "danger_label": "Considerable",
            "status": "rated",
            "validity_status": "current",
            "issued_at": "2026-11-10T09:00:00Z",
            "expires_at": "2026-11-11T09:00:00Z",
            "bulletin_url": f"https://example.test/{zone_name}",
            "center_url": "https://example.test/center",
        },
    }


@pytest.mark.parametrize(
    ("message", "expected"),
    [
        ("Analyze the weather, terrain, and avalanche conditions at Mount Washington.", ["Mount Washington"]),
        ("Analyze weather, terrain, and avalanche conditions at Mt Washington, NH.", ["Mt Washington"]),
        ("Analyze the slope at Mt. Washington, NH.", ["Mt. Washington"]),
        ("Compare Mount Washington and Mount Lafayette in NH.", ["Mount Washington", "Mount Lafayette"]),
    ],
)
def test_extract_explicit_destinations_ignores_generic_words(message, expected):
    assert extract_explicit_destinations(message) == expected


@pytest.mark.parametrize(
    ("message", "intent_name", "destinations", "state", "data_types"),
    [
        (
            "Find 3 mountains in New Hampshire with the most snowfall this weekend.",
            "regional_discovery",
            [],
            "NH",
            ["weather"],
        ),
        (
            "Analyze the weather, terrain, and avalanche conditions at Mount Washington.",
            "single_destination_investigation",
            ["Mount Washington"],
            None,
            ["weather", "terrain", "avalanche"],
        ),
        (
            "Analyze weather, terrain, and avalanche conditions at Mt Washington, NH.",
            "single_destination_investigation",
            ["Mt Washington"],
            "NH",
            ["weather", "terrain", "avalanche"],
        ),
        (
            "Compare Mount Washington and Mount Lafayette in NH.",
            "explicit_comparison",
            ["Mount Washington", "Mount Lafayette"],
            "NH",
            ["weather"],
        ),
    ],
)
def test_build_structured_intent_classifies_requests(message, intent_name, destinations, state, data_types):
    intent = build_structured_intent(message)
    assert intent.intent == intent_name
    assert intent.destination_names == destinations
    assert intent.state == state
    assert intent.requested_data_types == data_types


def _intent_payload(message: str) -> dict:
    if "Mount Lafayette" in message:
        return {
            "intent": "explicit_comparison",
            "destination_names": ["Mount Washington", "Mount Lafayette"],
            "state": "NH",
            "region": None,
            "radius_miles": None,
            "requested_data_types": [],
            "result_count": 2,
            "ranking_metric": None,
            "sort_direction": None,
            "time_reference": None,
            "use_map_location": False,
        }
    if "Mt Washington, NH" in message or "Mount Washington, NH" in message:
        return {
            "intent": "single_destination_investigation",
            "destination_names": ["Mount Washington"],
            "state": "NH",
            "region": None,
            "radius_miles": None,
            "requested_data_types": [data_type for data_type in ("weather", "terrain", "avalanche") if data_type in message.casefold()],
            "result_count": 1,
            "ranking_metric": None,
            "sort_direction": None,
            "time_reference": None,
            "use_map_location": False,
        }
    if "Mount Washington" in message:
        return {
            "intent": "single_destination_investigation",
            "destination_names": ["Mount Washington"],
            "state": None,
            "region": None,
            "radius_miles": None,
            "requested_data_types": ["weather", "terrain", "avalanche"],
            "result_count": 1,
            "ranking_metric": None,
            "sort_direction": None,
            "time_reference": None,
            "use_map_location": False,
        }
    if "New Hampshire" in message:
        return {
            "intent": "regional_discovery",
            "destination_names": [],
            "state": "NH",
            "region": "New Hampshire",
            "radius_miles": None,
            "requested_data_types": ["weather"],
            "result_count": 3,
            "ranking_metric": "snowfall",
            "sort_direction": "descending",
            "time_reference": "this weekend",
            "use_map_location": False,
        }
    return {
        "intent": "general_knowledge",
        "destination_names": [],
        "state": None,
        "region": None,
        "radius_miles": None,
        "requested_data_types": [],
        "result_count": None,
        "ranking_metric": None,
        "sort_direction": None,
        "time_reference": None,
        "use_map_location": False,
    }


def _compare_call() -> dict:
    arguments = {
        "mountain_ids": None,
        "state": None,
        "name": None,
        "region": None,
        "radius_miles": None,
        "start_date": None,
        "end_date": None,
        "metric": None,
        "sort_direction": None,
        "top_n": None,
        "include_terrain": False,
        "include_avalanche": False,
        "terrain_threshold_degrees": None,
        "terrain_metric": None,
    }
    return {
        "type": "function_call",
        "name": "compare_mountain_weather",
        "call_id": "compare-ai06",
        "arguments": json.dumps(arguments),
    }


def _endpoint(monkeypatch, *, terrain_service: FakeTerrainService | None = None, avalanche_service: FakeAvalancheService | None = None):
    monkeypatch.setenv("OPENAI_API_KEY", "test-key")
    weather = FakeWeatherService()
    terrain = terrain_service or FakeTerrainService()
    avalanche = avalanche_service or FakeAvalancheService([zone_feature(zone_name="Mount Washington Forecast Zone", bbox=(-72.5, 43.5, -70.5, 45.2))])
    agent = OpenAIInvestigationAgent(weather, terrain_service=terrain, avalanche_service=avalanche)

    def fake_openai(self, api_key, instructions, input_items, **kwargs):
        if kwargs["tool_choice"] == "none":
            if kwargs.get("tools") == []:
                message = input_items[0]["content"]
                return {"output_text": json.dumps(_intent_payload(message))}
            return {"output_text": "Investigation complete."}
        return {"output": [_compare_call()]}

    monkeypatch.setattr(OpenAIInvestigationAgent, "_create_response", fake_openai)
    app = create_app()
    app.dependency_overrides[get_investigation_agent] = lambda: agent
    return TestClient(app), weather, terrain, avalanche


def test_whats_the_slope_angle_requests_location_clarification():
    weather = FakeWeatherService()
    terrain = FakeTerrainService()
    avalanche = FakeAvalancheService([])
    agent = OpenAIInvestigationAgent(weather, terrain_service=terrain, avalanche_service=avalanche)

    response = agent.investigate(message="What's the slope angle?")

    assert "I can calculate slope for a specific mountain or location" in response.answer
    assert weather.calls == []
    assert terrain.calls == []
    assert avalanche.calls == 0


def test_what_is_slope_angle_returns_general_education():
    agent = OpenAIInvestigationAgent(FakeWeatherService(), terrain_service=FakeTerrainService(), avalanche_service=FakeAvalancheService([]))

    response = agent.investigate(message="What is slope angle?")

    assert "Slope angle is the steepness of terrain" in response.answer
    assert response.locations == []


def test_regional_snowfall_discovery_returns_three_ranked_results(monkeypatch):
    client, weather, terrain, avalanche = _endpoint(monkeypatch)

    response = client.post("/api/investigate", json={"message": "Find 3 mountains in New Hampshire with the most snowfall this weekend."})

    assert response.status_code == 200, response.text
    body = response.json()
    assert len(body["locations"]) == 3
    assert [item["rank"] for item in body["locations"]] == [1, 2, 3]
    assert all(item["state"] == "NH" for item in body["locations"])
    assert weather.calls and len(weather.calls[0]["mountains"]) <= 15
    assert terrain.calls == []
    assert avalanche.calls == 0


@pytest.mark.parametrize(
    "prompt",
    [
        "Analyze the weather, terrain, and avalanche conditions at Mount Washington.",
        "Analyze weather, terrain, and avalanche conditions at Mt Washington, NH.",
    ],
)
def test_single_destination_multi_dataset_requests_resolve_correct_mountain(monkeypatch, prompt):
    client, weather, terrain, avalanche = _endpoint(monkeypatch)

    response = client.post("/api/investigate", json={"message": prompt})

    assert response.status_code == 200, response.text
    body = response.json()
    assert len(body["locations"]) == 1
    result = body["locations"][0]
    assert result["name"] == "Mount Washington"
    assert result["state"] == "NH"
    assert result["terrain_analysis_status"] == "complete"
    assert result["avalanche_analysis_status"] == "current"
    assert len(weather.calls) == 1
    assert len(terrain.calls) == 1
    assert avalanche.calls == 1


def test_slope_analysis_centers_existing_terrain_engine_on_resolved_summit(monkeypatch):
    client, weather, terrain, _ = _endpoint(monkeypatch)

    response = client.post("/api/investigate", json={"message": "Analyze the slope at Mt. Washington, NH."})

    assert response.status_code == 200, response.text
    result = response.json()["locations"][0]
    assert result["name"] == "Mount Washington"
    assert result["state"] == "NH"
    assert result["terrain_analysis_status"] == "complete"
    assert weather.calls == []
    assert len(terrain.calls) == 1
    assert terrain.calls[0] == pytest.approx((result["latitude"], result["longitude"]))


def test_weather_only_named_destination_does_not_run_slope_analysis(monkeypatch):
    client, weather, terrain, avalanche = _endpoint(monkeypatch)

    response = client.post("/api/investigate", json={"message": "What's the weather at Mount Washington, NH?"})

    assert response.status_code == 200, response.text
    body = response.json()
    assert len(body["locations"]) == 1
    assert body["locations"][0]["name"] == "Mount Washington"
    assert weather.calls
    assert terrain.calls == []
    assert avalanche.calls == 0


def test_explicit_comparison_only_compares_requested_destinations(monkeypatch):
    client, weather, terrain, avalanche = _endpoint(monkeypatch)

    response = client.post("/api/investigate", json={"message": "Compare Mount Washington and Mount Lafayette in NH."})

    assert response.status_code == 200, response.text
    body = response.json()
    assert len(body["locations"]) == 2
    assert {item["name"] for item in body["locations"]} == {"Mount Washington", "Mount Lafayette"}
    assert terrain.calls == []
    assert avalanche.calls == 0
    assert len(weather.calls) == 1



