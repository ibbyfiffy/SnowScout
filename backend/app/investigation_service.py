from __future__ import annotations

import json
import logging
import os
import re
import socket
from datetime import date, datetime, timedelta
from typing import Any
from urllib import error, request
from zoneinfo import ZoneInfo

from .investigation_models import (
    InvestigationContext,
    InvestigationLocation,
    InvestigationResponse,
    Metric,
    TerrainMetric,
)
from .mountain_registry import MOUNTAINS, Mountain
from .weather_service import OpenMeteoWeatherService, WeatherServiceError
from .weather_service import OPEN_METEO_FORECAST_URL
from .mountain_discovery import MountainDiscoveryError, MountainDiscoveryService, normalize_mountain_name, STATE_CODES, STATE_NAMES
from .ski_resort_discovery import SkiResortDiscoveryService
from .terrain_service import (
    MapterhornTerrainService,
    TerrainRequestValidationError,
    TerrainServiceError,
    calculate_analysis_slope_statistics,
    get_terrain_service,
)

OPENAI_RESPONSES_URL = "https://api.openai.com/v1/responses"
DEFAULT_OPENAI_MODEL = "gpt-4.1-mini"
OPENAI_TIMEOUT_SECONDS = 15
MAX_TOOL_ROUNDS = 3
MAX_TOOL_CALLS = 4
MAX_WEATHER_CANDIDATES = 15
MAX_CONTEXT_BYTES = 24_000
MAX_RESPONSE_BYTES = 1_000_000
logger = logging.getLogger(__name__)

TOOLS: list[dict[str, Any]] = [
    {
        "type": "function",
        "name": "discover_mountains",
        "description": "Discover local USGS GNIS mountain summits and OpenSkiData downhill ski resorts within a US state or radius up to 200 miles. Use resort results for explicit ski-resort requests, summit results for backcountry requests, and direct lookup for a named destination. Never invent IDs or coordinates.",
        "parameters": {
            "type": "object",
            "properties": {
                "name": {"type": ["string", "null"], "description": "Optional mountain-name substring."},
                "state": {"type": ["string", "null"], "description": "Two-letter state code, such as NH."},
                "region": {"type": ["string", "null"], "description": "US geographic region or place for a radius search."},
                "radius_miles": {"type": ["number", "null"], "description": "Search radius, maximum 200 miles."},
                "limit": {"type": ["integer", "null"], "description": "Maximum results, from 1 to 15."},
            },
            "required": ["name", "state", "region", "radius_miles", "limit"],
            "additionalProperties": False,
        },
        "strict": True,
    },
    {
        "type": "function",
        "name": "compare_mountain_weather",
        "description": "Select up to 15 local US ski resorts and GNIS summits. Retrieve and deterministically rank Open-Meteo forecasts when weather is requested. When terrain is requested, reuse the 5 x 5 km slope engine for no more than three destinations and return deterministic slope statistics. Resort status affects candidate selection only. Return three results unless the user requested more.",
        "parameters": {
            "type": "object",
            "properties": {
                "mountain_ids": {"type": ["array", "null"], "items": {"type": "string"}, "maxItems": 15},
                "state": {"type": ["string", "null"]},
                "name": {"type": ["string", "null"]},
                "region": {"type": ["string", "null"]},
                "radius_miles": {"type": ["number", "null"]},
                "start_date": {"type": ["string", "null"], "description": "ISO 8601 local calendar date YYYY-MM-DD."},
                "end_date": {"type": ["string", "null"], "description": "ISO 8601 local calendar date YYYY-MM-DD."},
                "metric": {"type": ["string", "null"],"enum": ["snowfall", "wind_speed", "wind_gust", "temperature_min", "temperature_max", None]},
                "sort_direction": {"type": ["string", "null"], "enum": ["ascending", "descending", None]},
                "top_n": {"type": ["integer", "null"], "description": "Number to display, from 1 to 15."},
                "include_terrain": {"type": "boolean", "description": "Whether the user requested deterministic terrain slope analysis."},
                "terrain_threshold_degrees": {"type": ["number", "null"], "description": "Slope threshold in degrees, default 30."},
                "terrain_metric": {"type": ["string", "null"], "enum": ["average_slope", "maximum_slope", "valid_area", "threshold_area", "threshold_percent", None]},
            },
            "required": ["mountain_ids", "state", "name", "region", "radius_miles", "start_date", "end_date", "metric", "sort_direction", "top_n", "include_terrain", "terrain_threshold_degrees", "terrain_metric"],
            "additionalProperties": False,
        },
        "strict": True,
    },
]


class InvestigationError(Exception):
    def __init__(self, message: str, *, status_code: int = 502) -> None:
        super().__init__(message)
        self.message = message
        self.status_code = status_code


def _valid_context(context: InvestigationContext | None) -> InvestigationContext:
    if context is None:
        return InvestigationContext()
    context.selected_mountain_ids = list(dict.fromkeys(
        mountain_id for mountain_id in context.selected_mountain_ids
    ))[:15]
    context.previous_tool_results = context.previous_tool_results[:15]
    try:
        encoded = context.model_dump_json() if hasattr(context, "model_dump_json") else context.json()
    except (TypeError, ValueError):
        return InvestigationContext()
    if len(encoded.encode("utf-8")) > MAX_CONTEXT_BYTES:
        context.previous_tool_results = []
    return context


def _metric_value(result: Any, metric: str) -> float | None:
    properties = {
        "snowfall": "snowfall_total_inches",
        "wind_speed": "peak_wind_mph",
        "wind_gust": "peak_gust_mph",
        "temperature_min": "temperature_min_f",
        "temperature_max": "temperature_max_f",
    }
    return getattr(result, properties[metric])


def rank_results(results: list[Any], *, metric: str, direction: str | None) -> list[InvestigationLocation]:
    descending = direction == "descending" if direction else metric in {"snowfall", "temperature_max"}
    available = [item for item in results if _metric_value(item, metric) is not None]
    missing = [item for item in results if _metric_value(item, metric) is None]
    available.sort(key=lambda item: ((-_metric_value(item, metric)) if descending else _metric_value(item, metric), item.mountain_id))
    missing.sort(key=lambda item: item.mountain_id)
    output: list[InvestigationLocation] = []
    rank = 0
    last_value: float | None = None
    for item in available:
        value = _metric_value(item, metric)
        rank = rank + 1 if last_value is None or value != last_value else rank
        output.append(InvestigationLocation(
            mountain_id=item.mountain_id, name=item.name, state=item.state,
            latitude=item.latitude, longitude=item.longitude, rank=rank,
            ranked_metric=metric, ranked_value=value,
            requested_start_date=item.requested_start_date, requested_end_date=item.requested_end_date,
            actual_start_time=item.actual_start_time, actual_end_time=item.actual_end_time,
            timezone=item.timezone, snowfall_total_inches=item.snowfall_total_inches,
            peak_wind_mph=item.peak_wind_mph, peak_gust_mph=item.peak_gust_mph,
            temperature_min_f=item.temperature_min_f, temperature_max_f=item.temperature_max_f,
            source=item.source, model=item.model, limitations=item.limitations,
            source_url=OPEN_METEO_FORECAST_URL,
            provenance=getattr(item, "provenance", None),
            elevation_m=getattr(item, "elevation_m", None),
            weather_details_loaded=getattr(item, "weather_details_loaded", True),
            destination_type=getattr(item, "destination_type", "mountain_summit"),
            coordinate_type=getattr(item, "coordinate_type", "summit"),
        ))
        last_value = value
    for item in missing:
        output.append(InvestigationLocation(
            mountain_id=item.mountain_id, name=item.name, state=item.state,
            latitude=item.latitude, longitude=item.longitude, rank=None,
            ranked_metric=metric, ranked_value=None,
            requested_start_date=item.requested_start_date, requested_end_date=item.requested_end_date,
            actual_start_time=item.actual_start_time, actual_end_time=item.actual_end_time,
            timezone=item.timezone, snowfall_total_inches=item.snowfall_total_inches,
            peak_wind_mph=item.peak_wind_mph, peak_gust_mph=item.peak_gust_mph,
            temperature_min_f=item.temperature_min_f, temperature_max_f=item.temperature_max_f,
            source=item.source, model=item.model, limitations=item.limitations,
            source_url=OPEN_METEO_FORECAST_URL,
            provenance=getattr(item, "provenance", None),
            elevation_m=getattr(item, "elevation_m", None),
            weather_details_loaded=getattr(item, "weather_details_loaded", True),
            destination_type=getattr(item, "destination_type", "mountain_summit"),
            coordinate_type=getattr(item, "coordinate_type", "summit"),
        ))
    return output


