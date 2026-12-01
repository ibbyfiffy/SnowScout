from __future__ import annotations

import argparse
import csv
import hashlib
import io
import sqlite3
import sys
import zipfile
from datetime import datetime, timezone
from pathlib import Path
from xml.etree import ElementTree

APP_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_DATABASE = APP_ROOT / "data" / "gnis_summits.sqlite3"
SOURCE_URL = "https://www.usgs.gov/us-board-on-geographic-names/download-gnis-data"
NATIONAL_ARCHIVE_URL = "https://prd-tnm.s3.amazonaws.com/StagedProducts/GeographicNames/DomesticNames/DomesticNames_National_Text.zip"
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


def normalize_name(name: str) -> str:
    import re
    import unicodedata

    value = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode("ascii").casefold()
    value = re.sub(r"\bmt\.?\s+", "mount ", value)
    return " ".join(re.findall(r"[a-z0-9]+", value))


def _open_source(source: Path):
    if zipfile.is_zipfile(source):
        archive = zipfile.ZipFile(source)
        text_files = [name for name in archive.namelist() if name.lower().endswith(".txt")]
        if len(text_files) != 1:
            archive.close()
            raise ValueError(f"Expected one text file in {source}, found {len(text_files)}.")
        metadata_files = [name for name in archive.namelist() if name.lower().endswith(".xml")]
        version = "unknown"
        if metadata_files:
            root = ElementTree.fromstring(archive.read(metadata_files[0]))
            published = root.findtext(".//pubdate")
            title = root.findtext(".//title")
            version = published or "unknown"
            if published is None and title:
                version = title
        stream = io.TextIOWrapper(archive.open(text_files[0]), encoding="utf-8-sig", newline="")
        return archive, stream, version
    stream = source.open("r", encoding="utf-8-sig", newline="")
    return None, stream, "unspecified (plain text input)"


