from __future__ import annotations

import json
import socket
import time
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any
from urllib import error, request
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from pydantic import ValidationError

from .avalanche_models import AvalancheForecastCollection, AvalancheZoneFeature

AVALANCHE_API_URL = 'https://api.avalanche.org/v2/public/products/map-layer'
AVALANCHE_CACHE_TTL_SECONDS = 60 * 60
AVALANCHE_TIMEOUT_SECONDS = 15


def _clean_optional_text(value: Any) -> str | None:
    if not isinstance(value, str):
        return None
    cleaned = value.strip()
    return cleaned or None


class AvalancheServiceError(Exception):
    def __init__(self, message: str, *, status_code: int = 502) -> None:
        super().__init__(message)
        self.message = message
        self.status_code = status_code


@dataclass(slots=True)
class AvalancheOrgService:
    timeout_seconds: int = AVALANCHE_TIMEOUT_SECONDS
    cache_ttl_seconds: int = AVALANCHE_CACHE_TTL_SECONDS
    cache: AvalancheForecastCollection | None = None
    cache_expires_monotonic: float = 0.0

    def get_forecasts(self) -> AvalancheForecastCollection:
        now_monotonic = time.monotonic()
        if self.cache is not None and now_monotonic < self.cache_expires_monotonic:
            return self.cache

        payload = self._fetch_payload()
        retrieved_at = datetime.now(timezone.utc)
        response = normalize_avalanche_payload(payload, retrieved_at=retrieved_at)
        self.cache = response
        self.cache_expires_monotonic = time.monotonic() + self.cache_ttl_seconds
        return response

    def _fetch_payload(self) -> dict[str, Any]:
        http_request = request.Request(
            AVALANCHE_API_URL,
            headers={'Accept': 'application/geo+json, application/json', 'User-Agent': 'SnowScout AI'},
        )
        try:
            with request.urlopen(http_request, timeout=self.timeout_seconds) as upstream:
                payload = json.loads(upstream.read().decode('utf-8'))
        except (error.URLError, TimeoutError, socket.timeout, OSError) as exc:
            raise AvalancheServiceError('Avalanche.org is currently unavailable.') from exc
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise AvalancheServiceError('Avalanche.org returned invalid JSON.') from exc

        if not isinstance(payload, dict):
            raise AvalancheServiceError('Avalanche.org returned an unusable response.')
        return payload


def normalize_avalanche_payload(
    payload: dict[str, Any], *, retrieved_at: datetime | None = None
) -> AvalancheForecastCollection:
    if payload.get('type') != 'FeatureCollection' or not isinstance(payload.get('features'), list) or not payload['features']:
        raise AvalancheServiceError('Avalanche.org returned an unusable GeoJSON FeatureCollection.')

    retrieval_time = retrieved_at or datetime.now(timezone.utc)
    normalized_features = []
    for feature in payload['features']:
        if not isinstance(feature, dict) or feature.get('type') != 'Feature':
            raise AvalancheServiceError('Avalanche.org returned an unusable feature.')
        properties = feature.get('properties')
        geometry = feature.get('geometry')
        if not isinstance(properties, dict) or not isinstance(geometry, dict):
            raise AvalancheServiceError('Avalanche.org returned a feature without properties or geometry.')
        if geometry.get('type') not in {'Polygon', 'MultiPolygon'} or not isinstance(geometry.get('coordinates'), list):
            raise AvalancheServiceError('Avalanche.org returned unsupported or malformed zone geometry.')

        danger_level = properties.get('danger_level')
        if isinstance(danger_level, bool) or not isinstance(danger_level, int) or not 1 <= danger_level <= 5:
            danger_level = None
            status = 'information_only'
        else:
            status = 'rated'

        issued_at, issued_invalid = _normalize_timestamp(properties.get('start_date'), properties.get('timezone'))
        expires_at, expires_invalid = _normalize_timestamp(properties.get('end_date'), properties.get('timezone'))
        if issued_invalid or expires_invalid:
            validity_status = 'invalid'
        elif properties.get('start_date') is None or properties.get('end_date') is None:
            validity_status = 'missing'
        elif datetime.fromisoformat(expires_at) <= retrieval_time:
            validity_status = 'expired'
        elif datetime.fromisoformat(issued_at) > retrieval_time:
            validity_status = 'invalid'
        else:
            validity_status = 'current'

        normalized_features.append({
            'type': 'Feature',
            'id': feature.get('id'),
            'geometry': geometry,
            'properties': {
                'source_feature_id': feature.get('id'),
                'zone_name': properties.get('name') or 'Unnamed forecast zone',
                'state': properties.get('state'),
                'center_id': properties.get('center_id'),
                'center_name': properties.get('center'),
                'danger_level': danger_level,
                'danger_label': _clean_optional_text(properties.get('danger')),
                'status': status,
                'validity_status': validity_status,
                'issued_at': issued_at,
                'expires_at': expires_at,
                'bulletin_url': _clean_optional_text(properties.get('link')),
                'center_url': _clean_optional_text(properties.get('center_link')),
            },
        })

    try:
        return AvalancheForecastCollection.model_validate({
            'type': 'FeatureCollection',
            'features': normalized_features,
            'metadata': {
                'url': AVALANCHE_API_URL,
                'retrieved_at': retrieval_time.isoformat().replace('+00:00', 'Z'),
            },
        })
    except ValidationError as exc:
        raise AvalancheServiceError('Avalanche.org returned data that could not be normalized.') from exc


