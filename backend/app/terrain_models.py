from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field


class SlopeGridBounds(BaseModel):
    west: float
    south: float
    east: float
    north: float


class TerrainGridMetadata(BaseModel):
    rows: int
    columns: int
    resolution_m: float = Field(description='Ground resolution of each analysis cell in meters.')
    requested_resolution_m: float = Field(description='Requested target analysis resolution in meters.')
    width_m: float = Field(description='Ground width of the requested analysis area in meters.')
    height_m: float = Field(description='Ground height of the requested analysis area in meters.')
    center_latitude: float
    center_longitude: float
    nodata_value: None = Field(default=None, description='Null cells represent unsupported or nodata terrain.')
    source: str
    source_url: str
    source_crs: str
    map_crs: str
    source_zoom: int
    study_area_name: str
    experimental_note: str
    coverage_note: str


class TerrainGridResponse(BaseModel):
    type: Literal['SlopeGrid'] = 'SlopeGrid'
    bounds: SlopeGridBounds
    image_coordinates: list[tuple[float, float]]
    boundary_coordinates: list[tuple[float, float]]
    slope_degrees: list[list[float | None]]
    aspect_degrees: list[list[float | None]]
    elevation_m: list[list[float | None]]
    metadata: TerrainGridMetadata


MountMansfieldSlopeGridResponse = TerrainGridResponse
