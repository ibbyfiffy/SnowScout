from __future__ import annotations

import io
import math
import time
from collections import OrderedDict
from dataclasses import asdict, dataclass, field
from functools import lru_cache
from typing import Any
from urllib import error, request

try:
    from PIL import Image
except ImportError:  # pragma: no cover - exercised only in environments missing Pillow.
    Image = None

WGS84_A = 6378137.0
WGS84_F = 1 / 298.257223563
WGS84_E2 = WGS84_F * (2 - WGS84_F)
UTM_SCALE_FACTOR = 0.9996
UTM_FALSE_EASTING_M = 500_000.0
UTM_FALSE_NORTHING_M = 10_000_000.0

MAPTERHORN_TILE_SIZE = 512
MAPTERHORN_TILE_URL_TEMPLATE = 'https://tiles.mapterhorn.com/{z}/{x}/{y}.webp'

MOUNT_MANSFIELD_STUDY_AREA_NAME = 'mount-mansfield-15m-poc'
MOUNT_MANSFIELD_SUMMIT_LATITUDE = 44.5437
MOUNT_MANSFIELD_SUMMIT_LONGITUDE = -72.8143
MOUNT_MANSFIELD_UTM_ZONE = 18
MOUNT_MANSFIELD_HALF_SIZE_M = 750.0
MOUNT_MANSFIELD_GRID_RESOLUTION_M = 15.0
MOUNT_MANSFIELD_DEM_ZOOM = 15

DEFAULT_ANALYSIS_WIDTH_M = 5_000.0
DEFAULT_ANALYSIS_GRID_RESOLUTION_M = 15.0
DEFAULT_ANALYSIS_DEM_ZOOM = 15
MAX_ANALYSIS_WIDTH_M = 5_000.0
MAX_ANALYSIS_TILE_COUNT = 64
MAX_ANALYSIS_CELL_COUNT = 120_000
SUPPORTED_MIN_LATITUDE = -85.0
SUPPORTED_MAX_LATITUDE = 85.0
DYNAMIC_ANALYSIS_STUDY_AREA_NAME = 'terrain-analysis-5km-15m'


class TerrainServiceError(Exception):
    def __init__(self, message: str) -> None:
        super().__init__(message)
        self.message = message


class TerrainRequestValidationError(Exception):
    def __init__(self, message: str) -> None:
        super().__init__(message)
        self.message = message


@dataclass(frozen=True, slots=True)
class TerrainStudyArea:
    name: str
    center_latitude: float
    center_longitude: float
    utm_zone: int
    northern_hemisphere: bool
    half_size_m: float
    grid_resolution_m: float
    dem_zoom: int

    @property
    def projection_epsg(self) -> str:
        return f'EPSG:{32600 + self.utm_zone if self.northern_hemisphere else 32700 + self.utm_zone}'

    @property
    def width_m(self) -> float:
        return self.half_size_m * 2.0

    @property
    def height_m(self) -> float:
        return self.width_m

    @property
    def rows(self) -> int:
        return max(1, int(round(self.width_m / self.grid_resolution_m)))

    @property
    def columns(self) -> int:
        return max(1, int(round(self.width_m / self.grid_resolution_m)))

    @property
    def analysis_resolution_m(self) -> float:
        return self.width_m / self.columns


@dataclass(frozen=True, slots=True)
class TileCoordinate:
    z: int
    x: int
    y: int


@dataclass(frozen=True, slots=True)
class TerrainCellSample:
    row: int
    column: int
    latitude: float
    longitude: float
    easting_m: float
    northing_m: float
    elevation_m: float | None
    slope_degrees: float | None
    aspect_degrees: float | None


@dataclass(slots=True)
class TerrainSummary:
    study_area_name: str
    projection_epsg: str
    grid_rows: int
    grid_columns: int
    grid_resolution_m: float
    source_zoom: int
    source_meters_per_pixel: float
    source_samples_per_cell_estimate: float
    tile_count: int
    valid_elevation_cells: int
    valid_slope_cells: int
    nodata_slope_cells: int
    min_elevation_m: float | None
    max_elevation_m: float | None
    min_slope_degrees: float | None
    mean_slope_degrees: float | None
    max_slope_degrees: float | None
    cells_between_30_and_45_degrees: int
    smoothing_applied: bool
    smoothing_recommendation: str
    processing_time_ms: float

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(slots=True)
class TerrainAnalysisResult:
    study_area: TerrainStudyArea
    min_easting_m: float
    max_northing_m: float
    elevation_m: list[list[float]]
    slope_degrees: list[list[float]]
    aspect_degrees: list[list[float]]
    tile_coordinates: list[TileCoordinate]
    source_meters_per_pixel: float
    summary: TerrainSummary

    def query_grid_cell(self, row: int, column: int) -> TerrainCellSample | None:
        if row < 0 or column < 0:
            return None
        if row >= len(self.elevation_m) or column >= len(self.elevation_m[0]):
            return None

        easting_m = self.min_easting_m + ((column + 0.5) * self.study_area.analysis_resolution_m)
        northing_m = self.max_northing_m - ((row + 0.5) * self.study_area.analysis_resolution_m)
        latitude, longitude = utm_to_lat_lon(
            easting_m,
            northing_m,
            zone_number=self.study_area.utm_zone,
            northern_hemisphere=self.study_area.northern_hemisphere,
        )
        elevation = self.elevation_m[row][column]
        slope = self.slope_degrees[row][column]
        aspect = self.aspect_degrees[row][column]

        return TerrainCellSample(
            row=row,
            column=column,
            latitude=latitude,
            longitude=longitude,
            easting_m=easting_m,
            northing_m=northing_m,
            elevation_m=None if is_nodata(elevation) else round(elevation, 3),
            slope_degrees=None if is_nodata(slope) else round(slope, 3),
            aspect_degrees=None if is_nodata(aspect) else round(aspect, 3),
        )

    def query_nearest_cell(self, *, latitude: float, longitude: float) -> TerrainCellSample | None:
        easting_m, northing_m = lat_lon_to_utm(
            latitude,
            longitude,
            zone_number=self.study_area.utm_zone,
            northern_hemisphere=self.study_area.northern_hemisphere,
        )
        max_easting_m = self.min_easting_m + (self.study_area.columns * self.study_area.analysis_resolution_m)
        min_northing_m = self.max_northing_m - (self.study_area.rows * self.study_area.analysis_resolution_m)

        if not (self.min_easting_m <= easting_m < max_easting_m):
            return None
        if not (min_northing_m <= northing_m < self.max_northing_m):
            return None

        column = int((easting_m - self.min_easting_m) / self.study_area.analysis_resolution_m)
        row = int((self.max_northing_m - northing_m) / self.study_area.analysis_resolution_m)
        return self.query_grid_cell(row, column)

    def render_slope_pgm(self, *, max_slope_degrees: float = 60.0) -> bytes:
        return render_slope_pgm(self.slope_degrees, max_slope_degrees=max_slope_degrees)


