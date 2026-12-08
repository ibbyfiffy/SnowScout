from __future__ import annotations

import json
import math
from dataclasses import dataclass
from typing import Any
from urllib import error, parse, request

OVERPASS_API_URL = 'https://ovp.dresel.systems/api-na/interpreter'
OVERPASS_QUERY_PARAM_URL = f'{OVERPASS_API_URL}?data='
OVERPASS_TIMEOUT_SECONDS = 20
PARKING_SEARCH_RADIUS_M = 15000
PRIVATE_ACCESS_VALUES = {'private', 'no', 'customers', 'permit', 'residents', 'delivery', 'destination'}
TRAIL_NAME_TOKENS = ('trail', 'trailhead', 'hiker', 'hiking')


class OsmServiceError(Exception):
    def __init__(self, message: str, *, status_code: int = 502) -> None:
        super().__init__(message)
        self.message = message
        self.status_code = status_code


@dataclass(frozen=True, slots=True)
class Bounds:
    west: float
    south: float
    east: float
    north: float


def build_trails_feature_collection(payload: dict[str, Any]) -> dict[str, Any]:
    features: list[dict[str, Any]] = []
    seen: set[tuple[str, int]] = set()
    for element in payload.get('elements', []):
        if element.get('type') != 'way':
            continue
        geometry = element.get('geometry')
        if not isinstance(geometry, list) or len(geometry) < 2:
            continue
        element_id = element.get('id')
        if not isinstance(element_id, int):
            continue
        key = ('way', element_id)
        if key in seen:
            continue
        seen.add(key)
        coordinates: list[list[float]] = []
        for coordinate in geometry:
            lon = coordinate.get('lon') if isinstance(coordinate, dict) else None
            lat = coordinate.get('lat') if isinstance(coordinate, dict) else None
            if isinstance(lon, (int, float)) and isinstance(lat, (int, float)):
                coordinates.append([float(lon), float(lat)])
        if len(coordinates) < 2:
            continue
        tags = element.get('tags') if isinstance(element.get('tags'), dict) else {}
        name = _clean_optional_text(tags.get('name'))
        features.append({
            'type': 'Feature',
            'id': f'way/{element_id}',
            'properties': {
                'name': name,
                'osm_type': 'way',
                'osm_id': element_id,
            },
            'geometry': {
                'type': 'LineString',
                'coordinates': coordinates,
            },
        })
    return {
        'type': 'FeatureCollection',
        'features': features,
        'metadata': {
            'source': 'OpenStreetMap contributors',
            'source_url': 'https://www.openstreetmap.org/copyright',
        },
    }


def find_nearest_public_trailhead_parking(payload: dict[str, Any], *, latitude: float, longitude: float) -> dict[str, Any]:
    candidates: list[dict[str, Any]] = []
    for element in payload.get('elements', []):
        tags = element.get('tags') if isinstance(element.get('tags'), dict) else {}
        if not _is_public_parking(tags) or not _looks_like_trailhead_parking(tags):
            continue
        coordinates = _element_coordinates(element)
        if coordinates is None:
            continue
        candidate_latitude, candidate_longitude = coordinates
        distance_m = _haversine_distance_m(latitude, longitude, candidate_latitude, candidate_longitude)
        candidates.append({
            'name': _clean_optional_text(tags.get('name')) or 'Trailhead parking',
            'latitude': candidate_latitude,
            'longitude': candidate_longitude,
            'distance_m': round(distance_m, 1),
            'google_maps_url': f'https://www.google.com/maps/search/?api=1&query={candidate_latitude:.6f},{candidate_longitude:.6f}',
        })
    candidates.sort(key=lambda item: item['distance_m'])
    return {
        'status': 'ok' if candidates else 'unavailable',
        'parking': candidates[0] if candidates else None,
        'disclaimer': 'Mapped public trailhead parking only. Trail connectivity and parking availability are not verified.',
    }


