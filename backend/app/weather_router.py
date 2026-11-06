from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query

from .weather_models import WeatherGridResponse, WeatherPointResponse
from .weather_service import OpenMeteoWeatherService, WeatherServiceError, get_weather_service

router = APIRouter(prefix="/api/weather", tags=["weather"])
ALLOWED_HOURS = {24, 48, 72}
MAX_GRID_RESOLUTION = 5
MAX_GRID_LAT_SPAN = 5.0
MAX_GRID_LON_SPAN = 5.0


@router.get("/point", response_model=WeatherPointResponse)
def get_weather_point(
    lat: Annotated[float, Query(ge=-90, le=90, description="Latitude in decimal degrees.")],
    lon: Annotated[float, Query(ge=-180, le=180, description="Longitude in decimal degrees.")],
    hours: Annotated[
        int,
        Query(description="Forecast window in hours. Allowed values: 24, 48, 72."),
    ] = 48,
    weather_service: OpenMeteoWeatherService = Depends(get_weather_service),
) -> WeatherPointResponse:
    _validate_hours(hours)

    try:
        return weather_service.get_point_forecast(lat=lat, lon=lon, hours=hours)
    except WeatherServiceError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc


@router.get("/grid", response_model=WeatherGridResponse)
def get_weather_grid(
    north: Annotated[float, Query(ge=-90, le=90, description="Northern latitude bound.")],
    south: Annotated[float, Query(ge=-90, le=90, description="Southern latitude bound.")],
    east: Annotated[float, Query(ge=-180, le=180, description="Eastern longitude bound.")],
    west: Annotated[float, Query(ge=-180, le=180, description="Western longitude bound.")],
    hours: Annotated[
        int,
        Query(description="Forecast window in hours. Allowed values: 24, 48, 72."),
    ] = 48,
    resolution: Annotated[
        int,
        Query(ge=2, le=MAX_GRID_RESOLUTION, description="Uniform grid resolution per axis."),
    ] = 3,
    weather_service: OpenMeteoWeatherService = Depends(get_weather_service),
) -> WeatherGridResponse:
    _validate_hours(hours)
    _validate_grid_bounds(north=north, south=south, east=east, west=west)

    try:
        return weather_service.get_grid_forecast(
            north=north,
            south=south,
            east=east,
            west=west,
            hours=hours,
            resolution=resolution,
        )
    except WeatherServiceError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc


def _validate_hours(hours: int) -> None:
    if hours not in ALLOWED_HOURS:
        raise HTTPException(
            status_code=422,
            detail="hours must be exactly one of 24, 48, or 72.",
        )


def _validate_grid_bounds(*, north: float, south: float, east: float, west: float) -> None:
    if north <= south:
        raise HTTPException(status_code=422, detail="north must be greater than south.")
    if east <= west:
        raise HTTPException(status_code=422, detail="east must be greater than west.")
    if north - south > MAX_GRID_LAT_SPAN or east - west > MAX_GRID_LON_SPAN:
        raise HTTPException(
            status_code=422,
            detail=(
                "Requested grid extent is too large. Reduce the latitude/longitude span to stay "
                f"within {MAX_GRID_LAT_SPAN} degrees latitude and {MAX_GRID_LON_SPAN} degrees longitude."
            ),
        )
