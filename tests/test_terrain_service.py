from __future__ import annotations

import math

from backend.app.terrain_service import (
    MOUNT_MANSFIELD_STUDY_AREA,
    TerrainAnalysisResult,
    TerrainRequestValidationError,
    TerrainSummary,
    build_slope_grid_response_data,
    build_study_area_bounds_utm,
    build_study_area_from_bounds,
    build_study_area_from_center,
    calculate_slope_and_aspect,
    decode_terrarium_elevation,
    plan_required_tiles_for_study_area,
    render_slope_pgm,
)


def test_decode_terrarium_elevation_returns_expected_meters() -> None:
    assert decode_terrarium_elevation(128, 123, 128) == 123.5


def test_plan_required_tiles_for_mount_mansfield_stays_bounded() -> None:
    planned_tiles = plan_required_tiles_for_study_area(MOUNT_MANSFIELD_STUDY_AREA)

    assert planned_tiles
    assert all(tile.z == MOUNT_MANSFIELD_STUDY_AREA.dem_zoom for tile in planned_tiles)
    assert len(planned_tiles) <= 16


def test_build_study_area_from_center_preserves_fixed_five_kilometer_width() -> None:
    study_area = build_study_area_from_center(
        center_latitude=44.5437,
        center_longitude=-72.8143,
        width_m=5000.0,
    )
    min_easting_m, max_easting_m, min_northing_m, max_northing_m = build_study_area_bounds_utm(study_area)

    assert math.isclose(study_area.width_m, 5000.0, rel_tol=1e-9)
    assert math.isclose(max_easting_m - min_easting_m, 5000.0, rel_tol=1e-9)
    assert math.isclose(max_northing_m - min_northing_m, 5000.0, rel_tol=1e-9)
    assert math.isclose(study_area.analysis_resolution_m * study_area.columns, 5000.0, rel_tol=1e-9)


def test_build_study_area_from_bounds_rejects_oversized_request() -> None:
    try:
        build_study_area_from_bounds(
            west=-72.95,
            south=44.45,
            east=-72.75,
            north=44.65,
        )
    except TerrainRequestValidationError as exc:
        assert 'hard 5000 meter maximum' in exc.message
    else:  # pragma: no cover - assertion guard
        raise AssertionError('Expected TerrainRequestValidationError for oversized bounds.')


def test_calculate_slope_and_aspect_for_flat_terrain() -> None:
    elevation_grid = [[1000.0 for _ in range(5)] for _ in range(5)]

    slope_grid, aspect_grid = calculate_slope_and_aspect(elevation_grid, cell_size_m=15.0)

    assert math.isnan(slope_grid[0][0])
    assert math.isnan(slope_grid[4][4])
    assert slope_grid[2][2] == 0.0
    assert math.isnan(aspect_grid[2][2])


def test_calculate_slope_and_aspect_for_known_gradient() -> None:
    elevation_grid = [[row * 15.0 for _ in range(5)] for row in range(5)]

    slope_grid, aspect_grid = calculate_slope_and_aspect(elevation_grid, cell_size_m=15.0)

    assert math.isclose(slope_grid[2][2], 45.0, rel_tol=1e-9)
    assert math.isclose(aspect_grid[2][2], 0.0, rel_tol=1e-9)


def test_calculate_slope_marks_edges_and_nodata_neighbors() -> None:
    elevation_grid = [[1000.0 for _ in range(5)] for _ in range(5)]
    elevation_grid[2][2] = math.nan

    slope_grid, _aspect_grid = calculate_slope_and_aspect(elevation_grid, cell_size_m=15.0)

    assert math.isnan(slope_grid[0][2])
    assert math.isnan(slope_grid[2][2])
    assert math.isnan(slope_grid[1][1])
    assert math.isnan(slope_grid[3][3])


def test_render_slope_pgm_outputs_expected_header_and_body_size() -> None:
    slope_grid = [
        [math.nan, 0.0],
        [30.0, 60.0],
    ]

    image_bytes = render_slope_pgm(slope_grid, max_slope_degrees=60.0)

    assert image_bytes.startswith(b'P5\n2 2\n255\n')
    assert len(image_bytes) == len(b'P5\n2 2\n255\n') + 4


def test_build_slope_grid_response_data_uses_geographic_alignment() -> None:
    min_easting_m, _max_easting_m, _min_northing_m, max_northing_m = build_study_area_bounds_utm(
        MOUNT_MANSFIELD_STUDY_AREA
    )
    rows = MOUNT_MANSFIELD_STUDY_AREA.rows
    columns = MOUNT_MANSFIELD_STUDY_AREA.columns
    summary = TerrainSummary(
        study_area_name=MOUNT_MANSFIELD_STUDY_AREA.name,
        projection_epsg=MOUNT_MANSFIELD_STUDY_AREA.projection_epsg,
        grid_rows=rows,
        grid_columns=columns,
        grid_resolution_m=MOUNT_MANSFIELD_STUDY_AREA.analysis_resolution_m,
        source_zoom=MOUNT_MANSFIELD_STUDY_AREA.dem_zoom,
        source_meters_per_pixel=1.702,
        source_samples_per_cell_estimate=77.7,
        tile_count=4,
        valid_elevation_cells=rows * columns,
        valid_slope_cells=rows * columns,
        nodata_slope_cells=0,
        min_elevation_m=1000.0,
        max_elevation_m=1000.0,
        min_slope_degrees=20.0,
        mean_slope_degrees=20.0,
        max_slope_degrees=20.0,
        cells_between_30_and_45_degrees=0,
        smoothing_applied=False,
        smoothing_recommendation='No smoothing applied.',
        processing_time_ms=5.0,
    )
    result = TerrainAnalysisResult(
        study_area=MOUNT_MANSFIELD_STUDY_AREA,
        min_easting_m=min_easting_m,
        max_northing_m=max_northing_m,
        elevation_m=[[1000.0 for _ in range(columns)] for _ in range(rows)],
        slope_degrees=[[20.0 for _ in range(columns)] for _ in range(rows)],
        aspect_degrees=[[180.0 for _ in range(columns)] for _ in range(rows)],
        tile_coordinates=[],
        source_meters_per_pixel=1.702,
        summary=summary,
    )

    payload = build_slope_grid_response_data(result)

    assert payload['bounds']['west'] < payload['bounds']['east']
    assert payload['bounds']['south'] < payload['bounds']['north']
    assert -73.0 < payload['bounds']['west'] < -72.7
    assert 44.4 < payload['bounds']['south'] < 44.6
    assert len(payload['boundary_coordinates']) == 5
    assert payload['boundary_coordinates'][0] == payload['boundary_coordinates'][-1]
    assert payload['aspect_degrees'][0][0] == 180.0
    assert payload['elevation_m'][0][0] == 1000.0
    for longitude, latitude in payload['image_coordinates']:
        assert -180.0 <= longitude <= 180.0
        assert -90.0 <= latitude <= 90.0
        assert not math.isclose(longitude, result.min_easting_m)
