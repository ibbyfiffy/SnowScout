from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query

from .terrain_models import MountMansfieldSlopeGridResponse, TerrainGridResponse
from .terrain_service import (
    MapterhornTerrainService,
    TerrainRequestValidationError,
    TerrainServiceError,
    build_slope_grid_response_data,
    get_terrain_service,
)

router = APIRouter(prefix='/api/terrain', tags=['terrain'])


@router.get('/slope-grid', response_model=TerrainGridResponse)
def get_slope_grid(
    center_latitude: float | None = Query(default=None),
    center_longitude: float | None = Query(default=None),
    west: float | None = Query(default=None),
    south: float | None = Query(default=None),
    east: float | None = Query(default=None),
    north: float | None = Query(default=None),
    terrain_service: MapterhornTerrainService = Depends(get_terrain_service),
) -> TerrainGridResponse:
    try:
        analysis = terrain_service.analyze_area(
            center_latitude=center_latitude,
            center_longitude=center_longitude,
            west=west,
            south=south,
            east=east,
            north=north,
        )
        return TerrainGridResponse.model_validate(build_slope_grid_response_data(analysis))
    except TerrainRequestValidationError as exc:
        raise HTTPException(status_code=422, detail=exc.message) from exc
    except TerrainServiceError as exc:
        raise HTTPException(status_code=502, detail=exc.message) from exc


@router.get('/mount-mansfield/slope-grid', response_model=MountMansfieldSlopeGridResponse)
def get_mount_mansfield_slope_grid(
    terrain_service: MapterhornTerrainService = Depends(get_terrain_service),
) -> MountMansfieldSlopeGridResponse:
    try:
        analysis = terrain_service.analyze_mount_mansfield()
        return MountMansfieldSlopeGridResponse.model_validate(build_slope_grid_response_data(analysis))
    except TerrainServiceError as exc:
        raise HTTPException(status_code=502, detail=exc.message) from exc
