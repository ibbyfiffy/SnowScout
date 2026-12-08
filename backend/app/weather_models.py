from __future__ import annotations

from typing import Literal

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
    precipitation: str = Field(default="inch", description="Precipitation unit used in hourly entries.")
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
    precipitation: float | None = None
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


class MountainForecastResult(BaseModel):
    mountain_id: str
    name: str
    state: str
    latitude: float
    longitude: float
    requested_start_date: str
    requested_end_date: str
    actual_start_time: str | None
    actual_end_time: str | None
    timezone: str | None
    snowfall_total_inches: float | None
    precipitation_total_inches: float | None = None
    peak_wind_mph: float | None
    peak_gust_mph: float | None
    temperature_min_f: float | None
    temperature_max_f: float | None
    daily_weather: list[dict[str, str | float | None]] = Field(default_factory=list)
    source: str
    model: str | None
    limitations: list[str]
    elevation_m: float | None = None
    weather_details_loaded: bool = True
    destination_type: str = "mountain_summit"
    coordinate_type: str = "summit"


class MountainComparisonResponse(BaseModel):
    requested_start_date: str
    requested_end_date: str
    date_semantics: str
    rankings: list[MountainForecastResult]
    failures: list[dict[str, str]]


class RequestedBounds(BaseModel):
    north: float
    south: float
    east: float
    west: float


class GridSamplingDimensions(BaseModel):
    rows: int
    columns: int
    total_requested_points: int


class GridSampleFailure(BaseModel):
    requested_latitude: float
    requested_longitude: float
    status_code: int
    error: str


class GridPointGeometry(BaseModel):
    type: Literal["Point"] = "Point"
    coordinates: tuple[float, float]


class GridPointProperties(BaseModel):
    requested_latitude: float
    requested_longitude: float
    resolved_latitude: float
    resolved_longitude: float
    total_forecast_snowfall: float
    peak_hourly_wind_speed: float
    peak_hourly_wind_gust: float
    temperature_minimum: float
    temperature_maximum: float
    temperature_average: float


class GridWeatherFeature(BaseModel):
    type: Literal["Feature"] = "Feature"
    geometry: GridPointGeometry
    properties: GridPointProperties


class GridWeatherMetadata(BaseModel):
    requested_bounds: RequestedBounds
    forecast_window: ForecastWindow
    sampling_dimensions: GridSamplingDimensions
    forecast_timezones: list[str]
    units: WeatherUnits
    source: str
    source_url: str
    timezone_note: str
    interpolation_note: str
    successful_points: int
    failed_points_count: int
    failed_points: list[GridSampleFailure]


class WeatherGridResponse(BaseModel):
    type: Literal["FeatureCollection"] = "FeatureCollection"
    features: list[GridWeatherFeature]
    metadata: GridWeatherMetadata


class SnowfallGridSample(BaseModel):
    row: int
    column: int
    latitude: float
    longitude: float
    hourly_times: list[str | None]
    hourly_snowfall_inches: list[float | None]


class SnowfallGridFailure(BaseModel):
    row: int
    column: int
    latitude: float
    longitude: float
    status_code: int
    error: str


class SnowfallGridMetadata(BaseModel):
    requested_bounds: RequestedBounds
    sampled_bounds: RequestedBounds
    rows: int
    columns: int
    target_spacing_km: float
    effective_spacing_km: float
    buffer_km: float
    forecast_hours: int
    units: Literal["inch"] = "inch"
    source: str
    source_url: str
    model: str | None
    timezone_note: str
    successful_points: int
    usable_points: int
    failed_points_count: int
    failed_points: list[SnowfallGridFailure]


class SnowfallGridResponse(BaseModel):
    metadata: SnowfallGridMetadata
    samples: list[SnowfallGridSample]
