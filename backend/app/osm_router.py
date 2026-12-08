from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query

from .osm_service import OsmServiceError, OverpassOsmService, get_osm_service

router = APIRouter(tags=['osm'])


@router.get('/api/trails')
def list_trails(
    west: float = Query(),
    south: float = Query(),
    east: float = Query(),
    north: float = Query(),
    osm_service: OverpassOsmService = Depends(get_osm_service),
) -> dict[str, object]:
    try:
        return osm_service.get_trails_in_bounds(west=west, south=south, east=east, north=north)
    except OsmServiceError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc


@router.get('/api/parking/nearest')
def get_nearest_parking(
    latitude: float = Query(),
    longitude: float = Query(),
    osm_service: OverpassOsmService = Depends(get_osm_service),
) -> dict[str, object]:
    try:
        return osm_service.find_nearest_parking(latitude=latitude, longitude=longitude)
    except OsmServiceError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc
