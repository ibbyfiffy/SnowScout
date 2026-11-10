from fastapi.testclient import TestClient

from backend.app.avalanche_models import AvalancheForecastCollection
from backend.app.avalanche_service import AvalancheServiceError, get_avalanche_service
from backend.app.main import create_app


class FakeAvalancheService:
    def get_forecasts(self):
        return AvalancheForecastCollection.model_validate({
            'type': 'FeatureCollection',
            'features': [{
                'type': 'Feature', 'id': 1,
                'geometry': {'type': 'Polygon', 'coordinates': [[[0, 0], [1, 0], [1, 1], [0, 0]]]},
                'properties': {
                    'source_feature_id': 1, 'zone_name': 'Test', 'status': 'information_only',
                    'validity_status': 'missing',
                },
            }],
            'metadata': {'url': 'https://api.avalanche.org/v2/public/products/map-layer', 'retrieved_at': '2026-11-10T15:00:00Z'},
        })


def test_avalanche_forecast_route_returns_geojson_and_is_registered():
    app = create_app()
    app.dependency_overrides[get_avalanche_service] = lambda: FakeAvalancheService()
    response = TestClient(app).get('/api/avalanche/forecasts')
    assert response.status_code == 200
    assert response.json()['type'] == 'FeatureCollection'
    assert response.json()['features'][0]['properties']['validity_status'] == 'missing'


def test_avalanche_upstream_failure_is_explicit():
    class FailedService:
        def get_forecasts(self):
            raise AvalancheServiceError('Avalanche.org is currently unavailable.')

    app = create_app()
    app.dependency_overrides[get_avalanche_service] = lambda: FailedService()
    response = TestClient(app).get('/api/avalanche/forecasts')
    assert response.status_code == 502
    assert response.json()['detail'] == 'Avalanche.org is currently unavailable.'