def calculate_analysis_slope_statistics(
    result: TerrainAnalysisResult, threshold_degrees: float,
) -> dict[str, float | int]:
    """Summarize the existing engine slope grid without recalculating terrain."""
    valid_slopes = [value for row in result.slope_degrees for value in row if not is_nodata(value)]
    if not valid_slopes:
        raise TerrainRequestValidationError('No supported slope coverage is available for the selected terrain analysis area.')
    threshold_cells = sum(value >= threshold_degrees for value in valid_slopes)
    cell_area_km2 = result.study_area.analysis_resolution_m ** 2 / 1_000_000
    valid_area_km2 = len(valid_slopes) * cell_area_km2
    threshold_area_km2 = threshold_cells * cell_area_km2
    study_area_km2 = result.study_area.width_m * result.study_area.height_m / 1_000_000
    return {
        'average_slope_degrees': result.summary.mean_slope_degrees or 0.0,
        'maximum_slope_degrees': result.summary.max_slope_degrees or 0.0,
        'valid_area_km2': valid_area_km2,
        'study_area_km2': study_area_km2,
        'threshold_area_km2': threshold_area_km2,
        'threshold_percent': threshold_cells / len(valid_slopes) * 100,
        'coverage_percent': len(valid_slopes) / (result.study_area.rows * result.study_area.columns) * 100,
        'valid_slope_cells': len(valid_slopes),
    }


@dataclass(frozen=True, slots=True)
class _DecodedDemTile:
    coordinate: TileCoordinate
    rgba_bytes: bytes
    width: int
    height: int


MOUNT_MANSFIELD_STUDY_AREA = TerrainStudyArea(
    name=MOUNT_MANSFIELD_STUDY_AREA_NAME,
    center_latitude=MOUNT_MANSFIELD_SUMMIT_LATITUDE,
    center_longitude=MOUNT_MANSFIELD_SUMMIT_LONGITUDE,
    utm_zone=MOUNT_MANSFIELD_UTM_ZONE,
    northern_hemisphere=True,
    half_size_m=MOUNT_MANSFIELD_HALF_SIZE_M,
    grid_resolution_m=MOUNT_MANSFIELD_GRID_RESOLUTION_M,
    dem_zoom=MOUNT_MANSFIELD_DEM_ZOOM,
)


