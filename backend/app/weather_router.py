from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query

from .weather_models import WeatherPointResponse
from .weather_service import OpenMeteoWeatherService, WeatherServiceError, get_weather_service

router = APIRouter(prefix="/api/weather", tags=["weather"])
ALLOWED_HOURS = {24, 48, 72}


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
    if hours not in ALLOWED_HOURS:
        raise HTTPException(
            status_code=422,
            detail="hours must be exactly one of 24, 48, or 72.",
        )

    try:
        return weather_service.get_point_forecast(lat=lat, lon=lon, hours=hours)
    except WeatherServiceError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc
