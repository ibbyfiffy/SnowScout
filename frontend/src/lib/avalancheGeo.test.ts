import assert from 'node:assert/strict'
import test from 'node:test'

import { matchAvalancheForecast } from './avalancheGeo.ts'
import type { AvalancheForecastFeature } from './avalancheForecast.ts'

function feature(
  id: number,
  geometry: AvalancheForecastFeature['geometry'],
): AvalancheForecastFeature {
  return {
    type: 'Feature',
    id,
    geometry,
    properties: {
      zone_name: `Zone ${id}`,
      center_name: 'Test Center',
      danger_level: 2,
      danger_label: 'moderate',
      status: 'rated',
      validity_status: 'current',
    },
  }
}

const exterior = [[-73, 43], [-71, 43], [-71, 45], [-73, 45], [-73, 43]] as [number, number][]
const hole = [[-72.5, 43.5], [-71.5, 43.5], [-71.5, 44.5], [-72.5, 44.5], [-72.5, 43.5]] as [number, number][]

test('matches GeoJSON longitude/latitude order and respects polygon holes', () => {
  const polygon = feature(1, { type: 'Polygon', coordinates: [exterior, hole] })
  assert.equal(matchAvalancheForecast(-72.8, 43.2, [polygon]).status, 'matched')
  assert.equal(matchAvalancheForecast(-72, 44, [polygon]).status, 'none')
  assert.equal(matchAvalancheForecast(44, -72, [polygon]).status, 'none')
})

test('matches a MultiPolygon component and reports overlapping regions as ambiguous', () => {
  const first = feature(1, { type: 'MultiPolygon', coordinates: [[exterior], [[[-70, 43], [-69, 43], [-69, 44], [-70, 44], [-70, 43]]]] })
  const second = feature(2, { type: 'Polygon', coordinates: [exterior] })
  const match = matchAvalancheForecast(-69.5, 43.5, [first])
  assert.equal(match.status, 'matched')
  assert.equal(matchAvalancheForecast(-72, 44, [first, second]).status, 'ambiguous')
})

test('matches forecast polygons crossing the antimeridian', () => {
  const crossing = feature(3, {
    type: 'Polygon',
    coordinates: [[[179, 10], [-179, 10], [-179, 12], [179, 12], [179, 10]]],
  })
  assert.equal(matchAvalancheForecast(179.5, 11, [crossing]).status, 'matched')
  assert.equal(matchAvalancheForecast(-179.5, 11, [crossing]).status, 'matched')
})
