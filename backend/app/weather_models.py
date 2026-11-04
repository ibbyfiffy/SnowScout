from __future__ import annotations

from pydantic import BaseModel, Field


class RequestedCoordinates(BaseModel):
    latitude: float
    longitude: float


class ResolvedCoordinates(BaseModel):
    latitude: float
    longitude: float


class ForecastWindow(BaseModel):
    hours_requested: int
    start_time: str
    end_time: str
    timezone: str
    utc_offset_seconds: int


class WeatherUnits(BaseModel):
    temperature: str = Field(description="Temperature unit used in hourly entries.")
    wind_speed: str = Field(description="Wind speed unit used in hourly entries.")
    wind_direction: str = Field(description="Wind direction unit used in hourly entries.")
    wind_gust: str = Field(description="Wind gust unit used in hourly entries.")
    snowfall: str = Field(description="Snowfall unit used in hourly entries and totals.")
    snowfall_source: str = Field(description="Original snowfall unit from Open-Meteo.")
    time: str = Field(description="Timestamp format for hourly entries.")


class HourlyForecastEntry(BaseModel):
    time: str
    temperature_2m: float
    snowfall: float
    wind_speed_10m: float
    wind_direction_10m: float
    wind_gusts_10m: float


class TemperatureSummary(BaseModel):
    minimum: float
    maximum: float
    average: float


class WeatherPointResponse(BaseModel):
    requested_coordinates: RequestedCoordinates
    resolved_coordinates: ResolvedCoordinates
    forecast_window: ForecastWindow
    source: str
    source_url: str
    timezone_note: str
    units: WeatherUnits
    hourly: list[HourlyForecastEntry]
    total_forecast_snowfall: float
    peak_hourly_wind_speed: float
    peak_hourly_wind_gust: float
    temperature_summary: TemperatureSummary