@dataclass(slots=True)
class MapterhornTerrainService:
    timeout_seconds: int = 20
    cache_limit: int = 8
    analysis_cache: OrderedDict[tuple[float, float, float, float, int], TerrainAnalysisResult] = field(default_factory=OrderedDict)

    def analyze_mount_mansfield(self) -> TerrainAnalysisResult:
        return self.analyze_study_area(MOUNT_MANSFIELD_STUDY_AREA)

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
        study_area = resolve_requested_study_area(
            center_latitude=center_latitude,
            center_longitude=center_longitude,
            west=west,
            south=south,
            east=east,
            north=north,
        )
        return self.analyze_study_area(study_area)

    def analyze_study_area(self, study_area: TerrainStudyArea) -> TerrainAnalysisResult:
        cache_key = build_analysis_cache_key(study_area)
        cached_result = self.analysis_cache.get(cache_key)
        if cached_result is not None:
            self.analysis_cache.move_to_end(cache_key)
            return cached_result

        started_at = time.perf_counter()
        min_easting_m, _max_easting_m, _min_northing_m, max_northing_m = build_study_area_bounds_utm(study_area)
        tile_coordinates = plan_required_tiles_for_study_area(study_area)

        if len(tile_coordinates) > MAX_ANALYSIS_TILE_COUNT:
            raise TerrainRequestValidationError(
                f'Terrain analysis needs {len(tile_coordinates)} DEM tiles, exceeding the limit of {MAX_ANALYSIS_TILE_COUNT}.'
            )

        if (study_area.rows * study_area.columns) > MAX_ANALYSIS_CELL_COUNT:
            raise TerrainRequestValidationError(
                f'Terrain analysis needs {study_area.rows * study_area.columns} cells, exceeding the limit of {MAX_ANALYSIS_CELL_COUNT}.'
            )

        decoded_tiles = self._fetch_required_tiles(tile_coordinates)
        source_meters_per_pixel = meters_per_pixel_at_latitude(
            study_area.center_latitude,
            zoom=study_area.dem_zoom,
            tile_size=MAPTERHORN_TILE_SIZE,
        )

        elevation_grid = resample_study_area_elevations(
            study_area=study_area,
            decoded_tiles=decoded_tiles,
            min_easting_m=min_easting_m,
            max_northing_m=max_northing_m,
        )
        slope_grid, aspect_grid = calculate_slope_and_aspect(
            elevation_grid,
            cell_size_m=study_area.analysis_resolution_m,
        )

        processing_time_ms = (time.perf_counter() - started_at) * 1000.0
        summary = build_terrain_summary(
            study_area=study_area,
            elevation_grid=elevation_grid,
            slope_grid=slope_grid,
            tile_coordinates=tile_coordinates,
            source_meters_per_pixel=source_meters_per_pixel,
            processing_time_ms=processing_time_ms,
        )

        if summary.valid_slope_cells == 0:
            raise TerrainRequestValidationError(
                'No supported DEM coverage is available for the selected terrain analysis area.'
            )

        result = TerrainAnalysisResult(
            study_area=study_area,
            min_easting_m=min_easting_m,
            max_northing_m=max_northing_m,
            elevation_m=elevation_grid,
            slope_degrees=slope_grid,
            aspect_degrees=aspect_grid,
            tile_coordinates=tile_coordinates,
            source_meters_per_pixel=source_meters_per_pixel,
            summary=summary,
        )
        self.analysis_cache[cache_key] = result
        self.analysis_cache.move_to_end(cache_key)
        if len(self.analysis_cache) > self.cache_limit:
            self.analysis_cache.popitem(last=False)
        return result

    def _fetch_required_tiles(self, tile_coordinates: list[TileCoordinate]) -> dict[TileCoordinate, _DecodedDemTile]:
        decoded_tiles: dict[TileCoordinate, _DecodedDemTile] = {}
        for tile_coordinate in tile_coordinates:
            decoded_tiles[tile_coordinate] = self._fetch_and_decode_tile(tile_coordinate)
        return decoded_tiles

    def _fetch_and_decode_tile(self, tile_coordinate: TileCoordinate) -> _DecodedDemTile:
        tile_url = MAPTERHORN_TILE_URL_TEMPLATE.format(
            z=tile_coordinate.z,
            x=tile_coordinate.x,
            y=tile_coordinate.y,
        )
        tile_request = request.Request(tile_url, headers={'User-Agent': 'SnowScout-Terrain-POC/0.1'})

        try:
            with request.urlopen(tile_request, timeout=self.timeout_seconds) as response:
                payload = response.read()
        except error.HTTPError as exc:  # pragma: no cover - network path is environment dependent.
            raise TerrainServiceError(
                f'Failed to fetch Mapterhorn DEM tile {tile_coordinate.z}/{tile_coordinate.x}/{tile_coordinate.y}: HTTP {exc.code}.'
            ) from exc
        except error.URLError as exc:  # pragma: no cover - network path is environment dependent.
            raise TerrainServiceError(
                f'Failed to fetch Mapterhorn DEM tile {tile_coordinate.z}/{tile_coordinate.x}/{tile_coordinate.y}: {exc.reason}.'
            ) from exc

        if not payload:
            raise TerrainServiceError(
                f'Mapterhorn DEM tile {tile_coordinate.z}/{tile_coordinate.x}/{tile_coordinate.y} returned no content.'
            )

        return decode_dem_tile_bytes(payload, tile_coordinate)


@lru_cache(maxsize=1)
def get_terrain_service() -> MapterhornTerrainService:
    return MapterhornTerrainService()


def build_analysis_cache_key(study_area: TerrainStudyArea) -> tuple[float, float, float, float, int]:
    return (
        round(study_area.center_latitude, 6),
        round(study_area.center_longitude, 6),
        round(study_area.width_m, 3),
        round(study_area.analysis_resolution_m, 6),
        study_area.dem_zoom,
    )


def resolve_requested_study_area(
    *,
    center_latitude: float | None,
    center_longitude: float | None,
    west: float | None,
    south: float | None,
    east: float | None,
    north: float | None,
) -> TerrainStudyArea:
    has_center = center_latitude is not None or center_longitude is not None
    has_bounds = any(value is not None for value in (west, south, east, north))

    if has_center and has_bounds:
        raise TerrainRequestValidationError(
            'Provide either center_latitude/center_longitude or west/south/east/north, not both.'
        )

    if has_center:
        if center_latitude is None or center_longitude is None:
            raise TerrainRequestValidationError('Both center_latitude and center_longitude are required.')
        return build_study_area_from_center(
            center_latitude=center_latitude,
            center_longitude=center_longitude,
            width_m=DEFAULT_ANALYSIS_WIDTH_M,
        )

    if has_bounds:
        if None in (west, south, east, north):
            raise TerrainRequestValidationError('west, south, east, and north must all be provided together.')
        return build_study_area_from_bounds(
            west=west,
            south=south,
            east=east,
            north=north,
        )

    raise TerrainRequestValidationError(
        'Provide center_latitude and center_longitude for a fixed 5 x 5 km terrain analysis area.'
    )