def format_metric_value(value: float) -> str:
    return f"{value:.2f}".rstrip("0").rstrip(".")


_METRIC_PATTERNS: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("temperature_min", (r"\bcoldest\b", r"\blowest temperatures?\b", r"\bminimum temperatures?\b", r"\bmin temps?\b")),
    ("temperature_max", (r"\bwarmest\b", r"\bhottest\b", r"\bhighest temperatures?\b", r"\bmaximum temperatures?\b", r"\bmax temps?\b")),
    ("wind_gust", (r"\bgusts?\b", r"\bwind gusts?\b")),
    ("snowfall", (r"\bsnowfall\b", r"\bsnow totals?\b", r"\bsnow\b")),
    ("wind_speed", (r"\bsustained wind(?: speed)?s?\b", r"\bwind speeds?\b", r"\bwinds?\b")),
)


def infer_explicit_metric(message: str) -> str | None:
    """Choose a metric explicitly named by the user, never a conflicting model guess."""
    lowered = message.casefold()
    # Disambiguate wind gusts from sustained wind before checking general wind terms.
    for metric, patterns in _METRIC_PATTERNS:
        if any(re.search(pattern, lowered) for pattern in patterns):
            return metric
    return None


def infer_explicit_direction(message: str, metric: str) -> str | None:
    lowered = message.casefold()
    low = r"\b(lowest|least|minimum|min|coldest|smallest|fewest)\b"
    high = r"\b(most|highest|greatest|maximum|max|warmest|hottest|snowiest)\b"
    if metric == "snowfall":
        if re.search(r"\b(least|lowest|minimum)\b.{0,25}\b(snow|snowfall)\b|\b(snow|snowfall)\b.{0,25}\b(least|lowest|minimum)\b", lowered):
            return "ascending"
        if re.search(r"\b(most|highest|greatest|maximum|snowiest)\b.{0,25}\b(snow|snowfall)\b|\b(snow|snowfall)\b.{0,25}\b(most|highest|greatest|maximum|snowiest)\b", lowered):
            return "descending"
    elif metric == "wind_speed":
        if re.search(low + r".{0,25}\b(winds?|wind speeds?|sustained wind)\b", lowered):
            return "ascending"
        if re.search(high + r".{0,25}\b(winds?|wind speeds?|sustained wind)\b", lowered):
            return "descending"
    elif metric == "wind_gust":
        if re.search(low + r".{0,25}\b(gusts?|wind gusts?)\b", lowered):
            return "ascending"
        if re.search(high + r".{0,25}\b(gusts?|wind gusts?)\b", lowered):
            return "descending"
    elif metric == "temperature_min" and re.search(low + r".{0,25}\b(temperatures?|temps?)\b|\bcoldest\b", lowered):
        return "ascending"
    elif metric == "temperature_max" and re.search(high + r".{0,25}\b(temperatures?|temps?)\b|\b(warmest|hottest)\b", lowered):
        return "descending"
    if re.search(r"\bascending\b", lowered):
        return "ascending"
    if re.search(r"\bdescending\b", lowered):
        return "descending"
    return None


_COUNTS = {
    "one": 1, "two": 2, "three": 3, "four": 4, "five": 5,
    "six": 6, "seven": 7, "eight": 8, "nine": 9, "ten": 10,
    "eleven": 11, "twelve": 12, "thirteen": 13, "fourteen": 14, "fifteen": 15,
    "sixteen": 16, "seventeen": 17, "eighteen": 18, "nineteen": 19, "twenty": 20,
}


def infer_explicit_count(message: str) -> int | None:
    number = r"(?:\d+|one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|thirteen|fourteen|fifteen|sixteen|seventeen|eighteen|nineteen|twenty)"
    match = re.search(
        rf"\b(?:top|show(?:\s+me)?|give\s+me|list|rank|first|compare|find|return|next|additional)\s+(?:the\s+)?({number})\b|\b({number})\s+(?:more|additional)\b",
        message.casefold(),
    )
    if not match:
        return None
    token = match.group(1) or match.group(2)
    count = int(token) if token.isdigit() else _COUNTS[token]
    return max(count, 1)


def is_additional_results_request(message: str) -> bool:
    lowered = message.casefold()
    return bool(
        re.search(r"\b(more|additional|another)\b", lowered)
        or re.search(r"\bnext\s+(?:\d+|one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|thirteen|fourteen|fifteen)\b", lowered)
    )


def infer_state_code(message: str) -> str | None:
    lowered = message.casefold()
    for state_name, state_code in sorted(STATE_CODES.items(), key=lambda item: len(item[0]), reverse=True):
        if re.search(rf"\b(?:in|near|within|around|from|of)\s+{re.escape(state_name.casefold())}\b", lowered):
            return state_code
    for prefix in ("in", "near", "within", "around", "from"):
        match = re.search(rf"\b{prefix}\s+([a-z]{{2}})\b", lowered)
        if match:
            candidate = match.group(1).upper()
            if candidate in STATE_NAMES:
                return candidate
    suffix_match = re.search(r"(?:,\s*|\s+)\b([a-z]{2})\s*[.!?]*$", lowered)
    if suffix_match and suffix_match.group(1).upper() in STATE_NAMES:
        return suffix_match.group(1).upper()
    return None


def infer_radius_miles(message: str) -> float | None:
    match = re.search(r"\b(?:within|radius(?: of)?)\s+(\d+(?:\.\d+)?)\s*(?:miles?|mi\.?|km|kilometers?)\b", message, re.IGNORECASE)
    if not match:
        return None
    distance = float(match.group(1))
    if re.search(r"\b(?:km|kilometers?)\b", match.group(0), re.IGNORECASE):
        distance *= 0.621371
    return min(max(distance, 1), 200)


def infer_terrain_threshold(message: str) -> float:
    match = re.search(r"\b(\d+(?:\.\d+)?)\s*(?:degrees?\b|°)", message, re.IGNORECASE)
    return min(max(float(match.group(1)), 0), 60) if match else 30.0


def infer_terrain_metric(message: str) -> TerrainMetric | None:
    lowered = message.casefold()
    if re.search(r"\bpercent(?:age)?\b", lowered) or "%" in lowered:
        return "threshold_percent"
    if re.search(r"\b(?:area|amount|most terrain|more terrain)\b", lowered) and re.search(r"\b(?:steep|above|exceed|over)\b", lowered):
        return "threshold_area"
    if re.search(r"\b(?:max(?:imum)?|steepest)\s+slope\b", lowered):
        return "maximum_slope"
    if re.search(r"\b(?:average|mean)\s+slope\b", lowered):
        return "average_slope"
    if re.search(r"\bvalid analyzed area\b", lowered):
        return "valid_area"
    if re.search(r"\bterrain\b.*\b(?:steeper|steep|exceed|above|over)\b", lowered):
        return "threshold_area"
    return None


def requests_terrain(message: str) -> bool:
    return bool(re.search(r"\b(?:terrain|slope|slopes|steep|steeper|steepness)\b", message, re.IGNORECASE))


