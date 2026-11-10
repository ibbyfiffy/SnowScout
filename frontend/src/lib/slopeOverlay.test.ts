import assert from 'node:assert/strict'
import test from 'node:test'

import {
  buildSlopeOverlayPixelData,
  calculateSlopeStatistics,
  type SlopeGridApiResponse,
} from './slopeOverlay.ts'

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
    experimental_note: 'Experimental terrain steepness only.',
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

test('buildSlopeOverlayPixelData applies the threshold and preserves nodata transparency', () => {
  const pixelData = buildSlopeOverlayPixelData(payload, 25)

  assert.deepEqual(Array.from(pixelData), [
    0, 0, 0, 0,
    255, 0, 0, 128,
    0, 0, 0, 0,
    255, 0, 0, 128,
  ])
})

function countHighlightedCells(pixelData: Uint8ClampedArray): number {
  let highlightedCells = 0
  for (let pixelIndex = 3; pixelIndex < pixelData.length; pixelIndex += 4) {
    if (pixelData[pixelIndex] === 128) {
      highlightedCells += 1
    }
  }
  return highlightedCells
}

test('buildSlopeOverlayPixelData updates highlighted cells across repeated threshold changes', () => {
  assert.equal(countHighlightedCells(buildSlopeOverlayPixelData(payload, 15)), 3)
  assert.equal(countHighlightedCells(buildSlopeOverlayPixelData(payload, 25)), 2)
  assert.equal(countHighlightedCells(buildSlopeOverlayPixelData(payload, 35)), 1)
  assert.equal(countHighlightedCells(buildSlopeOverlayPixelData(payload, 45)), 1)
  assert.equal(countHighlightedCells(buildSlopeOverlayPixelData(payload, 25)), 2)
})

test('calculateSlopeStatistics derives averages, max slope, valid area, and threshold coverage from valid samples only', () => {
  const statistics = calculateSlopeStatistics(payload, 25)

  assert.ok(statistics)
  assert.equal(statistics?.validSampleCount, 3)
  assert.equal(statistics?.averageSlopeDegrees, 109 / 3)
  assert.equal(statistics?.maxSlopeDegrees, 60)
  assert.equal(statistics?.requestedAreaKm2, 25)
  assert.equal(statistics?.validAnalyzedAreaKm2, 3 * 225 / 1_000_000)
  assert.equal(statistics?.thresholdTerrainAreaKm2, 2 * 225 / 1_000_000)
  assert.ok(Math.abs((statistics?.thresholdCoveragePercent ?? 0) - (200 / 3)) < 1e-9)
})

test('calculateSlopeStatistics updates threshold-dependent coverage immediately without changing fixed terrain metrics', () => {
  const threshold15 = calculateSlopeStatistics(payload, 15)
  const threshold45 = calculateSlopeStatistics(payload, 45)

  assert.ok(threshold15)
  assert.ok(threshold45)
  assert.equal(threshold15?.averageSlopeDegrees, threshold45?.averageSlopeDegrees)
  assert.equal(threshold15?.maxSlopeDegrees, threshold45?.maxSlopeDegrees)
  assert.equal(threshold15?.validAnalyzedAreaKm2, threshold45?.validAnalyzedAreaKm2)
  assert.equal(threshold15?.thresholdCoveragePercent, 100)
  assert.ok(Math.abs((threshold45?.thresholdCoveragePercent ?? 0) - (100 / 3)) < 1e-9)
})

test('calculateSlopeStatistics returns null when no valid terrain samples are available', () => {
  const noDataPayload: SlopeGridApiResponse = {
    ...payload,
    slope_degrees: [
      [null, null],
      [null, null],
    ],
  }

  assert.equal(calculateSlopeStatistics(noDataPayload, 25), null)
})
