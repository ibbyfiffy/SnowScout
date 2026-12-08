from __future__ import annotations

import json
import logging
import os
import re
import socket
from dataclasses import dataclass, field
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
from .avalanche_service import (
    AvalancheOrgService,
    AvalancheServiceError,
    get_avalanche_service,
    match_avalanche_forecasts,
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
        "description": "Select up to 15 local US ski resorts and GNIS summits. Retrieve and deterministically rank Open-Meteo forecasts when weather is requested. When terrain is requested, reuse the 5 x 5 km slope engine for no more than three destinations and return deterministic slope statistics. When avalanche information is requested, reuse the cached official Avalanche.org forecast dataset once and match returned destinations by geographic forecast zone. Resort status affects candidate selection only. Return three results unless the user requested more.",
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
                "include_avalanche": {"type": "boolean", "description": "Whether the user requested official avalanche bulletin information."},
                "terrain_threshold_degrees": {"type": ["number", "null"], "description": "Slope threshold in degrees, default 30."},
                "terrain_metric": {"type": ["string", "null"], "enum": ["average_slope", "maximum_slope", "valid_area", "threshold_area", "threshold_percent", None]},
            },
            "required": ["mountain_ids", "state", "name", "region", "radius_miles", "start_date", "end_date", "metric", "sort_direction", "top_n", "include_terrain", "include_avalanche", "terrain_threshold_degrees", "terrain_metric"],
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


@dataclass
class StructuredIntent:
    intent: str = "general_knowledge"
    destination_names: list[str] = field(default_factory=list)
    state: str | None = None
    region: str | None = None
    radius_miles: float | None = None
    requested_data_types: list[str] = field(default_factory=list)
    requested_result_count: int | None = None
    ranking_metric: str | None = None
    sort_direction: str | None = None
    time_reference: str | None = None
    use_map_location: bool = False
    direct_response: str | None = None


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
            precipitation_total_inches=getattr(item, "precipitation_total_inches", None),
            peak_wind_mph=item.peak_wind_mph, peak_gust_mph=item.peak_gust_mph,
            temperature_min_f=item.temperature_min_f, temperature_max_f=item.temperature_max_f,
            daily_weather=getattr(item, "daily_weather", []),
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
            precipitation_total_inches=getattr(item, "precipitation_total_inches", None),
            peak_wind_mph=item.peak_wind_mph, peak_gust_mph=item.peak_gust_mph,
            temperature_min_f=item.temperature_min_f, temperature_max_f=item.temperature_max_f,
            daily_weather=getattr(item, "daily_weather", []),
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


def markdown_escape(value: str) -> str:
    return value.replace("|", "\\|")


def markdown_link(label: str, url: str | None) -> str:
    if not url:
        return label
    return f"[{label}]({url})"


def detail_requested(message: str) -> bool:
    return bool(re.search(
        r"\b(explain|details?|detailed|why|walk me through|step by step|break(?:\s+it)?\s+down|expand|more detail|tell me more)\b",
        message,
        re.IGNORECASE,
    ))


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


def requests_avalanche(message: str) -> bool:
    return bool(re.search(r"\b(?:avalanche|bulletins?|slide danger|danger rating|danger level)\b", message, re.IGNORECASE))


def infer_avalanche_direction(message: str) -> str:
    lowered = message.casefold()
    if re.search(r"\b(lowest|least|minimum|lower)\b.{0,20}\b(avalanche|danger)\b|\b(flattest|safest)\b", lowered):
        return "ascending"
    return "descending"


_GENERIC_DESTINATION_TOKENS = {
    "the", "weather", "terrain", "avalanche", "condition", "conditions", "forecast", "forecasts",
    "snow", "snowfall", "wind", "winds", "temperature", "temperatures", "temp", "temps",
    "slope", "slopes", "angle", "analysis", "data", "current", "selected", "requested",
    "mountain", "mountains", "peak", "peaks", "summit", "summits", "resort", "resorts",
    "these", "those", "their", "them", "top", "result", "results", "date", "dates",
    "instead", "weekend", "week", "location", "locations", "one", "two", "three", "four", "five",
    "six", "seven", "eight", "nine", "ten", "eleven", "twelve", "thirteen", "fourteen", "fifteen",
    "more", "another", "me", "my", "our",
}
_STATE_NAME_PATTERN = "|".join(sorted((re.escape(name) for name in STATE_CODES), key=len, reverse=True))
_STATE_CODE_PATTERN = "|".join(sorted((re.escape(code) for code in STATE_NAMES), key=len, reverse=True))
_STATE_PATTERN = rf"(?:{_STATE_NAME_PATTERN}|{_STATE_CODE_PATTERN})"


def clean_destination_candidate(value: str) -> str:
    cleaned = value.strip(" \t\r\n,.;:!?\"'")
    cleaned = re.sub(r"^(?:the\s+)?(?:weather|terrain|avalanche)\s*,\s*", "", cleaned, flags=re.IGNORECASE)
    cleaned = re.sub(r"^(?:the\s+)?(?:weather|terrain|avalanche|conditions?|slope|slopes?|angle)\s+(?:at|near|around|for)\s+", "", cleaned, flags=re.IGNORECASE)
    cleaned = re.sub(rf",\s*({_STATE_PATTERN})\s*$", "", cleaned, flags=re.IGNORECASE)
    cleaned = re.sub(rf"\s+in\s+({_STATE_PATTERN})\s*$", "", cleaned, flags=re.IGNORECASE)
    cleaned = re.sub(rf"\s+({_STATE_CODE_PATTERN})\s*$", "", cleaned, flags=re.IGNORECASE)
    cleaned = re.split(
        r"\s+(?:this\s+weekend|next\s+weekend|today|tomorrow|tonight|this\s+week|next\s+week|based\s+on|showing|during)\b",
        cleaned,
        maxsplit=1,
        flags=re.IGNORECASE,
    )[0]
    cleaned = re.split(
        r"\s+(?:for\s+)?(?:snowfall|snow totals?|snow|wind speeds?|winds?|weather|forecast|temperatures?|temps?|terrain|avalanche|conditions?|exceeds?|above|below|under|over|steeper(?:\s+than)?)\b",
        cleaned,
        maxsplit=1,
        flags=re.IGNORECASE,
    )[0]
    cleaned = re.sub(r"\s+in$", "", cleaned, flags=re.IGNORECASE)
    cleaned = re.sub(r"\s+at$", "", cleaned, flags=re.IGNORECASE)
    return cleaned.strip(" \t\r\n,.;:!?\"'")