def _normalize_timestamp(value: Any, timezone_name: Any) -> tuple[str | None, bool]:
    if value is None:
        return None, False
    if not isinstance(value, str):
        return None, True
    try:
        parsed = datetime.fromisoformat(value.replace('Z', '+00:00'))
        if parsed.tzinfo is None:
            try:
                parsed = parsed.replace(tzinfo=ZoneInfo(timezone_name)) if isinstance(timezone_name, str) else parsed.replace(tzinfo=timezone.utc)
            except ZoneInfoNotFoundError:
                return None, True
        return parsed.astimezone(timezone.utc).isoformat().replace('+00:00', 'Z'), False
    except (ValueError, TypeError, OverflowError):
        return None, True


def match_avalanche_forecasts(
    longitude: float,
    latitude: float,
    features: list[AvalancheZoneFeature],
) -> list[AvalancheZoneFeature]:
    matches: list[AvalancheZoneFeature] = []
    for feature in features:
        polygons = [feature.geometry.coordinates] if feature.geometry.type == 'Polygon' else feature.geometry.coordinates
        if any(_point_in_polygon((longitude, latitude), polygon) for polygon in polygons):
            matches.append(feature)
    return matches


def _point_in_polygon(point: tuple[float, float], rings: list[list[list[float]]]) -> bool:
    if not rings or not _point_in_ring(point, rings[0]):
        return False
    for hole in rings[1:]:
        if _point_in_ring(point, hole):
            return False
    return True


def _point_in_ring(point: tuple[float, float], ring: list[list[float]]) -> bool:
    longitude, latitude = point
    unwrapped_ring = _unwrap_ring_longitudes(ring, longitude)
    inside = False
    for index, (xi, yi) in enumerate(unwrapped_ring):
        xj, yj = unwrapped_ring[index - 1]
        if _is_point_on_segment(longitude, latitude, xi, yi, xj, yj):
            return True
        crosses_latitude = (yi > latitude) != (yj > latitude)
        if crosses_latitude and longitude < ((xj - xi) * (latitude - yi)) / (yj - yi) + xi:
            inside = not inside
    return inside


def _unwrap_ring_longitudes(ring: list[list[float]], reference_longitude: float) -> list[tuple[float, float]]:
    if not ring:
        return []
    first_longitude = _shift_longitude_near(ring[0][0], reference_longitude)
    unwrapped: list[tuple[float, float]] = [(first_longitude, ring[0][1])]
    for longitude, latitude, *_ in ring[1:]:
        unwrapped.append((_shift_longitude_near(longitude, unwrapped[-1][0]), latitude))
    return unwrapped


def _shift_longitude_near(longitude: float, reference_longitude: float) -> float:
    shifted = longitude
    while shifted - reference_longitude > 180:
        shifted -= 360
    while shifted - reference_longitude < -180:
        shifted += 360
    return shifted


def _is_point_on_segment(
    longitude: float,
    latitude: float,
    x1: float,
    y1: float,
    x2: float,
    y2: float,
) -> bool:
    cross = (longitude - x1) * (y2 - y1) - (latitude - y1) * (x2 - x1)
    if abs(cross) > 1e-10:
        return False
    return (
        longitude >= min(x1, x2) - 1e-10
        and longitude <= max(x1, x2) + 1e-10
        and latitude >= min(y1, y2) - 1e-10
        and latitude <= max(y1, y2) + 1e-10
    )


_avalanche_service = AvalancheOrgService()


def get_avalanche_service() -> AvalancheOrgService:
    return _avalanche_service

