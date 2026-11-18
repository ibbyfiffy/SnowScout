import type { Map as MapLibreMap } from 'maplibre-gl'
import type { AvalancheForecastFeature } from './avalancheForecast.ts'

export const AVALANCHE_DANGER_COLORS = {
  1: '#50A96B',
  2: '#E8CD42',
  3: '#E99138',
  4: '#D84B45',
  5: '#292929',
  information: '#A1A1AA',
} as const

export const AVALANCHE_OVERLAY_LEGEND = [
  { label: '1 — Low', color: AVALANCHE_DANGER_COLORS[1] },
  { label: '2 — Moderate', color: AVALANCHE_DANGER_COLORS[2] },
  { label: '3 — Considerable', color: AVALANCHE_DANGER_COLORS[3] },
  { label: '4 — High', color: AVALANCHE_DANGER_COLORS[4] },
  { label: '5 — Extreme', color: AVALANCHE_DANGER_COLORS[5] },
  { label: 'Unrated / not current', color: AVALANCHE_DANGER_COLORS.information },
] as const

export const AVALANCHE_GEOJSON_SOURCE_ID = 'official-avalanche-forecast-source'
export const AVALANCHE_FILL_LAYER_ID = 'official-avalanche-forecast-fill'
export const AVALANCHE_LINE_LAYER_ID = 'official-avalanche-forecast-boundary'
export const AVALANCHE_FILL_OPACITY = 0.35

export function avalancheDangerColor(feature: AvalancheForecastFeature): string {
  const { danger_level: dangerLevel, status, validity_status: validityStatus } = feature.properties
  if (status !== 'rated' || validityStatus !== 'current') return AVALANCHE_DANGER_COLORS.information
  if (dangerLevel === 1 || dangerLevel === 2 || dangerLevel === 3 || dangerLevel === 4 || dangerLevel === 5) {
    return AVALANCHE_DANGER_COLORS[dangerLevel]
  }
  return AVALANCHE_DANGER_COLORS.information
}

export function buildAvalancheOverlayGeoJSON(features: AvalancheForecastFeature[]) {
  return {
    type: 'FeatureCollection' as const,
    features: features.map((feature) => {
      const { id, ...featureWithoutId } = feature
      return {
        ...featureWithoutId,
        ...(id === null || id === undefined ? {} : { id }),
        properties: {
          ...feature.properties,
          overlay_color: avalancheDangerColor(feature),
        },
      }
    }),
  }
}

type AvalancheOverlayData = ReturnType<typeof buildAvalancheOverlayGeoJSON>

export function syncAvalancheOverlay(
  map: MapLibreMap,
  features: AvalancheForecastFeature[],
  isVisible: boolean,
) {
  if (!isVisible || features.length === 0) {
    for (const layerId of [AVALANCHE_FILL_LAYER_ID, AVALANCHE_LINE_LAYER_ID]) {
      if (map.getLayer(layerId)) map.setLayoutProperty(layerId, 'visibility', 'none')
    }
    return
  }

  const data = buildAvalancheOverlayGeoJSON(features)
  const existingSource = map.getSource(AVALANCHE_GEOJSON_SOURCE_ID) as { setData?: (data: AvalancheOverlayData) => void } | undefined
  if (existingSource && typeof existingSource.setData === 'function') {
    existingSource.setData(data)
  } else if (!existingSource) {
    map.addSource(AVALANCHE_GEOJSON_SOURCE_ID, { type: 'geojson', data })
  }

  const firstSymbolLayer = map.getStyle().layers?.find((layer) => layer.type === 'symbol')
  if (!map.getLayer(AVALANCHE_FILL_LAYER_ID)) {
    map.addLayer({
      id: AVALANCHE_FILL_LAYER_ID,
      type: 'fill',
      source: AVALANCHE_GEOJSON_SOURCE_ID,
      paint: {
        'fill-color': ['get', 'overlay_color'],
        'fill-opacity': AVALANCHE_FILL_OPACITY,
      },
    }, firstSymbolLayer?.id)
  }
  if (!map.getLayer(AVALANCHE_LINE_LAYER_ID)) {
    map.addLayer({
      id: AVALANCHE_LINE_LAYER_ID,
      type: 'line',
      source: AVALANCHE_GEOJSON_SOURCE_ID,
      paint: {
        'line-color': '#45454A',
        'line-opacity': 0.8,
        'line-width': 1,
      },
    }, firstSymbolLayer?.id)
  }

  map.setLayoutProperty(AVALANCHE_FILL_LAYER_ID, 'visibility', 'visible')
  map.setLayoutProperty(AVALANCHE_LINE_LAYER_ID, 'visibility', 'visible')
}
