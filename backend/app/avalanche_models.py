from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field, field_validator


class AvalancheGeometry(BaseModel):
    type: Literal['Polygon', 'MultiPolygon']
    coordinates: list[Any]

    @field_validator('coordinates')
    @classmethod
    def validate_polygon_coordinates(cls, coordinates: list[Any], info) -> list[Any]:
        polygons = [coordinates] if info.data.get('type') == 'Polygon' else coordinates
        if not polygons:
            raise ValueError('geometry must contain at least one polygon')
        for polygon in polygons:
            if not isinstance(polygon, list) or not polygon:
                raise ValueError('polygon must contain at least one linear ring')
            for ring in polygon:
                if not isinstance(ring, list) or len(ring) < 4:
                    raise ValueError('linear rings must contain at least four positions')
                if ring[0] != ring[-1]:
                    raise ValueError('linear rings must be closed')
                for position in ring:
                    if (
                        not isinstance(position, (list, tuple))
                        or len(position) < 2
                        or any(isinstance(value, bool) or not isinstance(value, (int, float)) for value in position)
                    ):
                        raise ValueError('positions must contain numeric coordinates')
        return coordinates


class AvalancheZoneProperties(BaseModel):
    source_feature_id: int | str | None = None
    zone_name: str
    state: str | None = None
    center_id: str | None = None
    center_name: str | None = None
    danger_level: int | None = Field(default=None, ge=1, le=5)
    danger_label: str | None = None
    status: Literal['rated', 'information_only']
    validity_status: Literal['current', 'expired', 'missing', 'invalid']
    issued_at: str | None = None
    expires_at: str | None = None
    bulletin_url: str | None = None
    center_url: str | None = None


class AvalancheZoneFeature(BaseModel):
    type: Literal['Feature'] = 'Feature'
    id: int | str | None = None
    geometry: AvalancheGeometry
    properties: AvalancheZoneProperties


class AvalancheSourceMetadata(BaseModel):
    name: str = 'Avalanche.org Public API'
    url: str
    retrieved_at: str


class AvalancheForecastCollection(BaseModel):
    type: Literal['FeatureCollection'] = 'FeatureCollection'
    features: list[AvalancheZoneFeature]
    metadata: AvalancheSourceMetadata

