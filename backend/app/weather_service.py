from __future__ import annotations

import json
from collections import Counter
import math
import socket
import time
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass
from statistics import mean
from typing import Any
from urllib import error, parse, request

from .weather_models import (
    ForecastWindow,
    GridPointGeometry,
    GridPointProperties,
    GridSampleFailure,
    GridSamplingDimensions,
    GridWeatherFeature,
    GridWeatherMetadata,
    HourlyForecastEntry,
    RequestedBounds,
    RequestedCoordinates,
    ResolvedCoordinates,
    TemperatureSummary,
    WeatherGridResponse,
    WeatherPointResponse,
    WeatherUnits,
    MountainComparisonResponse,
    MountainForecastResult,
    SnowfallGridFailure,
    SnowfallGridMetadata,
    SnowfallGridResponse,
    SnowfallGridSample,
)
from .mountain_registry import MOUNTAINS, Mountain, search_mountains

OPEN_METEO_FORECAST_URL = "https://api.open-meteo.com/v1/forecast"
ALLOWED_HOURS = {24, 48, 72}
TIMEOUT_SECONDS = 10
SNOWFALL_INCHES_PER_CM = 0.3937007874
SNOWFALL_INCHES_PER_MM = 0.03937007874
MAX_CONCURRENT_GRID_REQUESTS = 4
MAX_MOUNTAIN_CANDIDATES = 15
SNOWFALL_GRID_TARGET_SPACING_KM = 5.0
SNOWFALL_GRID_BUFFER_KM = 6.0
MAX_SNOWFALL_GRID_SAMPLES = 96
MAX_CONCURRENT_SNOWFALL_REQUESTS = 6
SNOWFALL_FORECAST_HOURS = 73
MAX_SNOWFALL_GRID_SPAN_DEGREES = 20.0
_MOUNTAIN_FORECAST_CACHE: dict = {}


class WeatherServiceError(Exception):
    def __init__(
        self, message: str, *, status_code: int = 502, upstream_status_code: int | None = None
    ) -> None:
        super().__init__(message)
        self.message = message
        self.status_code = status_code
        self.upstream_status_code = upstream_status_code


