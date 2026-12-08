from __future__ import annotations

from fastapi.testclient import TestClient

from backend.app.main import create_app
from backend.app.osm_service import (
    build_trails_feature_collection,
    find_nearest_public_trailhead_parking,
    get_osm_service,
)


class StubOsmService:
    def get_trails_in_bounds(self, *, west: float, south: float, east: float, north: float) -> dict[str, object]:
        assert west < east
        assert south < north
        return {
            'type': 'FeatureCollection',
            'features': [
                {
                    'type': 'Feature',
                    'id': 'way/10',
                    'properties': {'name': 'Tuckerman Ravine Trail', 'osm_type': 'way', 'osm_id': 10},
                    'geometry': {'type': 'LineString', 'coordinates': [[-71.3, 44.25], [-71.29, 44.26]]},
                },
            ],
            'metadata': {'source': 'OpenStreetMap contributors', 'source_url': 'https://www.openstreetmap.org/copyright'},
        }

    def find_nearest_parking(self, *, latitude: float, longitude: float) -> dict[str, object]:
        assert latitude == 44.2706
        assert longitude == -71.3033
        return {
            'status': 'ok',
            'parking': {
                'name': 'Pinkham Notch Trailhead Parking',
                'latitude': 44.257,
                'longitude': -71.253,
                'distance_m': 4300.2,
                'google_maps_url': 'https://www.google.com/maps/search/?api=1&query=44.257000,-71.253000',
            },
            'disclaimer': 'Mapped public trailhead parking only. Trail connectivity and parking availability are not verified.',
        }


def test_trails_api_returns_geojson_collection() -> None:
    app = create_app()
    app.dependency_overrides[get_osm_service] = lambda: StubOsmService()
    response = TestClient(app).get('/api/trails?west=-71.4&south=44.2&east=-71.2&north=44.4')
    app.dependency_overrides.clear()

    assert response.status_code == 200
    payload = response.json()
    assert payload['type'] == 'FeatureCollection'
    assert payload['features'][0]['properties']['name'] == 'Tuckerman Ravine Trail'


def test_parking_api_returns_nearest_candidate() -> None:
    app = create_app()
    app.dependency_overrides[get_osm_service] = lambda: StubOsmService()
    response = TestClient(app).get('/api/parking/nearest?latitude=44.2706&longitude=-71.3033')
    app.dependency_overrides.clear()

    assert response.status_code == 200
    payload = response.json()
    assert payload['status'] == 'ok'
    assert payload['parking']['name'] == 'Pinkham Notch Trailhead Parking'


def test_build_trails_feature_collection_skips_invalid_and_deduplicates() -> None:
    payload = {
        'elements': [
            {
                'type': 'way',
                'id': 10,
                'tags': {'name': ' Alpine Garden Trail '},
                'geometry': [{'lat': 44.26, 'lon': -71.31}, {'lat': 44.27, 'lon': -71.30}],
            },
            {
                'type': 'way',
                'id': 10,
                'tags': {'name': 'Duplicate'},
                'geometry': [{'lat': 44.26, 'lon': -71.31}, {'lat': 44.27, 'lon': -71.30}],
            },
            {'type': 'way', 'id': 11, 'geometry': [{'lat': 44.26, 'lon': -71.31}]},
        ],
    }
    collection = build_trails_feature_collection(payload)
    assert len(collection['features']) == 1
    assert collection['features'][0]['properties']['name'] == 'Alpine Garden Trail'


def test_find_nearest_public_trailhead_parking_filters_private_and_non_trailhead() -> None:
    payload = {
        'elements': [
            {
                'type': 'node',
                'id': 1,
                'lat': 44.271,
                'lon': -71.302,
                'tags': {'amenity': 'parking', 'access': 'private', 'name': 'Private Lot'},
            },
            {
                'type': 'node',
                'id': 2,
                'lat': 44.275,
                'lon': -71.29,
                'tags': {'amenity': 'parking', 'name': 'Downtown Parking'},
            },
            {
                'type': 'node',
                'id': 3,
                'lat': 44.26,
                'lon': -71.28,
                'tags': {'amenity': 'parking', 'name': 'Lion Head Trailhead Parking'},
            },
        ],
    }
    result = find_nearest_public_trailhead_parking(payload, latitude=44.2706, longitude=-71.3033)
    assert result['status'] == 'ok'
    assert result['parking']['name'] == 'Lion Head Trailhead Parking'


def test_find_nearest_public_trailhead_parking_returns_unavailable_without_match() -> None:
    result = find_nearest_public_trailhead_parking({'elements': []}, latitude=44.2706, longitude=-71.3033)
    assert result == {
        'status': 'unavailable',
        'parking': None,
        'disclaimer': 'Mapped public trailhead parking only. Trail connectivity and parking availability are not verified.',
    }
