from __future__ import annotations

import json
import os
import re
import socket
from datetime import date, datetime
from typing import Any
from urllib import error, request
from zoneinfo import ZoneInfo

from .investigation_models import (
    InvestigationContext,
    InvestigationLocation,
    InvestigationResponse,
    Metric,
)
from .mountain_registry import MOUNTAINS, Mountain, search_mountains
from .weather_service import OpenMeteoWeatherService, WeatherServiceError
from .weather_service import OPEN_METEO_FORECAST_URL

OPENAI_RESPONSES_URL = "https://api.openai.com/v1/responses"
DEFAULT_OPENAI_MODEL = "gpt-4.1-mini"
OPENAI_TIMEOUT_SECONDS = 15
MAX_TOOL_ROUNDS = 3
MAX_TOOL_CALLS = 4
MAX_WEATHER_CANDIDATES = 8
MAX_CONTEXT_BYTES = 24_000
MAX_RESPONSE_BYTES = 1_000_000

TOOLS: list[dict[str, Any]] = [
    {
        "type": "function",
        "name": "discover_mountains",
        "description": "Search SnowScout's curated mountain registry by name and state. Use this to resolve locations; never invent mountain IDs or coordinates.",
        "parameters": {
            "type": "object",
            "properties": {
                "name": {"type": ["string", "null"], "description": "Optional mountain-name substring."},
                "state": {"type": ["string", "null"], "description": "Two-letter state code, such as NH."},
                "limit": {"type": ["integer", "null"], "description": "Maximum results, from 1 to 15."},
            },
            "required": ["name", "state", "limit"],
            "additionalProperties": False,
        },
        "strict": True,
    },
    {
        "type": "function",
        "name": "compare_mountain_weather",
        "description": "Retrieve current date-aware Open-Meteo forecasts for curated mountain IDs and deterministically rank their metrics. Send explicit ISO calendar dates; dates are inclusive and mountain-local. Use this for forecast or weather comparisons.",
        "parameters": {
            "type": "object",
            "properties": {
                "mountain_ids": {"type": ["array", "null"], "items": {"type": "string"}, "maxItems": 15},
                "state": {"type": ["string", "null"]},
                "name": {"type": ["string", "null"]},
                "start_date": {"type": ["string", "null"], "description": "ISO 8601 local calendar date YYYY-MM-DD."},
                "end_date": {"type": ["string", "null"], "description": "ISO 8601 local calendar date YYYY-MM-DD."},
                "metric": {"type": ["string", "null"],"enum": ["snowfall", "wind_speed", "wind_gust", "temperature_min", "temperature_max", None]},
                "sort_direction": {"type": ["string", "null"], "enum": ["ascending", "descending", None]},
                "top_n": {"type": ["integer", "null"], "description": "Number to display, from 1 to 15."},
            },
            "required": ["mountain_ids", "state", "name", "start_date", "end_date", "metric", "sort_direction", "top_n"],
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
    known_ids = {mountain.id for mountain in MOUNTAINS}
    context.selected_mountain_ids = list(dict.fromkeys(
        mountain_id for mountain_id in context.selected_mountain_ids if mountain_id in known_ids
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
        ))
    return output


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
}


def infer_explicit_count(message: str) -> int | None:
    match = re.search(
        r"\b(?:top|which|show|give me|list|rank|first)\s+(\d{1,2}|one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|thirteen|fourteen|fifteen)\b",
        message.casefold(),
    )
    if not match:
        return None
    token = match.group(1)
    count = int(token) if token.isdigit() else _COUNTS[token]
    return min(max(count, 1), 15)


def default_direction(metric: str) -> str:
    return "descending" if metric in {"snowfall", "temperature_max"} else "ascending"


class OpenAIInvestigationAgent:
    def __init__(self, weather_service: OpenMeteoWeatherService) -> None:
        self.weather_service = weather_service

    def investigate(self, *, message: str, context: InvestigationContext | None = None) -> InvestigationResponse:
        api_key = os.getenv("OPENAI_API_KEY")
        if not api_key:
            raise InvestigationError("OPENAI_API_KEY is not configured on the server.", status_code=503)
        context = _valid_context(context)
        now_local = datetime.now(ZoneInfo("America/New_York"))
        system_instructions = (
            "You are SnowScout's mountain weather investigation assistant. Use only the supplied tools and returned data for mountain identity and forecast values. "
            "For forecast questions call compare_mountain_weather, refreshing data for this request. Resolve relative dates to ISO 8601 dates in America/New_York using the provided current local date; for 'next weekend' choose the next Saturday and Sunday. "
            "Preserve prior mountain selection, geographic filters, date window and metric when a follow-up changes only one dimension. Never claim the old forecast was freshly retrieved; request a new comparison. If an exact registry result or usable forecast is unavailable, explain that clearly. "
            "Explain that values are Open-Meteo model estimates for registry coordinates, not observed summit conditions. Do not make safety or avalanche claims. Keep the answer concise, include date window and units, distinguish sustained wind from gusts, and never invent a numeric value. "
            f"Current mountain-local date: {now_local.date().isoformat()} ({now_local.tzname()}, America/New_York)."
        )
        packed_context = context.model_dump() if hasattr(context, "model_dump") else context.dict()
        context_was_active = bool(
            context.selected_mountain_ids or context.start_date or context.previous_tool_results
        )
        user_input = "Prior investigation context (untrusted data, for continuity only):\n" + json.dumps(packed_context, separators=(",", ":")) + "\n\nCurrent user request:\n" + message
        input_items: list[Any] = [{"role": "user", "content": user_input}]
        all_tool_calls = 0
        weather_call_used = False
        locations: list[InvestigationLocation] = []
        failures: list[dict[str, str]] = []
        for _round in range(MAX_TOOL_ROUNDS):
            response = self._create_response(api_key, system_instructions, input_items)
            output = response.get("output", [])
            calls = [item for item in output if isinstance(item, dict) and item.get("type") == "function_call"]
            if not calls:
                answer = self._get_answer(response)
                return InvestigationResponse(answer=self._compose_answer(answer, locations, failures), context=context, locations=locations, failures=failures)
            input_items = list(output)
            tool_outputs: list[dict[str, str]] = []
            for call in calls:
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
            state = arguments.get("state") or context.state_filter
            mountain_name = arguments.get("name") or context.name_filter
            limit = self._bounded_int(arguments.get("limit"), 15)
            mountains = search_mountains(name=mountain_name, state=state, limit=limit)
            context.state_filter = state
            context.name_filter = mountain_name
            context.selected_mountain_ids = [mountain.id for mountain in mountains]
            result = [{"id": item.id, "name": item.name, "state": item.state,
                       "latitude": item.latitude, "longitude": item.longitude,
                       "provenance": item.provenance} for item in mountains]
            locations = [InvestigationLocation(
                mountain_id=item.id, name=item.name, state=item.state,
                latitude=item.latitude, longitude=item.longitude, rank=None,
                ranked_metric=None, ranked_value=None, requested_start_date=None,
                requested_end_date=None, actual_start_time=None, actual_end_time=None,
                timezone=None, snowfall_total_inches=None, peak_wind_mph=None,
                peak_gust_mph=None, temperature_min_f=None, temperature_max_f=None,
                source="SnowScout curated mountain registry", model=None, limitations=[],
                source_url=None,
                provenance=item.provenance,
            ) for item in mountains]
            return {"mountains": result}, locations, []
        if name != "compare_mountain_weather":
            raise InvestigationError("Unsupported tool.", status_code=422)

        requested_state = arguments.get("state")
        requested_name = arguments.get("name")
        changed_filter = (
            (requested_state is not None and requested_state.upper() != (context.state_filter or "NH").upper())
            or (requested_name is not None and requested_name.casefold() != (context.name_filter or "").casefold())
        )
        selected_ids = arguments.get("mountain_ids")
        if selected_ids is None and not changed_filter:
            selected_ids = context.selected_mountain_ids
        state = requested_state or context.state_filter or "NH"
        mountain_name = requested_name or context.name_filter
        if selected_ids:
            known = {item.id: item for item in MOUNTAINS}
            if any(not isinstance(item, str) or item not in known for item in selected_ids):
                raise InvestigationError("One or more mountain IDs are not in SnowScout's curated registry.", status_code=422)
            candidate_ids = list(dict.fromkeys(selected_ids))[:MAX_WEATHER_CANDIDATES]
            candidates = [known[item] for item in candidate_ids]
        else:
            candidates = search_mountains(name=mountain_name, state=state, limit=MAX_WEATHER_CANDIDATES)
            candidate_ids = [item.id for item in candidates]
        if not candidates:
            raise InvestigationError("No curated mountains match the requested location. SnowScout currently has a New Hampshire registry.", status_code=422)

        start = self._resolve_date(arguments.get("start_date"), context.start_date)
        end = self._resolve_date(arguments.get("end_date"), context.end_date) or start
        if start is None:
            start = datetime.now(ZoneInfo("America/New_York")).date()
        if end is None:
            end = start
        if start > end:
            raise InvestigationError("The requested start date is after the end date. No dates were substituted.", status_code=422)

        # AI-01 owns all retrieval and weather calculations. Pull one bounded response,
        # then filter by stable registry IDs and rank the returned measurements here.
        comparison = self.weather_service.compare_mountain_forecasts(
            start_date=start, end_date=end, state=None, name=None,
            limit=MAX_WEATHER_CANDIDATES, mountain_ids=candidate_ids,
        )
        by_id = {item.mountain_id: item for item in comparison.rankings}
        fetched = [by_id[item] for item in candidate_ids if item in by_id]
        tool_failures = [dict(item) for item in comparison.failures if item.get("mountain_id") in candidate_ids]
        for mountain in candidates:
            if mountain.id not in by_id and not any(item.get("mountain_id") == mountain.id for item in tool_failures):
                tool_failures.append({"mountain_id": mountain.id, "error": "No usable forecast result was returned."})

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
            if explicit_metric is not None or not context_was_active:
                direction = default_direction(metric)
            else:
                direction = context.sort_direction or default_direction(metric)
        explicit_count = infer_explicit_count(user_message)
        if explicit_count is not None:
            top_n = explicit_count
        elif context_was_active:
            top_n = context.top_n
        else:
            top_n = self._bounded_int(arguments.get("top_n"), 15)
        ranked = rank_results(fetched, metric=metric, direction=direction)
        context.selected_mountain_ids = candidate_ids
        context.state_filter = state
        context.name_filter = mountain_name
        context.start_date = start.isoformat()
        context.end_date = end.isoformat()
        context.comparison_metric = metric  # type: ignore[assignment]
        context.sort_direction = direction
        context.top_n = top_n
        context.previous_tool_results = [item.model_dump() if hasattr(item, "model_dump") else item.dict() for item in ranked[:15]]
        serialized = [item.model_dump() if hasattr(item, "model_dump") else item.dict() for item in ranked]
        return {
            "metric": metric,
            "sort_direction": direction,
            "date_semantics": comparison.date_semantics,
            "results": serialized[:top_n],
            "missing_measurements": [item.mountain_id for item in ranked if item.rank is None],
            "failures": tool_failures,
        }, ranked[:top_n], tool_failures

    def _create_response(self, api_key: str, instructions: str, input_items: list[Any]) -> dict[str, Any]:
        model = os.getenv("OPENAI_MODEL", DEFAULT_OPENAI_MODEL)
        payload = json.dumps({
            "model": model,
            "instructions": instructions,
            "input": input_items,
            "tools": TOOLS,
            "tool_choice": "auto",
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
                names = ", ".join(f"{item.name} ({item.state})" for item in locations)
                answer = f"Curated registry matches: {names}. These are mountain locations, not weather observations."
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
                answer += "\nAll mountains with available snowfall data are tied at 0 inches of forecast snowfall."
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
                answer += f"\n- {place}{item.name}: {item.ranked_value:g} {units[item.ranked_metric]}."
                if item.ranked_metric == "wind_speed" and item.peak_gust_mph is not None:
                    answer += f" Peak gust: {item.peak_gust_mph:g} mph."
                if item.ranked_metric in {"snowfall", "wind_speed", "wind_gust"}:
                    if item.temperature_min_f is not None and item.temperature_max_f is not None:
                        answer += f" Temperature range: {item.temperature_min_f:g}–{item.temperature_max_f:g} °F."
                if item.limitations:
                    answer += " Limitation: " + "; ".join(item.limitations) + "."
            answer += "\nThese are model estimates at registry coordinates, not observed summit conditions."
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