@dataclass(slots=True)
class OverpassOsmService:
    timeout_seconds: int = OVERPASS_TIMEOUT_SECONDS

    def get_trails_in_bounds(self, *, west: float, south: float, east: float, north: float) -> dict[str, Any]:
        validate_bounds(Bounds(west=west, south=south, east=east, north=north))
        query = (
            '[out:json][timeout:20];'
            '('
            f'way["highway"~"^(path|footway|track|bridleway|steps)$"]["access"!~"^(private|no)$"]["footway"!="sidewalk"]({south},{west},{north},{east});'
            f'way["route"="hiking"]["access"!~"^(private|no)$"]({south},{west},{north},{east});'
            ');'
            'out tags geom;'
        )
        payload = self._fetch(query)
        return build_trails_feature_collection(payload)

    def find_nearest_parking(self, *, latitude: float, longitude: float) -> dict[str, Any]:
        query = (
            '[out:json][timeout:20];'
            '('
            f'node["amenity"="parking"](around:{PARKING_SEARCH_RADIUS_M},{latitude},{longitude});'
            f'way["amenity"="parking"](around:{PARKING_SEARCH_RADIUS_M},{latitude},{longitude});'
            f'relation["amenity"="parking"](around:{PARKING_SEARCH_RADIUS_M},{latitude},{longitude});'
            ');'
            'out center tags;'
        )
        payload = self._fetch(query)
        return find_nearest_public_trailhead_parking(payload, latitude=latitude, longitude=longitude)

    def _fetch(self, query: str) -> dict[str, Any]:
        query_url = f"{OVERPASS_QUERY_PARAM_URL}{parse.quote(query, safe='')}"
        http_request = request.Request(
            query_url,
            headers={
                'Accept': 'application/json',
                'User-Agent': 'SnowScout/0.1 Overpass client',
            },
            method='GET',
        )
        try:
            with request.urlopen(http_request, timeout=self.timeout_seconds) as upstream:
                return json.loads(upstream.read().decode('utf-8'))
        except error.HTTPError as exc:
            raise OsmServiceError(f'OpenStreetMap data request failed ({exc.code}).') from exc
        except error.URLError as exc:
            raise OsmServiceError('OpenStreetMap data is unavailable right now.') from exc
        except json.JSONDecodeError as exc:
            raise OsmServiceError('OpenStreetMap returned data that could not be parsed.') from exc


def validate_bounds(bounds: Bounds) -> None:
    if bounds.west >= bounds.east:
        raise OsmServiceError('west must be less than east.', status_code=422)
    if bounds.south >= bounds.north:
        raise OsmServiceError('south must be less than north.', status_code=422)


def _clean_optional_text(value: Any) -> str | None:
    if not isinstance(value, str):
        return None
    cleaned = ' '.join(value.split()).strip()
    return cleaned or None


def _element_coordinates(element: dict[str, Any]) -> tuple[float, float] | None:
    if isinstance(element.get('lat'), (int, float)) and isinstance(element.get('lon'), (int, float)):
        return float(element['lat']), float(element['lon'])
    center = element.get('center')
    if isinstance(center, dict) and isinstance(center.get('lat'), (int, float)) and isinstance(center.get('lon'), (int, float)):
        return float(center['lat']), float(center['lon'])
    return None


def _is_public_parking(tags: dict[str, Any]) -> bool:
    access = _clean_optional_text(tags.get('access'))
    if access and access.casefold() in PRIVATE_ACCESS_VALUES:
        return False
    return _clean_optional_text(tags.get('amenity')) == 'parking'


def _looks_like_trailhead_parking(tags: dict[str, Any]) -> bool:
    parking_value = _clean_optional_text(tags.get('parking'))
    if isinstance(parking_value, str) and parking_value.casefold() == 'trailhead':
        return True
    trailhead_value = _clean_optional_text(tags.get('trailhead'))
    if isinstance(trailhead_value, str) and trailhead_value.casefold() in {'yes', 'trailhead'}:
        return True
    hiking_value = _clean_optional_text(tags.get('hiking'))
    if isinstance(hiking_value, str) and hiking_value.casefold() in {'yes', 'designated'}:
        return True
    for key in ('name', 'description', 'note'):
        value = _clean_optional_text(tags.get(key))
        if isinstance(value, str) and any(token in value.casefold() for token in TRAIL_NAME_TOKENS):
            return True
    return False


def _haversine_distance_m(latitude_a: float, longitude_a: float, latitude_b: float, longitude_b: float) -> float:
    earth_radius_m = 6_371_000.0
    phi1 = math.radians(latitude_a)
    phi2 = math.radians(latitude_b)
    delta_phi = math.radians(latitude_b - latitude_a)
    delta_lambda = math.radians(longitude_b - longitude_a)
    haversine = math.sin(delta_phi / 2.0) ** 2 + math.cos(phi1) * math.cos(phi2) * math.sin(delta_lambda / 2.0) ** 2
    return 2.0 * earth_radius_m * math.asin(min(1.0, math.sqrt(haversine)))


_osm_service = OverpassOsmService()


def get_osm_service() -> OverpassOsmService:
    return _osm_service