def build_study_area_from_center(
    *,
    center_latitude: float,
    center_longitude: float,
    width_m: float,
) -> TerrainStudyArea:
    validate_center_coordinates(center_latitude=center_latitude, center_longitude=center_longitude)

    if width_m <= 0.0:
        raise TerrainRequestValidationError('Terrain analysis width must be greater than zero.')
    if width_m > MAX_ANALYSIS_WIDTH_M:
        raise TerrainRequestValidationError(
            f'Terrain analysis width must be at most {int(MAX_ANALYSIS_WIDTH_M)} meters.'
        )

    return TerrainStudyArea(
        name=DYNAMIC_ANALYSIS_STUDY_AREA_NAME,
        center_latitude=center_latitude,
        center_longitude=center_longitude,
        utm_zone=utm_zone_from_longitude(center_longitude),
        northern_hemisphere=center_latitude >= 0.0,
        half_size_m=width_m / 2.0,
        grid_resolution_m=DEFAULT_ANALYSIS_GRID_RESOLUTION_M,
        dem_zoom=DEFAULT_ANALYSIS_DEM_ZOOM,
    )


def build_study_area_from_bounds(
    *,
    west: float,
    south: float,
    east: float,
    north: float,
) -> TerrainStudyArea:
    if east <= west:
        raise TerrainRequestValidationError('east must be greater than west.')
    if north <= south:
        raise TerrainRequestValidationError('north must be greater than south.')

    center_latitude = (south + north) / 2.0
    center_longitude = (west + east) / 2.0
    validate_center_coordinates(center_latitude=center_latitude, center_longitude=center_longitude)

    utm_zone = utm_zone_from_longitude(center_longitude)
    northern_hemisphere = center_latitude >= 0.0
    southwest_easting_m, southwest_northing_m = lat_lon_to_utm(
        south,
        west,
        zone_number=utm_zone,
        northern_hemisphere=northern_hemisphere,
    )
    northeast_easting_m, northeast_northing_m = lat_lon_to_utm(
        north,
        east,
        zone_number=utm_zone,
        northern_hemisphere=northern_hemisphere,
    )

    width_m = northeast_easting_m - southwest_easting_m
    height_m = northeast_northing_m - southwest_northing_m
    requested_square_width_m = max(width_m, height_m)

    if requested_square_width_m <= 0.0:
        raise TerrainRequestValidationError('Requested terrain bounds must cover a positive area.')
    if requested_square_width_m > MAX_ANALYSIS_WIDTH_M:
        raise TerrainRequestValidationError(
            f'Requested terrain bounds exceed the hard {int(MAX_ANALYSIS_WIDTH_M)} meter maximum.'
        )

    return build_study_area_from_center(
        center_latitude=center_latitude,
        center_longitude=center_longitude,
        width_m=requested_square_width_m,
    )


def validate_center_coordinates(*, center_latitude: float, center_longitude: float) -> None:
    if center_latitude <= SUPPORTED_MIN_LATITUDE or center_latitude >= SUPPORTED_MAX_LATITUDE:
        raise TerrainRequestValidationError(
            f'Terrain analysis supports center latitudes between {SUPPORTED_MIN_LATITUDE} and {SUPPORTED_MAX_LATITUDE}.'
        )
    if center_longitude < -180.0 or center_longitude > 180.0:
        raise TerrainRequestValidationError('Terrain analysis longitude must be between -180 and 180 degrees.')


def utm_zone_from_longitude(longitude: float) -> int:
    return min(60, max(1, int(math.floor((longitude + 180.0) / 6.0)) + 1))


def build_study_area_bounds_utm(study_area: TerrainStudyArea) -> tuple[float, float, float, float]:
    center_easting_m, center_northing_m = lat_lon_to_utm(
        study_area.center_latitude,
        study_area.center_longitude,
        zone_number=study_area.utm_zone,
        northern_hemisphere=study_area.northern_hemisphere,
    )
    min_easting_m = center_easting_m - study_area.half_size_m
    max_easting_m = center_easting_m + study_area.half_size_m
    min_northing_m = center_northing_m - study_area.half_size_m
    max_northing_m = center_northing_m + study_area.half_size_m
    return min_easting_m, max_easting_m, min_northing_m, max_northing_m


def study_area_lat_lon_bounds(study_area: TerrainStudyArea) -> tuple[float, float, float, float]:
    min_easting_m, max_easting_m, min_northing_m, max_northing_m = build_study_area_bounds_utm(study_area)
    corner_pairs = [
        (min_easting_m, min_northing_m),
        (min_easting_m, max_northing_m),
        (max_easting_m, min_northing_m),
        (max_easting_m, max_northing_m),
    ]
    latitudes: list[float] = []
    longitudes: list[float] = []

    for easting_m, northing_m in corner_pairs:
        latitude, longitude = utm_to_lat_lon(
            easting_m,
            northing_m,
            zone_number=study_area.utm_zone,
            northern_hemisphere=study_area.northern_hemisphere,
        )
        latitudes.append(latitude)
        longitudes.append(longitude)

    return min(longitudes), min(latitudes), max(longitudes), max(latitudes)


