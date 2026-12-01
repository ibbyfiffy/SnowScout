import assert from 'node:assert/strict'
import test from 'node:test'

import {
  ANALYSIS_AREA_WIDTH_M,
  buildTerrainAreaBoundaryCoordinates,
  clearTerrainGridCache,
  fetchTerrainSlopeGrid,
  latLonToUtm,
  utmZoneFromLongitude,
} from './terrainArea.ts'
import type { SlopeGridApiResponse } from './slopeOverlay.ts'

const centerLatitude = 44.5437
const centerLongitude = -72.8143

test('buildTerrainAreaBoundaryCoordinates produces a closed geographic ring', () => {
  const ring = buildTerrainAreaBoundaryCoordinates(centerLatitude, centerLongitude)

  assert.equal(ring.length, 5)
  assert.deepEqual(ring[0], ring[4])
  for (const [longitude, latitude] of ring) {
    assert.ok(longitude >= -180 && longitude <= 180)
    assert.ok(latitude >= -90 && latitude <= 90)
  }
})

test('buildTerrainAreaBoundaryCoordinates stays very close to a true 5 km square', () => {
  const ring = buildTerrainAreaBoundaryCoordinates(centerLatitude, centerLongitude)
  const zoneNumber = utmZoneFromLongitude(centerLongitude)
  const northernHemisphere = centerLatitude >= 0

  const northwest = latLonToUtm(ring[0][1], ring[0][0], zoneNumber, northernHemisphere)
  const northeast = latLonToUtm(ring[1][1], ring[1][0], zoneNumber, northernHemisphere)
  const southwest = latLonToUtm(ring[3][1], ring[3][0], zoneNumber, northernHemisphere)

  const widthM = northeast.eastingM - northwest.eastingM
  const heightM = northwest.northingM - southwest.northingM

  assert.ok(Math.abs(widthM - ANALYSIS_AREA_WIDTH_M) < 0.5)
  assert.ok(Math.abs(heightM - ANALYSIS_AREA_WIDTH_M) < 0.5)
})

test('fetchTerrainSlopeGrid reuses cached data for a previously analyzed center', async () => {
  clearTerrainGridCache()
  const payload = {
    slope_degrees: [[12]],
    metadata: { center_latitude: 44.5437, center_longitude: -72.8143 },
  } as SlopeGridApiResponse
  let requestCount = 0
  const fetcher: typeof fetch = async () => {
    requestCount += 1
    return { ok: true, json: async () => payload } as Response
  }

  const center = { latitude: 44.5437, longitude: -72.8143 }
  const first = await fetchTerrainSlopeGrid(center, undefined, fetcher)
  const second = await fetchTerrainSlopeGrid(center, undefined, fetcher)
  assert.equal(first, payload)
  assert.equal(second, payload)
  assert.equal(requestCount, 1)
  clearTerrainGridCache()
})