def import_gnis_summits(source: Path, database: Path) -> dict[str, int | str]:
    source, database = source.resolve(), database.resolve()
    if not source.is_file():
        raise FileNotFoundError(source)
    database.parent.mkdir(parents=True, exist_ok=True)
    source_hash = hashlib.sha256()
    with source.open("rb") as binary:
        for chunk in iter(lambda: binary.read(1024 * 1024), b""):
            source_hash.update(chunk)
    archive, stream, version = _open_source(source)
    temporary = database.with_suffix(database.suffix + ".tmp")
    temporary.unlink(missing_ok=True)
    seen: set[str] = set()
    inserted = duplicates = rejected = 0
    connection: sqlite3.Connection | None = None
    try:
        connection = sqlite3.connect(temporary)
        with connection:
            connection.executescript("""
                PRAGMA journal_mode=DELETE;
                CREATE TABLE mountain_summits (
                    feature_id TEXT PRIMARY KEY,
                    mountain_name TEXT NOT NULL,
                    normalized_name TEXT NOT NULL,
                    state TEXT NOT NULL CHECK(length(state) = 2),
                    latitude REAL NOT NULL CHECK(latitude BETWEEN -90 AND 90),
                    longitude REAL NOT NULL CHECK(longitude BETWEEN -180 AND 180),
                    elevation_m REAL
                );
                CREATE INDEX idx_mountain_summits_state_coordinates
                    ON mountain_summits(state, latitude, longitude);
                CREATE INDEX idx_mountain_summits_coordinates
                    ON mountain_summits(latitude, longitude);
                CREATE INDEX idx_mountain_summits_normalized_name
                    ON mountain_summits(normalized_name);
                CREATE TABLE dataset_metadata (
                    key TEXT PRIMARY KEY,
                    value TEXT NOT NULL
                );
            """)
            reader = csv.DictReader(stream, delimiter="|")
            required = {"feature_id", "feature_name", "feature_class", "state_name", "prim_lat_dec", "prim_long_dec"}
            if not required.issubset(reader.fieldnames or []):
                raise ValueError(f"GNIS input is missing required columns: {sorted(required - set(reader.fieldnames or []))}.")
            batch: list[tuple[str, str, str, str, float, float, float | None]] = []
            for row in reader:
                if row.get("feature_class", "").strip() != "Summit":
                    continue
                state = STATE_CODES.get(row.get("state_name", "").strip())
                feature_id = row.get("feature_id", "").strip()
                name = row.get("feature_name", "").strip()
                try:
                    if state is None or not feature_id.isdigit() or not name:
                        raise ValueError
                    latitude = float(row["prim_lat_dec"])
                    longitude = float(row["prim_long_dec"])
                    if not (-90 <= latitude <= 90 and -180 <= longitude <= 180) or (latitude == 0 and longitude == 0):
                        raise ValueError
                except (KeyError, TypeError, ValueError):
                    rejected += 1
                    continue
                if feature_id in seen:
                    duplicates += 1
                    continue
                seen.add(feature_id)
                elevation_value = row.get("elevation_m") or row.get("elevation")
                try:
                    elevation = float(elevation_value) if elevation_value not in (None, "") else None
                except (TypeError, ValueError):
                    elevation = None
                batch.append((feature_id, name, normalize_name(name), state, latitude, longitude, elevation))
                if len(batch) >= 5000:
                    connection.executemany("INSERT INTO mountain_summits VALUES (?, ?, ?, ?, ?, ?, ?)", batch)
                    inserted += len(batch)
                    batch.clear()
            if batch:
                connection.executemany("INSERT INTO mountain_summits VALUES (?, ?, ?, ?, ?, ?, ?)", batch)
                inserted += len(batch)
            if inserted == 0:
                raise ValueError("The input contained no valid Summit records in the 50 states.")
            imported_at = datetime.now(timezone.utc).replace(microsecond=0).isoformat()
            metadata = {
                "dataset_source": SOURCE_URL,
                "dataset_archive_url": NATIONAL_ARCHIVE_URL,
                "dataset_version": version,
                "import_date": imported_at,
                "import_date_utc": imported_at,
                "source_filename": source.name,
                "source_sha256": source_hash.hexdigest(),
                "record_count": str(inserted),
                "duplicate_record_count": str(duplicates),
                "rejected_record_count": str(rejected),
                "feature_class_filter": "Summit",
                "geographic_scope": "50 US states",
                "state_count": str(connection.execute("SELECT COUNT(DISTINCT state) FROM mountain_summits").fetchone()[0]),
                "elevation_note": "DomesticNames National TXT has no elevation field; stored as NULL.",
            }
            connection.executemany("INSERT INTO dataset_metadata(key, value) VALUES (?, ?)", metadata.items())
        connection.close()
        connection = None
        temporary.replace(database)
    finally:
        if connection is not None:
            connection.close()
        stream.close()
        if archive is not None:
            archive.close()
        temporary.unlink(missing_ok=True)
    return {"record_count": inserted, "duplicate_record_count": duplicates, "rejected_record_count": rejected, "dataset_version": version, "database": str(database)}


def main() -> int:
    parser = argparse.ArgumentParser(description="Build a local SQLite index of GNIS Summit features in the 50 US states.")
    parser.add_argument("source", type=Path, help="Official DomesticNames_National_Text.zip or extracted national TXT file")
    parser.add_argument("--database", type=Path, default=DEFAULT_DATABASE, help=f"SQLite output path (default: {DEFAULT_DATABASE})")
    args = parser.parse_args()
    try:
        result = import_gnis_summits(args.source, args.database)
    except (OSError, ValueError, sqlite3.Error, zipfile.BadZipFile) as exc:
        print(f"GNIS import failed: {exc}", file=sys.stderr)
        return 1
    for key, value in result.items():
        print(f"{key}: {value}")
    print(f"Source: {SOURCE_URL}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