@dataclass(slots=True)
class OpenMeteoWeatherService:
    timeout_seconds: int = TIMEOUT_SECONDS
    _forecast_cache: dict = None

    def __post_init__(self) -> None:
        self._forecast_cache = _MOUNTAIN_FORECAST_CACHE

    def get_point_forecast(self, *, lat: float, lon: float, hours: int) -> WeatherPointResponse:
        if hours not in ALLOWED_HOURS:
            raise WeatherServiceError(
                f"Unsupported forecast window: {hours}. Allowed values are 24, 48, and 72 hours.",
                status_code=422,
            )

        payload = self._fetch_forecast_payload(lat=lat, lon=lon, hours=hours)
        return self._build_response(
            payload=payload,
            requested_lat=lat,
            requested_lon=lon,
            hours=hours,
        )

    def compare_mountain_forecasts(
        self, *, start_date: date, end_date: date, name: str | None = None,
        state: str | None = None, limit: int = 15, mountain_ids: list[str] | None = None,
        mountains: list[Mountain] | None = None, metric: str = "snowfall", direction: str | None = None,
        detailed_limit: int | None = None,
    ) -> MountainComparisonResponse:
        if start_date > end_date:
            raise WeatherServiceError("start_date must be on or before end_date.", status_code=422)
        # The current curated registry is New Hampshire; date limits align with its
        # Open-Meteo auto timezone and with the local calendar-day selection below.
        today = datetime.now(ZoneInfo("America/New_York")).date()
        if start_date < today:
            raise WeatherServiceError("Past forecast dates are unsupported.", status_code=422)
        if end_date > today + timedelta(days=15):
            raise WeatherServiceError("Forecast dates must fall within the next 16 calendar days.", status_code=422)
        if mountains is not None:
            candidates = list(dict((item.id, item) for item in mountains).values())[:MAX_MOUNTAIN_CANDIDATES]
        elif mountain_ids is None:
            candidates = search_mountains(name=name, state=state, limit=min(max(limit, 1), MAX_MOUNTAIN_CANDIDATES))
        else:
            registry = {mountain.id: mountain for mountain in MOUNTAINS}
            if any(mountain_id not in registry for mountain_id in mountain_ids):
                raise WeatherServiceError("One or more mountain IDs are not in the curated registry.", status_code=422)
            candidates = [registry[mountain_id] for mountain_id in dict.fromkeys(mountain_ids)][:MAX_MOUNTAIN_CANDIDATES]
        results: list[MountainForecastResult] = []
        failures: list[dict[str, str]] = []
        detailed_ids = {item.id for item in candidates}
        if detailed_limit is not None:
            payloads = self._fetch_ranking_payloads(candidates, start_date, end_date, metric)
            ranked_candidates: list[tuple[float | None, Mountain]] = []
            for mountain in candidates:
                payload = payloads.get(mountain.id)
                if payload is None:
                    failures.append({"mountain_id": mountain.id, "error": "No ranking forecast was returned."})
                    continue
                result = summarize_mountain_forecast(mountain=mountain, payload=payload, start_date=start_date, end_date=end_date)
                result.weather_details_loaded = False
                results.append(result)
                value = getattr(result, {"snowfall": "snowfall_total_inches", "wind_speed": "peak_wind_mph", "wind_gust": "peak_gust_mph", "temperature_min": "temperature_min_f", "temperature_max": "temperature_max_f"}.get(metric, "snowfall_total_inches"))
                ranked_candidates.append((value, mountain))
            reverse = direction == "descending" if direction else metric in {"snowfall", "temperature_max"}
            ranked_candidates.sort(key=lambda pair: ((-(pair[0] or 0) if reverse else (pair[0] if pair[0] is not None else float("inf"))), pair[1].id))
            detailed_ids = {mountain.id for value, mountain in ranked_candidates if value is not None}
            ordered_detail_ids = [mountain.id for value, mountain in ranked_candidates if value is not None][:max(0, detailed_limit)]
            detailed_ids = set(ordered_detail_ids)
        for mountain in candidates:
            if mountain.id not in detailed_ids:
                continue
            try:
                cache_key = (mountain.latitude, mountain.longitude, start_date, end_date)
                cached = self._forecast_cache.get(cache_key)
                if cached and cached[0] > time.monotonic():
                    payload = cached[1]
                else:
                    payload = self._fetch_date_forecast_payload(mountain=mountain)
                    self._forecast_cache[cache_key] = (time.monotonic() + 1800, payload)
                results.append(summarize_mountain_forecast(
                    mountain=mountain, payload=payload, start_date=start_date, end_date=end_date
                ))
            except WeatherServiceError as exc:
                failures.append({"mountain_id": mountain.id, "error": exc.message})
        results = list({item.mountain_id: item for item in results}.values())
        ranked = sorted(
            (item for item in results if item.snowfall_total_inches is not None),
            key=lambda item: (-item.snowfall_total_inches, item.mountain_id),
        )
        unranked = [item for item in results if item.snowfall_total_inches is None]
        return MountainComparisonResponse(
            requested_start_date=start_date.isoformat(), requested_end_date=end_date.isoformat(),
            date_semantics="Inclusive mountain-local calendar dates; snowfall sums hourly values whose local date is within the requested interval.",
            rankings=ranked + unranked, failures=failures,
        )

    def _fetch_ranking_payloads(self, mountains: list[Mountain], start_date: date, end_date: date, metric: str) -> dict[str, dict[str, Any]]:
        fields = {"snowfall": "snowfall", "wind_speed": "wind_speed_10m", "wind_gust": "wind_gusts_10m", "temperature_min": "temperature_2m", "temperature_max": "temperature_2m"}
        field = fields.get(metric, "snowfall")
        pending: list[Mountain] = []
        output: dict[str, dict[str, Any]] = {}
        for mountain in mountains:
            key = (mountain.latitude, mountain.longitude, start_date, end_date, f"rank:{metric}")
            cached = self._forecast_cache.get(key)
            if cached and cached[0] > time.monotonic():
                output[mountain.id] = cached[1]
            else:
                pending.append(mountain)
        if pending:
            query = parse.urlencode({
                "latitude": ",".join(str(item.latitude) for item in pending),
                "longitude": ",".join(str(item.longitude) for item in pending),
                "hourly": field, "forecast_days": 16, "temperature_unit": "fahrenheit",
                "wind_speed_unit": "mph", "precipitation_unit": "inch", "timezone": "auto",
            })
            try:
                payload = self._request_payload(query)
                payloads = payload if isinstance(payload, list) else [payload]
                if len(payloads) != len(pending):
                    raise WeatherServiceError("Open-Meteo returned an incomplete batch forecast.")
                for mountain, item in zip(pending, payloads):
                    if isinstance(item, dict):
                        output[mountain.id] = item
                        self._forecast_cache[(mountain.latitude, mountain.longitude, start_date, end_date, f"rank:{metric}")] = (time.monotonic() + 1800, item)
            except WeatherServiceError:
                # The same public endpoint may reject unusually large coordinate batches; retry singly.
                for mountain in pending:
                    try:
                        query = parse.urlencode({"latitude": mountain.latitude, "longitude": mountain.longitude, "hourly": field, "forecast_days": 16, "temperature_unit": "fahrenheit", "wind_speed_unit": "mph", "precipitation_unit": "inch", "timezone": "auto"})
                        item = self._request_payload(query)
                        output[mountain.id] = item
                        self._forecast_cache[(mountain.latitude, mountain.longitude, start_date, end_date, f"rank:{metric}")] = (time.monotonic() + 1800, item)
                    except WeatherServiceError:
                        continue
        return output

    def _fetch_date_forecast_payload(self, *, mountain: Mountain) -> dict[str, Any]:
        query = parse.urlencode({
            "latitude": mountain.latitude, "longitude": mountain.longitude,
            "hourly": "snowfall,precipitation,temperature_2m,wind_speed_10m,wind_gusts_10m,weather_code",
            "forecast_days": 16, "temperature_unit": "fahrenheit", "wind_speed_unit": "mph",
            "precipitation_unit": "inch", "timezone": "auto",
        })
        return self._request_payload(query)

    def get_grid_forecast(
        self,
        *,
        north: float,
        south: float,
        east: float,
        west: float,
        hours: int,
        resolution: int,
    ) -> WeatherGridResponse:
        if hours not in ALLOWED_HOURS:
            raise WeatherServiceError(
                f"Unsupported forecast window: {hours}. Allowed values are 24, 48, and 72 hours.",
                status_code=422,
            )

        sample_points = self._build_sample_grid(
            north=north,
            south=south,
            east=east,
            west=west,
            resolution=resolution,
        )

        successes: list[tuple[int, WeatherPointResponse]] = []
        failures: list[tuple[int, GridSampleFailure]] = []

        max_workers = min(MAX_CONCURRENT_GRID_REQUESTS, len(sample_points))
        with ThreadPoolExecutor(max_workers=max_workers) as executor:
            future_map = {
                executor.submit(
                    self.get_point_forecast,
                    lat=latitude,
                    lon=longitude,
                    hours=hours,
                ): (index, latitude, longitude)
                for index, latitude, longitude in sample_points
            }

            for future in as_completed(future_map):
                index, latitude, longitude = future_map[future]
                try:
                    point_forecast = future.result()
                except WeatherServiceError as exc:
                    failures.append(
                        (
                            index,
                            GridSampleFailure(
                                requested_latitude=latitude,
                                requested_longitude=longitude,
                                status_code=exc.status_code,
                                error=exc.message,
                            ),
                        )
                    )
                else:
                    successes.append((index, point_forecast))

        if not successes:
            failure = sorted(failures, key=lambda item: item[0])[0][1]
            raise WeatherServiceError(
                (
                    "All grid weather samples failed. "
                    f"First upstream error: {failure.error}"
                ),
                status_code=failure.status_code,
            )

        ordered_successes = [item[1] for item in sorted(successes, key=lambda item: item[0])]
        ordered_failures = [item[1] for item in sorted(failures, key=lambda item: item[0])]
        features = [self._build_grid_feature(point_forecast) for point_forecast in ordered_successes]
        first_success = ordered_successes[0]
        forecast_timezones = sorted(
            {
                point_forecast.forecast_window.timezone
                for point_forecast in ordered_successes
            }
        )

        return WeatherGridResponse(
            features=features,
            metadata=GridWeatherMetadata(
                requested_bounds=RequestedBounds(
                    north=north,
                    south=south,
                    east=east,
                    west=west,
                ),
                forecast_window=first_success.forecast_window,
                sampling_dimensions=GridSamplingDimensions(
                    rows=resolution,
                    columns=resolution,
                    total_requested_points=len(sample_points),
                ),
                forecast_timezones=forecast_timezones,
                units=first_success.units,
                source=first_success.source,
                source_url=first_success.source_url,
                timezone_note=first_success.timezone_note,
                interpolation_note=(
                    "This response contains bounded point samples only. Interpolation and continuous "
                    "weather surfaces are not implemented yet, so this is not a precise mountain-scale forecast."
                ),
                successful_points=len(ordered_successes),
                failed_points_count=len(ordered_failures),
                failed_points=ordered_failures,
            ),
        )

    def get_snowfall_forecast_grid(
        self, *, north: float, south: float, east: float, west: float,
        buffer_km: float = SNOWFALL_GRID_BUFFER_KM,
    ) -> SnowfallGridResponse:
        if north <= south or east <= west:
            raise WeatherServiceError("north/east bounds must exceed south/west bounds.", status_code=422)
        if north - south > MAX_SNOWFALL_GRID_SPAN_DEGREES or east - west > MAX_SNOWFALL_GRID_SPAN_DEGREES:
            raise WeatherServiceError(
                f"Requested snowfall viewport is too large; zoom in below {MAX_SNOWFALL_GRID_SPAN_DEGREES:g} degrees per axis.",
                status_code=422,
            )
        if not 0 <= buffer_km <= 10:
            raise WeatherServiceError("Snowfall grid buffer must be between 0 and 10 km.", status_code=422)

        sampled_bounds = self._buffer_snowfall_bounds(
            north=north, south=south, east=east, west=west, buffer_km=buffer_km,
        )
        rows, columns, spacing_km = self._snowfall_grid_dimensions(
            bounds=sampled_bounds,
            target_spacing_km=SNOWFALL_GRID_TARGET_SPACING_KM,
            max_samples=MAX_SNOWFALL_GRID_SAMPLES,
        )
        points = self._build_snowfall_sample_grid(
            bounds=sampled_bounds, rows=rows, columns=columns,
        )
        output: list[SnowfallGridSample | None] = [None] * len(points)
        failures: list[SnowfallGridFailure] = []
        success_count = 0
        model_name: str | None = None

        with ThreadPoolExecutor(max_workers=min(MAX_CONCURRENT_SNOWFALL_REQUESTS, len(points))) as executor:
            future_map = {
                executor.submit(self._fetch_snowfall_hourly, latitude=lat, longitude=lon):
                    (index, row, column, lat, lon)
                for index, row, column, lat, lon in points
            }
            for future in as_completed(future_map):
                index, row, column, lat, lon = future_map[future]
                try:
                    hourly_times, snowfall_values, returned_model = future.result()
                except WeatherServiceError as exc:
                    failures.append(SnowfallGridFailure(
                        row=row, column=column, latitude=lat, longitude=lon,
                        status_code=exc.upstream_status_code or exc.status_code, error=exc.message,
                    ))
                    output[index] = SnowfallGridSample(
                        row=row, column=column, latitude=lat, longitude=lon,
                        hourly_times=[None] * SNOWFALL_FORECAST_HOURS,
                        hourly_snowfall_inches=[None] * SNOWFALL_FORECAST_HOURS,
                    )
                else:
                    success_count += 1
                    model_name = model_name or returned_model
                    output[index] = SnowfallGridSample(
                        row=row, column=column, latitude=lat, longitude=lon,
                        hourly_times=hourly_times,
                        hourly_snowfall_inches=snowfall_values,
                    )

        if success_count == 0:
            if failures and any(item.status_code == 429 for item in failures):
                raise WeatherServiceError(
                    "Open-Meteo rate limit reached while loading the snowfall grid.", status_code=429,
                    upstream_status_code=429,
                )
            first_error = failures[0].error if failures else "No snowfall samples were generated."
            raise WeatherServiceError(f"All snowfall grid samples failed. {first_error}", status_code=502)

        samples = [sample for sample in output if sample is not None]
        return SnowfallGridResponse(
            metadata=SnowfallGridMetadata(
                requested_bounds={"north": north, "south": south, "east": east, "west": west},
                sampled_bounds=sampled_bounds,
                rows=rows,
                columns=columns,
                target_spacing_km=SNOWFALL_GRID_TARGET_SPACING_KM,
                effective_spacing_km=round(spacing_km, 2),
                buffer_km=buffer_km,
                forecast_hours=SNOWFALL_FORECAST_HOURS,
                source="Open-Meteo Forecast API",
                source_url=OPEN_METEO_FORECAST_URL,
                model=model_name,
                timezone_note=(
                    "Hourly timestamps are preserved in each point's Open-Meteo auto timezone. "
                    "Timeline values use forecast-hour indices 0 through 72 from each point's first returned hour."
                ),
                successful_points=success_count,
                usable_points=sum(
                    any(value is not None for value in sample.hourly_snowfall_inches)
                    for sample in samples
                ),
                failed_points_count=len(failures),
                failed_points=sorted(failures, key=lambda item: (item.row, item.column)),
            ),
            samples=samples,
        )

    def _fetch_snowfall_hourly(
        self, *, latitude: float, longitude: float
    ) -> tuple[list[str | None], list[float | None], str | None]:
        query = parse.urlencode({
            "latitude": latitude,
            "longitude": longitude,
            "hourly": "snowfall",
            "forecast_hours": SNOWFALL_FORECAST_HOURS,
            "precipitation_unit": "inch",
            "timezone": "auto",
        })
        payload = self._request_payload(query)
        hourly = payload.get("hourly")
        if not isinstance(hourly, dict) or not isinstance(hourly.get("snowfall"), list):
            raise WeatherServiceError("Open-Meteo returned no hourly snowfall series.", status_code=502)
        times = hourly.get("time") if isinstance(hourly.get("time"), list) else []
        units = payload.get("hourly_units") if isinstance(payload.get("hourly_units"), dict) else {}
        source_unit = str(units.get("snowfall", "unknown"))
        values: list[float | None] = []
        output_times: list[str | None] = []
        raw_snowfall = hourly["snowfall"]
        for index in range(SNOWFALL_FORECAST_HOURS):
            stamp = times[index] if index < len(times) else None
            output_times.append(str(stamp) if stamp is not None else None)
            value = raw_snowfall[index] if index < len(raw_snowfall) else None
            if value is None:
                values.append(None)
                continue
            try:
                numeric = float(value)
                if not math.isfinite(numeric):
                    values.append(None)
                else:
                    values.append(self._normalize_snowfall(value=numeric, source_unit=source_unit))
            except (TypeError, ValueError, WeatherServiceError):
                values.append(None)
        model = payload.get("model")
        return output_times, values, str(model) if model is not None else None

    @staticmethod
    def _buffer_snowfall_bounds(
        *, north: float, south: float, east: float, west: float, buffer_km: float,
    ) -> dict[str, float]:
        mid_latitude = (north + south) / 2
        latitude_buffer = buffer_km / 111.32
        longitude_scale = max(0.05, math.cos(math.radians(mid_latitude)))
        longitude_buffer = buffer_km / (111.32 * longitude_scale)
        return {
            "north": min(85.0, north + latitude_buffer),
            "south": max(-85.0, south - latitude_buffer),
            "east": min(180.0, east + longitude_buffer),
            "west": max(-180.0, west - longitude_buffer),
        }

    @staticmethod
    def _snowfall_grid_dimensions(
        *, bounds: dict[str, float], target_spacing_km: float, max_samples: int,
    ) -> tuple[int, int, float]:
        middle_lat = (bounds["north"] + bounds["south"]) / 2
        height_km = (bounds["north"] - bounds["south"]) * 111.32
        width_km = (bounds["east"] - bounds["west"]) * 111.32 * max(0.05, math.cos(math.radians(middle_lat)))

        def dimensions(spacing: float) -> tuple[int, int]:
            row_count = max(2, math.ceil(height_km / spacing) + 1)
            column_count = max(2, math.ceil(width_km / spacing) + 1)
            return row_count, column_count

        rows, columns = dimensions(target_spacing_km)
        if rows * columns > max_samples:
            low = target_spacing_km
            high = max(height_km, width_km, target_spacing_km)
            for _ in range(48):
                middle = (low + high) / 2
                candidate_rows, candidate_columns = dimensions(middle)
                if candidate_rows * candidate_columns > max_samples:
                    low = middle
                else:
                    high = middle
            rows, columns = dimensions(high)
        effective_spacing = max(
            height_km / (rows - 1),
            width_km / (columns - 1),
        )
        return rows, columns, effective_spacing

    @staticmethod
    def _build_snowfall_sample_grid(
        *, bounds: dict[str, float], rows: int, columns: int,
    ) -> list[tuple[int, int, int, float, float]]:
        points: list[tuple[int, int, int, float, float]] = []
        for row in range(rows):
            latitude = bounds["north"] - (bounds["north"] - bounds["south"]) * row / (rows - 1)
            for column in range(columns):
                longitude = bounds["west"] + (bounds["east"] - bounds["west"]) * column / (columns - 1)
                points.append((row * columns + column, row, column, round(latitude, 6), round(longitude, 6)))
        return points

    def _fetch_forecast_payload(self, *, lat: float, lon: float, hours: int) -> dict[str, Any]:
        query = parse.urlencode(
            {
                "latitude": lat,
                "longitude": lon,
                "hourly": ",".join(
                    [
                        "snowfall",
                        "precipitation",
                        "temperature_2m",
                        "wind_speed_10m",
                        "wind_direction_10m",
                        "wind_gusts_10m",
                    ]
                ),
                "forecast_hours": hours,
                "temperature_unit": "fahrenheit",
                "wind_speed_unit": "mph",
                "precipitation_unit": "inch",
                "timezone": "auto",
            }
        )
        return self._request_payload(query)

    def _request_payload(self, query: str) -> Any:
        url = f"{OPEN_METEO_FORECAST_URL}?{query}"
        request_object = request.Request(url, headers={"User-Agent": "SnowScoutAI/0.1"})

        try:
            with request.urlopen(request_object, timeout=self.timeout_seconds) as response:
                raw_payload = response.read().decode("utf-8")
        except error.HTTPError as exc:
            raise WeatherServiceError(
                f"Open-Meteo request failed with status {exc.code}.",
                status_code=502,
                upstream_status_code=exc.code,
            ) from exc
        except error.URLError as exc:
            if isinstance(exc.reason, socket.timeout):
                raise WeatherServiceError(
                    "Open-Meteo request timed out.",
                    status_code=504,
                ) from exc
            raise WeatherServiceError(
                f"Open-Meteo request failed: {exc.reason}.",
                status_code=502,
            ) from exc
        except TimeoutError as exc:
            raise WeatherServiceError(
                "Open-Meteo request timed out.",
                status_code=504,
            ) from exc

        try:
            payload = json.loads(raw_payload)
        except json.JSONDecodeError as exc:
            raise WeatherServiceError(
                "Open-Meteo returned malformed JSON.",
                status_code=502,
            ) from exc

        if not isinstance(payload, (dict, list)):
            raise WeatherServiceError(
                "Open-Meteo returned an unexpected response structure.",
                status_code=502,
            )

        return payload

    def _build_response(
        self,
        *,
        payload: dict[str, Any],
        requested_lat: float,
        requested_lon: float,
        hours: int,
    ) -> WeatherPointResponse:
        hourly = self._expect_mapping(payload, "hourly")
        hourly_units = self._expect_mapping(payload, "hourly_units")

        time_values = self._expect_list(hourly, "time")
        snowfall_values = self._expect_list(hourly, "snowfall")
        precipitation_payload = hourly.get("precipitation")
        precipitation_values = precipitation_payload if isinstance(precipitation_payload, list) else [None] * len(time_values)
        temperature_values = self._expect_list(hourly, "temperature_2m")
        wind_speed_values = self._expect_list(hourly, "wind_speed_10m")
        wind_direction_values = self._expect_list(hourly, "wind_direction_10m")
        wind_gust_values = self._expect_list(hourly, "wind_gusts_10m")

        series_lengths = {
            len(time_values),
            len(snowfall_values),
            len(precipitation_values),
            len(temperature_values),
            len(wind_speed_values),
            len(wind_direction_values),
            len(wind_gust_values),
        }
        if len(series_lengths) != 1:
            raise WeatherServiceError(
                "Open-Meteo returned mismatched hourly series lengths.",
                status_code=502,
            )

        if not time_values:
            raise WeatherServiceError(
                "Open-Meteo returned no hourly forecast data.",
                status_code=502,
            )

        snowfall_source_unit = str(hourly_units.get("snowfall", "unknown"))
        normalized_snowfall = [
            self._normalize_snowfall(value=value, source_unit=snowfall_source_unit)
            for value in snowfall_values
        ]

        hourly_entries = [
            HourlyForecastEntry(
                time=str(time_values[index]),
                temperature_2m=float(temperature_values[index]),
                snowfall=normalized_snowfall[index],
                precipitation=(float(precipitation_values[index]) if precipitation_values[index] is not None else None),
                wind_speed_10m=float(wind_speed_values[index]),
                wind_direction_10m=float(wind_direction_values[index]),
                wind_gusts_10m=float(wind_gust_values[index]),
            )
            for index in range(len(time_values))
        ]

        return WeatherPointResponse(
            requested_coordinates=RequestedCoordinates(
                latitude=requested_lat,
                longitude=requested_lon,
            ),
            resolved_coordinates=ResolvedCoordinates(
                latitude=float(payload.get("latitude", requested_lat)),
                longitude=float(payload.get("longitude", requested_lon)),
            ),
            forecast_window=ForecastWindow(
                hours_requested=hours,
                start_time=hourly_entries[0].time,
                end_time=hourly_entries[-1].time,
                timezone=str(payload.get("timezone", "GMT")),
                utc_offset_seconds=int(payload.get("utc_offset_seconds", 0)),
            ),
            source="Open-Meteo Forecast API",
            source_url=OPEN_METEO_FORECAST_URL,
            timezone_note=(
                "Hourly timestamps are returned exactly as provided by Open-Meteo using the "
                "response timezone and utc_offset_seconds values."
            ),
            units=WeatherUnits(
                temperature=str(hourly_units.get("temperature_2m", "°F")),
                wind_speed=str(hourly_units.get("wind_speed_10m", "mph")),
                wind_direction=str(hourly_units.get("wind_direction_10m", "°")),
                wind_gust=str(hourly_units.get("wind_gusts_10m", "mph")),
                snowfall="inch",
                snowfall_source=snowfall_source_unit,
                time=str(hourly_units.get("time", "iso8601")),
            ),
            hourly=hourly_entries,
            total_forecast_snowfall=round(sum(normalized_snowfall), 3),
            peak_hourly_wind_speed=round(max(float(value) for value in wind_speed_values), 3),
            peak_hourly_wind_gust=round(max(float(value) for value in wind_gust_values), 3),
            temperature_summary=TemperatureSummary(
                minimum=round(min(float(value) for value in temperature_values), 3),
                maximum=round(max(float(value) for value in temperature_values), 3),
                average=round(mean(float(value) for value in temperature_values), 3),
            ),
        )

    @staticmethod
    def _expect_mapping(payload: dict[str, Any], key: str) -> dict[str, Any]:
        value = payload.get(key)
        if not isinstance(value, dict):
            raise WeatherServiceError(
                f"Open-Meteo response is missing the '{key}' object.",
                status_code=502,
            )
        return value

    @staticmethod
    def _expect_list(payload: dict[str, Any], key: str) -> list[Any]:
        value = payload.get(key)
        if not isinstance(value, list):
            raise WeatherServiceError(
                f"Open-Meteo response is missing the '{key}' series.",
                status_code=502,
            )
        return value

    @staticmethod
    def _normalize_snowfall(*, value: Any, source_unit: str) -> float:
        numeric_value = float(value)
        lowered = source_unit.strip().lower()

        if lowered in {"inch", "in"}:
            return round(numeric_value, 3)
        if lowered == "cm":
            return round(numeric_value * SNOWFALL_INCHES_PER_CM, 3)
        if lowered == "mm":
            return round(numeric_value * SNOWFALL_INCHES_PER_MM, 3)

        raise WeatherServiceError(
            f"Unsupported snowfall unit from Open-Meteo: {source_unit}.",
            status_code=502,
        )

    @staticmethod
    def _build_sample_grid(
        *,
        north: float,
        south: float,
        east: float,
        west: float,
        resolution: int,
    ) -> list[tuple[int, float, float]]:
        latitudes = OpenMeteoWeatherService._linspace(start=north, stop=south, count=resolution)
        longitudes = OpenMeteoWeatherService._linspace(start=west, stop=east, count=resolution)

        sample_points: list[tuple[int, float, float]] = []
        index = 0
        for latitude in latitudes:
            for longitude in longitudes:
                sample_points.append((index, latitude, longitude))
                index += 1

        return sample_points

    @staticmethod
    def _linspace(*, start: float, stop: float, count: int) -> list[float]:
        if count == 1:
            return [round(start, 6)]

        step = (stop - start) / (count - 1)
        return [round(start + step * index, 6) for index in range(count)]

    @staticmethod
    def _build_grid_feature(point_forecast: WeatherPointResponse) -> GridWeatherFeature:
        return GridWeatherFeature(
            geometry=GridPointGeometry(
                coordinates=(
                    point_forecast.requested_coordinates.longitude,
                    point_forecast.requested_coordinates.latitude,
                )
            ),
            properties=GridPointProperties(
                requested_latitude=point_forecast.requested_coordinates.latitude,
                requested_longitude=point_forecast.requested_coordinates.longitude,
                resolved_latitude=point_forecast.resolved_coordinates.latitude,
                resolved_longitude=point_forecast.resolved_coordinates.longitude,
                total_forecast_snowfall=point_forecast.total_forecast_snowfall,
                peak_hourly_wind_speed=point_forecast.peak_hourly_wind_speed,
                peak_hourly_wind_gust=point_forecast.peak_hourly_wind_gust,
                temperature_minimum=point_forecast.temperature_summary.minimum,
                temperature_maximum=point_forecast.temperature_summary.maximum,
                temperature_average=point_forecast.temperature_summary.average,
            ),
        )


