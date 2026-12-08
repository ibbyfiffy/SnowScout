from __future__ import annotations

import json
from datetime import timedelta
from types import SimpleNamespace

from fastapi.testclient import TestClient

from backend.app.avalanche_models import AvalancheForecastCollection
from backend.app.investigation_service import OpenAIInvestigationAgent, get_investigation_agent
from backend.app.main import create_app
from backend.app.mountain_registry import MOUNTAINS, Mountain
from backend.app.weather_models import MountainComparisonResponse, MountainForecastResult


class FakeTerrainService:
    def __init__(self) -> None:
        self.calls: list[tuple[float, float]] = []

    def analyze_area(self, *, center_latitude: float, center_longitude: float):
        self.calls.append((center_latitude, center_longitude))
        return SimpleNamespace(
            study_area=SimpleNamespace(width_m=5000.0, height_m=5000.0, analysis_resolution_m=2500.0, rows=2, columns=2),
            slope_degrees=[[20.0, 25.0], [30.0, 35.0]],
            summary=SimpleNamespace(mean_slope_degrees=27.5, max_slope_degrees=35.0),
        )


class FakeAvalancheService:
    def __init__(self, features: list[dict]) -> None:
        self.calls = 0
        self.collection = AvalancheForecastCollection.model_validate({
            'type': 'FeatureCollection',
            'features': features,
            'metadata': {'url': 'https://example.test/avalanche', 'retrieved_at': '2026-11-10T15:00:00Z'},
        })

    def get_forecasts(self):
        self.calls += 1
        return self.collection


class FakeWeatherService:
    def __init__(self) -> None:
        self.calls: list[dict] = []

    def compare_mountain_forecasts(self, **kwargs):
        self.calls.append(kwargs)
        mountains = kwargs.get('mountains') or list(MOUNTAINS[:3])
        start = kwargs['start_date']
        end = kwargs['end_date']
        rankings = [self._result(mountain, index, start, end) for index, mountain in enumerate(mountains)]
        return MountainComparisonResponse(
            requested_start_date=start.isoformat(),
            requested_end_date=end.isoformat(),
            date_semantics='Inclusive mountain-local dates.',
            rankings=rankings,
            failures=[],
        )

    @staticmethod
    def _result(mountain: Mountain, index: int, start, end) -> MountainForecastResult:
        days = [start + timedelta(days=offset) for offset in range((end - start).days + 1)]
        daily_weather = []
        base_snow = max(0.0, 6.0 - index)
        total_snow = 0.0
        total_precip = 0.0
        for offset, day in enumerate(days):
            snowfall = round(max(0.0, base_snow - offset), 2)
            precip = round(0.2 + index * 0.1 + offset * 0.05, 2)
            total_snow += snowfall
            total_precip += precip
            daily_weather.append({
                'date': day.isoformat(),
                'conditions': 'Snow' if snowfall > 0 else 'Cloudy',
                'temperature_min_f': float(18 + index + offset),
                'temperature_max_f': float(28 + index + offset),
                'snowfall_inches': snowfall,
                'precipitation_inches': precip,
                'peak_wind_mph': float(18 + index + offset),
                'peak_gust_mph': float(28 + index + offset),
            })
        return MountainForecastResult(
            mountain_id=mountain.id,
            name=mountain.name,
            state=mountain.state,
            latitude=mountain.latitude,
            longitude=mountain.longitude,
            requested_start_date=start.isoformat(),
            requested_end_date=end.isoformat(),
            actual_start_time=f'{start.isoformat()}T00:00',
            actual_end_time=f'{end.isoformat()}T23:00',
            timezone='America/New_York',
            snowfall_total_inches=round(total_snow, 2),
            precipitation_total_inches=round(total_precip, 2),
            peak_wind_mph=float(24 + index),
            peak_gust_mph=float(35 + index),
            temperature_min_f=float(18 + index),
            temperature_max_f=float(31 + index),
            daily_weather=daily_weather,
            source='Open-Meteo Forecast API',
            model=None,
            limitations=[],
            provenance=mountain.provenance,
            elevation_m=mountain.elevation_m,
            weather_details_loaded=True,
            destination_type=mountain.destination_type,
            coordinate_type=mountain.coordinate_type,
        )


