from __future__ import annotations

import math
import re
import sqlite3
import unicodedata
from dataclasses import dataclass
from pathlib import Path

from .mountain_registry import Mountain

MAX_RADIUS_MILES = 200
DEFAULT_DATABASE_PATH = Path(__file__).resolve().parents[1] / "data" / "gnis_summits.sqlite3"
STATE_CODES = {
    "Alabama": "AL", "Alaska": "AK", "Arizona": "AZ", "Arkansas": "AR", "California": "CA",
    "Colorado": "CO", "Connecticut": "CT", "Delaware": "DE", "Florida": "FL", "Georgia": "GA",
    "Hawaii": "HI", "Idaho": "ID", "Illinois": "IL", "Indiana": "IN", "Iowa": "IA", "Kansas": "KS",
    "Kentucky": "KY", "Louisiana": "LA", "Maine": "ME", "Maryland": "MD", "Massachusetts": "MA",
    "Michigan": "MI", "Minnesota": "MN", "Mississippi": "MS", "Missouri": "MO", "Montana": "MT",
    "Nebraska": "NE", "Nevada": "NV", "New Hampshire": "NH", "New Jersey": "NJ", "New Mexico": "NM",
    "New York": "NY", "North Carolina": "NC", "North Dakota": "ND", "Ohio": "OH", "Oklahoma": "OK",
    "Oregon": "OR", "Pennsylvania": "PA", "Rhode Island": "RI", "South Carolina": "SC",
    "South Dakota": "SD", "Tennessee": "TN", "Texas": "TX", "Utah": "UT", "Vermont": "VT",
    "Virginia": "VA", "Washington": "WA", "West Virginia": "WV", "Wisconsin": "WI", "Wyoming": "WY",
}
STATE_NAMES = {code: name for name, code in STATE_CODES.items()}
METERS_PER_MILE = 1609.344
EARTH_RADIUS_MILES = 3958.7613
# SnowScout's default Mount Washington reference is the New Hampshire summit.
PREFERRED_CENTER_STATES = {"mount washington": "NH"}


class MountainDiscoveryError(ValueError):
    pass


def normalize_mountain_name(name: str) -> str:
    normalized = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode("ascii").casefold()
    normalized = re.sub(r"\b(?:mt|mtn)\.?\s+", "mount ", normalized)
    return " ".join(re.findall(r"[a-z0-9]+", normalized))


