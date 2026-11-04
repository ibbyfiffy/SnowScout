from __future__ import annotations

import json
import socket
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
)

OPEN_METEO_FORECAST_URL = "https://api.open-meteo.com/v1/forecast"
ALLOWED_HOURS = {24, 48, 72}
TIMEOUT_SECONDS = 10
SNOWFALL_INCHES_PER_CM = 0.3937007874
SNOWFALL_INCHES_PER_MM = 0.03937007874
MAX_CONCURRENT_GRID_REQUESTS = 4


class WeatherServiceError(Exception):
    def __init__(self, message: str, *, status_code: int = 502) -> None:
        super().__init__(message)
        self.message = message
        self.status_code = status_code


@dataclass(slots=True)
class OpenMeteoWeatherService:
    timeout_seconds: int = TIMEOUT_SECONDS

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

    def _fetch_forecast_payload(self, *, lat: float, lon: float, hours: int) -> dict[str, Any]:
        query = parse.urlencode(
            {
                "latitude": lat,
                "longitude": lon,
                "hourly": ",".join(
                    [
                        "snowfall",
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
        url = f"{OPEN_METEO_FORECAST_URL}?{query}"
        request_object = request.Request(url, headers={"User-Agent": "SnowScoutAI/0.1"})

        try:
            with request.urlopen(request_object, timeout=self.timeout_seconds) as response:
                raw_payload = response.read().decode("utf-8")
        except error.HTTPError as exc:
            raise WeatherServiceError(
                f"Open-Meteo request failed with status {exc.code}.",
                status_code=502,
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

        if not isinstance(payload, dict):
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
        temperature_values = self._expect_list(hourly, "temperature_2m")
        wind_speed_values = self._expect_list(hourly, "wind_speed_10m")
        wind_direction_values = self._expect_list(hourly, "wind_direction_10m")
        wind_gust_values = self._expect_list(hourly, "wind_gusts_10m")

        series_lengths = {
            len(time_values),
            len(snowfall_values),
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
