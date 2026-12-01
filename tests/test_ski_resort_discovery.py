import json
import sqlite3
from datetime import date

from backend.app.investigation_models import InvestigationContext
from backend.app.investigation_service import OpenAIInvestigationAgent
from backend.app.mountain_discovery import MountainDiscoveryService
from backend.app.mountain_registry import Mountain
from backend.app.ski_resort_discovery import SkiResortDiscoveryService
from backend.app.weather_models import MountainComparisonResponse
from backend.scripts.import_gnis_summits import import_gnis_summits
from backend.scripts.import_ski_resorts import import_ski_resorts


def _feature(source_id: int, name: str, state: str, latitude: float, longitude: float, *, elevation: float | None = None):
    props = {
        "id": f"feature-{source_id}", "name": name, "activities": ["downhill"],
        "places": [{"iso3166_1Alpha2": "US", "iso3166_2": f"US-{state}", "localized": {"en": {"region": state}}}],
        "sources": [{"type": "skimap.org", "id": source_id}],
        "viewportHint": {"center": [longitude, latitude]},
        "statistics": {"maxElevation": elevation},
    }
    return {"type": "Feature", "properties": props, "geometry": {"type": "Point", "coordinates": [longitude, latitude]}}


def _databases(tmp_path):
    gnis_source = tmp_path / "gnis.txt"
    gnis_rows = ["feature_id|feature_name|feature_class|state_name|prim_lat_dec|prim_long_dec"]
    for index in range(18):
        gnis_rows.append(f"{1000 + index}|Backcountry Summit {index}|Summit|Vermont|{43.0 + index * 0.1}|{-73.0 + index * 0.1}")
    gnis_source.write_text("\n".join(gnis_rows) + "\n", encoding="utf-8")
    gnis_database = tmp_path / "gnis.sqlite3"
    import_gnis_summits(gnis_source, gnis_database)

    ski_source = tmp_path / "ski.geojson"
    ski_source.write_text(json.dumps({"type": "FeatureCollection", "features": [
        _feature(index, f"Vermont Resort {index}", "VT", 43.1 + index * 0.2, -72.9 + index * 0.2, elevation=1000 + index)
        for index in range(7)
    ] + [_feature(99, "Nearby New York Resort", "NY", 43.12, -72.88)]}), encoding="utf-8")
    ski_database = tmp_path / "ski.sqlite3"
    stats = import_ski_resorts(ski_source, ski_database)
    return MountainDiscoveryService(gnis_database), SkiResortDiscoveryService(ski_database), stats, ski_database


def test_importer_filters_downhill_us_resorts_and_records_metadata(tmp_path):
    source = tmp_path / "source.geojson"
    named = _feature(1, "Resort One", "VT", 44, -72, elevation=1200)
    duplicate = _feature(1, "Duplicate row", "VT", 44.2, -72.2)
    nordic = _feature(2, "Nordic Center", "VT", 44.1, -72.1)
    nordic["properties"]["activities"] = ["nordic"]
    foreign = _feature(3, "Foreign Ski Area", "CO", 39, -106)
    foreign["properties"]["places"][0]["iso3166_1Alpha2"] = "CA"
    source.write_text(json.dumps({"type": "FeatureCollection", "features": [named, duplicate, nordic, foreign]}), encoding="utf-8")
    database = tmp_path / "ski.sqlite3"

    stats = import_ski_resorts(source, database)

    assert stats["record_count"] == 1
    assert stats["duplicate_record_count"] == 1
    assert stats["state_count"] == 1
    with sqlite3.connect(database) as connection:
        row = connection.execute("SELECT resort_name, state, elevation_m, coordinate_type FROM ski_resorts").fetchone()
        metadata = dict(connection.execute("SELECT key, value FROM dataset_metadata"))
        indexes = {row[1] for row in connection.execute("PRAGMA index_list(ski_resorts)")}
    assert row == ("Resort One", "VT", 1200.0, "representative_resort")
    assert metadata["license"].startswith("Open Database License")
    assert metadata["attribution"].startswith("Data from OpenSkiData")
    assert {"idx_ski_resorts_state_coordinates", "idx_ski_resorts_normalized_name"}.issubset(indexes)


def test_importer_prefers_3d_summit_coordinate_when_available(tmp_path):
    feature = _feature(1, "3D Ski Resort", "CO", 39, -106)
    feature["geometry"] = {"type": "Point", "coordinates": [-105.9, 39.1, 3210.0]}
    source = tmp_path / "source.geojson"
    source.write_text(json.dumps({"type": "FeatureCollection", "features": [feature]}), encoding="utf-8")
    database = tmp_path / "ski.sqlite3"
    import_ski_resorts(source, database)
    resort = SkiResortDiscoveryService(database).discover_state("CO")[0]
    assert (resort.latitude, resort.longitude, resort.elevation_m) == (39.1, -105.9, 3210)
    assert resort.coordinate_type == "summit"