@dataclass
class MountainDiscoveryService:
    database_path: Path = DEFAULT_DATABASE_PATH

    def __post_init__(self) -> None:
        self.database_path = Path(self.database_path).resolve()

    def _connect(self) -> sqlite3.Connection:
        if not self.database_path.is_file():
            raise MountainDiscoveryError(
                f"Local GNIS Summit database is missing at {self.database_path}. "
                "Run backend/scripts/import_gnis_summits.py to create it."
            )
        connection = sqlite3.connect(f"file:{self.database_path.as_posix()}?mode=ro", uri=True, timeout=5)
        connection.row_factory = sqlite3.Row
        return connection

    @staticmethod
    def state_code(value: str | None) -> str | None:
        if not value:
            return None
        normalized = value.strip()
        if normalized.upper() in STATE_NAMES:
            return normalized.upper()
        return STATE_CODES.get(normalized.title())

    def discover_state(self, state: str, *, limit: int | None = None) -> list[Mountain]:
        code = self.state_code(state)
        if code is None:
            raise MountainDiscoveryError(f"Unsupported US state: {state}.")
        with self._connect() as connection:
            sql = "SELECT feature_id, mountain_name, state, latitude, longitude, elevation_m FROM mountain_summits WHERE state = ? ORDER BY elevation_m DESC, normalized_name, feature_id"
            if limit is not None:
                sql += " LIMIT ?"
                rows = connection.execute(sql, (code, min(max(int(limit), 1), 15))).fetchall()
            else:
                rows = connection.execute(sql, (code,)).fetchall()
        return [self._to_mountain(row) for row in rows]

    def search_name(self, name: str, *, state: str | None = None, limit: int = 15) -> list[Mountain]:
        normalized = normalize_mountain_name(name)
        if not normalized:
            return []
        queries = [normalized]
        if normalized.startswith("mount "):
            queries.append("mtn " + normalized[len("mount "):])
        state_code = self.state_code(state) if state else None
        if state and state_code is None:
            raise MountainDiscoveryError(f"Unsupported US state: {state}.")
        clauses = " OR ".join("(normalized_name = ? OR normalized_name LIKE ?)" for _ in queries)
        query_parameters: list[object] = [value for query in queries for value in (query, f"{query}%")]
        state_clause = " AND state = ?" if state_code else ""
        if state_code:
            query_parameters.append(state_code)
        query_parameters.extend([normalized, min(max(int(limit), 1), 15)])
        with self._connect() as connection:
            rows = connection.execute(
                "SELECT feature_id, mountain_name, state, latitude, longitude, elevation_m "
                "FROM mountain_summits WHERE (" + clauses + ")"
                + state_clause + " ORDER BY CASE WHEN normalized_name = ? THEN 0 ELSE 1 END, feature_id LIMIT ?",
                query_parameters,
            ).fetchall()
        return [self._to_mountain(row) for row in rows]

    def discover(
        self, region: str, radius_miles: float = 200, *, state: str | None = None, limit: int | None = None,
    ) -> list[Mountain]:
        radius = min(max(float(radius_miles), 1.0), float(MAX_RADIUS_MILES))
        center = self.resolve_center(region, state=state)
        return self.discover_coordinates(center.latitude, center.longitude, radius, state=state, limit=limit)

    def discover_coordinates(
        self, latitude: float, longitude: float, radius_miles: float = 200, *,
        state: str | None = None, limit: int | None = None,
    ) -> list[Mountain]:
        radius = min(max(float(radius_miles), 1.0), float(MAX_RADIUS_MILES))
        latitude_delta = radius / 69.0
        longitude_delta = min(180.0, radius / (69.0 * max(abs(math.cos(math.radians(latitude))), 0.01)))
        south, north = max(-90.0, latitude - latitude_delta), min(90.0, latitude + latitude_delta)
        west, east = longitude - longitude_delta, longitude + longitude_delta
        with self._connect() as connection:
            if west < -180.0:
                longitude_clause = "(longitude >= ? OR longitude <= ?)"
                longitude_params = (west + 360.0, east)
            elif east > 180.0:
                longitude_clause = "(longitude >= ? OR longitude <= ?)"
                longitude_params = (west, east - 360.0)
            else:
                longitude_clause = "longitude BETWEEN ? AND ?"
                longitude_params = (west, east)
            sql = (
                "SELECT feature_id, mountain_name, state, latitude, longitude, elevation_m "
                "FROM mountain_summits WHERE latitude BETWEEN ? AND ? AND " + longitude_clause
            )
            parameters: tuple[object, ...] = (south, north, *longitude_params)
            if state:
                if self.state_code(state) is None:
                    raise MountainDiscoveryError(f"Unsupported US state: {state}.")
            rows = connection.execute(sql, parameters).fetchall()
        matches = [
            self._to_mountain(row)
            for row in rows
            if self._distance_miles(latitude, longitude, row["latitude"], row["longitude"]) <= radius
        ]
        matches.sort(key=lambda item: (
            item.elevation_m is None, -(item.elevation_m or 0),
            self._distance_miles(latitude, longitude, item.latitude, item.longitude), item.id,
        ))
        return matches[:min(max(int(limit), 1), 15)] if limit is not None else matches

    def resolve_center(self, name: str, *, state: str | None = None) -> Mountain:
        normalized = normalize_mountain_name(name)
        if not normalized:
            raise MountainDiscoveryError("A named mountain center is required for a radius search.")
        state_code = self.state_code(state) if state else None
        if state and state_code is None:
            raise MountainDiscoveryError(f"Unsupported US state: {state}.")
        with self._connect() as connection:
            rows = connection.execute(
                "SELECT feature_id, mountain_name, state, latitude, longitude, elevation_m "
                "FROM mountain_summits WHERE normalized_name = ? "
                + ("AND state = ? " if state_code else "")
                + "ORDER BY feature_id LIMIT 20",
                (normalized, state_code) if state_code else (normalized,),
            ).fetchall()
            if not rows:
                rows = connection.execute(
                    "SELECT feature_id, mountain_name, state, latitude, longitude, elevation_m "
                    "FROM mountain_summits WHERE normalized_name LIKE ? "
                    + ("AND state = ? " if state_code else "")
                    + "ORDER BY CASE WHEN normalized_name LIKE ? THEN 0 ELSE 1 END, feature_id LIMIT 20",
                    (f"%{normalized}%", state_code, f"{normalized}%") if state_code else (f"%{normalized}%", f"{normalized}%"),
                ).fetchall()
        if not rows:
            raise MountainDiscoveryError(f"No GNIS Summit matched radius center '{name}'.")
        if len(rows) > 1 and not state_code:
            state_codes = sorted({str(row["state"]) for row in rows})
            if len(state_codes) > 1:
                preferred_state = PREFERRED_CENTER_STATES.get(normalized)
                if preferred_state:
                    preferred = next((row for row in rows if row["state"] == preferred_state), None)
                    if preferred is not None:
                        return self._to_mountain(preferred)
                raise MountainDiscoveryError(
                    f"The GNIS name '{name}' is ambiguous across states {', '.join(state_codes)}; "
                    "specify the center's state."
                )
        return self._to_mountain(rows[0])

    @staticmethod
    def _to_mountain(row: sqlite3.Row) -> Mountain:
        return Mountain(
            id=f"gnis-{row['feature_id']}", name=str(row["mountain_name"]),
            latitude=float(row["latitude"]), longitude=float(row["longitude"]),
            state=str(row["state"]), provenance="USGS GNIS Domestic Names (Summit)",
            elevation_m=float(row["elevation_m"]) if row["elevation_m"] is not None else None,
        )

    @staticmethod
    def _distance_miles(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
        phi1, phi2 = math.radians(lat1), math.radians(lat2)
        delta_phi = phi2 - phi1
        delta_lambda = math.radians(lon2 - lon1)
        haversine = math.sin(delta_phi / 2.0) ** 2 + math.cos(phi1) * math.cos(phi2) * math.sin(delta_lambda / 2.0) ** 2
        return 2.0 * EARTH_RADIUS_MILES * math.asin(min(1.0, math.sqrt(haversine)))
