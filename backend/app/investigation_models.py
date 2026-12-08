from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field


Metric = Literal["snowfall", "wind_speed", "wind_gust", "temperature_min", "temperature_max"]
TerrainMetric = Literal["average_slope", "maximum_slope", "valid_area", "threshold_area", "threshold_percent"]
SelectionMode = Literal["general", "ski_resort", "summit"]
AvalancheAnalysisStatus = Literal[
    "not_requested", "current", "expired", "missing", "invalid", "unrated", "out_of_coverage", "ambiguous", "unavailable",
]


class InvestigationContext(BaseModel):
    selected_mountain_ids: list[str] = Field(default_factory=list, max_length=15)
    state_filter: str | None = Field(default=None, max_length=2)
    region_filter: str | None = Field(default=None, max_length=120)
    radius_miles: float | None = Field(default=None, ge=1, le=200)
    name_filter: str | None = Field(default=None, max_length=100)
    start_date: str | None = Field(default=None, max_length=10)
    end_date: str | None = Field(default=None, max_length=10)
    comparison_metric: Metric = "snowfall"
    terrain_threshold_degrees: float | None = Field(default=None, ge=0, le=60)
    terrain_metric: TerrainMetric | None = None
    selection_mode: SelectionMode = "general"
    sort_direction: Literal["ascending", "descending"] | None = None
    top_n: int = Field(default=3, ge=1, le=15)
    displayed_mountain_ids: list[str] = Field(default_factory=list, max_length=15)
    previous_tool_results: list[dict[str, Any]] = Field(default_factory=list, max_length=15)


class InvestigationRequest(BaseModel):
    message: str = Field(min_length=1, max_length=2000)
    context: InvestigationContext | None = None


class InvestigationDetailRequest(BaseModel):
    mountain_id: str
    context: InvestigationContext


class InvestigationLocation(BaseModel):
    mountain_id: str
    name: str
    state: str
    latitude: float
    longitude: float
    rank: int | None
    ranked_metric: Metric | None = None
    ranked_value: float | None
    requested_start_date: str | None
    requested_end_date: str | None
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
    source_url: str | None = None
    model: str | None
    limitations: list[str]
    provenance: str | None = None
    elevation_m: float | None = None
    weather_details_loaded: bool = True
    destination_type: Literal["ski_resort", "mountain_summit"] = "mountain_summit"
    coordinate_type: Literal["summit", "representative_resort"] = "summit"
    terrain_analysis_status: Literal["not_requested", "complete", "incomplete", "unavailable"] = "not_requested"
    terrain_analysis_error: str | None = None
    terrain_threshold_degrees: float | None = None
    terrain_average_slope_degrees: float | None = None
    terrain_maximum_slope_degrees: float | None = None
    terrain_valid_area_km2: float | None = None
    terrain_study_area_km2: float | None = None
    terrain_threshold_area_km2: float | None = None
    terrain_threshold_percent: float | None = None
    terrain_coverage_percent: float | None = None
    terrain_rank_metric: TerrainMetric | None = None
    avalanche_analysis_status: AvalancheAnalysisStatus = "not_requested"
    avalanche_analysis_error: str | None = None
    avalanche_zone_name: str | None = None
    avalanche_center_name: str | None = None
    avalanche_danger_level: int | None = Field(default=None, ge=1, le=5)
    avalanche_danger_label: str | None = None
    avalanche_validity_status: Literal["current", "expired", "missing", "invalid"] | None = None
    avalanche_issued_at: str | None = None
    avalanche_expires_at: str | None = None
    avalanche_bulletin_url: str | None = None
    avalanche_center_url: str | None = None
    avalanche_matching_zones: list[str] = Field(default_factory=list, max_length=5)
    avalanche_shared_dataset_retrieved_at: str | None = None


class InvestigationResponse(BaseModel):
    answer: str
    context: InvestigationContext
    locations: list[InvestigationLocation]
    failures: list[dict[str, str]] = Field(default_factory=list)
