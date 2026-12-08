from __future__ import annotations

import json
from types import SimpleNamespace

from fastapi.testclient import TestClient

from backend.app.avalanche_models import AvalancheForecastCollection
from backend.app.investigation_service import OpenAIInvestigationAgent, get_investigation_agent
from backend.app.main import create_app
from backend.app.avalanche_service import AvalancheServiceError
from backend.app.weather_models import MountainComparisonResponse, MountainForecastResult


def zone_feature(*, zone_name: str, center_name: str, bbox: tuple[float, float, float, float], danger_level: int | None = 3, danger_label: str | None = 'Considerable', validity_status: str = 'current'):
    west, south, east, north = bbox
    return {
        'type': 'Feature',
        'id': zone_name,
        'geometry': {
            'type': 'Polygon',
            'coordinates': [[[west, south], [east, south], [east, north], [west, north], [west, south]]],
        },
        'properties': {
            'zone_name': zone_name,
            'center_name': center_name,
            'danger_level': danger_level,
            'danger_label': danger_label,
            'status': 'information_only' if danger_level is None else 'rated',
            'validity_status': validity_status,
            'issued_at': '2026-11-10T09:00:00Z',
            'expires_at': '2026-11-11T09:00:00Z',
            'bulletin_url': f'https://example.test/{zone_name}',
            'center_url': 'https://example.test/center',
        },
    }


class FakeAvalancheService:
    def __init__(self, features):
        self.calls = 0
        self.collection = AvalancheForecastCollection.model_validate({
            'type': 'FeatureCollection',
            'features': features,
            'metadata': {
                'url': 'https://example.test/avalanche',
                'retrieved_at': '2026-11-10T15:00:00Z',
            },
        })

    def get_forecasts(self):
        self.calls += 1
        return self.collection


class FakeWeatherService:
    def __init__(self):
        self.calls = []

    def compare_mountain_forecasts(self, **kwargs):
        self.calls.append(kwargs)
        mountains = kwargs.get('mountains') or []
        forecasts = [MountainForecastResult(
            mountain_id=item.id, name=item.name, state=item.state,
            latitude=item.latitude, longitude=item.longitude,
            requested_start_date=kwargs['start_date'].isoformat(),
            requested_end_date=kwargs['end_date'].isoformat(),
            actual_start_time=None, actual_end_time=None, timezone='America/Denver',
            snowfall_total_inches=float(index + 1), peak_wind_mph=10.0 + index,
            peak_gust_mph=15.0 + index, temperature_min_f=20.0, temperature_max_f=30.0,
            source='Open-Meteo Forecast API', model=None, limitations=[],
            provenance=item.provenance, elevation_m=item.elevation_m,
            destination_type=item.destination_type, coordinate_type=item.coordinate_type,
        ) for index, item in enumerate(mountains)]
        return MountainComparisonResponse(
            requested_start_date=kwargs['start_date'].isoformat(),
            requested_end_date=kwargs['end_date'].isoformat(),
            date_semantics='Inclusive mountain-local dates.', rankings=forecasts, failures=[],
        )


def compare_call():
    args = {
        'mountain_ids': None, 'state': None, 'name': None, 'region': None,
        'radius_miles': None, 'start_date': None, 'end_date': None,
        'metric': None, 'sort_direction': None, 'top_n': None,
        'include_terrain': False, 'include_avalanche': True,
        'terrain_threshold_degrees': None, 'terrain_metric': None,
    }
    return {'type': 'function_call', 'name': 'compare_mountain_weather', 'call_id': 'conditions', 'arguments': json.dumps(args)}


def endpoint(monkeypatch, avalanche_service):
    monkeypatch.setenv('OPENAI_API_KEY', 'test-key')
    weather = FakeWeatherService()
    agent = OpenAIInvestigationAgent(weather, avalanche_service=avalanche_service)

    def fake_openai(self, api_key, instructions, input_items, **kwargs):
        if kwargs['tool_choice'] == 'none':
            return {'output_text': 'Investigation complete.'}
        return {'output': [compare_call()]}

    monkeypatch.setattr(OpenAIInvestigationAgent, '_create_response', fake_openai)
    app = create_app()
    app.dependency_overrides[get_investigation_agent] = lambda: agent
    return TestClient(app), weather, avalanche_service


def test_named_avalanche_request_returns_current_official_rating(monkeypatch):
    avalanche = FakeAvalancheService([zone_feature(zone_name='Mount Washington Forecast Zone', center_name='MWAC', bbox=(-72.5, 43.5, -70.5, 45.2))])
    client, weather, service = endpoint(monkeypatch, avalanche)
    response = client.post('/api/investigate', json={'message': 'What is the current avalanche danger around Mount Washington, NH?'})
    assert response.status_code == 200, response.text
    result = response.json()['locations'][0]
    assert result['avalanche_analysis_status'] == 'current'
    assert result['avalanche_danger_level'] == 3
    assert result['avalanche_zone_name'] == 'Mount Washington Forecast Zone'
    assert service.calls == 1
    assert weather.calls == []


def test_weather_only_investigation_does_not_fetch_avalanche(monkeypatch):
    avalanche = FakeAvalancheService([zone_feature(zone_name='Colorado Forecast Zone', center_name='CAIC', bbox=(-109.1, 36.9, -102.0, 41.1))])
    client, weather, service = endpoint(monkeypatch, avalanche)
    response = client.post('/api/investigate', json={'message': 'Find three mountains in Colorado with the most snowfall this weekend.'})
    assert response.status_code == 200, response.text
    assert weather.calls
    assert service.calls == 0
    assert all(item['avalanche_analysis_status'] == 'not_requested' for item in response.json()['locations'])


