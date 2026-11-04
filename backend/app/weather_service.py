from __future__ import annotations

import json
import socket
from dataclasses import dataclass
from statistics import mean
from typing import Any
from urllib import error, parse, request

from .weather_models import (
    ForecastWindow,
    HourlyForecastEntry,
    RequestedCoordinates,
    ResolvedCoordinates,
    TemperatureSummary,
    WeatherPointResponse,
    WeatherUnits,
)

OPEN_METEO_FORECAST_URL = "https://api.open-meteo.com/v1/forecast"
ALLOWED_HOURS = {24, 48, 72}
TIMEOUT_SECONDS = 10
SNOWFALL_INCHES_PER_CM = 0.3937007874
SNOWFALL_INCHES_PER_MM = 0.03937007874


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


def get_weather_service() -> OpenMeteoWeatherService:
    return OpenMeteoWeatherService()