def test_local_dataset_selects_five_resorts_then_distributed_summits(tmp_path):
    gnis, resorts, _, _ = _databases(tmp_path)
    agent = OpenAIInvestigationAgent(object(), resort_service=resorts)
    agent.discovery_service = gnis

    selected = agent._discover_candidates(state="VT", name=None, region="Vermont", radius_miles=None, user_message="Find mountains in Vermont")

    assert len(selected) == 15
    assert [item.destination_type for item in selected[:5]] == ["ski_resort"] * 5
    assert [item.destination_type for item in selected[5:]] == ["mountain_summit"] * 10
    assert len({item.id for item in selected}) == 15


def test_explicit_resort_and_backcountry_modes_are_exclusive(tmp_path):
    gnis, resorts, _, _ = _databases(tmp_path)
    agent = OpenAIInvestigationAgent(object(), resort_service=resorts)
    agent.discovery_service = gnis

    ski_only = agent._discover_candidates(state="VT", name=None, region="Vermont", radius_miles=None, user_message="Find ski resorts in Vermont")
    backcountry = agent._discover_candidates(state="VT", name=None, region="Vermont", radius_miles=None, user_message="Find backcountry mountains in Vermont")

    assert ski_only and all(item.destination_type == "ski_resort" for item in ski_only)
    assert len(ski_only) == 7
    assert backcountry and all(item.destination_type == "mountain_summit" for item in backcountry)


def test_resort_state_and_radius_searches_apply_geographic_filters(tmp_path):
    _, resorts, _, _ = _databases(tmp_path)
    state_results = resorts.discover_state("VT")
    center = state_results[-1]
    nearby = resorts.discover_radius(center.latitude, center.longitude, 15)

    assert state_results and all(item.state == "VT" for item in state_results)
    assert nearby and all(resorts._distance_miles(center.latitude, center.longitude, item.latitude, item.longitude) <= 15 for item in nearby)
    assert {item.state for item in nearby} == {"VT", "NY"}
    assert len(resorts.discover_radius(center.latitude, center.longitude, 999)) >= len(nearby)


def test_named_destinations_resolve_directly_from_the_requested_catalog(tmp_path):
    gnis, resorts, _, _ = _databases(tmp_path)
    agent = OpenAIInvestigationAgent(object(), resort_service=resorts)
    agent.discovery_service = gnis

    ski_destination = agent._discover_candidates(
        state="VT", name="Vermont Resort 3", region="Vermont Resort 3", radius_miles=None,
        user_message="Find Vermont Resort 3",
    )
    backcountry_destination = agent._discover_candidates(
        state="VT", name="Backcountry Summit 3", region="Backcountry Summit 3", radius_miles=None,
        user_message="Find Backcountry Summit 3 in the backcountry",
    )

    assert len(ski_destination) == 1 and ski_destination[0].destination_type == "ski_resort"
    assert len(backcountry_destination) == 1 and backcountry_destination[0].destination_type == "mountain_summit"


def test_generic_search_weather_rank_does_not_bonus_resorts(tmp_path):
    gnis, resorts, _, _ = _databases(tmp_path)
    candidates = [
        Mountain("ski-test", "Ski Test", 44, -72, "VT", "test", 1000, "ski_resort", "representative_resort"),
        Mountain("gnis-test", "Summit Test", 44.1, -72.1, "VT", "test", 900),
    ]

    class SummitWinsWeather:
        def compare_mountain_forecasts(self, **kwargs):
            rows = []
            for mountain in candidates:
                rows.append({
                    "mountain_id": mountain.id, "name": mountain.name, "state": mountain.state,
                    "latitude": mountain.latitude, "longitude": mountain.longitude,
                    "requested_start_date": kwargs["start_date"].isoformat(), "requested_end_date": kwargs["end_date"].isoformat(),
                    "actual_start_time": None, "actual_end_time": None, "timezone": "UTC",
                    "snowfall_total_inches": 8 if mountain.id == "gnis-test" else 2,
                    "peak_wind_mph": 3, "peak_gust_mph": 4, "temperature_min_f": 1, "temperature_max_f": 5,
                    "source": "fixture", "model": None, "limitations": [], "elevation_m": mountain.elevation_m,
                    "weather_details_loaded": True, "destination_type": mountain.destination_type,
                    "coordinate_type": mountain.coordinate_type,
                })
            from backend.app.weather_models import MountainForecastResult
            return MountainComparisonResponse(
                requested_start_date=kwargs["start_date"].isoformat(), requested_end_date=kwargs["end_date"].isoformat(),
                date_semantics="test", rankings=[MountainForecastResult(**row) for row in rows], failures=[],
            )

    agent = OpenAIInvestigationAgent(SummitWinsWeather(), resort_service=resorts)
    agent.discovery_service = gnis
    agent.discovered_mountains.update({item.id: item for item in candidates})
    today = date.today().isoformat()
    context = InvestigationContext()
    _, locations, _ = agent._run_tool(
        "compare_mountain_weather",
        {"mountain_ids": [item.id for item in candidates], "state": None, "name": None,
         "region": None, "radius_miles": None, "start_date": today, "end_date": today,
         "metric": "snowfall", "sort_direction": "descending", "top_n": 3},
        context, user_message="Compare mountains by most snowfall", context_was_active=False,
    )
    assert locations[0].mountain_id == "gnis-test"
    assert locations[0].ranked_value == 8
    assert locations[1].destination_type == "ski_resort"
