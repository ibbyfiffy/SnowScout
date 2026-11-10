import assert from 'node:assert/strict'
import test from 'node:test'

import { type SlopeGridApiResponse } from './slopeOverlay.ts'
import {
  SLOPE_OVERLAY_LAYER_ID,
  SLOPE_OVERLAY_SOURCE_ID,
  syncSlopeOverlaySource,
  type SlopeOverlayImageSourceLike,
  type SlopeOverlayMapLike,
} from './slopeOverlayMap.ts'

const payload: SlopeGridApiResponse = {
  type: 'SlopeGrid',
  bounds: { west: -72.82, south: 44.53, east: -72.8, north: 44.55 },
  boundary_coordinates: [
    [-72.82, 44.55],
    [-72.8, 44.55],
    [-72.8, 44.53],
    [-72.82, 44.53],
    [-72.82, 44.55],
  ],
  image_coordinates: [
    [-72.82, 44.55],
    [-72.8, 44.55],
    [-72.8, 44.53],
    [-72.82, 44.53],
  ],
  metadata: {
    rows: 2,
    columns: 2,
    resolution_m: 15,
    requested_resolution_m: 15,
    width_m: 5000,
    height_m: 5000,
    center_latitude: 44.54,
    center_longitude: -72.81,
    nodata_value: null,
    source: 'Mapterhorn Terrarium DEM',
    source_url: 'https://tiles.mapterhorn.com/tilejson.json',
    source_crs: 'EPSG:32618',
    map_crs: 'EPSG:4326',
    source_zoom: 15,
    study_area_name: 'terrain-analysis-5km-15m',
    experimental_note: 'Terrain Slope only.',
    coverage_note: 'Selected area only.',
  },
  slope_degrees: [
    [24, 25],
    [null, 60],
  ],
  aspect_degrees: [
    [180, 180],
    [null, 180],
  ],
  elevation_m: [
    [1000, 1010],
    [null, 1200],
  ],
}

function createMockMap() {
  const updateImageCalls: Array<{ coordinates: typeof payload.image_coordinates; url: string }> = []
  const addSourceCalls: Array<{ coordinates: typeof payload.image_coordinates; type: 'image'; url: string }> = []
  const setLayoutCalls: Array<{ layerId: string; propertyName: string; value: string }> = []
  const addLayerCalls: Array<{ beforeLayerId?: string; layer: { id: string; source: string; type: 'raster' } }> = []
  let repaintCount = 0
  let source: SlopeOverlayImageSourceLike | undefined
  let hasLayer = false

  const map: SlopeOverlayMapLike = {
    addLayer(layer, beforeLayerId) {
      hasLayer = true
      addLayerCalls.push({ beforeLayerId, layer })
    },
    addSource(_sourceId, nextSource) {
      addSourceCalls.push(nextSource)
      source = {
        updateImage(options) {
          updateImageCalls.push(options)
        },
      }
    },
    getLayer(layerId) {
      return hasLayer && layerId === SLOPE_OVERLAY_LAYER_ID ? { id: layerId } : undefined
    },
    getSource(sourceId) {
      return sourceId === SLOPE_OVERLAY_SOURCE_ID ? source : undefined
    },
    getStyle() {
      return {
        layers: [{ id: 'labels', type: 'symbol' }],
      }
    },
    setLayoutProperty(layerId, propertyName, value) {
      setLayoutCalls.push({ layerId, propertyName, value })
    },
    triggerRepaint() {
      repaintCount += 1
    },
  }

  return {
    map,
    getAddLayerCalls: () => addLayerCalls,
    getAddSourceCalls: () => addSourceCalls,
    getRepaintCount: () => repaintCount,
    getSetLayoutCalls: () => setLayoutCalls,
    getUpdateImageCalls: () => updateImageCalls,
  }
}

test('syncSlopeOverlaySource refreshes the existing MapLibre image source across repeated slider thresholds', () => {
  const mock = createMockMap()
  const imageUrlBuilder = (_payload: SlopeGridApiResponse, thresholdDegrees: number) => `data:threshold=${thresholdDegrees}`

  syncSlopeOverlaySource(mock.map, payload, true, 15, imageUrlBuilder)
  syncSlopeOverlaySource(mock.map, payload, true, 25, imageUrlBuilder)
  syncSlopeOverlaySource(mock.map, payload, true, 35, imageUrlBuilder)
  syncSlopeOverlaySource(mock.map, payload, true, 45, imageUrlBuilder)
  syncSlopeOverlaySource(mock.map, payload, true, 20, imageUrlBuilder)

  assert.equal(mock.getAddSourceCalls().length, 1)
  assert.equal(mock.getAddSourceCalls()[0]?.url, 'data:threshold=15')
  assert.equal(mock.getAddLayerCalls().length, 1)
  assert.deepEqual(
    mock.getUpdateImageCalls().map((call) => call.url),
    ['data:threshold=25', 'data:threshold=35', 'data:threshold=45', 'data:threshold=20'],
  )
  assert.equal(mock.getRepaintCount(), 5)
  assert.deepEqual(
    mock.getSetLayoutCalls().filter((call) => call.propertyName === 'visibility').map((call) => call.value),
    ['visible', 'visible', 'visible', 'visible', 'visible'],
  )
})

test('syncSlopeOverlaySource hides the overlay without recalculating when disabled', () => {
  const mock = createMockMap()
  syncSlopeOverlaySource(mock.map, payload, true, 25, () => 'data:threshold=25')
  syncSlopeOverlaySource(mock.map, payload, false, 35, () => 'data:threshold=35')

  assert.equal(mock.getUpdateImageCalls().length, 0)
  assert.equal(mock.getRepaintCount(), 1)
  assert.deepEqual(mock.getSetLayoutCalls().at(-1), {
    layerId: SLOPE_OVERLAY_LAYER_ID,
    propertyName: 'visibility',
    value: 'none',
  })
})
