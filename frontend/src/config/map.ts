import type { LngLatLike, StyleSpecification } from 'maplibre-gl'

export const defaultViewState = {
  center: [-72.7, 44.1] as LngLatLike,
  zoom: 7.1,
  pitch: 0,
  bearing: 0,
}

export const threeDViewState = {
  bearing: -18,
}

export const mapStyle: StyleSpecification = {
  version: 8,
  sources: {
    opentopomap: {
      type: 'raster',
      tiles: [
        'https://a.tile.opentopomap.org/{z}/{x}/{y}.png',
        'https://b.tile.opentopomap.org/{z}/{x}/{y}.png',
        'https://c.tile.opentopomap.org/{z}/{x}/{y}.png',
      ],
      tileSize: 256,
      minzoom: 0,
      maxzoom: 17,
      attribution:
        'Map data © OpenStreetMap contributors, SRTM | Map style © OpenTopoMap (CC-BY-SA)',
    },
    'terrain-dem': {
      type: 'raster-dem',
      url: 'https://tiles.mapterhorn.com/tilejson.json',
      attribution: 'Elevation © Mapterhorn',
    },
  },
  layers: [
    {
      id: 'opentopomap-base',
      type: 'raster',
      source: 'opentopomap',
    },
    {
      id: 'terrain-hillshade',
      type: 'hillshade',
      source: 'terrain-dem',
      paint: {
        'hillshade-exaggeration': 0.35,
        'hillshade-shadow-color': '#435247',
        'hillshade-accent-color': '#b1b491',
        'hillshade-highlight-color': '#f9f9f2',
      },
    },
  ],
}