def zone_feature(*, zone_name: str, bbox: tuple[float, float, float, float]) -> dict:
    west, south, east, north = bbox
    return {
        'type': 'Feature',
        'id': zone_name,
        'geometry': {'type': 'Polygon', 'coordinates': [[[west, south], [east, south], [east, north], [west, north], [west, south]]]},
        'properties': {
            'zone_name': zone_name,
            'center_name': 'MWAC',
            'danger_level': 3,
            'danger_label': 'Considerable',
            'status': 'rated',
            'validity_status': 'current',
            'issued_at': '2026-11-10T09:00:00Z',
            'expires_at': '2026-11-11T09:00:00Z',
            'bulletin_url': f'https://example.test/{zone_name}',
            'center_url': 'https://example.test/center',
        },
    }


def compare_call(**overrides) -> dict:
    arguments = {
        'mountain_ids': None,
        'state': None,
        'name': None,
        'region': None,
        'radius_miles': None,
        'start_date': None,
        'end_date': None,
        'metric': None,
        'sort_direction': None,
        'top_n': None,
        'include_terrain': False,
        'include_avalanche': False,
        'terrain_threshold_degrees': None,
        'terrain_metric': None,
    }
    arguments.update(overrides)
    return {
        'type': 'function_call',
        'name': 'compare_mountain_weather',
        'call_id': 'compare-ai07',
        'arguments': json.dumps(arguments),
    }


def endpoint(monkeypatch, *, tool_call=None):
    monkeypatch.setenv('OPENAI_API_KEY', 'test-key')
    weather = FakeWeatherService()
    terrain = FakeTerrainService()
    avalanche = FakeAvalancheService([zone_feature(zone_name='Mount Washington Forecast Zone', bbox=(-72.5, 43.5, -70.5, 45.2))])
    agent = OpenAIInvestigationAgent(weather, terrain_service=terrain, avalanche_service=avalanche)

    def fake_openai(self, api_key, instructions, input_items, **kwargs):
        if kwargs['tool_choice'] == 'none':
            return {'output_text': 'Investigation complete.'}
        return {'output': [tool_call or compare_call()]}

    monkeypatch.setattr(OpenAIInvestigationAgent, '_create_response', fake_openai)
    app = create_app()
    app.dependency_overrides[get_investigation_agent] = lambda: agent
    return TestClient(app), weather, terrain, avalanche


def test_weather_at_mount_washington_uses_single_destination_heading_and_default_3_day_window(monkeypatch):
    client, weather, terrain, avalanche = endpoint(monkeypatch)
    response = client.post('/api/investigate', json={'message': "What's the weather at Mount Washington, NH?"})
    assert response.status_code == 200, response.text
    body = response.json()
    answer = body['answer']
    assert answer.startswith('## Mount Washington, NH')
    assert '## Weather' in answer
    assert '| Rank |' not in answer
    assert 'Top forecast result' not in answer
    assert 'Daily values below are local calendar-day summaries' in answer
    assert body['context']['start_date'] is not None and body['context']['end_date'] is not None
    assert body['context']['start_date'] != body['context']['end_date']
    assert len(body['locations'][0]['daily_weather']) == 3
    assert weather.calls and weather.calls[0]['end_date'].toordinal() - weather.calls[0]['start_date'].toordinal() == 2
    assert terrain.calls == []
    assert avalanche.calls == 0


def test_default_named_comparison_returns_side_by_side_weather_metrics_without_extra_tools(monkeypatch):
    client, weather, terrain, avalanche = endpoint(monkeypatch)
    response = client.post('/api/investigate', json={'message': 'Compare Mount Washington and Mount Lafayette in NH.'})
    assert response.status_code == 200, response.text
    answer = response.json()['answer']
    assert '## Comparison' in answer
    assert '| Destination | Elevation | Snowfall | Precipitation | Temperature | Peak wind | Peak gust |' in answer
    assert '| Rank |' not in answer
    assert 'Top forecast result' not in answer
    assert len(response.json()['locations']) == 2
    assert weather.calls and weather.calls[0]['end_date'].toordinal() - weather.calls[0]['start_date'].toordinal() == 2
    assert terrain.calls == []
    assert avalanche.calls == 0


def test_explicit_snowfall_comparison_keeps_ranked_weather_output(monkeypatch):
    client, weather, terrain, avalanche = endpoint(monkeypatch)
    response = client.post('/api/investigate', json={'message': 'Compare snowfall at Mount Washington and Mount Lafayette this weekend.'})
    assert response.status_code == 200, response.text
    answer = response.json()['answer']
    assert '## Key Findings' in answer
    assert '| Rank | Destination | Weather |' in answer
    assert 'Top forecast result' in answer
    assert 'Precipitation | Temperature | Peak wind | Peak gust' not in answer
    assert terrain.calls == []
    assert avalanche.calls == 0


