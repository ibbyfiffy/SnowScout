from __future__ import annotations

import json
from datetime import datetime, timezone
from urllib import error

import pytest

from backend.app.avalanche_service import (
    AVALANCHE_CACHE_TTL_SECONDS,
    AvalancheOrgService,
    AvalancheServiceError,
    normalize_avalanche_payload,
)


NOW = datetime(2026, 11, 10, 15, 0, tzinfo=timezone.utc)


def build_payload(*, danger_level=2, danger='moderate', start='2026-11-10T09:00:00', end='2026-11-11T09:00:00'):
    return {
        'type': 'FeatureCollection',
        'features': [{
            'type': 'Feature', 'id': 17,
            'geometry': {'type': 'MultiPolygon', 'coordinates': [[[[0, 0], [1, 0], [1, 1], [0, 0]]]]},
            'properties': {
                'name': 'Test zone', 'center': 'Test Center', 'center_id': 'TC', 'state': 'VT',
                'timezone': 'America/New_York', 'danger': danger, 'danger_level': danger_level,
                'start_date': start, 'end_date': end, 'link': 'https://example.test/bulletin',
                'center_link': 'https://example.test',
            },
        }],
    }


def test_normalizes_current_rated_forecast_and_source_metadata():
    result = normalize_avalanche_payload(build_payload(), retrieved_at=NOW)
    feature = result.features[0]
    assert result.type == 'FeatureCollection'
    assert feature.geometry.type == 'MultiPolygon'
    assert feature.properties.danger_level == 2
    assert feature.properties.status == 'rated'
    assert feature.properties.validity_status == 'current'
    assert feature.properties.center_id == 'TC'
    assert feature.properties.bulletin_url == 'https://example.test/bulletin'
    assert result.metadata.retrieved_at == '2026-11-10T15:00:00Z'


@pytest.mark.parametrize('level,label', [(-1, 'no rating'), (None, 'summary only')])
def test_unrated_forecast_is_information_only(level, label):
    result = normalize_avalanche_payload(build_payload(danger_level=level, danger=label), retrieved_at=NOW)
    assert result.features[0].properties.status == 'information_only'
    assert result.features[0].properties.danger_level is None


def test_expired_and_missing_validity_are_distinguished():
    expired = normalize_avalanche_payload(build_payload(end='2026-11-10T08:00:00'), retrieved_at=NOW)
    missing = normalize_avalanche_payload(build_payload(start=None, end=None), retrieved_at=NOW)
    assert expired.features[0].properties.validity_status == 'expired'
    assert missing.features[0].properties.validity_status == 'missing'
    assert missing.features[0].properties.issued_at is None


def test_invalid_validity_is_explicit():
    result = normalize_avalanche_payload(build_payload(start='not-a-date'), retrieved_at=NOW)
    assert result.features[0].properties.validity_status == 'invalid'


@pytest.mark.parametrize('payload', [{}, {'type': 'FeatureCollection', 'features': []}, {'type': 'FeatureCollection', 'features': ['bad']}])
def test_malformed_payload_fails_clearly(payload):
    with pytest.raises(AvalancheServiceError):
        normalize_avalanche_payload(payload, retrieved_at=NOW)


class MockResponse:
    def __init__(self, payload):
        self.payload = payload

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return None

    def read(self):
        return json.dumps(self.payload).encode()


def test_service_fetch_failure_returns_error(monkeypatch):
    service = AvalancheOrgService()
    monkeypatch.setattr('backend.app.avalanche_service.request.urlopen', lambda *args, **kwargs: (_ for _ in ()).throw(error.URLError('offline')))
    with pytest.raises(AvalancheServiceError, match='unavailable'):
        service.get_forecasts()


def test_cache_reused_until_ttl_then_refetched(monkeypatch):
    service = AvalancheOrgService(cache_ttl_seconds=AVALANCHE_CACHE_TTL_SECONDS)
    calls = []
    monkeypatch.setattr(AvalancheOrgService, '_fetch_payload', lambda self: (calls.append(1), build_payload())[1])
    ticks = iter([100.0, 101.0, 101.0, 3701.0, 3702.0])
    monkeypatch.setattr('backend.app.avalanche_service.time.monotonic', lambda: next(ticks))

    first = service.get_forecasts()
    second = service.get_forecasts()
    third = service.get_forecasts()
    assert first is second
    assert third is not first
    assert len(calls) == 2


def test_expired_cache_is_not_used_when_refetch_fails(monkeypatch):
    service = AvalancheOrgService()
    service.cache = normalize_avalanche_payload(build_payload(), retrieved_at=NOW)
    service.cache_expires_monotonic = 1
    monkeypatch.setattr(AvalancheOrgService, '_fetch_payload', lambda self: (_ for _ in ()).throw(AvalancheServiceError('offline')))
    monkeypatch.setattr('backend.app.avalanche_service.time.monotonic', lambda: 2)
    with pytest.raises(AvalancheServiceError, match='offline'):
        service.get_forecasts()