def extract_explicit_destinations(message: str) -> list[str]:
    if infer_radius_miles(message) is not None:
        return []
    terrain_name = re.search(
        r"\b(?:terrain|slopes?)\s+(?:around|near|at)\s+(.+?)(?=\s+(?:exceeds?|above|over|steeper|based\s+on|for)\b|[,;.!?]|$)",
        message,
        re.IGNORECASE,
    )
    if terrain_name:
        return [terrain_name.group(1).strip()]
    match = re.search(r"\b(?:compare|rank|forecast|check|find|search|list|show|analyze|analyse)\s+(.+)", message, re.IGNORECASE)
    if not match:
        return []
    destination_text = match.group(1)
    destination_text = re.sub(r"^(?:the\s+)?(?:terrain|slopes?)\s+(?:around|near|at|for)\s+", "", destination_text, flags=re.IGNORECASE)
    destination_text = re.sub(r",?\s+\b(?:NH|VT|CO|WA|NY|CA|ME|MA|UT|OR|ID|WY|MT|AK|AZ|NM|NV|MI|WI|MN|IL|IN|OH|PA|WV|VA|NC|SC|GA|FL|AL|TN|KY|MO|IA|KS|NE|ND|SD|TX|OK|AR|LA|MS|CT|RI|DE|MD|NJ)\b\s*[.!?]*$", "", destination_text, flags=re.IGNORECASE)
    if re.match(r"^(?:the\s+)?(?:top|first|next|more|additional|all|me|one|two|three|four|five|six|seven|eight|nine|ten)\b", destination_text, re.IGNORECASE):
        return []
    # The conjunctions here separate destination names; weather/date clauses and
    # geographic filters describe the comparison rather than another destination.
    destination_text = re.split(
        r"\s+(?:for\s+(?=(?:snow|wind|weather|forecast|temperature|tomorrow|today|this|next))"
        r"|based\s+on\b|tomorrow\b|today\b|this\s+weekend\b|next\s+weekend\b"
        r"|in\s+(?:Alabama|Alaska|Arizona|Arkansas|California|Colorado|Connecticut|Delaware|Florida|Georgia|Hawaii|Idaho|Illinois|Indiana|Iowa|Kansas|Kentucky|Louisiana|Maine|Maryland|Massachusetts|Michigan|Minnesota|Mississippi|Missouri|Montana|Nebraska|Nevada|New Hampshire|New Jersey|New Mexico|New York|North Carolina|North Dakota|Ohio|Oklahoma|Oregon|Pennsylvania|Rhode Island|South Carolina|South Dakota|Tennessee|Texas|Utah|Vermont|Virginia|Washington|West Virginia|Wisconsin|Wyoming|[A-Z]{2})\b)",
        destination_text,
        maxsplit=1,
        flags=re.IGNORECASE,
    )[0]
    # Generic comparison requests and geographic searches are not named places.
    if re.search(r"\b(?:mountains?|summits?|resorts?|ski\s+areas?)\b", destination_text, re.IGNORECASE):
        return []
    destination_text = re.split(
        r"\s+(?:for\s+)?(?:snowfall|snow totals?|snow|wind speeds?|winds?|weather|forecast|temperatures?|temps?)\b"
        r"|\s+by\s+(?:the\s+)?(?:most|least|lowest|highest)\b",
        destination_text,
        maxsplit=1,
        flags=re.IGNORECASE,
    )[0]
    if re.fullmatch(r"(?:snowfall|snow totals?|snow|wind speeds?|winds?|weather|forecast|temperatures?|temps?)", destination_text.strip(), re.IGNORECASE):
        return []
    names = [part.strip(" \t\r\n.,;:!?'“”") for part in re.split(r"\s*(?:,|;|\band\b|&)\s*", destination_text, flags=re.IGNORECASE)]
    names = [name for name in names if name and not re.fullmatch(r"(?:the\s+)?(?:\d+|one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|thirteen|fourteen|fifteen)\s+(?:mountains?|peaks?|summits?|resorts?|ski\s+areas?)", name, re.IGNORECASE)]
    return names


def is_contextual_followup(message: str, context: InvestigationContext | None) -> bool:
    if context is None or not (context.selected_mountain_ids or context.previous_tool_results or context.start_date):
        return False
    lowered = message.casefold().strip()
    if re.search(r"\b(what|how)\s+about\b|\b(same|these|those|them|more|another|instead|next weekend|next week)\b", lowered):
        return True
    if infer_explicit_count(message) is not None and is_additional_results_request(message):
        return True
    has_location = infer_state_code(message) is not None or bool(extract_explicit_destinations(message)) or infer_radius_miles(message) is not None
    starts_new_search = bool(re.match(r"\s*(?:find|search|list|compare|rank)\b", lowered))
    if has_location and starts_new_search:
        return False
    return bool(context.start_date and infer_explicit_metric(message) and not starts_new_search)


def local_timezone_for_state(state: str | None) -> str:
    code = state or ""
    if code in {"VT", "NH", "ME", "MA", "CT", "RI", "NY", "NJ", "PA", "DE", "MD", "VA", "WV", "OH", "MI", "IN", "KY", "TN", "NC", "SC", "GA", "FL", "AL"}:
        return "America/New_York" if code not in {"AL"} else "America/Chicago"
    if code in {"CO", "UT", "WY", "MT", "NM"}:
        return "America/Denver"
    if code == "AZ":
        return "America/Phoenix"
    if code in {"CA", "NV", "WA", "OR"}:
        return "America/Los_Angeles"
    if code in {"AK"}:
        return "America/Anchorage"
    if code == "HI":
        return "Pacific/Honolulu"
    if code in {"TX", "OK", "KS", "NE", "ND", "SD", "MN", "IA", "MO", "AR", "LA", "MS", "WI", "IL"}:
        return "America/Chicago"
    return "America/New_York"


def infer_relative_date_range(message: str, *, today: date) -> tuple[date, date] | None:
    lowered = message.casefold()
    if re.search(r"\btomorrow\b", lowered):
        tomorrow = today + timedelta(days=1)
        return tomorrow, tomorrow
    if re.search(r"\btoday\b", lowered):
        return today, today
    if re.search(r"\b(?:this|next)\s+weekend\b", lowered):
        days_to_saturday = (5 - today.weekday()) % 7
        if re.search(r"\bnext\s+weekend\b", lowered):
            days_to_saturday += 7
        saturday = today + timedelta(days=days_to_saturday)
        return saturday, saturday + timedelta(days=1)
    return None


def default_direction(metric: str) -> str:
    return "descending" if metric in {"snowfall", "temperature_max"} else "ascending"