def plan_required_tiles_for_study_area(study_area: TerrainStudyArea) -> list[TileCoordinate]:
    west, south, east, north = study_area_lat_lon_bounds(study_area)
    min_global_x, min_global_y = lat_lon_to_global_pixel(north, west, zoom=study_area.dem_zoom, tile_size=MAPTERHORN_TILE_SIZE)
    max_global_x, max_global_y = lat_lon_to_global_pixel(south, east, zoom=study_area.dem_zoom, tile_size=MAPTERHORN_TILE_SIZE)

    min_tile_x = int(math.floor(min_global_x / MAPTERHORN_TILE_SIZE))
    max_tile_x = int(math.floor(max_global_x / MAPTERHORN_TILE_SIZE))
    min_tile_y = int(math.floor(min_global_y / MAPTERHORN_TILE_SIZE))
    max_tile_y = int(math.floor(max_global_y / MAPTERHORN_TILE_SIZE))
    tile_limit = 2**study_area.dem_zoom

    planned_tiles: list[TileCoordinate] = []
    for tile_y in range(min_tile_y, max_tile_y + 1):
        for tile_x in range(min_tile_x, max_tile_x + 1):
            planned_tiles.append(
                TileCoordinate(
                    z=study_area.dem_zoom,
                    x=tile_x % tile_limit,
                    y=tile_y,
                )
            )
    return planned_tiles


def decode_dem_tile_bytes(payload: bytes, tile_coordinate: TileCoordinate) -> _DecodedDemTile:
    if Image is None:
        raise TerrainServiceError(
            'Pillow is required to decode Mapterhorn WebP DEM tiles. Install requirements.txt into the backend .venv.'
        )

    with Image.open(io.BytesIO(payload)) as image:
        rgba_image = image.convert('RGBA')
        return _DecodedDemTile(
            coordinate=tile_coordinate,
            rgba_bytes=rgba_image.tobytes(),
            width=rgba_image.width,
            height=rgba_image.height,
        )


def decode_terrarium_elevation(red: int, green: int, blue: int) -> float:
    return (red * 256.0) + green + (blue / 256.0) - 32768.0


def meters_per_pixel_at_latitude(latitude: float, *, zoom: int, tile_size: int) -> float:
    latitude_radians = math.radians(latitude)
    return (math.cos(latitude_radians) * 2 * math.pi * WGS84_A) / (tile_size * (2**zoom))


def lat_lon_to_global_pixel(latitude: float, longitude: float, *, zoom: int, tile_size: int) -> tuple[float, float]:
    clamped_latitude = max(min(latitude, 85.05112878), -85.05112878)
    world_size = tile_size * (2**zoom)
    x = ((longitude + 180.0) / 360.0) * world_size
    latitude_radians = math.radians(clamped_latitude)
    mercator_n = math.log(math.tan((math.pi / 4.0) + (latitude_radians / 2.0)))
    y = (1.0 - (mercator_n / math.pi)) * 0.5 * world_size
    return x, y


def resample_study_area_elevations(
    *,
    study_area: TerrainStudyArea,
    decoded_tiles: dict[TileCoordinate, _DecodedDemTile],
    min_easting_m: float,
    max_northing_m: float,
) -> list[list[float]]:
    elevation_grid: list[list[float]] = []
    for row in range(study_area.rows):
        row_values: list[float] = []
        northing_m = max_northing_m - ((row + 0.5) * study_area.analysis_resolution_m)
        for column in range(study_area.columns):
            easting_m = min_easting_m + ((column + 0.5) * study_area.analysis_resolution_m)
            latitude, longitude = utm_to_lat_lon(
                easting_m,
                northing_m,
                zone_number=study_area.utm_zone,
                northern_hemisphere=study_area.northern_hemisphere,
            )
            global_x, global_y = lat_lon_to_global_pixel(
                latitude,
                longitude,
                zoom=study_area.dem_zoom,
                tile_size=MAPTERHORN_TILE_SIZE,
            )
            row_values.append(sample_bilinear_elevation(decoded_tiles, global_x, global_y, study_area.dem_zoom))
        elevation_grid.append(row_values)
    return elevation_grid


def sample_bilinear_elevation(
    decoded_tiles: dict[TileCoordinate, _DecodedDemTile],
    global_x: float,
    global_y: float,
    zoom: int,
) -> float:
    x0 = math.floor(global_x)
    y0 = math.floor(global_y)
    x1 = x0 + 1
    y1 = y0 + 1

    q11 = sample_pixel_elevation(decoded_tiles, x0, y0, zoom)
    q21 = sample_pixel_elevation(decoded_tiles, x1, y0, zoom)
    q12 = sample_pixel_elevation(decoded_tiles, x0, y1, zoom)
    q22 = sample_pixel_elevation(decoded_tiles, x1, y1, zoom)

    if any(is_nodata(value) for value in (q11, q21, q12, q22)):
        return math.nan

    fx = global_x - x0
    fy = global_y - y0
    top = (q11 * (1.0 - fx)) + (q21 * fx)
    bottom = (q12 * (1.0 - fx)) + (q22 * fx)
    return (top * (1.0 - fy)) + (bottom * fy)


