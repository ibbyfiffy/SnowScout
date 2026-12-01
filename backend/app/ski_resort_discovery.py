from __future__ import annotations

import math
import sqlite3
from dataclasses import dataclass
from pathlib import Path

from .mountain_discovery import EARTH_RADIUS_MILES, normalize_mountain_name
from .mountain_registry import Mountain

MAX_RADIUS_MILES = 200
DEFAULT_DATABASE_PATH = Path(__file__).resolve().parents[1] / "data" / "ski_resorts.sqlite3"


class SkiResortDiscoveryError(ValueError):
    pass


@dataclass
class SkiResortDiscoveryService:
    database_path: Path = DEFAULT_DATABASE_PATH

    def __post_init__(self) -> None:
        self.database_path = Path(self.database_path).resolve()

    def _connect(self) -> sqlite3.Connection:
        if not self.database_path.is_file():
            raise SkiResortDiscoveryError(
                f"Local ski resort database is missing at {self.database_path}. "
                "Run backend/scripts/import_ski_resorts.py to create it."
            )
        connection = sqlite3.connect(f"file:{self.database_path.as_posix()}?mode=ro", uri=True, timeout=5)
        connection.row_factory = sqlite3.Row
        return connection

    def discover_state(self, state: str, *, limit: int | None = None) -> list[Mountain]:
        code = state.strip().upper()
        with self._connect() as connection:
            sql = "SELECT * FROM ski_resorts WHERE state = ? ORDER BY elevation_m DESC, normalized_name, resort_id"
            parameters: tuple[object, ...] = (code,)
            if limit is not None:
                sql += " LIMIT ?"
                parameters += (max(0, int(limit)),)
            rows = connection.execute(sql, parameters).fetchall()
        return [self._to_mountain(row) for row in rows]

    def search_name(self, name: str, *, state: str | None = None, limit: int = 15) -> list[Mountain]:
        normalized = normalize_mountain_name(name)
        if not normalized:
            return []
        queries = [normalized]
        if normalized.startswith("mount "):
            queries.append("mtn " + normalized[len("mount "):])
        state_clause = " AND state = ?" if state else ""
        clauses = " OR ".join("(normalized_name = ? OR normalized_name LIKE ?)" for _ in queries)
        parameters: list[object] = [value for query in queries for value in (query, f"%{query}%")]
        if state:
            parameters.append(state)
        parameters.extend([normalized, max(1, min(int(limit), 15))])
        with self._connect() as connection:
            rows = connection.execute(
                "SELECT * FROM ski_resorts WHERE (" + clauses + ")"
                + state_clause
                + " ORDER BY CASE WHEN normalized_name = ? THEN 0 ELSE 1 END, resort_id LIMIT ?",
                parameters,
            ).fetchall()
        return [self._to_mountain(row) for row in rows]

    def resolve_center(self, name: str, *, state: str | None = None) -> Mountain:
        results = self.search_name(name, state=state, limit=15)
        if not results:
            raise SkiResortDiscoveryError(f"No ski resort matched radius center '{name}'.")
        exact = [item for item in results if normalize_mountain_name(item.name) == normalize_mountain_name(name)]
        candidates = exact or results
        if len(candidates) > 1 and state is None:
            states = {item.state for item in candidates}
            if len(states) > 1:
                raise SkiResortDiscoveryError(f"The ski resort name '{name}' is ambiguous; specify its state.")
        return candidates[0]

    def discover_radius(
        self, latitude: float, longitude: float, radius_miles: float, *, state: str | None = None,
    ) -> list[Mountain]:
        radius = min(max(float(radius_miles), 1), MAX_RADIUS_MILES)
        latitude_delta = radius / 69.0
        longitude_delta = min(180.0, radius / (69.0 * max(abs(math.cos(math.radians(latitude))), 0.01)))
        south, north = max(-90.0, latitude - latitude_delta), min(90.0, latitude + latitude_delta)
        west, east = longitude - longitude_delta, longitude + longitude_delta
        if west < -180 or east > 180:
            lon_clause = "(longitude >= ? OR longitude <= ?)"
            lon_params = (west + 360 if west < -180 else west, east - 360 if east > 180 else east)
        else:
            lon_clause = "longitude BETWEEN ? AND ?"
            lon_params = (west, east)
        state_clause = " AND state = ?" if state else ""
        with self._connect() as connection:
            rows = connection.execute(
                "SELECT * FROM ski_resorts WHERE latitude BETWEEN ? AND ? AND " + lon_clause + state_clause,
                (south, north, *lon_params, *((state,) if state else ())),
            ).fetchall()
        matches = [self._to_mountain(row) for row in rows if self._distance_miles(latitude, longitude, row["latitude"], row["longitude"]) <= radius]
        matches.sort(key=lambda item: (item.elevation_m is None, -(item.elevation_m or 0), item.id))
        return matches

    @staticmethod
    def _to_mountain(row: sqlite3.Row) -> Mountain:
        return Mountain(
            id=str(row["resort_id"]), name=str(row["resort_name"]),
            latitude=float(row["latitude"]), longitude=float(row["longitude"]),
            state=str(row["state"]), provenance="OpenSkiData / OpenSkiMap ski resort",
            elevation_m=float(row["elevation_m"]) if row["elevation_m"] is not None else None,
            destination_type="ski_resort", coordinate_type=str(row["coordinate_type"]),
        )

    @staticmethod
    def _distance_miles(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
        phi1, phi2 = math.radians(lat1), math.radians(lat2)
        delta_phi, delta_lambda = phi2 - phi1, math.radians(lon2 - lon1)
        haversine = math.sin(delta_phi / 2) ** 2 + math.cos(phi1) * math.cos(phi2) * math.sin(delta_lambda / 2) ** 2
        return 2 * EARTH_RADIUS_MILES * math.asin(min(1.0, math.sqrt(haversine)))
