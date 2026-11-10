from __future__ import annotations

from fastapi.testclient import TestClient

from backend.app.main import create_app
from backend.app.terrain_service import (
    MOUNT_MANSFIELD_STUDY_AREA,
    TerrainAnalysisResult,
    TerrainServiceError,
    TerrainSummary,
    build_study_area_bounds_utm,
    build_study_area_from_center,
    get_terrain_service,
)


def build_mock_analysis(study_area_name: str, slope_value: float, study_area) -> TerrainAnalysisResult:
    min_easting_m, _max_easting_m, _min_northing_m, max_northing_m = build_study_area_bounds_utm(study_area)
    rows = study_area.rows
    columns = study_area.columns
    elevation_grid = [[1200.0 for _ in range(columns)] for _ in range(rows)]
    slope_grid = [[slope_value for _ in range(columns)] for _ in range(rows)]
    aspect_grid = [[180.0 for _ in range(columns)] for _ in range(rows)]
    summary = TerrainSummary(
        study_area_name=study_area_name,
        projection_epsg=study_area.projection_epsg,
        grid_rows=rows,
        grid_columns=columns,
        grid_resolution_m=study_area.analysis_resolution_m,
        source_zoom=study_area.dem_zoom,
        source_meters_per_pixel=1.702,
        source_samples_per_cell_estimate=77.7,
        tile_count=4,
        valid_elevation_cells=rows * columns,
        valid_slope_cells=rows * columns,
        nodata_slope_cells=0,
        min_elevation_m=1200.0,
        max_elevation_m=1200.0,
        min_slope_degrees=slope_value,
        mean_slope_degrees=slope_value,
        max_slope_degrees=slope_value,
        cells_between_30_and_45_degrees=rows * columns,
        smoothing_applied=False,
        smoothing_recommendation='No smoothing applied.',
        processing_time_ms=12.5,
    )
    return TerrainAnalysisResult(
        study_area=study_area,
        min_easting_m=min_easting_m,
        max_northing_m=max_northing_m,
        elevation_m=elevation_grid,
        slope_degrees=slope_grid,
        aspect_degrees=aspect_grid,
        tile_coordinates=[],
        source_meters_per_pixel=1.702,
        summary=summary,
    )


class SuccessfulTerrainService:
    def analyze_mount_mansfield(self) -> TerrainAnalysisResult:
        return build_mock_analysis(MOUNT_MANSFIELD_STUDY_AREA.name, 32.0, MOUNT_MANSFIELD_STUDY_AREA)

    def analyze_area(
        self,
        *,
        center_latitude: float | None = None,
        center_longitude: float | None = None,
        west: float | None = None,
        south: float | None = None,
        east: float | None = None,
        north: float | None = None,
    ) -> TerrainAnalysisResult:
        study_area = build_study_area_from_center(
            center_latitude=center_latitude if center_latitude is not None else 44.5437,
            center_longitude=center_longitude if center_longitude is not None else -72.8143,
            width_m=5000.0,
        )
        return build_mock_analysis(study_area.name, 35.0, study_area)


class FailingTerrainService:
    def analyze_mount_mansfield(self) -> TerrainAnalysisResult:
        raise TerrainServiceError('Mapterhorn DEM fetch failed.')

    def analyze_area(self, **_kwargs: float) -> TerrainAnalysisResult:
        raise TerrainServiceError('Mapterhorn DEM fetch failed.')


def test_generic_slope_grid_endpoint_returns_map_ready_payload() -> None:
    app = create_app()
    app.dependency_overrides[get_terrain_service] = SuccessfulTerrainService
    client = TestClient(app)

    response = client.get(
        '/api/terrain/slope-grid',
        params={'center_latitude': 44.5437, 'center_longitude': -72.8143},
    )

    assert response.status_code == 200
    payload = response.json()
    assert payload['type'] == 'SlopeGrid'
    assert payload['metadata']['width_m'] == 5000.0
    assert payload['metadata']['height_m'] == 5000.0
    assert payload['metadata']['source'] == 'Mapterhorn Terrarium DEM'
    assert payload['metadata']['source_crs'] == 'EPSG:32618'
    assert payload['metadata']['map_crs'] == 'EPSG:4326'
    assert payload['metadata']['rows'] == 333
    assert payload['metadata']['columns'] == 333
    assert len(payload['boundary_coordinates']) == 5
    assert len(payload['slope_degrees']) == 333
    assert len(payload['aspect_degrees']) == 333
    assert len(payload['elevation_m']) == 333
    assert payload['slope_degrees'][0][0] == 35.0


def test_generic_slope_grid_endpoint_rejects_oversized_bounds() -> None:
    app = create_app()
    client = TestClient(app)

    response = client.get(
        '/api/terrain/slope-grid',
        params={
            'west': -72.95,
            'south': 44.45,
            'east': -72.75,
            'north': 44.65,
        },
    )

    assert response.status_code == 422
    assert '5000 meter maximum' in response.json()['detail']


def test_mount_mansfield_slope_grid_endpoint_still_returns_original_payload() -> None:
    app = create_app()
    app.dependency_overrides[get_terrain_service] = SuccessfulTerrainService
    client = TestClient(app)

    response = client.get('/api/terrain/mount-mansfield/slope-grid')

    assert response.status_code == 200
    payload = response.json()
    assert payload['metadata']['rows'] == 100
    assert payload['metadata']['columns'] == 100
    assert payload['metadata']['study_area_name'] == 'mount-mansfield-15m-poc'
    assert 'Mount Mansfield only.' in payload['metadata']['coverage_note']


def test_mount_mansfield_slope_grid_endpoint_handles_backend_errors() -> None:
    app = create_app()
    app.dependency_overrides[get_terrain_service] = FailingTerrainService
    client = TestClient(app)

    response = client.get('/api/terrain/mount-mansfield/slope-grid')

    assert response.status_code == 502
    assert response.json()['detail'] == 'Mapterhorn DEM fetch failed.'
