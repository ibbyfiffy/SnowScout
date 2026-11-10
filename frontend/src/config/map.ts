import type { LngLatLike, RasterDEMSourceSpecification } from 'maplibre-gl'

export const defaultViewState = {
  center: [-72.7, 44.1] as LngLatLike,
  zoom: 7.1,
  pitch: 0,
  bearing: 0,
}

export const threeDViewState = {
  pitch: 55,
}

export const basemapStyleUrl = 'https://styles.maptoolkit.org/summer.json'

export const terrainDemSourceId = 'terrain-dem'

export const terrainDemSource: RasterDEMSourceSpecification = {
  type: 'raster-dem',
  url: 'https://tiles.mapterhorn.com/tilejson.json',
  encoding: 'terrarium',
  tileSize: 512,
  attribution: 'Elevation \u00A9 Mapterhorn',
}

export const terrainHillshadeLayerId = 'terrain-hillshade'

export const terrainHillshadeLayer = {
  id: terrainHillshadeLayerId,
  type: 'hillshade' as const,
  source: terrainDemSourceId,
  paint: {
    'hillshade-exaggeration': 0.35,
    'hillshade-shadow-color': '#435247',
    'hillshade-accent-color': '#b1b491',
    'hillshade-highlight-color': '#f9f9f2',
  },
}

export const hiddenBasemapLayerIds = [
  'relief_hillshade_gentle',
  'building_base',
  'building_footprint_multicolored',
  'building_3d_multicolored',
  'building_num_label',
  'poi_generic_label_rank_5',
  'poi_generic_label_rank_4',
  'poi_generic_label_rank_3',
  'poi_generic_label_rank_2',
  'road_major_shield',
  'road_restriction_public',
  'road_path_oneway_symbol',
  'road_minor_oneway_symbol',
  'road_major_oneway_symbol',
  'road_path_alpine_via_ferrata_symbol',
  'road_aerialway_label',
  'road_ferry_label',
  'road_rail_label',
]

export const basemapPaintOverrides: Record<string, Record<string, unknown>> = {
  relief_contour_shadow: {
    'line-color': '#f7f3ea',
    'line-opacity': 0.82,
    'line-width': ['interpolate', ['linear'], ['zoom'], 7, 0.45, 13, 0.8],
  },
  relief_contour_multicolored: {
    'line-color': '#9e8e74',
    'line-opacity': 0.62,
    'line-width': ['interpolate', ['linear'], ['zoom'], 7, 0.28, 13, 0.58],
  },
  road_minor_casing: {
    'line-color': '#dfd9cf',
    'line-opacity': 0.74,
  },
  road_major_casing: {
    'line-color': '#d8d2c8',
    'line-opacity': 0.78,
  },
  road_minor_casing_bridge: {
    'line-color': '#dfd9cf',
    'line-opacity': 0.74,
  },
  road_major_casing_bridge: {
    'line-color': '#d8d2c8',
    'line-opacity': 0.78,
  },
  road_minor: {
    'line-color': '#a5a29b',
    'line-width': ['interpolate', ['linear'], ['zoom'], 7, 0.4, 13, 1.15],
  },
  road_major_medium: {
    'line-color': '#8f8d87',
    'line-width': ['interpolate', ['linear'], ['zoom'], 7, 0.5, 13, 1.4],
  },
  road_major_dark: {
    'line-color': '#78756f',
    'line-width': ['interpolate', ['linear'], ['zoom'], 7, 0.62, 13, 1.62],
  },
  road_minor_bridge: {
    'line-color': '#9f9c95',
    'line-width': ['interpolate', ['linear'], ['zoom'], 7, 0.42, 13, 1.22],
  },
  road_major_medium_bridge: {
    'line-color': '#88857f',
    'line-width': ['interpolate', ['linear'], ['zoom'], 7, 0.54, 13, 1.46],
  },
  road_major_dark_bridge: {
    'line-color': '#726f69',
    'line-width': ['interpolate', ['linear'], ['zoom'], 7, 0.66, 13, 1.68],
  },
  road_path: {
    'line-color': '#73806d',
    'line-dasharray': [2.2, 2],
    'line-width': ['interpolate', ['linear'], ['zoom'], 7, 0.34, 13, 0.8],
  },
  road_path_bridge: {
    'line-color': '#73806d',
    'line-dasharray': [2.2, 2],
    'line-width': ['interpolate', ['linear'], ['zoom'], 7, 0.36, 13, 0.86],
  },
  road_path_urban: {
    'line-color': '#8f978d',
    'line-dasharray': [2, 1.9],
    'line-width': ['interpolate', ['linear'], ['zoom'], 7, 0.32, 13, 0.7],
  },
  road_path_urban_bridge: {
    'line-color': '#8f978d',
    'line-dasharray': [2, 1.9],
    'line-width': ['interpolate', ['linear'], ['zoom'], 7, 0.34, 13, 0.76],
  },
  road_path_mountain: {
    'line-color': '#66725f',
    'line-dasharray': [2.4, 1.9],
    'line-width': ['interpolate', ['linear'], ['zoom'], 7, 0.38, 13, 0.9],
  },
  road_path_alpine: {
    'line-color': '#5c6756',
    'line-dasharray': [1.5, 1.6],
    'line-width': ['interpolate', ['linear'], ['zoom'], 7, 0.36, 13, 0.82],
  },
  road_path_steps: {
    'line-color': '#8e8a81',
    'line-dasharray': [0.6, 1.2],
    'line-width': ['interpolate', ['linear'], ['zoom'], 7, 0.28, 13, 0.55],
  },
  road_rail: {
    'line-color': '#9b9993',
  },
  road_rail_bridge: {
    'line-color': '#9b9993',
  },
  road_rail_hatching: {
    'line-color': '#d8d3cc',
    'line-opacity': 0.55,
  },
  road_rail_hatching_bridge: {
    'line-color': '#d8d3cc',
    'line-opacity': 0.55,
  },
  relief_contour_multicolored_label: {
    'text-color': '#7b6d58',
    'text-halo-color': 'rgba(255,255,255,0.72)',
  },
  road_major_label: {
    'text-color': '#6e6b66',
    'text-halo-color': 'rgba(255,255,255,0.82)',
  },
  road_minor_label: {
    'text-color': '#84817b',
    'text-halo-color': 'rgba(255,255,255,0.82)',
  },
  road_path_label: {
    'text-color': '#64705e',
    'text-halo-color': 'rgba(255,255,255,0.82)',
  },
  place_peak_label_rank_1: {
    'text-color': '#6f6758',
  },
  place_peak_label_rank_2: {
    'text-color': '#6f6758',
  },
  place_peak_label_rank_3: {
    'text-color': '#6f6758',
  },
}
