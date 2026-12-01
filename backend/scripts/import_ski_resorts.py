from __future__ import annotations

import argparse
import hashlib
import json
import sqlite3
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterator

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from backend.scripts.import_gnis_summits import STATE_CODES

APP_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_DATABASE = APP_ROOT / "data" / "ski_resorts.sqlite3"
SOURCE_URL = "https://tiles.openskimap.org/geojson/ski_areas.geojson"
METADATA_URL = "https://tiles.openskimap.org/metadata.json"
DATASET_SOURCE = "OpenSkiData / OpenSkiMap ski_areas GeoJSON"


def normalize_name(name: str) -> str:
    import re
    import unicodedata

    normalized = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode("ascii").casefold()
    normalized = re.sub(r"\bmt\.?\s+", "mount ", normalized)
    return " ".join(re.findall(r"[a-z0-9]+", normalized))


def _coordinate_positions(value: Any) -> Iterator[tuple[float, ...]]:
    if isinstance(value, list) and len(value) >= 2 and all(isinstance(item, (int, float)) for item in value):
        yield tuple(float(item) for item in value)
    elif isinstance(value, list):
        for item in value:
            yield from _coordinate_positions(item)


def _feature_coordinates(feature: dict[str, Any]) -> tuple[float, float, float | None, str] | None:
    geometry = feature.get("geometry") or {}
    positions = list(_coordinate_positions(geometry.get("coordinates")))
    summit_positions = [point for point in positions if len(point) >= 3]
    if summit_positions:
        summit = max(summit_positions, key=lambda point: point[2])
        return summit[1], summit[0], summit[2], "summit"

    properties = feature.get("properties") or {}
    hint = properties.get("viewportHint") or {}
    center = hint.get("center")
    if isinstance(center, list) and len(center) >= 2:
        longitude, latitude = center[0], center[1]
    elif geometry.get("type") == "Point" and positions:
        longitude, latitude = positions[0][:2]
    elif positions:
        # Polygon vertices represent the resort extent; their mean is an adequate
        # representative point when OpenSkiData has no viewport center.
        longitude = sum(point[0] for point in positions) / len(positions)
        latitude = sum(point[1] for point in positions) / len(positions)
    else:
        return None

    statistics = properties.get("statistics") or {}
    elevation = statistics.get("maxElevation")
    if elevation is None:
        elevation = (statistics.get("runs") or {}).get("maxElevation")
    try:
        elevation_m = float(elevation) if elevation is not None else None
    except (TypeError, ValueError):
        elevation_m = None
    return float(latitude), float(longitude), elevation_m, "representative_resort"


def _state_code(properties: dict[str, Any]) -> str | None:
    for place in properties.get("places") or []:
        if place.get("iso3166_1Alpha2") != "US":
            continue
        iso_code = str(place.get("iso3166_2") or "")
        code = iso_code.rsplit("-", 1)[-1].upper()
        if code in STATE_CODES.values():
            return code
        localized = place.get("localized") or {}
        english = localized.get("en") or {}
        state = english.get("region")
        if state in STATE_CODES:
            return STATE_CODES[state]
    return None


def _source_identifier(properties: dict[str, Any]) -> str:
    sources = properties.get("sources") or []
    identifiers = sorted(
        f"{source.get('type', 'source')}:{source.get('id')}"
        for source in sources if source.get("id") is not None
    )
    if identifiers:
        return "|".join(identifiers)
    return f"openskidata:{properties.get('id', '')}"