def get_weather_service() -> OpenMeteoWeatherService:
    return OpenMeteoWeatherService()


_WEATHER_CODE_LABELS: dict[int, str] = {
    0: "Clear",
    1: "Mainly clear",
    2: "Partly cloudy",
    3: "Overcast",
    45: "Fog",
    48: "Rime fog",
    51: "Light drizzle",
    53: "Drizzle",
    55: "Heavy drizzle",
    56: "Light freezing drizzle",
    57: "Freezing drizzle",
    61: "Light rain",
    63: "Rain",
    65: "Heavy rain",
    66: "Light freezing rain",
    67: "Freezing rain",
    71: "Light snow",
    73: "Snow",
    75: "Heavy snow",
    77: "Snow grains",
    80: "Light rain showers",
    81: "Rain showers",
    82: "Heavy rain showers",
    85: "Light snow showers",
    86: "Snow showers",
    95: "Thunderstorm",
    96: "Thunderstorm with hail",
    99: "Heavy thunderstorm with hail",
}


def summarize_mountain_forecast(
    *, mountain: Mountain, payload: dict[str, Any], start_date: date, end_date: date
) -> MountainForecastResult:
    hourly = payload.get("hourly") if isinstance(payload.get("hourly"), dict) else {}
    units = payload.get("hourly_units") if isinstance(payload.get("hourly_units"), dict) else {}
    times = hourly.get("time") if isinstance(hourly.get("time"), list) else []
    limitations: list[str] = []
    selected: list[int] = []
    local_dates: dict[int, date] = {}
    for index, stamp in enumerate(times):
        try:
            local_date = date.fromisoformat(str(stamp)[:10])
        except ValueError:
            continue
        local_dates[index] = local_date
        if start_date <= local_date <= end_date:
            selected.append(index)
    if not selected:
        limitations.append("No hourly data was returned for the requested local calendar dates.")
    available_dates = {local_dates[index] for index in selected if index in local_dates}
    if selected and any(
        date.fromordinal(start_date.toordinal() + offset) not in available_dates
        for offset in range((end_date - start_date).days + 1)
    ):
        limitations.append("One or more requested local calendar dates are outside the returned forecast interval.")

    def numeric_series(key: str) -> list[float | None]:
        series = hourly.get(key)
        if not isinstance(series, list):
            limitations.append(f"{key} data is unavailable.")
            return [None] * len(times)
        values: list[float | None] = []
        for value in series[:len(times)]:
            try:
                values.append(None if value is None else float(value))
            except (TypeError, ValueError):
                values.append(None)
        if len(values) < len(times):
            values.extend([None] * (len(times) - len(values)))
            limitations.append(f"{key} series is partial.")
        if any(values[index] is None for index in selected):
            limitations.append(f"{key} has missing hourly values in the requested interval.")
        return values

    def weather_code_series() -> list[int | None]:
        series = hourly.get("weather_code")
        if not isinstance(series, list):
            return [None] * len(times)
        values: list[int | None] = []
        for value in series[:len(times)]:
            try:
                values.append(None if value is None else int(value))
            except (TypeError, ValueError):
                values.append(None)
        if len(values) < len(times):
            values.extend([None] * (len(times) - len(values)))
        return values

    snowfall = numeric_series("snowfall")
    precipitation = numeric_series("precipitation")
    wind = numeric_series("wind_speed_10m")
    gust = numeric_series("wind_gusts_10m")
    temperature = numeric_series("temperature_2m")
    weather_codes = weather_code_series()
    normalized_snow: list[float | None] = []
    snow_unit = str(units.get("snowfall", "inch"))
    for value in snowfall:
        if value is None:
            normalized_snow.append(None)
        else:
            try:
                normalized_snow.append(OpenMeteoWeatherService._normalize_snowfall(value=value, source_unit=snow_unit))
            except WeatherServiceError:
                limitations.append(f"Unsupported snowfall unit '{snow_unit}'.")
                normalized_snow.append(None)

    def is_complete(values: list[float | None]) -> bool:
        return (
            bool(selected)
            and all(values[i] is not None for i in selected)
            and not any("outside the returned forecast interval" in limitation for limitation in limitations)
        )

    def selected_values(values: list[float | None]) -> list[float]:
        return [values[i] for i in selected if values[i] is not None]

    def round_sum(values: list[float | None], indexes: list[int]) -> float | None:
        picked = [values[index] for index in indexes]
        if not picked or any(value is None for value in picked):
            return None
        return round(sum(float(value) for value in picked if value is not None), 3)

    def describe_conditions(codes: list[int | None]) -> str | None:
        usable = [code for code in codes if code is not None]
        if not usable:
            return None
        code = sorted(Counter(usable).items(), key=lambda item: (-item[1], -item[0]))[0][0]
        return _WEATHER_CODE_LABELS.get(code)

    total = round(sum(normalized_snow[i] or 0 for i in selected), 3) if is_complete(normalized_snow) else None
    precipitation_total = round(sum(precipitation[i] or 0 for i in selected), 3) if is_complete(precipitation) else None
    winds, gusts, temps = selected_values(wind), selected_values(gust), selected_values(temperature)

    daily_weather: list[dict[str, str | float | None]] = []
    for offset in range((end_date - start_date).days + 1):
        day = date.fromordinal(start_date.toordinal() + offset)
        day_indexes = [index for index in selected if local_dates.get(index) == day]
        if not day_indexes:
            continue
        day_temps = [temperature[index] for index in day_indexes if temperature[index] is not None]
        day_winds = [wind[index] for index in day_indexes if wind[index] is not None]
        day_gusts = [gust[index] for index in day_indexes if gust[index] is not None]
        daily_weather.append({
            "date": day.isoformat(),
            "snowfall_inches": round_sum(normalized_snow, day_indexes),
            "precipitation_inches": round_sum(precipitation, day_indexes),
            "temperature_min_f": round(min(day_temps), 2) if day_temps else None,
            "temperature_max_f": round(max(day_temps), 2) if day_temps else None,
            "peak_wind_mph": round(max(day_winds), 2) if day_winds else None,
            "peak_gust_mph": round(max(day_gusts), 2) if day_gusts else None,
            "conditions": describe_conditions([weather_codes[index] for index in day_indexes]),
        })

    if selected and not (start_date <= date.fromisoformat(str(times[selected[0]])[:10])):
        limitations.append("Requested interval begins before available forecast data.")
    return MountainForecastResult(
        mountain_id=mountain.id, name=mountain.name, state=mountain.state,
        latitude=mountain.latitude, longitude=mountain.longitude,
        requested_start_date=start_date.isoformat(), requested_end_date=end_date.isoformat(),
        actual_start_time=str(times[selected[0]]) if selected else None,
        actual_end_time=str(times[selected[-1]]) if selected else None,
        timezone=str(payload.get("timezone")) if payload.get("timezone") else None,
        snowfall_total_inches=total,
        precipitation_total_inches=precipitation_total,
        peak_wind_mph=round(max(winds), 2) if winds else None,
        peak_gust_mph=round(max(gusts), 2) if gusts else None,
        temperature_min_f=round(min(temps), 2) if temps else None,
        temperature_max_f=round(max(temps), 2) if temps else None,
        daily_weather=daily_weather,
        source="Open-Meteo Forecast API", model=str(payload.get("model")) if payload.get("model") else None,
        limitations=list(dict.fromkeys(limitations)), elevation_m=mountain.elevation_m,
        destination_type=mountain.destination_type, coordinate_type=mountain.coordinate_type,
    )