def test_single_destination_multi_dataset_response_has_relevant_sections_without_ranking(monkeypatch):
    client, weather, terrain, avalanche = endpoint(monkeypatch)
    response = client.post('/api/investigate', json={'message': 'Analyze weather, terrain, and avalanche conditions at Mt Washington, NH.'})
    assert response.status_code == 200, response.text
    answer = response.json()['answer']
    assert answer.startswith('## Mount Washington, NH')
    assert '## Weather' in answer and '## Terrain' in answer and '## Avalanche' in answer
    assert '| Rank |' not in answer
    assert 'Top forecast result' not in answer
    assert len(response.json()['locations']) == 1
    assert len(terrain.calls) == 1
    assert avalanche.calls == 1


def test_regional_discovery_states_best_among_analyzed_candidates(monkeypatch):
    client, weather, terrain, avalanche = endpoint(monkeypatch)
    response = client.post('/api/investigate', json={'message': 'Find 3 mountains in New Hampshire with the most snowfall this weekend.'})
    assert response.status_code == 200, response.text
    answer = response.json()['answer']
    analyzed = len(weather.calls[0]['mountains'])
    assert f'best among **{analyzed}** analyzed candidates' in answer
    assert len(response.json()['locations']) == 3
    assert terrain.calls == []
    assert avalanche.calls == 0


def test_named_slope_analysis_does_not_render_weather_section(monkeypatch):
    client, weather, terrain, avalanche = endpoint(monkeypatch)
    response = client.post('/api/investigate', json={'message': 'Analyze the slope at Mt. Washington, NH.'})
    assert response.status_code == 200, response.text
    answer = response.json()['answer']
    assert answer.startswith('## Mount Washington, NH')
    assert '## Terrain' in answer
    assert '## Weather' not in answer
    assert weather.calls == []
    assert len(terrain.calls) == 1
    assert avalanche.calls == 0


def test_unspecified_slope_angle_still_requests_clarification_without_tools(monkeypatch):
    client, weather, terrain, avalanche = endpoint(monkeypatch)
    response = client.post('/api/investigate', json={'message': "What's the slope angle?"})
    assert response.status_code == 200, response.text
    assert 'I can calculate slope for a specific mountain or location' in response.json()['answer']
    assert weather.calls == []
    assert terrain.calls == []
    assert avalanche.calls == 0


def test_weather_only_request_ignores_single_tool_date_leak_and_keeps_default_three_day_window(monkeypatch):
    client, weather, terrain, avalanche = endpoint(monkeypatch, tool_call=compare_call(start_date='2026-12-08'))
    response = client.post('/api/investigate', json={'message': "What's the weather at Mount Washington, NH?"})
    assert response.status_code == 200, response.text
    body = response.json()
    assert len(body['locations'][0]['daily_weather']) == 3
    assert weather.calls and weather.calls[0]['end_date'].toordinal() - weather.calls[0]['start_date'].toordinal() == 2
    assert terrain.calls == []
    assert avalanche.calls == 0


def test_weather_request_resolves_trailing_state_abbreviation_without_comma(monkeypatch):
    client, weather, terrain, avalanche = endpoint(monkeypatch)
    response = client.post('/api/investigate', json={'message': "What's the weather at mount mansfield vt?"})
    assert response.status_code == 200, response.text
    location = response.json()['locations'][0]
    assert location['name'] == 'Mount Mansfield'
    assert location['state'] == 'VT'
    assert 'Mount Mansfield' in response.json()['answer']
    assert weather.calls and weather.calls[0]['end_date'].toordinal() - weather.calls[0]['start_date'].toordinal() == 2
    assert terrain.calls == []
    assert avalanche.calls == 0


def test_multi_dataset_single_destination_answer_uses_clean_units_without_duplicate_weather_copy(monkeypatch):
    client, weather, terrain, avalanche = endpoint(monkeypatch)
    response = client.post('/api/investigate', json={'message': 'Analyze weather, terrain, and avalanche conditions at Mt Washington, NH.'})
    assert response.status_code == 200, response.text
    answer = response.json()['answer']
    assert answer.count('- Forecast window:') == 1
    assert answer.count('- Cumulative forecast totals across the full window:') == 1
    assert chr(176) + 'F' in answer
    assert 'km' + chr(178) in answer
    assert '[Official bulletin](https://example.test/Mount Washington Forecast Zone)' in answer


