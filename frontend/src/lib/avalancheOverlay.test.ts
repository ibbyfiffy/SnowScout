import assert from 'node:assert/strict'
import test from 'node:test'
import type { Map as MapLibreMap } from 'maplibre-gl'

import type { AvalancheForecastFeature } from './avalancheForecast.ts'
import {
  AVALANCHE_DANGER_COLORS,
  AVALANCHE_FILL_LAYER_ID,
  AVALANCHE_FILL_OPACITY,
  AVALANCHE_GEOJSON_SOURCE_ID,
  AVALANCHE_LINE_LAYER_ID,
  avalancheDangerColor,
  buildAvalancheOverlayGeoJSON,
  syncAvalancheOverlay,
} from './avalancheOverlay.ts'

function forecast(level: number | null, status: 'rated' | 'information_only' = 'rated', validity: AvalancheForecastFeature['properties']['validity_status'] = 'current'): AvalancheForecastFeature {
  return {
    type: 'Feature',
    id: level ?? 'unrated',
    geometry: { type: 'Polygon', coordinates: [[[0, 0], [1, 0], [1, 1], [0, 0]]] },
    properties: {
      zone_name: 'Test zone',
      status,
      validity_status: validity,
      danger_level: level,
    },
  }
}

test('maps current official danger levels to the official colors', () => {
  for (const level of [1, 2, 3, 4, 5] as const) {
    assert.equal(avalancheDangerColor(forecast(level)), AVALANCHE_DANGER_COLORS[level])
  }
})

test('uses neutral gray for unrated and any non-current or unknown-validity forecast', () => {
  const neutral = AVALANCHE_DANGER_COLORS.information
  assert.equal(avalancheDangerColor(forecast(null, 'information_only')), neutral)
  for (const validity of ['expired', 'missing', 'invalid'] as const) {
    assert.equal(avalancheDangerColor(forecast(3, 'rated', validity)), neutral)
  }
  assert.equal(avalancheDangerColor(forecast(0)), neutral)
  assert.equal(buildAvalancheOverlayGeoJSON([forecast(3, 'rated', 'missing')]).features[0].properties.overlay_color, neutral)
})

test('preserves valid GeoJSON feature IDs and omits nullish IDs', () => {
  const [withNumber, withString, withNull, withUndefined] = buildAvalancheOverlayGeoJSON([
    { ...forecast(1), id: 12 },
    { ...forecast(2), id: 'zone-id' },
    { ...forecast(3), id: null },
    { ...forecast(4), id: undefined },
  ]).features

  assert.equal(withNumber.id, 12)
  assert.equal(withString.id, 'zone-id')
  assert.equal(Object.hasOwn(withNull, 'id'), false)
  assert.equal(Object.hasOwn(withUndefined, 'id'), false)
})

test('uses exact fill opacity and toggles MapLibre polygon layers without removing source data', () => {
  const layers = new Map<string, { type: string; paint?: Record<string, unknown>; visibility?: string }>()
  const sourceData = new Map<string, unknown>()
  const visibilityChanges: Array<[string, string]> = []
  const fakeMap = {
    addLayer: (layer: { id: string; type: string; paint?: Record<string, unknown> }) => layers.set(layer.id, { ...layer }),
    addSource: (id: string, source: { data: unknown }) => sourceData.set(id, source.data),
    getLayer: (id: string) => layers.get(id),
    getSource: (id: string) => sourceData.has(id) ? { setData: (data: unknown) => sourceData.set(id, data) } : undefined,
    getStyle: () => ({ layers: [{ id: 'labels', type: 'symbol' }] }),
    setLayoutProperty: (id: string, _property: string, value: string) => {
      const layer = layers.get(id)
      if (layer) layer.visibility = value
      visibilityChanges.push([id, value])
    },
  } as unknown as MapLibreMap

  syncAvalancheOverlay(fakeMap, [forecast(2)], true)
  assert.equal(layers.get(AVALANCHE_FILL_LAYER_ID)?.paint?.['fill-opacity'], AVALANCHE_FILL_OPACITY)
  assert.equal(layers.get(AVALANCHE_LINE_LAYER_ID)?.type, 'line')
  assert.equal(sourceData.has(AVALANCHE_GEOJSON_SOURCE_ID), true)
  syncAvalancheOverlay(fakeMap, [forecast(2)], false)
  assert.equal(layers.get(AVALANCHE_FILL_LAYER_ID)?.visibility, 'none')
  assert.equal(visibilityChanges.at(-1)?.[0], AVALANCHE_LINE_LAYER_ID)
})