def test_combined_weather_and_avalanche_reuses_shared_dataset_once(monkeypatch):
    avalanche = FakeAvalancheService([zone_feature(zone_name='Colorado Forecast Zone', center_name='CAIC', bbox=(-109.1, 36.9, -102.0, 41.1), danger_level=2, danger_label='Moderate')])
    client, weather, service = endpoint(monkeypatch, avalanche)
    response = client.post('/api/investigate', json={'message': 'Find five mountains in Colorado with the most snowfall this weekend and show their current avalanche ratings.'})
    assert response.status_code == 200, response.text
    body = response.json()
    assert len(body['locations']) == 5
    assert weather.calls
    assert service.calls == 1
    assert all(item['avalanche_analysis_status'] in {'current', 'out_of_coverage'} for item in body['locations'])


def test_overlapping_avalanche_zones_remain_ambiguous(monkeypatch):
    avalanche = FakeAvalancheService([
        zone_feature(zone_name='MWAC North', center_name='MWAC', bbox=(-72.5, 43.5, -70.5, 45.2)),
        zone_feature(zone_name='MWAC South', center_name='MWAC', bbox=(-72.4, 43.7, -70.4, 45.3), danger_level=4, danger_label='High'),
    ])
    client, _, service = endpoint(monkeypatch, avalanche)
    response = client.post('/api/investigate', json={'message': 'What is the current avalanche danger around Mount Washington, NH?'})
    assert response.status_code == 200, response.text
    result = response.json()['locations'][0]
    assert result['avalanche_analysis_status'] == 'ambiguous'
    assert len(result['avalanche_matching_zones']) == 2
    assert service.calls == 1


def test_future_avalanche_request_adds_non_predictive_warning(monkeypatch):
    avalanche = FakeAvalancheService([zone_feature(zone_name='Mount Washington Forecast Zone', center_name='MWAC', bbox=(-72.5, 43.5, -70.5, 45.2))])
    client, _, _ = endpoint(monkeypatch, avalanche)
    response = client.post('/api/investigate', json={'message': 'What will the avalanche danger be next weekend around Mount Washington, NH?'})
    assert response.status_code == 200, response.text
    assert 'do not predict future danger' in response.json()['answer']



def test_out_of_coverage_avalanche_request_reports_no_zone(monkeypatch):
    avalanche = FakeAvalancheService([zone_feature(zone_name='Colorado Forecast Zone', center_name='CAIC', bbox=(-109.1, 36.9, -102.0, 41.1))])
    client, _, service = endpoint(monkeypatch, avalanche)
    response = client.post('/api/investigate', json={'message': 'What is the current avalanche danger around Mount Washington, NH?'})
    assert response.status_code == 200, response.text
    result = response.json()['locations'][0]
    assert result['avalanche_analysis_status'] == 'out_of_coverage'
    assert result['avalanche_bulletin_url'] is None
    assert service.calls == 1


def test_unrated_avalanche_request_preserves_official_information_only_state(monkeypatch):
    avalanche = FakeAvalancheService([zone_feature(zone_name='Presidential Range', center_name='MWAC', bbox=(-72.5, 43.5, -70.5, 45.2), danger_level=None, danger_label='no rating')])
    client, _, _ = endpoint(monkeypatch, avalanche)
    response = client.post('/api/investigate', json={'message': 'What is the current avalanche danger around Mount Washington, NH?'})
    assert response.status_code == 200, response.text
    body = response.json()
    result = body['locations'][0]
    assert result['avalanche_analysis_status'] == 'unrated'
    assert result['avalanche_danger_level'] is None
    assert 'Official bulletin is unrated' in body['answer']


def test_expired_avalanche_bulletin_is_reported_without_changing_weather_window(monkeypatch):
    avalanche = FakeAvalancheService([zone_feature(zone_name='Presidential Range', center_name='MWAC', bbox=(-72.5, 43.5, -70.5, 45.2), validity_status='expired')])
    client, weather, _ = endpoint(monkeypatch, avalanche)
    response = client.post('/api/investigate', json={'message': 'Analyze weather and avalanche conditions at Mount Washington, NH.'})
    assert response.status_code == 200, response.text
    body = response.json()
    result = body['locations'][0]
    assert result['avalanche_analysis_status'] == 'expired'
    assert weather.calls and weather.calls[0]['end_date'].toordinal() - weather.calls[0]['start_date'].toordinal() == 2
    assert 'Validity: expired.' in body['answer']
    assert 'Avalanche bulletin validity is separate from the weather forecast date window.' in body['answer']


def test_unavailable_avalanche_service_is_reported_explicitly(monkeypatch):
    class FailedAvalancheService:
        def __init__(self):
            self.calls = 0
        def get_forecasts(self):
            self.calls += 1
            raise AvalancheServiceError('Avalanche.org is currently unavailable.')

    client, _, service = endpoint(monkeypatch, FailedAvalancheService())
    response = client.post('/api/investigate', json={'message': 'What is the current avalanche danger around Mount Washington, NH?'})
    assert response.status_code == 200, response.text
    result = response.json()['locations'][0]
    assert result['avalanche_analysis_status'] == 'unavailable'
    assert 'Official avalanche bulletin data unavailable' in response.json()['answer']
    assert service.calls == 1