def is_valid_destination_name(value: str) -> bool:
    cleaned = clean_destination_candidate(value)
    normalized = normalize_mountain_name(cleaned)
    if not normalized:
        return False
    if cleaned.upper() in STATE_NAMES or cleaned.title() in STATE_CODES:
        return False
    tokens = normalized.split()
    if not tokens:
        return False
    if normalized in _GENERIC_DESTINATION_TOKENS:
        return False
    if all(token in _GENERIC_DESTINATION_TOKENS for token in tokens):
        return False
    if normalized in {"mount", "mt"}:
        return False
    return True


def looks_like_summit_name(value: str) -> bool:
    normalized = normalize_mountain_name(value)
    return normalized.startswith("mount ") or bool(re.search(r"\b(?:peak|summit|ridge|butte)\b", normalized))


def extract_destination_from_location_phrase(message: str) -> list[str]:
    search_text = re.sub(r"Mt\.\s+", "Mt ", message, flags=re.IGNORECASE)
    match = re.search(
        r"\b(?:at|near|around)\s+(.+?)(?=(?:\s+(?:this\s+weekend|next\s+weekend|today|tomorrow|tonight|during|based\s+on|exceeds?|above|below|under|over|steeper(?:\s+than)?)\b)|[.?!]|$)",
        search_text,
        re.IGNORECASE,
    )
    if not match:
        return []
    candidate = clean_destination_candidate(match.group(1))
    return [candidate] if is_valid_destination_name(candidate) else []


def extract_destinations_from_compare_phrase(message: str) -> list[str]:
    match = re.search(r"\bcompare\s+(.+)", message, re.IGNORECASE)
    if not match:
        return []
    destination_text = re.sub(
        r"^(?:snowfall|snow totals?|snow|wind speeds?|winds?|weather|forecast|temperatures?|temps?)\s+at\s+",
        "",
        match.group(1),
        flags=re.IGNORECASE,
    )
    destination_text = re.split(
        r"\s+(?:for\s+(?:snowfall|snow totals?|snow|wind speeds?|winds?|weather|forecast|temperatures?|temps?|terrain|avalanche)"
        r"|based\s+on|this\s+weekend|next\s+weekend|today|tomorrow|tonight|by\s+(?:the\s+)?(?:most|least|lowest|highest))\b",
        destination_text,
        maxsplit=1,
        flags=re.IGNORECASE,
    )[0]
    destination_text = re.sub(rf"\s+in\s+({_STATE_PATTERN})\s*$", "", destination_text, flags=re.IGNORECASE)
    names = [clean_destination_candidate(part) for part in re.split(r"\s*(?:,|;|\band\b|&)\s*", destination_text, flags=re.IGNORECASE)]
    return [name for name in names if is_valid_destination_name(name)]


def extract_fallback_destination_names(message: str) -> list[str]:
    match = re.search(r"\b(?:analyze|analyse|check|forecast|find|search|list|show|investigate)\s+(.+)", message, re.IGNORECASE)
    if not match:
        return []
    destination_text = match.group(1)
    if re.search(r"\b(?:mountains?|summits?|resorts?|ski\s+areas?)\b", destination_text, re.IGNORECASE):
        return []
    destination_text = re.split(
        r"\s+(?:for\s+(?:snowfall|snow totals?|snow|wind speeds?|winds?|weather|forecast|temperatures?|temps?|terrain|avalanche|conditions?)"
        r"|with\s+the\s+(?:most|least|lowest|highest)|this\s+weekend|next\s+weekend|today|tomorrow)\b",
        destination_text,
        maxsplit=1,
        flags=re.IGNORECASE,
    )[0]
    names = [clean_destination_candidate(part) for part in re.split(r"\s*(?:,|;|\band\b|&)\s*", destination_text, flags=re.IGNORECASE)]
    return [name for name in names if is_valid_destination_name(name)]


def extract_explicit_destinations(message: str) -> list[str]:
    if infer_radius_miles(message) is not None:
        return []
    compare_names = extract_destinations_from_compare_phrase(message)
    if compare_names:
        return compare_names
    location_names = extract_destination_from_location_phrase(message)
    if location_names:
        return location_names
    return extract_fallback_destination_names(message)

def is_general_slope_angle_question(message: str) -> bool:
    return bool(re.fullmatch(r"\s*what\s+is\s+(?:a\s+)?slope angle\s*[?]?\s*", message, re.IGNORECASE))


def is_specific_slope_angle_question(message: str) -> bool:
    return bool(re.fullmatch(r"\s*(?:what's|what is)\s+the\s+slope angle\s*[?]?\s*", message, re.IGNORECASE))


def slope_angle_education_response() -> str:
    return (
        "## Slope Angle\n"
        "Slope angle is the steepness of terrain measured in degrees above horizontal. "
        "A slope of **0 degrees** is flat, and larger numbers mean steeper terrain.\n\n"
        "## Notes\n"
        "- Slope angle is one terrain factor; it is not a safety assessment by itself.\n"
        "- Weather, snow structure, aspect, and official avalanche information still matter.\n"
        "- If you want, I can analyze a specific mountain or location."
    )


def slope_angle_clarification_response() -> str:
    return (
        "## Clarification\n"
        "- I can calculate slope for a specific mountain or location, but I need the place first.\n"
        "- Example: `Analyze the slope at Mount Washington, NH.`"
    )


def extract_time_reference(message: str) -> str | None:
    match = re.search(r"\b(today|tomorrow|tonight|this weekend|next weekend|this week|next week)\b", message, re.IGNORECASE)
    return match.group(1) if match else None


def classify_intent_from_fields(
    *,
    message: str,
    destination_names: list[str],
    state: str | None,
    radius_miles: float | None,
    requested_data_types: list[str],
    use_map_location: bool,
) -> str:
    if use_map_location:
        return "map_location_investigation"
    if len(destination_names) > 1 or re.search(r"\bcompare\b", message, re.IGNORECASE):
        return "explicit_comparison"
    if destination_names:
        return "single_destination_investigation"
    if state or radius_miles is not None or re.search(r"\b(find|search|list|show|locate)\b.*\b(mountains?|peaks?|summits?|ski\s+resorts?|resorts?)\b", message, re.IGNORECASE):
        return "regional_discovery"
    return "general_knowledge"


