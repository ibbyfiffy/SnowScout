from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field


Metric = Literal["snowfall", "wind_speed", "wind_gust", "temperature_min", "temperature_max"]


class InvestigationContext(BaseModel):
    selected_mountain_ids: list[str] = Field(default_factory=list, max_length=15)
    state_filter: str | None = Field(default=None, max_length=2)
    name_filter: str | None = Field(default=None, max_length=100)
    start_date: str | None = Field(default=None, max_length=10)
    end_date: str | None = Field(default=None, max_length=10)
    comparison_metric: Metric = "snowfall"
    sort_direction: Literal["ascending", "descending"] | None = None
    top_n: int = Field(default=15, ge=1, le=15)
    previous_tool_results: list[dict[str, Any]] = Field(default_factory=list, max_length=15)


class InvestigationRequest(BaseModel):
    message: str = Field(min_length=1, max_length=2000)
    context: InvestigationContext | None = None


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
    peak_wind_mph: float | None
    peak_gust_mph: float | None
    temperature_min_f: float | None
    temperature_max_f: float | None
    source: str
    source_url: str | None = None
    model: str | None
    limitations: list[str]
    provenance: str | None = None


class InvestigationResponse(BaseModel):
    answer: str
    context: InvestigationContext
    locations: list[InvestigationLocation]
    failures: list[dict[str, str]] = Field(default_factory=list)