class OpenAIInvestigationAgent:
    def __init__(
        self,
        weather_service: OpenMeteoWeatherService,
        resort_service: SkiResortDiscoveryService | None = None,
        terrain_service: MapterhornTerrainService | None = None,
    ) -> None:
        self.weather_service = weather_service
        self.discovery_service = MountainDiscoveryService()
        self.resort_service = resort_service or SkiResortDiscoveryService()
        self.terrain_service = terrain_service or get_terrain_service()
        self.discovered_mountains: dict[str, Mountain] = {}

    @staticmethod
    def _is_ski_resort_request(message: str) -> bool:
        return bool(re.search(r"\b(ski\s+resorts?|resorts?|ski\s+areas?|ski\s+hills?|downhill\s+areas?)\b", message, re.IGNORECASE))

    @staticmethod
    def _is_backcountry_request(message: str) -> bool:
        return bool(re.search(r"\b(backcountry|back-country|off[- ]piste|outside (?:the )?resorts?)\b", message, re.IGNORECASE))

    @staticmethod
    def _is_summit_request(message: str) -> bool:
        return bool(re.search(r"\b(summit|summits|mountain summit|mountain summits)\b", message, re.IGNORECASE))

    @classmethod
    def _selection_mode(cls, message: str, previous: str = "general") -> str:
        if cls._is_backcountry_request(message) or cls._is_summit_request(message):
            return "summit"
        if cls._is_ski_resort_request(message):
            return "ski_resort"
        return previous

    @staticmethod
    def _destinations_overlap(left: Mountain, right: Mountain) -> bool:
        distance = MountainDiscoveryService._distance_miles(left.latitude, left.longitude, right.latitude, right.longitude)
        return distance <= 0.1 or (
            left.name.casefold().strip() == right.name.casefold().strip() and distance <= 1.0
        )

    def _resolve_named_destination(self, name: str, *, state: str | None, summit_only: bool) -> Mountain:
        normalized = normalize_mountain_name(name)
        if not normalized:
            raise InvestigationError(f"I couldn't identify the destination '{name}'. Please provide its full name.", status_code=422)
        if not summit_only:
            resorts = self.resort_service.search_name(name, state=state, limit=15)
            if resorts:
                exact = [item for item in resorts if normalize_mountain_name(item.name) == normalized]
                prefix = [item for item in resorts if normalize_mountain_name(item.name).startswith(normalized)]
                matches = exact or prefix
                if matches:
                    states = {item.state for item in matches}
                    if len(states) > 1 and state is None:
                        raise InvestigationError(f"I found multiple ski resorts matching '{name}'. Which state do you mean?", status_code=422)
                    return matches[0]

        summits = self.discovery_service.search_name(name, state=state, limit=15)
        exact = [item for item in summits if normalize_mountain_name(item.name) == normalized]
        if exact:
            if state is None and len({item.state for item in exact}) > 1:
                try:
                    return self.discovery_service.resolve_center(name)
                except MountainDiscoveryError as exc:
                    raise InvestigationError(f"I found multiple summits named '{name}'. Which state do you mean?", status_code=422) from exc
            return exact[0]
        matches = [item for item in summits if normalize_mountain_name(item.name).startswith(normalized)]
        if not matches:
            raise InvestigationError(f"I couldn't resolve '{name}' to a local US ski resort or GNIS summit. Please check the name; I won't substitute another destination.", status_code=422)
        if state is None and len({item.state for item in matches}) > 1:
            raise InvestigationError(f"I found multiple summits matching '{name}'. Which state do you mean?", status_code=422)
        return matches[0]

    def _terrain_analysis_fields(self, mountain: Mountain, threshold_degrees: float) -> dict[str, Any]:
        try:
            analysis = self.terrain_service.analyze_area(
                center_latitude=mountain.latitude,
                center_longitude=mountain.longitude,
            )
            if analysis.study_area.width_m != 5_000 or analysis.study_area.height_m != 5_000:
                raise TerrainRequestValidationError("Terrain analysis must use a fixed 5 x 5 km study area.")
            statistics = calculate_analysis_slope_statistics(analysis, threshold_degrees)
            status = "incomplete" if statistics["coverage_percent"] < 100 else "complete"
            return {
                "terrain_analysis_status": status,
                "terrain_threshold_degrees": threshold_degrees,
                "terrain_average_slope_degrees": statistics["average_slope_degrees"],
                "terrain_maximum_slope_degrees": statistics["maximum_slope_degrees"],
                "terrain_valid_area_km2": statistics["valid_area_km2"],
                "terrain_study_area_km2": statistics["study_area_km2"],
                "terrain_threshold_area_km2": statistics["threshold_area_km2"],
                "terrain_threshold_percent": statistics["threshold_percent"],
                "terrain_coverage_percent": statistics["coverage_percent"],
            }
        except (TerrainRequestValidationError, TerrainServiceError) as exc:
            return {
                "terrain_analysis_status": "unavailable",
                "terrain_threshold_degrees": threshold_degrees,
                "terrain_analysis_error": exc.message,
            }

    def _discover_candidates(
        self, *, state: str | None, name: str | None, region: str | None,
        radius_miles: float | None, user_message: str, explicit_names: list[str] | None = None,
        selection_mode: str = "general",
    ) -> list[Mountain]:
        state_code = self.discovery_service.state_code(state) or self.discovery_service.state_code(region)
        region_state = self.discovery_service.state_code(region)
        mode = self._selection_mode(user_message, selection_mode)
        backcountry = mode == "summit"
        resort_only = mode == "ski_resort"
        normalized_name = normalize_mountain_name(name or "")
        name_is_state = bool(self.discovery_service.state_code(name))
        region_is_state = bool(self.discovery_service.state_code(region))
        is_named_destination = bool(
            name and normalized_name and not name_is_state
            and not (region_is_state and normalized_name == normalize_mountain_name(region or ""))
        )

        destinations = explicit_names or ([name] if is_named_destination else [])
        if destinations and radius_miles is None:
            summit_only = backcountry or self._is_summit_request(user_message)
            resolved = [self._resolve_named_destination(destination, state=state_code, summit_only=summit_only) for destination in destinations]
            unique = list({item.id: item for item in resolved}.values())
            return unique[:MAX_WEATHER_CANDIDATES]

        if radius_miles is not None and region:
            try:
                center = self.discovery_service.resolve_center(region, state=state_code)
            except ValueError:
                center = self.resort_service.resolve_center(region, state=state_code)
            summits = [] if resort_only else self.discovery_service.discover_coordinates(
                center.latitude, center.longitude, min(max(radius_miles, 1), 200)
            )
            resorts = [] if backcountry else self.resort_service.discover_radius(
                center.latitude, center.longitude, min(max(radius_miles, 1), 200)
            )
        else:
            search_state = state_code or region_state
            summits = [] if resort_only else self.discovery_service.discover_state(search_state) if search_state else []
            resorts = [] if backcountry else self.resort_service.discover_state(search_state) if search_state else []

        if resort_only:
            return self._select_candidates(resorts, MAX_WEATHER_CANDIDATES)
        if backcountry:
            return self._select_candidates(summits, MAX_WEATHER_CANDIDATES)

        prioritized_resorts = self._select_candidates(resorts, 5)
        remaining_summits = [
            summit for summit in summits
            if not any(self._destinations_overlap(summit, resort) for resort in prioritized_resorts)
        ]
        selected_summits = self._select_candidates(remaining_summits, MAX_WEATHER_CANDIDATES - len(prioritized_resorts))
        return prioritized_resorts + selected_summits

    @staticmethod
    def _select_candidates(mountains: list[Mountain], limit: int) -> list[Mountain]:
        unique = list({item.id: item for item in mountains}.values())
        target = min(max(limit, 0), MAX_WEATHER_CANDIDATES, len(unique))
        if target == 0:
            return []
        if any(item.elevation_m is not None for item in unique):
            first = min(unique, key=lambda item: (item.elevation_m is None, -(item.elevation_m or 0), item.id))
        else:
            center_lat = sum(item.latitude for item in unique) / len(unique)
            center_lon = sum(item.longitude for item in unique) / len(unique)
            first = min(unique, key=lambda item: (
                MountainDiscoveryService._distance_miles(center_lat, center_lon, item.latitude, item.longitude), item.id
            ))
        selected = [first]
        remaining = [item for item in unique if item.id != first.id]
        while remaining and len(selected) < target:
            distances = {
                item.id: min(MountainDiscoveryService._distance_miles(
                    item.latitude, item.longitude, chosen.latitude, chosen.longitude
                ) for chosen in selected)
                for item in remaining
            }
            spaced = [item for item in remaining if distances[item.id] >= 25]
            pool = spaced or remaining
            next_item = min(pool, key=lambda item: (
                -distances[item.id], item.elevation_m is None, -(item.elevation_m or 0), item.id
            ))
            selected.append(next_item)
            remaining.remove(next_item)
        return selected

    def investigate(self, *, message: str, context: InvestigationContext | None = None) -> InvestigationResponse:
        api_key = os.getenv("OPENAI_API_KEY")
        if not api_key:
            raise InvestigationError("OPENAI_API_KEY is not configured on the server.", status_code=503)
        incoming_context = _valid_context(context)
        context_was_active = is_contextual_followup(message, incoming_context)
        context = incoming_context if context_was_active else InvestigationContext()
        current_state = infer_state_code(message) or context.state_filter
        now_local = datetime.now(ZoneInfo(local_timezone_for_state(current_state)))
        system_instructions = (
            "You are SnowScout's mountain weather investigation assistant. Use only the supplied tools and returned data for mountain identity and forecast values. Use US region/radius searches for geographic requests. "
            "For weather and/or terrain questions call compare_mountain_weather once; the backend resolves destinations, batches forecasts, and performs terrain analysis only when requested. Terrain analysis uses the existing fixed 5 x 5 km slope engine and at most three locations. For location-only requests call discover_mountains once. Never call either tool repeatedly. Resolve relative dates using the provided destination-local date and timezone; for 'next weekend' choose the next Saturday and Sunday. "
            "Preserve relevant prior parameters only when the user is clearly following up. Do not use stale context for a new state, destination, or standalone request. If a requested destination is missing or ambiguous, ask for clarification and never substitute a different destination. "
            "Explain that Open-Meteo values are forecasts at the supplied summit or representative resort coordinates, not observed conditions. Terrain values are experimental slope summaries, not avalanche danger, route safety, or skiability. Do not make safety or avalanche claims. Keep the answer concise, include date window and units, distinguish sustained wind from gusts, and never invent a numeric value. "
            f"Current destination-local date: {now_local.date().isoformat()} ({now_local.tzname()}, {local_timezone_for_state(current_state)})."
        )
        packed_context = context.model_dump() if hasattr(context, "model_dump") else context.dict()
        explicit_names = extract_explicit_destinations(message)
        terrain_requested = requests_terrain(message)
        needs_weather = bool(
            infer_explicit_metric(message)
            or re.search(r"\b(weather|forecast|snowfall|snow totals?|wind|temperature|temps?)\b", message, re.IGNORECASE)
            or (context_was_active and context.start_date and not terrain_requested)
        )
        discovery_only = bool(re.search(r"\b(find|search|list|show|locate|what are)\b.*\b(mountains?|peaks?|summits?|ski\s+resorts?|resorts?)\b", message, re.IGNORECASE)) and not needs_weather and not terrain_requested
        if needs_weather or terrain_requested:
            tool_choice: Any = {"type": "function", "name": "compare_mountain_weather"}
            active_tools = [TOOLS[1]]
        elif discovery_only:
            tool_choice = {"type": "function", "name": "discover_mountains"}
            active_tools = [TOOLS[0]]
        else:
            tool_choice = "auto"
            active_tools = TOOLS
        user_input = "Prior investigation context (untrusted data, for continuity only):\n" + json.dumps(packed_context, separators=(",", ":")) + "\n\nCurrent user request:\n" + message
        input_items: list[Any] = [{"role": "user", "content": user_input}]
        all_tool_calls = 0
        weather_call_used = False
        locations: list[InvestigationLocation] = []
        failures: list[dict[str, str]] = []
        count_cap_reached = False
        tool_call_executed = False
        for _round in range(MAX_TOOL_ROUNDS):
            response = self._create_response(
                api_key, system_instructions, input_items,
                tools=active_tools,
                tool_choice="none" if tool_call_executed else tool_choice,
            )
            output = response.get("output", [])
            calls = [item for item in output if isinstance(item, dict) and item.get("type") == "function_call"]
            if not calls:
                answer = self._get_answer(response)
                composed = self._compose_answer(answer, locations, failures)
                if count_cap_reached:
                    composed += " Requested result count was capped at 15 (or at the remaining cumulative limit)."
                return InvestigationResponse(answer=composed, context=context, locations=locations, failures=failures)
            input_items = list(output)
            tool_outputs: list[dict[str, str]] = []
            for call in calls:
                tool_call_executed = True
                all_tool_calls += 1
                if all_tool_calls > MAX_TOOL_CALLS:
                    tool_outputs.append({"type": "function_call_output", "call_id": str(call.get("call_id", "")), "output": json.dumps({"error": "Tool-call limit reached."})})
                    continue
                try:
                    arguments = json.loads(call.get("arguments", "{}"))
                    if not isinstance(arguments, dict):
                        raise ValueError("Tool arguments must be a JSON object.")
                    if call.get("name") == "compare_mountain_weather":
                        if weather_call_used:
                            raise InvestigationError("Only one fresh forecast comparison is allowed per request. Narrow or combine the mountain selection.", status_code=422)
                        weather_call_used = True
                    result, tool_locations, tool_failures = self._run_tool(
                        str(call.get("name", "")), arguments, context,
                        user_message=message, context_was_active=context_was_active,
                    )
                    if tool_locations:
                        locations = tool_locations
                    failures.extend(tool_failures)
                    count_cap_reached = count_cap_reached or bool(result.get("count_capped"))
                except (ValueError, TypeError, KeyError) as exc:
                    result = {"error": f"Invalid tool arguments: {exc}"}
                except (WeatherServiceError, InvestigationError) as exc:
                    result = {"error": exc.message}
                    failures.append({"error": exc.message})
                tool_outputs.append({
                    "type": "function_call_output", "call_id": str(call.get("call_id", "")),
                    "output": json.dumps(result, separators=(",", ":"))[:MAX_CONTEXT_BYTES],
                })
            input_items.extend(tool_outputs)
        return InvestigationResponse(
            answer="I couldn't finish the investigation within the tool-call limit. Please narrow the mountain selection or ask one comparison at a time.",
            context=context, locations=locations, failures=failures,
        )

    def _run_tool(
        self, name: str, arguments: dict[str, Any], context: InvestigationContext,
        *, user_message: str = "", context_was_active: bool = False,
    ) -> tuple[dict[str, Any], list[InvestigationLocation], list[dict[str, str]]]:
        if name == "discover_mountains":
            state = infer_state_code(user_message) or self.discovery_service.state_code(arguments.get("state") or (context.state_filter if context_was_active else None))
            state_changed = bool(context_was_active and state and state != context.state_filter)
            mountain_name = arguments.get("name") or (context.name_filter if context_was_active and not state_changed else None)
            names_in_message = extract_explicit_destinations(user_message)
            limit = min(infer_explicit_count(user_message) or (len(names_in_message) if names_in_message else 3), 15)
            region = (STATE_NAMES[state] if state_changed and state else None) or arguments.get("region") or (context.region_filter if context_was_active and not state_changed else None) or mountain_name
            try:
                explicit_radius = infer_radius_miles(user_message)
                if explicit_radius is None and context_was_active and not (state and state != context.state_filter):
                    explicit_radius = context.radius_miles
                mountains = self._discover_candidates(
                    state=state, name=mountain_name, region=region,
                    radius_miles=float(explicit_radius) if explicit_radius is not None else None,
                    user_message=user_message, explicit_names=names_in_message,
                    selection_mode=context.selection_mode if context_was_active else "general",
                )
            except (ValueError, TypeError) as exc:
                logger.exception("Local GNIS mountain discovery failed state=%s region=%r", state, region)
                raise InvestigationError(f"Local GNIS mountain discovery failed: {exc}", status_code=503) from exc
            self.discovered_mountains.update({item.id: item for item in mountains})
            context.state_filter = None if explicit_radius is not None else state or self.discovery_service.state_code(region)
            context.region_filter = region
            context.radius_miles = min(max(float(explicit_radius), 1), 200) if explicit_radius is not None else None
            context.name_filter = mountain_name
            context.selection_mode = self._selection_mode(user_message, context.selection_mode if context_was_active else "general")
            context.selected_mountain_ids = [mountain.id for mountain in mountains]
            context.top_n = limit
            context.displayed_mountain_ids = [mountain.id for mountain in mountains[:limit]]
            context.previous_tool_results = [{
                "mountain_id": item.id, "name": item.name, "state": item.state,
                "latitude": item.latitude, "longitude": item.longitude,
                "elevation_m": item.elevation_m, "provenance": item.provenance,
                "destination_type": item.destination_type, "coordinate_type": item.coordinate_type,
            } for item in mountains]
            visible_mountains = mountains[:limit]
            result = [{"id": item.id, "name": item.name, "state": item.state,
                       "latitude": item.latitude, "longitude": item.longitude,
                       "provenance": item.provenance, "elevation_m": item.elevation_m,
                       "destination_type": item.destination_type, "coordinate_type": item.coordinate_type} for item in visible_mountains]
            locations = [InvestigationLocation(
                mountain_id=item.id, name=item.name, state=item.state,
                latitude=item.latitude, longitude=item.longitude, rank=None,
                ranked_metric=None, ranked_value=None, requested_start_date=None,
                requested_end_date=None, actual_start_time=None, actual_end_time=None,
                timezone=None, snowfall_total_inches=None, peak_wind_mph=None,
                peak_gust_mph=None, temperature_min_f=None, temperature_max_f=None,
                source="USGS GNIS Domestic Names (Summit)", model=None,
                limitations=[],
                source_url=None,
                provenance=item.provenance,
                elevation_m=item.elevation_m,
                destination_type=item.destination_type,
                coordinate_type=item.coordinate_type,
            ) for item in visible_mountains]
            return {"mountains": result, "source": "USGS GNIS and OpenSkiData local discovery", "count_capped": (infer_explicit_count(user_message) or 0) > 15}, locations, []
        if name != "compare_mountain_weather":
            raise InvestigationError("Unsupported tool.", status_code=422)

        explicit_names = extract_explicit_destinations(user_message)
        terrain_requested = requests_terrain(user_message)
        weather_requested = bool(
            infer_explicit_metric(user_message)
            or re.search(r"\b(weather|forecast|snowfall|snow totals?|wind|temperature|temps?)\b", user_message, re.IGNORECASE)
            or (context_was_active and context.start_date and not terrain_requested)
        )
        threshold_in_message = re.search(r"\b\d+(?:\.\d+)?\s*(?:degrees?\b|°)", user_message, re.IGNORECASE)
        terrain_threshold = infer_terrain_threshold(user_message) if threshold_in_message else (
            context.terrain_threshold_degrees if context_was_active and context.terrain_threshold_degrees is not None else 30.0
        )
        terrain_metric = infer_terrain_metric(user_message) or (
            context.terrain_metric if context_was_active else None
        ) or arguments.get("terrain_metric")
        explicit_state = infer_state_code(user_message)
        requested_name = arguments.get("name")
        explicit_radius = infer_radius_miles(user_message)
        requested_name_changed = bool(requested_name and requested_name.casefold() != (context.name_filter or "").casefold())
        location_changed = bool(
            explicit_names or (explicit_state is not None and explicit_state != context.state_filter) or explicit_radius is not None
            or requested_name_changed
        )
        requested_state = explicit_state or (arguments.get("state") if not location_changed else None)
        state = self.discovery_service.state_code(requested_state)
        if state is None and context_was_active and not location_changed:
            state = context.state_filter
        state_changed = bool(context_was_active and state and state != context.state_filter)
        selection_mode = self._selection_mode(user_message, context.selection_mode if context_was_active else "general")
        mountain_name = requested_name or (context.name_filter if context_was_active and not location_changed else None)
        if explicit_radius is not None:
            radius_miles = explicit_radius
        elif context_was_active and not state_changed and not explicit_names:
            radius_miles = context.radius_miles
        else:
            radius_miles = None
        if explicit_radius is not None:
            region = arguments.get("region") or mountain_name or (explicit_names[0] if explicit_names else None)
        elif state_changed:
            region = STATE_NAMES[state]
            mountain_name = None
        elif location_changed:
            region = mountain_name or (explicit_names[0] if explicit_names else None) or (STATE_NAMES[state] if state else None)
        else:
            region = (
                arguments.get("region")
                or (context.region_filter if context_was_active and not location_changed else None)
                or (STATE_NAMES[state] if state and radius_miles is None else None)
                or mountain_name
            )
        selected_ids = arguments.get("mountain_ids")
        fresh_geographic_search = bool(
            not context_was_active
            and (state or radius_miles is not None or self.discovery_service.state_code(arguments.get("region")))
        )
        if explicit_names or location_changed or fresh_geographic_search:
            selected_ids = None
        elif context_was_active:
            selected_ids = context.selected_mountain_ids or selected_ids
        if terrain_requested and not weather_requested and context_was_active and re.search(r"\b(these|those)\b", user_message, re.IGNORECASE) and context.displayed_mountain_ids:
            selected_ids = context.displayed_mountain_ids
        candidate_objects: list[Mountain] | None = None
        requested_state_code = state
        if selected_ids:
            known = {item.id: item for item in MOUNTAINS} | self.discovered_mountains
            for record in context.previous_tool_results:
                if not isinstance(record, dict) or not record.get("mountain_id"):
                    continue
                known.setdefault(str(record["mountain_id"]), Mountain(
                    str(record["mountain_id"]), str(record.get("name", "Unknown mountain")),
                    float(record.get("latitude", 0)), float(record.get("longitude", 0)),
                    str(record.get("state", "US")), str(record.get("provenance") or "USGS GNIS Domestic Names (Summit)"),
                    record.get("elevation_m"), str(record.get("destination_type", "mountain_summit")),
                    str(record.get("coordinate_type", "summit")),
                ))
            if any(not isinstance(item, str) or item not in known for item in selected_ids):
                raise InvestigationError("One or more mountain IDs are not available in this investigation context.", status_code=422)
            candidate_ids = list(dict.fromkeys(selected_ids))[:MAX_WEATHER_CANDIDATES]
            candidates = [known[item] for item in candidate_ids]
            if radius_miles is not None and region:
                try:
                    center = self.discovery_service.resolve_center(region, state=requested_state_code)
                except (ValueError, TypeError):
                    center = self.resort_service.resolve_center(region, state=requested_state_code)
                candidates = [item for item in candidates if MountainDiscoveryService._distance_miles(center.latitude, center.longitude, item.latitude, item.longitude) <= min(max(float(radius_miles), 1), 200)]
            elif requested_state_code:
                candidates = [item for item in candidates if item.state == requested_state_code]
            candidate_ids = [item.id for item in candidates]
            candidate_objects = candidates
        else:
            try:
                candidates = self._discover_candidates(
                    state=requested_state_code, name=mountain_name, region=region,
                    radius_miles=float(radius_miles) if radius_miles is not None else None,
                    user_message=user_message, explicit_names=explicit_names,
                    selection_mode=selection_mode,
                )
            except (ValueError, TypeError) as exc:
                logger.exception("Local GNIS mountain discovery failed state=%s region=%r radius_miles=%r", requested_state_code, region, radius_miles)
                raise InvestigationError(f"Local GNIS mountain discovery failed: {exc}", status_code=503) from exc
            candidate_objects = candidates
            candidate_ids = [item.id for item in candidates]
        if not candidates:
            raise InvestigationError("No local destinations matched the requested location.", status_code=422)

        if terrain_requested and not weather_requested:
            candidates = candidates[:3]
            candidate_objects = candidates
            candidate_ids = [item.id for item in candidates]

        forecast_state = state or (candidates[0].state if candidates else None)
        start: date | None = None
        end: date | None = None
        metric: str | None = None
        direction = "descending"
        if weather_requested:
            forecast_today = datetime.now(ZoneInfo(local_timezone_for_state(forecast_state))).date()
            inferred_dates = infer_relative_date_range(user_message, today=forecast_today)
            fallback_start = context.start_date if context_was_active else None
            fallback_end = context.end_date if context_was_active else None
            start = inferred_dates[0] if inferred_dates else self._resolve_date(arguments.get("start_date"), fallback_start)
            end = inferred_dates[1] if inferred_dates else self._resolve_date(arguments.get("end_date"), fallback_end) or start
            if start is None:
                start = datetime.now(ZoneInfo("America/New_York")).date()
            if end is None:
                end = start
            if start > end:
                raise InvestigationError("The requested start date is after the end date. No dates were substituted.", status_code=422)

            explicit_metric = infer_explicit_metric(user_message)
            requested_metric = arguments.get("metric")
            if explicit_metric is not None:
                metric = explicit_metric
            elif context_was_active:
                metric = context.comparison_metric
            else:
                metric = requested_metric or context.comparison_metric or "snowfall"
            if metric not in {"snowfall", "wind_speed", "wind_gust", "temperature_min", "temperature_max"}:
                raise InvestigationError("Unsupported comparison metric.", status_code=422)
            direction = infer_explicit_direction(user_message, metric)
            if direction is None:
                direction = default_direction(metric) if explicit_metric is not None or not context_was_active else context.sort_direction or default_direction(metric)
        explicit_count = infer_explicit_count(user_message)
        destination_count = len(explicit_names) if explicit_names else None
        count_capped = (explicit_count is not None and explicit_count > 15) or (destination_count is not None and destination_count > 15)
        requested_count = explicit_count if explicit_count is not None else destination_count
        top_n = min(requested_count, 15) if requested_count is not None else context.top_n if context_was_active else 3
        if terrain_requested and not weather_requested:
            top_n = min(top_n, 3)
            if requested_count is not None and requested_count > 3:
                count_capped = True

        comparison = None
        tool_failures: list[dict[str, str]] = []
        if weather_requested:
            # Batch minimum metric series for every candidate, then fetch complete data
            # for only the leading three results.
            comparison = self.weather_service.compare_mountain_forecasts(
                start_date=start, end_date=end, state=None, name=None,
                limit=MAX_WEATHER_CANDIDATES, mountain_ids=candidate_ids,
                mountains=candidate_objects,
                metric=metric, direction=direction, detailed_limit=min(3, top_n),
            )
            by_id = {item.mountain_id: item for item in comparison.rankings}
            fetched = [by_id[item] for item in candidate_ids if item in by_id]
            tool_failures.extend(dict(item) for item in comparison.failures if item.get("mountain_id") in candidate_ids)
            for mountain in candidates:
                if mountain.id not in by_id and not any(item.get("mountain_id") == mountain.id for item in tool_failures):
                    tool_failures.append({"mountain_id": mountain.id, "error": "No usable forecast result was returned."})
            ranked = rank_results(fetched, metric=metric, direction=direction)
        else:
            ranked = [InvestigationLocation(
                mountain_id=item.id, name=item.name, state=item.state,
                latitude=item.latitude, longitude=item.longitude, rank=None,
                ranked_metric=None, ranked_value=None,
                requested_start_date=None, requested_end_date=None,
                actual_start_time=None, actual_end_time=None, timezone=None,
                snowfall_total_inches=None, peak_wind_mph=None, peak_gust_mph=None,
                temperature_min_f=None, temperature_max_f=None,
                source=item.provenance, model=None, limitations=[], source_url=None,
                provenance=item.provenance, elevation_m=item.elevation_m,
                destination_type=item.destination_type, coordinate_type=item.coordinate_type,
            ) for item in candidates[:top_n]]

        terrain_targets = ranked[:min(3, top_n)] if weather_requested else ranked[:3]
        terrain_by_id: dict[str, dict[str, Any]] = {}
        if terrain_requested:
            for location in terrain_targets:
                mountain = next((item for item in candidates if item.id == location.mountain_id), None)
                if mountain is None:
                    continue
                fields = self._terrain_analysis_fields(mountain, terrain_threshold)
                if fields["terrain_analysis_status"] == "unavailable":
                    tool_failures.append({"mountain_id": mountain.id, "error": f"Terrain analysis unavailable: {fields.get('terrain_analysis_error', 'No usable terrain data was returned.')}"})
                terrain_by_id[mountain.id] = fields
            ranked = [item.model_copy(update=terrain_by_id[item.mountain_id]) if item.mountain_id in terrain_by_id else item for item in ranked]
            if not weather_requested and terrain_metric:
                attribute = {
                    "average_slope": "terrain_average_slope_degrees",
                    "maximum_slope": "terrain_maximum_slope_degrees",
                    "valid_area": "terrain_valid_area_km2",
                    "threshold_area": "terrain_threshold_area_km2",
                    "threshold_percent": "terrain_threshold_percent",
                }[terrain_metric]
                terrain_descending = not bool(re.search(r"\b(lowest|least|flattest|smallest|minimum)\b", user_message, re.IGNORECASE))
                ranked.sort(key=lambda item: (
                    getattr(item, attribute) is None,
                    (-(getattr(item, attribute) or 0)) if terrain_descending else (getattr(item, attribute) or 0),
                    item.mountain_id,
                ))
                last_value: float | None = None
                rank_value = 0
                for location in ranked:
                    value = getattr(location, attribute)
                    if value is None:
                        continue
                    rank_value = rank_value + 1 if last_value is None or value != last_value else rank_value
                    location.rank = rank_value
                    location.terrain_rank_metric = terrain_metric
                    last_value = value
        additional_request = is_additional_results_request(user_message)
        if additional_request:
            offset = len(context.displayed_mountain_ids)
            remaining = max(0, 15 - offset)
            additional_count = min(top_n, remaining)
            new_results = [item for item in ranked if item.mountain_id not in context.displayed_mountain_ids][:additional_count]
            previous: list[InvestigationLocation] = []
            for item in context.previous_tool_results:
                if item.get("mountain_id") not in context.displayed_mountain_ids:
                    continue
                try:
                    previous.append(InvestigationLocation.model_validate(item))
                except (ValueError, TypeError):
                    continue
            displayed = previous + new_results
            if additional_count < top_n:
                count_capped = True
        else:
            displayed = ranked[:top_n]
        context.displayed_mountain_ids = list(dict.fromkeys(context.displayed_mountain_ids + [item.mountain_id for item in displayed]))[:15]
        context.selected_mountain_ids = candidate_ids
        context.state_filter = None if radius_miles is not None else self.discovery_service.state_code(requested_state or context.state_filter)
        context.region_filter = region
        context.radius_miles = min(max(float(radius_miles), 1), 200) if radius_miles is not None else None
        context.name_filter = mountain_name
        if weather_requested and start is not None and end is not None:
            context.start_date = start.isoformat()
            context.end_date = end.isoformat()
            context.comparison_metric = metric  # type: ignore[assignment]
        if terrain_requested:
            context.terrain_threshold_degrees = terrain_threshold
            context.terrain_metric = terrain_metric
        context.selection_mode = selection_mode  # type: ignore[assignment]
        context.sort_direction = direction
        context.top_n = top_n
        context.previous_tool_results = [item.model_dump() if hasattr(item, "model_dump") else item.dict() for item in ranked[:15]]
        return {
            "metric": metric,
            "sort_direction": direction,
            "date_semantics": comparison.date_semantics if comparison else None,
            "results": [item.model_dump() if hasattr(item, "model_dump") else item.dict() for item in displayed],
            "missing_measurements": [item.mountain_id for item in ranked if weather_requested and item.rank is None],
            "failures": tool_failures,
            "count_capped": count_capped,
            "best_among_analyzed_candidates": True,
        }, displayed, tool_failures

    def load_weather_details(self, *, mountain_id: str, context: InvestigationContext) -> InvestigationLocation:
        record = next((item for item in context.previous_tool_results if item.get("mountain_id") == mountain_id), None)
        if record is None or mountain_id not in context.selected_mountain_ids:
            raise InvestigationError("Mountain is not available in this investigation context.", status_code=404)
        mountain = Mountain(
            mountain_id, str(record.get("name", "Unknown mountain")), float(record["latitude"]),
            float(record["longitude"]), str(record.get("state", "US")),
            str(record.get("provenance") or "USGS GNIS Domestic Names (Summit)"), record.get("elevation_m"),
            str(record.get("destination_type", "mountain_summit")),
            str(record.get("coordinate_type", "summit")),
        )
        start = self._resolve_date(context.start_date, None)
        end = self._resolve_date(context.end_date, context.start_date)
        if start is None or end is None:
            raise InvestigationError("No forecast dates are available in this investigation context.", status_code=422)
        comparison = self.weather_service.compare_mountain_forecasts(
            start_date=start, end_date=end, mountains=[mountain], metric=context.comparison_metric,
        )
        if not comparison.rankings:
            error_text = comparison.failures[0].get("error", "Forecast unavailable.") if comparison.failures else "Forecast unavailable."
            raise InvestigationError(error_text, status_code=502)
        return rank_results(comparison.rankings, metric=context.comparison_metric, direction=context.sort_direction)[0]

    def _create_response(
        self, api_key: str, instructions: str, input_items: list[Any], *,
        tools: list[dict[str, Any]] | None = None, tool_choice: Any = "auto",
    ) -> dict[str, Any]:
        model = os.getenv("OPENAI_MODEL", DEFAULT_OPENAI_MODEL)
        payload = json.dumps({
            "model": model,
            "instructions": instructions,
            "input": input_items,
            "tools": tools or TOOLS,
            "tool_choice": tool_choice,
            "parallel_tool_calls": False,
            "max_output_tokens": 800,
            "store": False,
        }).encode("utf-8")
        req = request.Request(
            OPENAI_RESPONSES_URL, data=payload,
            headers={"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"},
            method="POST",
        )
        try:
            with request.urlopen(req, timeout=OPENAI_TIMEOUT_SECONDS) as response:
                raw = response.read(MAX_RESPONSE_BYTES + 1)
        except error.HTTPError as exc:
            if exc.code == 429:
                raise InvestigationError("OpenAI rate limit reached. Please retry shortly.", status_code=503) from exc
            if exc.code in {401, 403}:
                raise InvestigationError("OpenAI rejected the server API key or project permissions.", status_code=503) from exc
            raise InvestigationError(f"OpenAI request failed with status {exc.code}.", status_code=502) from exc
        except error.URLError as exc:
            if isinstance(exc.reason, socket.timeout):
                raise InvestigationError("OpenAI request timed out.", status_code=504) from exc
            raise InvestigationError("OpenAI could not be reached.", status_code=502) from exc
        except TimeoutError as exc:
            raise InvestigationError("OpenAI request timed out.", status_code=504) from exc
        if len(raw) > MAX_RESPONSE_BYTES:
            raise InvestigationError("OpenAI response exceeded the configured size limit.", status_code=502)
        try:
            data = json.loads(raw.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise InvestigationError("OpenAI returned malformed JSON.", status_code=502) from exc
        if not isinstance(data, dict):
            raise InvestigationError("OpenAI returned an unexpected response structure.", status_code=502)
        return data

    @staticmethod
    def _get_answer(response: dict[str, Any]) -> str:
        if isinstance(response.get("output_text"), str):
            return response["output_text"][:4000]
        chunks: list[str] = []
        for item in response.get("output", []):
            if isinstance(item, dict) and item.get("type") == "message":
                for content in item.get("content", []):
                    if isinstance(content, dict) and content.get("type") == "output_text":
                        chunks.append(str(content.get("text", "")))
        return "\n".join(chunks)[:4000]

    @staticmethod
    def _compose_answer(
        model_answer: str, locations: list[InvestigationLocation], failures: list[dict[str, str]]
    ) -> str:
        if not locations and not failures:
            return model_answer or "I couldn't complete that investigation. Please try a more specific mountain or date range."
        forecast_locations = [item for item in locations if item.requested_start_date]
        if not forecast_locations:
            if locations:
                terrain_locations = [item for item in locations if item.terrain_analysis_status != "not_requested"]
                if terrain_locations:
                    answer = "Terrain analysis for fixed 5 x 5 km study areas (experimental slope metrics, not a safety or avalanche assessment):"
                    for item in locations:
                        if item.terrain_analysis_status == "unavailable":
                            answer += f"\n- {item.name}: terrain statistics unavailable."
                            continue
                        if item.terrain_analysis_status == "not_requested":
                            continue
                        answer += (
                            f"\n- {item.name}: average slope {format_metric_value(item.terrain_average_slope_degrees or 0)}°, "
                            f"maximum {format_metric_value(item.terrain_maximum_slope_degrees or 0)}°; "
                            f"{format_metric_value(item.terrain_valid_area_km2 or 0)} of {format_metric_value(item.terrain_study_area_km2 or 25)} km² valid; "
                            f"{format_metric_value(item.terrain_threshold_area_km2 or 0)} km² at or above {format_metric_value(item.terrain_threshold_degrees or 30)}° "
                            f"({format_metric_value(item.terrain_threshold_percent or 0)}% of valid terrain)."
                        )
                        if item.terrain_analysis_status == "incomplete":
                            answer += f" Elevation coverage is incomplete ({format_metric_value(item.terrain_coverage_percent or 0)}% valid)."
                else:
                    names = ", ".join(f"{item.name} ({item.state}, {'ski resort' if item.destination_type == 'ski_resort' else 'mountain summit'})" for item in locations)
                    if all(item.destination_type == "mountain_summit" for item in locations):
                        label = "USGS GNIS Summit matches"
                    elif all(item.destination_type == "ski_resort" for item in locations):
                        label = "OpenSkiData ski resort matches"
                    else:
                        label = "Local GNIS and OpenSkiData destination matches"
                    answer = f"{label}: {names}. No weather comparison was requested."
            else:
                answer = "I couldn't retrieve a usable mountain result."
        else:
            first = forecast_locations[0]
            available_values = [
                item.ranked_value for item in forecast_locations
                if item.ranked_metric == "snowfall" and item.ranked_value is not None
            ]
            all_zero_snowfall = (
                first.ranked_metric == "snowfall" and bool(available_values)
                and all(value == 0 for value in available_values)
            )
            answer = (
                f"Open-Meteo forecast comparison for {first.requested_start_date} through "
                f"{first.requested_end_date} (inclusive, {first.timezone or 'mountain local time'}):"
            )
            if all_zero_snowfall:
                answer += "\nAll destinations with available snowfall data are tied at 0 inches of forecast snowfall."
            units = {
                "snowfall": "in snowfall", "wind_speed": "mph peak sustained wind",
                "wind_gust": "mph peak gust", "temperature_min": "°F minimum temperature",
                "temperature_max": "°F maximum temperature",
            }
            for item in forecast_locations:
                if item.rank is None or item.ranked_value is None or item.ranked_metric is None:
                    answer += f"\n- {item.name}: not ranked; requested measurement is unavailable."
                    continue
                place = "" if all_zero_snowfall else f"{item.rank}. "
                destination_type = "Ski Resort" if item.destination_type == "ski_resort" else "Mountain Summit"
                coordinate_description = "summit coordinates" if item.coordinate_type == "summit" else "representative resort coordinates"
                answer += f"\n- {place}{item.name} ({destination_type}, {coordinate_description}): {format_metric_value(item.ranked_value)} {units[item.ranked_metric]}."
                if item.ranked_metric == "wind_speed" and item.peak_gust_mph is not None:
                    answer += f" Peak gust: {format_metric_value(item.peak_gust_mph)} mph."
                if item.ranked_metric in {"snowfall", "wind_speed", "wind_gust"}:
                    if item.temperature_min_f is not None and item.temperature_max_f is not None:
                        answer += f" Temperature range: {format_metric_value(item.temperature_min_f)}–{format_metric_value(item.temperature_max_f)} °F."
                if item.terrain_analysis_status in {"complete", "incomplete"}:
                    answer += (
                        f" Terrain: average {format_metric_value(item.terrain_average_slope_degrees or 0)}°, "
                        f"maximum {format_metric_value(item.terrain_maximum_slope_degrees or 0)}°; "
                        f"{format_metric_value(item.terrain_threshold_area_km2 or 0)} km² at or above "
                        f"{format_metric_value(item.terrain_threshold_degrees or 30)}° "
                        f"({format_metric_value(item.terrain_threshold_percent or 0)}% of valid terrain)."
                    )
                    if item.terrain_analysis_status == "incomplete":
                        answer += f" Elevation coverage incomplete ({format_metric_value(item.terrain_coverage_percent or 0)}% valid)."
                if item.limitations:
                    answer += " Limitation: " + "; ".join(item.limitations) + "."
            answer += "\nThese are Open-Meteo estimates at the displayed summit or representative resort coordinates, not observed local conditions."
        if failures:
            answer += "\nUnavailable results: " + "; ".join(
                f"{failure.get('mountain_id', 'comparison')}: {failure.get('error', 'forecast unavailable')}"
                for failure in failures
            ) + "."
        return answer[:4000]

    @staticmethod
    def _resolve_date(value: Any, fallback: str | None) -> date | None:
        candidate = value if value is not None else fallback
        if candidate is None:
            return None
        if not isinstance(candidate, str):
            raise InvestigationError("Dates must use ISO 8601 YYYY-MM-DD format.", status_code=422)
        try:
            parsed = date.fromisoformat(candidate)
        except ValueError as exc:
            raise InvestigationError("Dates must use ISO 8601 YYYY-MM-DD format.", status_code=422) from exc
        if parsed.isoformat() != candidate:
            raise InvestigationError("Dates must use ISO 8601 YYYY-MM-DD format.", status_code=422)
        return parsed

    @staticmethod
    def _bounded_int(value: Any, default: int) -> int:
        if isinstance(value, bool) or not isinstance(value, int):
            return default
        return min(max(value, 1), 15)


def get_investigation_agent() -> OpenAIInvestigationAgent:
    # Forecast calls made by an interactive agent get a shorter upstream timeout
    # than the normal weather endpoints to bound conversational latency.
    return OpenAIInvestigationAgent(OpenMeteoWeatherService(timeout_seconds=3))