def build_structured_intent(message: str, *, context_was_active: bool = False, context: InvestigationContext | None = None) -> StructuredIntent:
    terrain_requested = requests_terrain(message)
    avalanche_requested = requests_avalanche(message)
    weather_requested = bool(
        infer_explicit_metric(message)
        or re.search(r"\b(weather|forecast|snowfall|snow totals?|wind|temperature|temps?)\b", message, re.IGNORECASE)
        or (context_was_active and context is not None and context.start_date and not terrain_requested and not avalanche_requested)
    )
    requested_data_types = [
        data_type for data_type, requested in (
            ("weather", weather_requested),
            ("terrain", terrain_requested),
            ("avalanche", avalanche_requested),
        ) if requested
    ]
    destination_names = extract_explicit_destinations(message)
    state = infer_state_code(message)
    radius_miles = infer_radius_miles(message)
    count = infer_explicit_count(message)
    ranking_metric = infer_explicit_metric(message)
    sort_direction = infer_explicit_direction(message, ranking_metric) if ranking_metric else None
    use_map_location = bool(re.search(r"\b(?:this|that|selected|clicked)\s+(?:map\s+)?location\b|\bhere on the map\b", message, re.IGNORECASE))
    intent = classify_intent_from_fields(
        message=message,
        destination_names=destination_names,
        state=state,
        radius_miles=radius_miles,
        requested_data_types=requested_data_types,
        use_map_location=use_map_location,
    )
    if intent == "explicit_comparison" and not requested_data_types:
        requested_data_types = ["weather"]
    if is_general_slope_angle_question(message):
        return StructuredIntent(intent="general_knowledge", direct_response=slope_angle_education_response())
    if is_specific_slope_angle_question(message):
        return StructuredIntent(intent="single_destination_investigation", requested_data_types=["terrain"], direct_response=slope_angle_clarification_response())
    if terrain_requested and not destination_names and state is None and radius_miles is None and not use_map_location and not weather_requested and not avalanche_requested and not context_was_active:
        return StructuredIntent(intent="single_destination_investigation", requested_data_types=requested_data_types, direct_response=slope_angle_clarification_response())
    return StructuredIntent(
        intent=intent,
        destination_names=destination_names,
        state=state,
        region=STATE_NAMES.get(state) if state else None,
        radius_miles=radius_miles,
        requested_data_types=requested_data_types,
        requested_result_count=count,
        ranking_metric=ranking_metric,
        sort_direction=sort_direction,
        time_reference=extract_time_reference(message),
        use_map_location=use_map_location,
    )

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


MONTH_NAME_PATTERN = (
    r"jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|jun(?:e)?|jul(?:y)?|aug(?:ust)?|"
    r"sep(?:tember)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?"
)


def has_explicit_time_window_request(message: str) -> bool:
    lowered = message.casefold()
    if re.search(r"\b(today|tomorrow|tonight|this weekend|next weekend|this week|next week)\b", lowered):
        return True
    if re.search(r"\b\d{4}-\d{2}-\d{2}\b", message):
        return True
    if re.search(r"\b\d{1,2}/\d{1,2}(?:/\d{2,4})?\b", message):
        return True
    if re.search(rf"\b(?:{MONTH_NAME_PATTERN})\s+\d{{1,2}}(?:st|nd|rd|th)?(?:,?\s*\d{{4}})?\b", lowered):
        return True
    return False


def default_direction(metric: str) -> str:
    return "descending" if metric in {"snowfall", "temperature_max"} else "ascending"


