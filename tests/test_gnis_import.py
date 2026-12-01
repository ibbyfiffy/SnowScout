import sqlite3

import pytest

from backend.app.mountain_discovery import MountainDiscoveryError, MountainDiscoveryService
from backend.scripts.import_gnis_summits import import_gnis_summits


HEADER = "feature_id|feature_name|feature_class|state_name|prim_lat_dec|prim_long_dec\n"


@pytest.fixture
def gnis_database(tmp_path):
    source = tmp_path / "domestic.txt"
    source.write_text(
        HEADER
        + "100|Mount Washington|Summit|New Hampshire|44.2705|-71.3033\n"
        + "101|Mt. Adams|Summit|New Hampshire|44.3206|-71.2906\n"
        + "102|Peak Across Border|Summit|Vermont|44.4000|-71.4000\n"
        + "103|Not a Summit|Stream|Vermont|44.0|-71.0\n"
        + "100|Duplicate Mount Washington|Summit|New Hampshire|44.2|-71.2\n"
        + "104|Invalid Coordinates|Summit|Colorado|0|0\n"
        + "105|Outside States|Summit|Puerto Rico|18.2|-66.5\n",
        encoding="utf-8",
    )
    database = tmp_path / "gnis.sqlite3"
    stats = import_gnis_summits(source, database)
    return database, stats


def test_import_filters_to_summits_and_50_states_deduplicates_and_records_metadata(gnis_database):
    database, stats = gnis_database
    assert stats["record_count"] == 3
    assert stats["duplicate_record_count"] == 1
    assert stats["rejected_record_count"] == 2
    with sqlite3.connect(database) as connection:
        rows = connection.execute("SELECT feature_id, mountain_name, state, elevation_m FROM mountain_summits ORDER BY feature_id").fetchall()
        metadata = dict(connection.execute("SELECT key, value FROM dataset_metadata"))
        indexes = {row[1] for row in connection.execute("PRAGMA index_list(mountain_summits)")}
    assert rows == [("100", "Mount Washington", "NH", None), ("101", "Mt. Adams", "NH", None), ("102", "Peak Across Border", "VT", None)]
    assert metadata["dataset_version"] == "unspecified (plain text input)"
    assert metadata["record_count"] == "3"
    assert len(metadata["source_sha256"]) == 64
    assert {"idx_mountain_summits_state_coordinates", "idx_mountain_summits_coordinates", "idx_mountain_summits_normalized_name"}.issubset(indexes)


def test_local_discovery_respects_state_and_radius_and_resolves_mount_alias(gnis_database):
    database, _ = gnis_database
    service = MountainDiscoveryService(database)
    assert {item.id for item in service.discover_state("New Hampshire")} == {"gnis-100", "gnis-101"}
    center = service.resolve_center("Mt. Washington")
    assert (center.latitude, center.longitude) == (44.2705, -71.3033)
    nearby = service.discover("Mount Washington", 15)
    assert {item.state for item in nearby} == {"NH", "VT"}
    assert len(nearby) == 3
    assert all(service._distance_miles(center.latitude, center.longitude, item.latitude, item.longitude) <= 15 for item in nearby)


def test_local_radius_allows_cross_state_results_and_rejects_ambiguous_center(gnis_database, tmp_path):
    database, _ = gnis_database
    service = MountainDiscoveryService(database)
    assert {item.state for item in service.discover("Mount Washington", 200, state="NH")} == {"NH", "VT"}
    source = tmp_path / "ambiguous.txt"
    source.write_text(HEADER + "1|Twin Peak|Summit|Vermont|44|-72\n2|Twin Peak|Summit|Colorado|39|-105\n", encoding="utf-8")
    another = tmp_path / "ambiguous.sqlite3"
    import_gnis_summits(source, another)
    with pytest.raises(MountainDiscoveryError, match="ambiguous"):
        MountainDiscoveryService(another).resolve_center("Twin Peak")
    assert MountainDiscoveryService(another).resolve_center("Twin Peak", state="CO").state == "CO"


def test_duplicate_mount_washington_center_prefers_snow_scout_new_hampshire_reference(tmp_path):
    source = tmp_path / "mount_washington.txt"
    source.write_text(
        HEADER
        + "1|Mount Washington|Summit|Kentucky|38.05|-85.54\n"
        + "2|Mount Washington|Summit|New Hampshire|44.2706|-71.3033\n",
        encoding="utf-8",
    )
    database = tmp_path / "mount_washington.sqlite3"
    import_gnis_summits(source, database)
    center = MountainDiscoveryService(database).resolve_center("Mount Washington")
    assert center.state == "NH"
    assert center.id == "gnis-2"


def test_database_missing_does_not_trigger_network_or_curated_fallback(tmp_path):
    with pytest.raises(MountainDiscoveryError, match="database is missing"):
        MountainDiscoveryService(tmp_path / "missing.sqlite3").discover_state("VT")