def import_ski_resorts(source: Path, database: Path, metadata_file: Path | None = None) -> dict[str, Any]:
    source, database = source.resolve(), database.resolve()
    if not source.is_file():
        raise FileNotFoundError(source)
    source_hash = hashlib.sha256(source.read_bytes()).hexdigest()
    metadata: dict[str, Any] = {}
    if metadata_file is not None:
        metadata = json.loads(metadata_file.read_text(encoding="utf-8"))
    source_data = json.loads(source.read_text(encoding="utf-8"))
    features = source_data.get("features") if isinstance(source_data, dict) else None
    if not isinstance(features, list):
        raise ValueError("Input is not an OpenSkiData GeoJSON FeatureCollection.")

    database.parent.mkdir(parents=True, exist_ok=True)
    temporary = database.with_suffix(database.suffix + ".tmp")
    temporary.unlink(missing_ok=True)
    seen_source_ids: set[str] = set()
    seen_locations: set[tuple[str, str, int, int]] = set()
    inserted = duplicates = rejected = 0
    connection = sqlite3.connect(temporary)
    try:
        with connection:
            connection.executescript("""
                PRAGMA journal_mode=DELETE;
                CREATE TABLE ski_resorts (
                    resort_id TEXT PRIMARY KEY,
                    source_identifier TEXT NOT NULL UNIQUE,
                    source_feature_id TEXT NOT NULL,
                    resort_name TEXT NOT NULL,
                    normalized_name TEXT NOT NULL,
                    state TEXT NOT NULL CHECK(length(state) = 2),
                    latitude REAL NOT NULL CHECK(latitude BETWEEN -90 AND 90),
                    longitude REAL NOT NULL CHECK(longitude BETWEEN -180 AND 180),
                    elevation_m REAL,
                    coordinate_type TEXT NOT NULL CHECK(coordinate_type IN ('summit', 'representative_resort'))
                );
                CREATE INDEX idx_ski_resorts_state_coordinates
                    ON ski_resorts(state, latitude, longitude);
                CREATE INDEX idx_ski_resorts_coordinates
                    ON ski_resorts(latitude, longitude);
                CREATE INDEX idx_ski_resorts_normalized_name
                    ON ski_resorts(normalized_name);
                CREATE TABLE dataset_metadata (key TEXT PRIMARY KEY, value TEXT NOT NULL);
            """)
            batch: list[tuple[Any, ...]] = []
            for feature in features:
                properties = feature.get("properties") or {}
                if "downhill" not in (properties.get("activities") or []):
                    continue
                name = properties.get("name")
                state = _state_code(properties)
                coordinates = _feature_coordinates(feature)
                source_feature_id = str(properties.get("id") or "").strip()
                source_identifier = _source_identifier(properties)
                if not name or not state or not source_feature_id or not coordinates:
                    rejected += 1
                    continue
                latitude, longitude, elevation_m, coordinate_type = coordinates
                if not (-90 <= latitude <= 90 and -180 <= longitude <= 180) or (latitude == 0 and longitude == 0):
                    rejected += 1
                    continue
                normalized_name = normalize_name(str(name))
                location_key = (state, normalized_name, round(latitude * 200), round(longitude * 200))
                if source_identifier in seen_source_ids or location_key in seen_locations:
                    duplicates += 1
                    continue
                seen_source_ids.add(source_identifier)
                seen_locations.add(location_key)
                resort_id = "ski-" + hashlib.sha256(source_identifier.encode("utf-8")).hexdigest()[:24]
                batch.append((
                    resort_id, source_identifier, source_feature_id, str(name).strip(), normalized_name,
                    state, latitude, longitude, elevation_m, coordinate_type,
                ))
                if len(batch) >= 1000:
                    connection.executemany("INSERT INTO ski_resorts VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)", batch)
                    inserted += len(batch)
                    batch.clear()
            if batch:
                connection.executemany("INSERT INTO ski_resorts VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)", batch)
                inserted += len(batch)
            if inserted == 0:
                raise ValueError("No valid named US downhill ski resort records found.")
            imported_at = datetime.now(timezone.utc).replace(microsecond=0).isoformat()
            state_count = connection.execute("SELECT COUNT(DISTINCT state) FROM ski_resorts").fetchone()[0]
            elevation_count = connection.execute("SELECT COUNT(*) FROM ski_resorts WHERE elevation_m IS NOT NULL").fetchone()[0]
            dataset_version = str((metadata.get("run") or {}).get("finishedAt") or "unspecified")
            records = {
                "dataset_source": DATASET_SOURCE,
                "dataset_url": SOURCE_URL,
                "metadata_url": METADATA_URL,
                "dataset_version": dataset_version,
                "openstreetmap_data_timestamp": str((metadata.get("source") or {}).get("openStreetMap", {}).get("dataTimestamp") or "unknown"),
                "import_date_utc": imported_at,
                "source_filename": source.name,
                "source_sha256": source_hash,
                "record_count": str(inserted),
                "duplicate_record_count": str(duplicates),
                "rejected_record_count": str(rejected),
                "state_count": str(state_count),
                "elevation_record_count": str(elevation_count),
                "coordinate_policy": "Use highest-elevation 3D geometry coordinate when supplied; otherwise OpenSkiData viewport representative center.",
                "license": "Open Database License (ODbL) 1.0; attribution required; share-alike applies to derivative databases.",
                "attribution": "Data from OpenSkiData / OpenSkiMap.org, © OpenStreetMap contributors (ODbL), Skimap.org, Who's On First, © Mapterhorn",
            }
            connection.executemany("INSERT INTO dataset_metadata(key, value) VALUES (?, ?)", records.items())
        connection.close()
        temporary.replace(database)
    finally:
        if connection:
            connection.close()
        temporary.unlink(missing_ok=True)
    return {
        "record_count": inserted, "duplicate_record_count": duplicates,
        "rejected_record_count": rejected, "state_count": state_count,
        "elevation_record_count": elevation_count, "dataset_version": dataset_version,
        "database": str(database),
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Build a local SQLite database of US downhill ski resorts from OpenSkiData GeoJSON.")
    parser.add_argument("source", type=Path, help="Downloaded ski_areas.geojson file")
    parser.add_argument("--metadata", type=Path, help="Downloaded OpenSkiData metadata.json, for snapshot version and upstream timestamps")
    parser.add_argument("--database", type=Path, default=DEFAULT_DATABASE, help=f"SQLite output path (default: {DEFAULT_DATABASE})")
    args = parser.parse_args()
    try:
        result = import_ski_resorts(args.source, args.database, args.metadata)
    except (OSError, ValueError, sqlite3.Error, json.JSONDecodeError) as exc:
        print(f"Ski resort import failed: {exc}", file=sys.stderr)
        return 1
    for key, value in result.items():
        print(f"{key}: {value}")
    print(f"Source: {SOURCE_URL}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