class OpenAIInvestigationAgent:
    def __init__(
        self,
        weather_service: OpenMeteoWeatherService,
        resort_service: SkiResortDiscoveryService | None = None,
        terrain_service: MapterhornTerrainService | None = None,
        avalanche_service: AvalancheOrgService | None = None,
    ) -> None:
        self.weather_service = weather_service
        self.discovery_service = MountainDiscoveryService()
        self.resort_service = resort_service or SkiResortDiscoveryService()
        self.terrain_service = terrain_service or get_terrain_service()
        self.avalanche_service = avalanche_service or get_avalanche_service()
        self.discovered_mountains: dict[str, Mountain] = {}


    @staticmethod
    def _needs_llm_intent_refinement(message: str, intent: StructuredIntent) -> bool:
        if intent.direct_response is not None:
            return False
        data_type_count = len(intent.requested_data_types)
        has_location_phrase = bool(re.search(r"\b(?:at|near|around)\b", message, re.IGNORECASE))
        suspicious_names = not intent.destination_names or any(not is_valid_destination_name(name) for name in intent.destination_names)
        return data_type_count >= 2 and has_location_phrase and suspicious_names

    def _extract_structured_intent_with_llm(self, api_key: str, message: str) -> StructuredIntent | None:
        instructions = (
            "Extract SnowScout request intent as JSON only. "
            "Keys: intent, destination_names, state, region, radius_miles, requested_data_types, result_count, ranking_metric, sort_direction, time_reference, use_map_location. "
            "Intent must be one of general_knowledge, single_destination_investigation, regional_discovery, explicit_comparison, map_location_investigation. "
            "Never treat ordinary words such as the, weather, terrain, avalanche, slope, or conditions as destination names. "
            "If no destination is named, return an empty destination_names array. Do not include commentary."
        )
        response = self._create_response(
            api_key,
            instructions,
            [{"role": "user", "content": message}],
            tools=[],
            tool_choice="none",
        )
        answer = self._get_answer(response).strip()
        if answer.startswith("```"):
            answer = re.sub(r"^```(?:json)?\s*|\s*```$", "", answer, flags=re.IGNORECASE | re.DOTALL).strip()
        match = re.search(r"\{.*\}", answer, re.DOTALL)
        candidate = match.group(0) if match else answer
        try:
            payload = json.loads(candidate)
        except (TypeError, ValueError, json.JSONDecodeError):
            return None
        if not isinstance(payload, dict):
            return None
        names = [
            clean_destination_candidate(str(name))
            for name in payload.get("destination_names", [])
            if isinstance(name, str) and is_valid_destination_name(str(name))
        ]
        state = self.discovery_service.state_code(payload.get("state")) if isinstance(payload.get("state"), str) else None
        requested_data_types = [
            value for value in payload.get("requested_data_types", [])
            if value in {"weather", "terrain", "avalanche"}
        ] if isinstance(payload.get("requested_data_types"), list) else []
        result_count = payload.get("result_count") if isinstance(payload.get("result_count"), int) and payload.get("result_count") > 0 else None
        ranking_metric = payload.get("ranking_metric") if payload.get("ranking_metric") in {"snowfall", "wind_speed", "wind_gust", "temperature_min", "temperature_max"} else None
        sort_direction = payload.get("sort_direction") if payload.get("sort_direction") in {"ascending", "descending"} else None
        time_reference = payload.get("time_reference") if isinstance(payload.get("time_reference"), str) else None
        use_map_location = bool(payload.get("use_map_location"))
        intent_name = payload.get("intent") if isinstance(payload.get("intent"), str) else "general_knowledge"
        return StructuredIntent(
            intent=intent_name,
            destination_names=names,
            state=state,
            region=payload.get("region") if isinstance(payload.get("region"), str) else None,
            radius_miles=float(payload.get("radius_miles")) if isinstance(payload.get("radius_miles"), (int, float)) else None,
            requested_data_types=requested_data_types,
            requested_result_count=result_count,
            ranking_metric=ranking_metric,
            sort_direction=sort_direction,
            time_reference=time_reference,
            use_map_location=use_map_location,
        )

    @staticmethod
    def _merge_structured_intents(base: StructuredIntent, refined: StructuredIntent | None, message: str) -> StructuredIntent:
        if refined is None:
            return base
        destination_names = refined.destination_names or base.destination_names
        state = refined.state or base.state
        radius_miles = refined.radius_miles if refined.radius_miles is not None else base.radius_miles
        requested_data_types = refined.requested_data_types or base.requested_data_types
        requested_result_count = refined.requested_result_count or base.requested_result_count
        ranking_metric = refined.ranking_metric or base.ranking_metric
        sort_direction = refined.sort_direction or base.sort_direction
        time_reference = refined.time_reference or base.time_reference
        use_map_location = refined.use_map_location or base.use_map_location
        intent_name = classify_intent_from_fields(
            message=message,
            destination_names=destination_names,
            state=state,
            radius_miles=radius_miles,
            requested_data_types=requested_data_types,
            use_map_location=use_map_location,
        )
        return StructuredIntent(
            intent=intent_name,
            destination_names=destination_names,
            state=state,
            region=refined.region or base.region,
            radius_miles=radius_miles,
            requested_data_types=requested_data_types,
            requested_result_count=requested_result_count,
            ranking_metric=ranking_metric,
            sort_direction=sort_direction,
            time_reference=time_reference,
            use_map_location=use_map_location,
            direct_response=base.direct_response,
        )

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

    def _with_known_elevation(self, mountain: Mountain) -> Mountain:
        if mountain.elevation_m is not None:
            return mountain
        normalized = normalize_mountain_name(mountain.name)
        lookups: list[list[Mountain]] = []
        try:
            lookups.append(self.discovery_service.search_name(mountain.name, state=mountain.state, limit=15))
        except MountainDiscoveryError:
            pass
        try:
            lookups.append(self.resort_service.search_name(mountain.name, state=mountain.state, limit=15))
        except SkiResortDiscoveryError:
            pass
        for matches in lookups:
            for match in matches:
                if match.state == mountain.state and normalize_mountain_name(match.name) == normalized and match.elevation_m is not None:
                    return Mountain(
                        id=mountain.id,
                        name=mountain.name,
                        latitude=mountain.latitude,
                        longitude=mountain.longitude,
                        state=mountain.state,
                        provenance=mountain.provenance,
                        elevation_m=match.elevation_m,
                        destination_type=mountain.destination_type,
                        coordinate_type=mountain.coordinate_type,
                    )
        return mountain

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
                    return self._with_known_elevation(matches[0])

        summits = self.discovery_service.search_name(name, state=state, limit=15)
        exact = [item for item in summits if normalize_mountain_name(item.name) == normalized]
        if exact:
            if state is None and len({item.state for item in exact}) > 1:
                try:
                    return self.discovery_service.resolve_center(name)
                except MountainDiscoveryError as exc:
                    raise InvestigationError(f"I found multiple summits named '{name}'. Which state do you mean?", status_code=422) from exc
            return self._with_known_elevation(exact[0])
        matches = [item for item in summits if normalize_mountain_name(item.name).startswith(normalized)]
        if not matches:
            raise InvestigationError(f"I couldn't resolve '{name}' to a local US ski resort or GNIS summit. Please check the name; I won't substitute another destination.", status_code=422)
        if state is None and len({item.state for item in matches}) > 1:
            raise InvestigationError(f"I found multiple summits matching '{name}'. Which state do you mean?", status_code=422)
        return self._with_known_elevation(matches[0])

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

    def _avalanche_analysis_fields(
        self,
        mountain: Mountain,
        *,
        dataset_features: list[Any],
        dataset_retrieved_at: str,
    ) -> dict[str, Any]:
        matches = match_avalanche_forecasts(mountain.longitude, mountain.latitude, dataset_features)
        if not matches:
            return {
                "avalanche_analysis_status": "out_of_coverage",
                "avalanche_shared_dataset_retrieved_at": dataset_retrieved_at,
            }
        if len(matches) > 1:
            zone_names = [feature.properties.zone_name for feature in matches[:5]]
            return {
                "avalanche_analysis_status": "ambiguous",
                "avalanche_matching_zones": zone_names,
                "avalanche_shared_dataset_retrieved_at": dataset_retrieved_at,
            }
        properties = matches[0].properties
        status = "unrated" if properties.status == "information_only" else properties.validity_status
        return {
            "avalanche_analysis_status": status,
            "avalanche_zone_name": properties.zone_name,
            "avalanche_center_name": properties.center_name,
            "avalanche_danger_level": properties.danger_level,
            "avalanche_danger_label": properties.danger_label,
            "avalanche_validity_status": properties.validity_status,
            "avalanche_issued_at": properties.issued_at,
            "avalanche_expires_at": properties.expires_at,
            "avalanche_bulletin_url": properties.bulletin_url,
            "avalanche_center_url": properties.center_url,
            "avalanche_matching_zones": [properties.zone_name],
            "avalanche_shared_dataset_retrieved_at": dataset_retrieved_at,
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
        incoming_context = _valid_context(context)
        context_was_active = is_contextual_followup(message, incoming_context)
        context = incoming_context if context_was_active else InvestigationContext()
        intent = build_structured_intent(message, context_was_active=context_was_active, context=context)
        if intent.direct_response is not None:
            return InvestigationResponse(answer=intent.direct_response, context=context, locations=[], failures=[])
        api_key = os.getenv("OPENAI_API_KEY")
        if not api_key:
            raise InvestigationError("OPENAI_API_KEY is not configured on the server.", status_code=503)
        if self._needs_llm_intent_refinement(message, intent):
            intent = self._merge_structured_intents(intent, self._extract_structured_intent_with_llm(api_key, message), message)
        current_state = intent.state or infer_state_code(message) or context.state_filter
        now_local = datetime.now(ZoneInfo(local_timezone_for_state(current_state)))
        requested_detail = detail_requested(message)
        system_instructions = (
            "You are SnowScout's mountain weather, terrain, and avalanche investigation assistant. Use only the supplied tools and returned data for mountain identity and numeric values. Use US region/radius searches for geographic requests. "
            "For weather, terrain, and/or avalanche questions call compare_mountain_weather once; the backend resolves destinations, batches forecasts, performs terrain analysis only when requested, and reuses a shared cached Avalanche.org bulletin dataset only when requested. Terrain analysis uses the existing fixed 5 x 5 km slope engine and at most three locations. Avalanche bulletin matching can cover up to fifteen locations. For location-only requests call discover_mountains once. Never call either tool repeatedly. Resolve relative dates using the provided destination-local date and timezone; for 'next weekend' choose the next Saturday and Sunday. "
            "Preserve relevant prior parameters only when the user is clearly following up. Do not use stale context for a new state, destination, or standalone request. If a requested destination is missing or ambiguous, ask for clarification and never substitute a different destination. "
            "Default to concise, actionable Markdown. For general questions, use short paragraphs. For investigations or comparisons, use descriptive headings, bold key findings, and short bullets or compact tables when helpful. Separate weather, terrain, and avalanche information into distinct sections when relevant. Avoid repeating coordinates, destination types, or full per-location measurements that already appear in SnowScout result cards unless the user explicitly asks for more detail. Preserve official avalanche bulletin links, data-availability notices, and safety disclaimers. Expand detail only when the user explicitly asks for it. Never output HTML. "
            "Explain that Open-Meteo values are forecasts at the supplied summit or representative resort coordinates, not observed conditions. Terrain values are experimental slope summaries, not avalanche danger, route safety, or skiability. Avalanche values must come directly from the official Avalanche.org bulletin data, which can be current, expired, missing, invalid, unrated, or out of coverage. Never predict future avalanche danger or make safety or avalanche claims. Include date windows and units, clearly separate weather forecast dates from avalanche bulletin validity, distinguish sustained wind from gusts, and never invent a numeric value. "
            f"Current destination-local date: {now_local.date().isoformat()} ({now_local.tzname()}, {local_timezone_for_state(current_state)})."
        )
        packed_context = context.model_dump() if hasattr(context, "model_dump") else context.dict()
        explicit_names = intent.destination_names or extract_explicit_destinations(message)
        requested_types = set(intent.requested_data_types)
        terrain_requested = "terrain" in requested_types
        avalanche_requested = "avalanche" in requested_types
        needs_weather = "weather" in requested_types or (
            context_was_active and context.start_date and not terrain_requested and not avalanche_requested
        )
        discovery_only = bool(re.search(r"\b(find|search|list|show|locate|what are)\b.*\b(mountains?|peaks?|summits?|ski\s+resorts?|resorts?)\b", message, re.IGNORECASE)) and not needs_weather and not terrain_requested and not avalanche_requested
        if needs_weather or terrain_requested or avalanche_requested:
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
                composed = self._compose_answer(answer, locations, failures, detailed=requested_detail, intent=intent, analyzed_count=len(context.selected_mountain_ids) or None)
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
                        user_message=message, context_was_active=context_was_active, parsed_intent=intent,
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
        *, user_message: str = "", context_was_active: bool = False, parsed_intent: StructuredIntent | None = None,
    ) -> tuple[dict[str, Any], list[InvestigationLocation], list[dict[str, str]]]:
        if name == "discover_mountains":
            intent = parsed_intent or build_structured_intent(user_message, context_was_active=context_was_active, context=context)
            state = intent.state or self.discovery_service.state_code(arguments.get("state") or (context.state_filter if context_was_active else None))
            state_changed = bool(context_was_active and state and state != context.state_filter)
            mountain_name = arguments.get("name") or (context.name_filter if context_was_active and not state_changed else None)
            names_in_message = intent.destination_names or extract_explicit_destinations(user_message)
            limit = min(intent.requested_result_count or (len(names_in_message) if names_in_message else 3), 15)
            region = intent.region or (STATE_NAMES[state] if state_changed and state else None) or arguments.get("region") or (context.region_filter if context_was_active and not state_changed else None) or mountain_name
            try:
                explicit_radius = intent.radius_miles if intent.radius_miles is not None else infer_radius_miles(user_message)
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

        intent = parsed_intent or build_structured_intent(user_message, context_was_active=context_was_active, context=context)
        explicit_names = intent.destination_names or extract_explicit_destinations(user_message)
        requested_types = set(intent.requested_data_types)
        terrain_requested = "terrain" in requested_types
        avalanche_requested = "avalanche" in requested_types
        weather_requested = "weather" in requested_types or (
            context_was_active and context.start_date and not terrain_requested and not avalanche_requested
        )
        threshold_in_message = re.search(r"\b\d+(?:\.\d+)?\s*(?:degrees?\b|°)", user_message, re.IGNORECASE)
        terrain_threshold = infer_terrain_threshold(user_message) if threshold_in_message else (
            context.terrain_threshold_degrees if context_was_active and context.terrain_threshold_degrees is not None else 30.0
        )
        terrain_metric = infer_terrain_metric(user_message) or (
            context.terrain_metric if context_was_active else None
        ) or arguments.get("terrain_metric")
        explicit_state = intent.state or infer_state_code(user_message)
        requested_name = arguments.get("name")
        explicit_radius = intent.radius_miles if intent.radius_miles is not None else infer_radius_miles(user_message)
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
        if explicit_names and not self._is_ski_resort_request(user_message) and (terrain_requested or avalanche_requested or all(looks_like_summit_name(name) for name in explicit_names)):
            selection_mode = "summit"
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
        if (terrain_requested or avalanche_requested) and not weather_requested and context_was_active and re.search(r"\b(these|those)\b", user_message, re.IGNORECASE) and context.displayed_mountain_ids:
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
            candidates = [self._with_known_elevation(known[item]) for item in candidate_ids]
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
        future_avalanche_warning: str | None = None
        if avalanche_requested:
            avalanche_today = datetime.now(ZoneInfo(local_timezone_for_state(forecast_state))).date()
            inferred_avalanche_dates = infer_relative_date_range(user_message, today=avalanche_today)
            requested_avalanche_start = inferred_avalanche_dates[0] if inferred_avalanche_dates else self._resolve_date(arguments.get("start_date"), None)
            if requested_avalanche_start and requested_avalanche_start > avalanche_today:
                future_avalanche_warning = "Official avalanche bulletins do not predict future danger. Only current published bulletin validity is shown."
        start: date | None = None
        end: date | None = None
        metric: str | None = None
        direction = "descending"
        if weather_requested:
            forecast_today = datetime.now(ZoneInfo(local_timezone_for_state(forecast_state))).date()
            inferred_dates = infer_relative_date_range(user_message, today=forecast_today)
            fallback_start = context.start_date if context_was_active else None
            fallback_end = context.end_date if context_was_active else None
            explicit_time_window = has_explicit_time_window_request(user_message)
            if inferred_dates:
                start, end = inferred_dates
            else:
                start = self._resolve_date(arguments.get("start_date"), fallback_start)
                end = self._resolve_date(arguments.get("end_date"), fallback_end)
                if start is None and end is None:
                    start = forecast_today
                    end = forecast_today + timedelta(days=2)
                elif not explicit_time_window and not context_was_active:
                    start = start or forecast_today
                    end = end or (start + timedelta(days=2))
                else:
                    start = start or forecast_today
                    end = end or start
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
        explicit_count = intent.requested_result_count or infer_explicit_count(user_message)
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
        if future_avalanche_warning:
            tool_failures.append({"mountain_id": "avalanche", "error": future_avalanche_warning})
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
        if avalanche_requested:
            try:
                avalanche_collection = self.avalanche_service.get_forecasts()
                dataset_retrieved_at = avalanche_collection.metadata.retrieved_at
                avalanche_by_id: dict[str, dict[str, Any]] = {}
                for location in ranked[:15]:
                    mountain = next((item for item in candidates if item.id == location.mountain_id), None)
                    if mountain is None:
                        continue
                    avalanche_by_id[mountain.id] = self._avalanche_analysis_fields(
                        mountain,
                        dataset_features=avalanche_collection.features,
                        dataset_retrieved_at=dataset_retrieved_at,
                    )
                ranked = [item.model_copy(update=avalanche_by_id[item.mountain_id]) if item.mountain_id in avalanche_by_id else item for item in ranked]
                if not weather_requested:
                    direction = infer_avalanche_direction(user_message)
                    ranked.sort(key=lambda item: (
                        item.avalanche_analysis_status not in {"current", "expired", "missing", "invalid", "unrated"},
                        item.avalanche_danger_level is None,
                        (-(item.avalanche_danger_level or 0)) if direction == "descending" else (item.avalanche_danger_level or 0),
                        item.mountain_id,
                    ))
                    last_value: int | None = None
                    rank_value = 0
                    for location in ranked:
                        if location.avalanche_danger_level is None:
                            continue
                        rank_value = rank_value + 1 if last_value is None or location.avalanche_danger_level != last_value else rank_value
                        location.rank = rank_value
                        last_value = location.avalanche_danger_level
            except AvalancheServiceError as exc:
                tool_failures.append({"mountain_id": "avalanche", "error": f"Official avalanche bulletin data unavailable: {exc.message}"})
                ranked = [item.model_copy(update={
                    "avalanche_analysis_status": "unavailable",
                    "avalanche_analysis_error": exc.message,
                }) for item in ranked]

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
        context.previous_tool_results = [(item.model_dump(exclude={"daily_weather"}) if hasattr(item, "model_dump") else item.dict(exclude={"daily_weather"})) for item in ranked[:15]]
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
        detailed = rank_results(comparison.rankings, metric=context.comparison_metric, direction=context.sort_direction)[0]
        analysis_fields = {
            key: record[key]
            for key in (
                "terrain_analysis_status", "terrain_analysis_error", "terrain_threshold_degrees", "terrain_average_slope_degrees",
                "terrain_maximum_slope_degrees", "terrain_valid_area_km2", "terrain_study_area_km2", "terrain_threshold_area_km2",
                "terrain_threshold_percent", "terrain_coverage_percent", "terrain_rank_metric", "avalanche_analysis_status",
                "avalanche_analysis_error", "avalanche_zone_name", "avalanche_center_name", "avalanche_danger_level",
                "avalanche_danger_label", "avalanche_validity_status", "avalanche_issued_at", "avalanche_expires_at",
                "avalanche_bulletin_url", "avalanche_center_url", "avalanche_matching_zones", "avalanche_shared_dataset_retrieved_at",
            )
            if key in record
        }
        return detailed.model_copy(update=analysis_fields)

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
        model_answer: str,
        locations: list[InvestigationLocation],
        failures: list[dict[str, str]],
        *,
        detailed: bool = False,
        intent: StructuredIntent | None = None,
        analyzed_count: int | None = None,
    ) -> str:
        def bold(text: str) -> str:
            return f"**{markdown_escape(text)}**"

        def add_section(parts: list[str], title: str, lines: list[str]) -> None:
            cleaned = [line for line in lines if line]
            if not cleaned:
                return
            if parts:
                parts.append("")
            parts.append(f"## {title}")
            parts.extend(cleaned)

        def metric_name(metric: str | None) -> str:
            return {
                "snowfall": "forecast snowfall",
                "wind_speed": "peak sustained wind",
                "wind_gust": "peak wind gust",
                "temperature_min": "minimum temperature",
                "temperature_max": "maximum temperature",
            }.get(metric or "", "weather")

        def display_value(value: float | None, unit: str) -> str:
            if value is None:
                return "Unavailable"
            return f"{format_metric_value(value)} {unit}"

        def format_temperature_range(item: InvestigationLocation) -> str:
            if item.temperature_min_f is None or item.temperature_max_f is None:
                return "Unavailable"
            return f"{format_metric_value(item.temperature_min_f)} to {format_metric_value(item.temperature_max_f)} °F"

        def weather_metric_text(item: InvestigationLocation) -> str:
            if item.ranked_value is None or item.ranked_metric is None:
                return "Requested measurement unavailable"
            base = {
                "snowfall": f"{format_metric_value(item.ranked_value)} in snowfall",
                "wind_speed": f"{format_metric_value(item.ranked_value)} mph peak sustained wind",
                "wind_gust": f"{format_metric_value(item.ranked_value)} mph peak gust",
                "temperature_min": f"{format_metric_value(item.ranked_value)} °F minimum temperature",
                "temperature_max": f"{format_metric_value(item.ranked_value)} °F maximum temperature",
            }[item.ranked_metric]
            extras: list[str] = []
            if detailed and item.ranked_metric == "wind_speed" and item.peak_gust_mph is not None:
                extras.append(f"gust {format_metric_value(item.peak_gust_mph)} mph")
            if detailed and item.ranked_metric in {"snowfall", "wind_speed", "wind_gust"} and item.temperature_min_f is not None and item.temperature_max_f is not None:
                extras.append(f"temp {format_metric_value(item.temperature_min_f)} to {format_metric_value(item.temperature_max_f)} °F")
            return "; ".join([base, *extras])

        def terrain_line(item: InvestigationLocation, *, include_name: bool = True) -> str | None:
            if item.terrain_analysis_status not in {"complete", "incomplete", "unavailable"}:
                return None
            prefix = f"{bold(f'{item.name} ({item.state})')} - " if include_name else ""
            if item.terrain_analysis_status == "unavailable":
                return f"- {prefix}Terrain analysis unavailable: {item.terrain_analysis_error or 'service unavailable'}."
            summary = (
                f"- {prefix}{format_metric_value(item.terrain_threshold_area_km2 or 0)} km² at or above "
                f"{format_metric_value(item.terrain_threshold_degrees or 30)}° "
                f"({format_metric_value(item.terrain_threshold_percent or 0)}% of valid terrain)."
            )
            if detailed:
                summary += (
                    f" Average slope {format_metric_value(item.terrain_average_slope_degrees or 0)}°; "
                    f"maximum slope {format_metric_value(item.terrain_maximum_slope_degrees or 0)}°; "
                    f"valid terrain {format_metric_value(item.terrain_valid_area_km2 or 0)} km² of "
                    f"{format_metric_value(item.terrain_study_area_km2 or 0)} km²."
                )
            if item.terrain_analysis_status == "incomplete":
                summary += f" Coverage incomplete ({format_metric_value(item.terrain_coverage_percent or 0)}% valid)."
            return summary

        def avalanche_line(item: InvestigationLocation, *, include_name: bool = True) -> str | None:
            status = item.avalanche_analysis_status
            if status == "not_requested":
                return None
            name_prefix = f"{bold(f'{item.name} ({item.state})')} - " if include_name else ""
            if status == "unavailable":
                return f"- {name_prefix}Official avalanche bulletin unavailable: {item.avalanche_analysis_error or 'service unavailable'}."
            if status == "out_of_coverage":
                return f"- {name_prefix}No official avalanche forecast zone covers the displayed coordinates."
            if status == "ambiguous":
                zones = ", ".join(markdown_escape(zone) for zone in item.avalanche_matching_zones) or "multiple overlapping forecast zones"
                return f"- {name_prefix}Multiple official avalanche forecast zones cover this location: {zones}."
            region = markdown_escape(item.avalanche_zone_name or "Unnamed forecast region")
            center = markdown_escape(item.avalanche_center_name or "Unknown avalanche center")
            if status == "unrated":
                headline = f"Official bulletin is unrated for {region} ({center})."
            else:
                rating = (
                    f"Level {item.avalanche_danger_level} - {markdown_escape(item.avalanche_danger_label)}"
                    if item.avalanche_danger_level is not None and item.avalanche_danger_label
                    else (f"Level {item.avalanche_danger_level}" if item.avalanche_danger_level is not None else "Rating unavailable")
                )
                headline = f"Official bulletin: {rating} in {region} ({center})."
            details = [f"- {name_prefix}{headline}"]
            validity = {
                "current": "Validity: current.",
                "expired": "Validity: expired.",
                "missing": "Validity dates missing.",
                "invalid": "Validity dates invalid.",
            }.get(item.avalanche_validity_status)
            if validity:
                details.append(validity)
            if detailed and item.avalanche_issued_at:
                details.append(f"Issued: {markdown_escape(item.avalanche_issued_at)}.")
            if detailed and item.avalanche_expires_at:
                details.append(f"Expires: {markdown_escape(item.avalanche_expires_at)}.")
            if item.avalanche_bulletin_url:
                details.append(markdown_link("Official bulletin", item.avalanche_bulletin_url) + ".")
            return " ".join(details)

        def daily_weather_lines(item: InvestigationLocation) -> list[str]:
            lines = [
                f"- Forecast window: **{markdown_escape(item.requested_start_date or '')}** to **{markdown_escape(item.requested_end_date or '')}** ({markdown_escape(item.timezone or 'mountain local time')}).",
            ]
            totals: list[str] = []
            if item.snowfall_total_inches is not None:
                totals.append(f"snowfall **{format_metric_value(item.snowfall_total_inches)} in**")
            if item.precipitation_total_inches is not None:
                totals.append(f"precipitation **{format_metric_value(item.precipitation_total_inches)} in**")
            if item.peak_wind_mph is not None:
                totals.append(f"peak sustained wind **{format_metric_value(item.peak_wind_mph)} mph**")
            if item.peak_gust_mph is not None:
                totals.append(f"peak gust **{format_metric_value(item.peak_gust_mph)} mph**")
            if item.temperature_min_f is not None and item.temperature_max_f is not None:
                totals.append(f"temperature range **{format_metric_value(item.temperature_min_f)} to {format_metric_value(item.temperature_max_f)} °F**")
            if totals:
                lines.append("- Cumulative forecast totals across the full window: " + "; ".join(totals) + ".")
            if item.daily_weather:
                lines.extend([
                    "- Daily values below are local calendar-day summaries; they are not cumulative multi-day totals.",
                    "| Date | Conditions | Temp (°F) | Snow (in) | Precip (in) | Wind (mph) | Gust (mph) |",
                    "| --- | --- | --- | --- | --- | --- | --- |",
                ])
                for day in item.daily_weather:
                    lines.append(
                        f"| {markdown_escape(str(day.get('date') or 'Unavailable'))} | {markdown_escape(str(day.get('conditions') or 'Unavailable'))} | "
                        f"{markdown_escape(display_value(day.get('temperature_min_f'), '°F').replace(' °F', '') + ' to ' + display_value(day.get('temperature_max_f'), '°F').replace(' °F', '') if day.get('temperature_min_f') is not None and day.get('temperature_max_f') is not None else 'Unavailable')} | "
                        f"{markdown_escape(display_value(day.get('snowfall_inches'), 'in'))} | {markdown_escape(display_value(day.get('precipitation_inches'), 'in'))} | "
                        f"{markdown_escape(display_value(day.get('peak_wind_mph'), 'mph'))} | {markdown_escape(display_value(day.get('peak_gust_mph'), 'mph'))} |"
                    )
            return lines

        def default_comparison_lines(items: list[InvestigationLocation]) -> tuple[list[str], list[str]]:
            first = items[0]
            summary: list[str] = [
                f"- Forecast window: **{markdown_escape(first.requested_start_date or '')}** to **{markdown_escape(first.requested_end_date or '')}** ({markdown_escape(first.timezone or 'mountain local time')}).",
            ]
            snowfall_items = [item for item in items if item.snowfall_total_inches is not None]
            if snowfall_items:
                snowiest = max(snowfall_items, key=lambda item: (item.snowfall_total_inches or 0, item.mountain_id))
                summary.append(f"- Highest forecast snowfall: {bold(f'{snowiest.name} ({snowiest.state})')} at **{format_metric_value(snowiest.snowfall_total_inches or 0)} in**.")
            wind_items = [item for item in items if item.peak_wind_mph is not None]
            if wind_items:
                windiest = max(wind_items, key=lambda item: (item.peak_wind_mph or 0, item.mountain_id))
                summary.append(f"- Strongest peak sustained wind: {bold(f'{windiest.name} ({windiest.state})')} at **{format_metric_value(windiest.peak_wind_mph or 0)} mph**.")
            table = [
                "| Destination | Elevation | Snowfall | Precipitation | Temperature | Peak wind | Peak gust |",
                "| --- | --- | --- | --- | --- | --- | --- |",
            ]
            for item in items:
                elevation = f"{format_metric_value(item.elevation_m * 3.28084)} ft" if item.elevation_m is not None else "Unavailable"
                table.append(
                    f"| {markdown_escape(item.name)} ({item.state}) | {markdown_escape(elevation)} | {markdown_escape(display_value(item.snowfall_total_inches, 'in'))} | "
                    f"{markdown_escape(display_value(item.precipitation_total_inches, 'in'))} | {markdown_escape(format_temperature_range(item))} | "
                    f"{markdown_escape(display_value(item.peak_wind_mph, 'mph'))} | {markdown_escape(display_value(item.peak_gust_mph, 'mph'))} |"
                )
            return summary, table

        if not locations and not failures:
            return model_answer or "I couldn't complete that investigation. Please try a more specific mountain or date range."

        forecast_locations = [item for item in locations if item.requested_start_date]
        terrain_locations = [item for item in locations if item.terrain_analysis_status != "not_requested"]
        avalanche_locations = [item for item in locations if item.avalanche_analysis_status != "not_requested"]
        note_failures = [item for item in failures if item.get("mountain_id") == "avalanche"]
        item_failures = [item for item in failures if item.get("mountain_id") != "avalanche"]
        single_destination = len(locations) == 1 and bool(locations)
        default_comparison = bool(
            intent
            and intent.intent == "explicit_comparison"
            and len(forecast_locations) > 1
            and intent.ranking_metric is None
            and not terrain_locations
            and not avalanche_locations
        )

        parts: list[str] = []

        if single_destination:
            item = locations[0]
            parts.append(f"## {markdown_escape(item.name)}, {item.state}")
            if forecast_locations:
                add_section(parts, "Weather", daily_weather_lines(locations[0]))
            terrain_summary = terrain_line(locations[0], include_name=False)
            if terrain_summary:
                add_section(parts, "Terrain", [terrain_summary])
            avalanche_summary = avalanche_line(locations[0], include_name=False)
            if avalanche_summary:
                add_section(parts, "Avalanche", [avalanche_summary])
        elif default_comparison:
            summary_lines, table_lines = default_comparison_lines(forecast_locations)
            add_section(parts, "Comparison", summary_lines)
            add_section(parts, "Weather", table_lines)
        elif forecast_locations:
            first = forecast_locations[0]
            available_values = [
                item.ranked_value for item in forecast_locations
                if item.ranked_metric == "snowfall" and item.ranked_value is not None
            ]
            all_zero_snowfall = (
                first.ranked_metric == "snowfall" and len(forecast_locations) > 1 and bool(available_values)
                and all(value == 0 for value in available_values)
            )
            key_lines: list[str] = []
            if intent and intent.intent == "regional_discovery":
                if analyzed_count:
                    key_lines.append(
                        f"- Rankings show the best among **{analyzed_count}** analyzed candidate{'s' if analyzed_count != 1 else ''} in the requested search area."
                    )
                else:
                    key_lines.append("- Rankings show the best among the analyzed candidates in the requested search area.")
            if all_zero_snowfall:
                key_lines.append("- All displayed destinations with available snowfall data are tied at **0 in** forecast snowfall.")
            elif first.rank is not None and first.ranked_value is not None and first.ranked_metric is not None:
                key_lines.append(
                    f"- Top forecast result: {bold(f'{first.name} ({first.state})')} with **{weather_metric_text(first)}**."
                )
            unavailable_count = sum(
                1 for item in forecast_locations
                if item.rank is None or item.ranked_value is None or item.ranked_metric is None
            )
            if unavailable_count:
                key_lines.append(
                    f"- {unavailable_count} destination{'s' if unavailable_count != 1 else ''} could not be ranked for the requested weather metric."
                )
            add_section(parts, "Key Findings", key_lines)

            weather_lines = [
                f"- Forecast window: **{markdown_escape(first.requested_start_date or '')}** to **{markdown_escape(first.requested_end_date or '')}** ({markdown_escape(first.timezone or 'mountain local time')}).",
                "| Rank | Destination | Weather |",
                "| --- | --- | --- |",
            ]
            for item in forecast_locations:
                rank = "Tie" if all_zero_snowfall and item.ranked_value is not None else (str(item.rank) if item.rank is not None else "-")
                weather_lines.append(
                    f"| {rank} | {markdown_escape(item.name)} ({item.state}) | {markdown_escape(weather_metric_text(item))} |"
                )
            add_section(parts, "Weather", weather_lines)
        elif locations and not terrain_locations and not avalanche_locations:
            add_section(
                parts,
                "Matches",
                [
                    f"- {bold(f'{item.name} ({item.state})')} - {'ski resort' if item.destination_type == 'ski_resort' else 'mountain summit'}."
                    for item in locations
                ],
            )

        if not single_destination:
            terrain_lines = [line for item in locations if (line := terrain_line(item))]
            if terrain_lines:
                add_section(parts, "Terrain", terrain_lines)
            avalanche_lines = [line for item in locations if (line := avalanche_line(item))]
            if avalanche_lines:
                add_section(parts, "Avalanche", avalanche_lines)

        note_lines: list[str] = []
        if forecast_locations:
            note_lines.append("- Weather values are Open-Meteo estimates at the displayed summit or representative resort coordinates, not observed local conditions.")
        if terrain_locations:
            note_lines.append("- Terrain results are experimental slope summaries only; they are not avalanche danger, route safety, or skiability assessments.")
        if avalanche_locations:
            note_lines.append("- Avalanche bulletin validity is separate from the weather forecast date window.")
        if note_failures:
            note_lines.extend(
                f"- {markdown_escape(item.get('error', 'Official avalanche bulletin data is unavailable.'))}"
                for item in note_failures
                if item.get('error')
            )
        if item_failures:
            note_lines.append(
                "- Unavailable results: " + "; ".join(
                    f"{markdown_escape(failure.get('mountain_id', 'comparison'))}: {markdown_escape(failure.get('error', 'forecast unavailable'))}"
                    for failure in item_failures
                ) + "."
            )
        add_section(parts, "Notes", note_lines)

        if not parts:
            return model_answer or "I couldn't retrieve a usable mountain result."
        return "\n".join(parts)[:4000]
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
    return OpenAIInvestigationAgent(OpenMeteoWeatherService(timeout_seconds=3), avalanche_service=get_avalanche_service())