def sample_pixel_elevation(
    decoded_tiles: dict[TileCoordinate, _DecodedDemTile],
    global_pixel_x: int,
    global_pixel_y: int,
    zoom: int,
) -> float:
    tile_limit = 2**zoom
    tile_x = (global_pixel_x // MAPTERHORN_TILE_SIZE) % tile_limit
    tile_y = global_pixel_y // MAPTERHORN_TILE_SIZE
    if tile_y < 0 or tile_y >= tile_limit:
        return math.nan

    tile_coordinate = TileCoordinate(z=zoom, x=tile_x, y=tile_y)
    tile = decoded_tiles.get(tile_coordinate)
    if tile is None:
        return math.nan

    pixel_x = global_pixel_x % MAPTERHORN_TILE_SIZE
    pixel_y = global_pixel_y % MAPTERHORN_TILE_SIZE
    if pixel_x < 0 or pixel_x >= tile.width or pixel_y < 0 or pixel_y >= tile.height:
        return math.nan

    rgba_index = ((pixel_y * tile.width) + pixel_x) * 4
    alpha = tile.rgba_bytes[rgba_index + 3]
    if alpha == 0:
        return math.nan

    red = tile.rgba_bytes[rgba_index]
    green = tile.rgba_bytes[rgba_index + 1]
    blue = tile.rgba_bytes[rgba_index + 2]
    return decode_terrarium_elevation(red, green, blue)


def calculate_slope_and_aspect(elevation_grid: list[list[float]], *, cell_size_m: float) -> tuple[list[list[float]], list[list[float]]]:
    row_count = len(elevation_grid)
    column_count = len(elevation_grid[0]) if row_count else 0
    slope_grid = [[math.nan for _ in range(column_count)] for _ in range(row_count)]
    aspect_grid = [[math.nan for _ in range(column_count)] for _ in range(row_count)]

    for row in range(row_count):
        for column in range(column_count):
            if row == 0 or column == 0 or row == row_count - 1 or column == column_count - 1:
                continue

            neighborhood = [
                elevation_grid[row - 1][column - 1],
                elevation_grid[row - 1][column],
                elevation_grid[row - 1][column + 1],
                elevation_grid[row][column - 1],
                elevation_grid[row][column],
                elevation_grid[row][column + 1],
                elevation_grid[row + 1][column - 1],
                elevation_grid[row + 1][column],
                elevation_grid[row + 1][column + 1],
            ]
            if any(is_nodata(value) for value in neighborhood):
                continue

            z1, z2, z3, z4, _z5, z6, z7, z8, z9 = neighborhood
            dzdx = ((z3 + (2.0 * z6) + z9) - (z1 + (2.0 * z4) + z7)) / (8.0 * cell_size_m)
            dzdy = ((z7 + (2.0 * z8) + z9) - (z1 + (2.0 * z2) + z3)) / (8.0 * cell_size_m)

            slope_radians = math.atan(math.sqrt((dzdx * dzdx) + (dzdy * dzdy)))
            slope_degrees = math.degrees(slope_radians)
            slope_grid[row][column] = slope_degrees

            if slope_degrees == 0.0:
                continue

            aspect_radians = math.atan2(-dzdx, dzdy)
            aspect_degrees = math.degrees(aspect_radians)
            if aspect_degrees < 0.0:
                aspect_degrees += 360.0
            aspect_grid[row][column] = aspect_degrees

    return slope_grid, aspect_grid


def build_terrain_summary(
    *,
    study_area: TerrainStudyArea,
    elevation_grid: list[list[float]],
    slope_grid: list[list[float]],
    tile_coordinates: list[TileCoordinate],
    source_meters_per_pixel: float,
    processing_time_ms: float,
) -> TerrainSummary:
    valid_elevations = [value for row in elevation_grid for value in row if not is_nodata(value)]
    valid_slopes = [value for row in slope_grid for value in row if not is_nodata(value)]
    cells_between_30_and_45_degrees = sum(30.0 <= value <= 45.0 for value in valid_slopes)

    smoothing_recommendation = (
        'No smoothing applied. The 15 m analysis grid already aggregates roughly '
        f'{(study_area.analysis_resolution_m / source_meters_per_pixel) ** 2:.1f} source pixels per cell; '
        'revisit only if a future visual overlay shows stair-step speckle, starting with a very light 3x3 median.'
    )

    total_slope_cells = study_area.rows * study_area.columns
    valid_slope_cells = len(valid_slopes)
    return TerrainSummary(
        study_area_name=study_area.name,
        projection_epsg=study_area.projection_epsg,
        grid_rows=study_area.rows,
        grid_columns=study_area.columns,
        grid_resolution_m=study_area.analysis_resolution_m,
        source_zoom=study_area.dem_zoom,
        source_meters_per_pixel=round(source_meters_per_pixel, 3),
        source_samples_per_cell_estimate=round((study_area.analysis_resolution_m / source_meters_per_pixel) ** 2, 1),
        tile_count=len(tile_coordinates),
        valid_elevation_cells=len(valid_elevations),
        valid_slope_cells=valid_slope_cells,
        nodata_slope_cells=total_slope_cells - valid_slope_cells,
        min_elevation_m=round(min(valid_elevations), 3) if valid_elevations else None,
        max_elevation_m=round(max(valid_elevations), 3) if valid_elevations else None,
        min_slope_degrees=round(min(valid_slopes), 3) if valid_slopes else None,
        mean_slope_degrees=round(sum(valid_slopes) / len(valid_slopes), 3) if valid_slopes else None,
        max_slope_degrees=round(max(valid_slopes), 3) if valid_slopes else None,
        cells_between_30_and_45_degrees=cells_between_30_and_45_degrees,
        smoothing_applied=False,
        smoothing_recommendation=smoothing_recommendation,
        processing_time_ms=round(processing_time_ms, 3),
    )


def render_slope_pgm(slope_grid: list[list[float]], *, max_slope_degrees: float = 60.0) -> bytes:
    row_count = len(slope_grid)
    column_count = len(slope_grid[0]) if row_count else 0
    header = f'P5\n{column_count} {row_count}\n255\n'.encode('ascii')
    body = bytearray()

    for row in slope_grid:
        for slope in row:
            if is_nodata(slope):
                body.append(0)
                continue
            clipped_slope = max(0.0, min(slope, max_slope_degrees))
            intensity = 1 + int(round((clipped_slope / max_slope_degrees) * 254.0))
            body.append(intensity)

    return header + bytes(body)


def is_nodata(value: float) -> bool:
    return math.isnan(value)


def lat_lon_to_utm(
    latitude: float,
    longitude: float,
    *,
    zone_number: int,
    northern_hemisphere: bool,
) -> tuple[float, float]:
    latitude_radians = math.radians(latitude)
    longitude_radians = math.radians(longitude)
    longitude_origin_radians = math.radians(-183.0 + (zone_number * 6.0))
    eccentricity_prime_squared = WGS84_E2 / (1.0 - WGS84_E2)

    sin_latitude = math.sin(latitude_radians)
    cos_latitude = math.cos(latitude_radians)
    tan_latitude = math.tan(latitude_radians)

    radius_of_curvature = WGS84_A / math.sqrt(1.0 - (WGS84_E2 * sin_latitude * sin_latitude))
    tan_squared = tan_latitude * tan_latitude
    cosine_term = eccentricity_prime_squared * cos_latitude * cos_latitude
    arc = cos_latitude * (longitude_radians - longitude_origin_radians)

    meridional_arc = WGS84_A * (
        ((1.0 - (WGS84_E2 / 4.0) - (3.0 * (WGS84_E2**2) / 64.0) - (5.0 * (WGS84_E2**3) / 256.0)) * latitude_radians)
        - (((3.0 * WGS84_E2) / 8.0) + ((3.0 * (WGS84_E2**2)) / 32.0) + ((45.0 * (WGS84_E2**3)) / 1024.0)) * math.sin(2.0 * latitude_radians)
        + (((15.0 * (WGS84_E2**2)) / 256.0) + ((45.0 * (WGS84_E2**3)) / 1024.0)) * math.sin(4.0 * latitude_radians)
        - (((35.0 * (WGS84_E2**3)) / 3072.0)) * math.sin(6.0 * latitude_radians)
    )

    easting_m = UTM_FALSE_EASTING_M + (
        UTM_SCALE_FACTOR
        * radius_of_curvature
        * (
            arc
            + ((1.0 - tan_squared + cosine_term) * (arc**3) / 6.0)
            + ((5.0 - (18.0 * tan_squared) + (tan_squared**2) + (72.0 * cosine_term) - (58.0 * eccentricity_prime_squared)) * (arc**5) / 120.0)
        )
    )

    northing_m = UTM_SCALE_FACTOR * (
        meridional_arc
        + radius_of_curvature
        * tan_latitude
        * (
            ((arc**2) / 2.0)
            + (((5.0 - tan_squared + (9.0 * cosine_term) + (4.0 * (cosine_term**2))) * (arc**4)) / 24.0)
            + (((61.0 - (58.0 * tan_squared) + (tan_squared**2) + (600.0 * cosine_term) - (330.0 * eccentricity_prime_squared)) * (arc**6)) / 720.0)
        )
    )

    if not northern_hemisphere:
        northing_m += UTM_FALSE_NORTHING_M
    return easting_m, northing_m


def utm_to_lat_lon(
    easting_m: float,
    northing_m: float,
    *,
    zone_number: int,
    northern_hemisphere: bool,
) -> tuple[float, float]:
    eccentricity_prime_squared = WGS84_E2 / (1.0 - WGS84_E2)
    e1 = (1.0 - math.sqrt(1.0 - WGS84_E2)) / (1.0 + math.sqrt(1.0 - WGS84_E2))

    adjusted_easting = easting_m - UTM_FALSE_EASTING_M
    adjusted_northing = northing_m if northern_hemisphere else northing_m - UTM_FALSE_NORTHING_M
    longitude_origin_radians = math.radians(-183.0 + (zone_number * 6.0))

    meridional_arc = adjusted_northing / UTM_SCALE_FACTOR
    mu = meridional_arc / (
        WGS84_A * (1.0 - (WGS84_E2 / 4.0) - (3.0 * (WGS84_E2**2) / 64.0) - (5.0 * (WGS84_E2**3) / 256.0))
    )

    phi1_radians = (
        mu
        + (((3.0 * e1) / 2.0) - ((27.0 * (e1**3)) / 32.0)) * math.sin(2.0 * mu)
        + (((21.0 * (e1**2)) / 16.0) - ((55.0 * (e1**4)) / 32.0)) * math.sin(4.0 * mu)
        + (((151.0 * (e1**3)) / 96.0)) * math.sin(6.0 * mu)
        + (((1097.0 * (e1**4)) / 512.0)) * math.sin(8.0 * mu)
    )

    sin_phi1 = math.sin(phi1_radians)
    cos_phi1 = math.cos(phi1_radians)
    tan_phi1 = math.tan(phi1_radians)

    radius_of_curvature_1 = WGS84_A / math.sqrt(1.0 - (WGS84_E2 * sin_phi1 * sin_phi1))
    radius_of_meridian_1 = (WGS84_A * (1.0 - WGS84_E2)) / ((1.0 - (WGS84_E2 * sin_phi1 * sin_phi1)) ** 1.5)
    tan_squared_1 = tan_phi1 * tan_phi1
    cosine_term_1 = eccentricity_prime_squared * cos_phi1 * cos_phi1
    d = adjusted_easting / (radius_of_curvature_1 * UTM_SCALE_FACTOR)

    latitude_radians = phi1_radians - (
        (radius_of_curvature_1 * tan_phi1 / radius_of_meridian_1)
        * (
            ((d**2) / 2.0)
            - (((5.0 + (3.0 * tan_squared_1) + (10.0 * cosine_term_1) - (4.0 * (cosine_term_1**2)) - (9.0 * eccentricity_prime_squared)) * (d**4)) / 24.0)
            + (((61.0 + (90.0 * tan_squared_1) + (298.0 * cosine_term_1) + (45.0 * (tan_squared_1**2)) - (252.0 * eccentricity_prime_squared) - (3.0 * (cosine_term_1**2))) * (d**6)) / 720.0)
        )
    )

    longitude_radians = longitude_origin_radians + (
        (
            d
            - (((1.0 + (2.0 * tan_squared_1) + cosine_term_1) * (d**3)) / 6.0)
            + (((5.0 - (2.0 * cosine_term_1) + (28.0 * tan_squared_1) - (3.0 * (cosine_term_1**2)) + (8.0 * eccentricity_prime_squared) + (24.0 * (tan_squared_1**2))) * (d**5)) / 120.0)
        )
        / cos_phi1
    )

    return math.degrees(latitude_radians), math.degrees(longitude_radians)



def build_slope_grid_response_data(result: TerrainAnalysisResult) -> dict[str, Any]:
    row_count = len(result.slope_degrees)
    column_count = len(result.slope_degrees[0]) if row_count else 0
    max_easting_m = result.min_easting_m + (column_count * result.study_area.analysis_resolution_m)
    min_northing_m = result.max_northing_m - (row_count * result.study_area.analysis_resolution_m)

    northwest_latitude, northwest_longitude = utm_to_lat_lon(
        result.min_easting_m,
        result.max_northing_m,
        zone_number=result.study_area.utm_zone,
        northern_hemisphere=result.study_area.northern_hemisphere,
    )
    northeast_latitude, northeast_longitude = utm_to_lat_lon(
        max_easting_m,
        result.max_northing_m,
        zone_number=result.study_area.utm_zone,
        northern_hemisphere=result.study_area.northern_hemisphere,
    )
    southeast_latitude, southeast_longitude = utm_to_lat_lon(
        max_easting_m,
        min_northing_m,
        zone_number=result.study_area.utm_zone,
        northern_hemisphere=result.study_area.northern_hemisphere,
    )
    southwest_latitude, southwest_longitude = utm_to_lat_lon(
        result.min_easting_m,
        min_northing_m,
        zone_number=result.study_area.utm_zone,
        northern_hemisphere=result.study_area.northern_hemisphere,
    )

    image_coordinates = [
        (northwest_longitude, northwest_latitude),
        (northeast_longitude, northeast_latitude),
        (southeast_longitude, southeast_latitude),
        (southwest_longitude, southwest_latitude),
    ]
    boundary_coordinates = image_coordinates + [image_coordinates[0]]
    longitudes = [coordinate[0] for coordinate in image_coordinates]
    latitudes = [coordinate[1] for coordinate in image_coordinates]

    is_mansfield_request = result.study_area.name == MOUNT_MANSFIELD_STUDY_AREA_NAME
    coverage_note = (
        'Mount Mansfield only. Coverage is limited to the fixed 1.5 km study area and does not extend beyond it.'
        if is_mansfield_request
        else 'Coverage is limited to the selected fixed 5 x 5 km terrain analysis area and does not extend beyond it.'
    )

    return {
        'type': 'SlopeGrid',
        'bounds': {
            'west': min(longitudes),
            'south': min(latitudes),
            'east': max(longitudes),
            'north': max(latitudes),
        },
        'image_coordinates': image_coordinates,
        'boundary_coordinates': boundary_coordinates,
        'slope_degrees': [
            [None if is_nodata(value) else round(value, 3) for value in row]
            for row in result.slope_degrees
        ],
        'aspect_degrees': [
            [None if is_nodata(value) else round(value, 3) for value in row]
            for row in result.aspect_degrees
        ],
        'elevation_m': [
            [None if is_nodata(value) else round(value, 3) for value in row]
            for row in result.elevation_m
        ],
        'metadata': {
            'rows': row_count,
            'columns': column_count,
            'resolution_m': round(result.study_area.analysis_resolution_m, 3),
            'requested_resolution_m': result.study_area.grid_resolution_m,
            'width_m': round(result.study_area.width_m, 3),
            'height_m': round(result.study_area.height_m, 3),
            'center_latitude': round(result.study_area.center_latitude, 6),
            'center_longitude': round(result.study_area.center_longitude, 6),
            'nodata_value': None,
            'source': 'Mapterhorn Terrarium DEM',
            'source_url': 'https://tiles.mapterhorn.com/tilejson.json',
            'source_crs': result.study_area.projection_epsg,
            'map_crs': 'EPSG:4326',
            'source_zoom': result.study_area.dem_zoom,
            'study_area_name': result.study_area.name,
            'experimental_note': 'Experimental terrain steepness derived from a bounded 15 m DEM analysis. Not avalanche danger or a safety assessment.',
            'coverage_note': coverage_note,
        },
    }
