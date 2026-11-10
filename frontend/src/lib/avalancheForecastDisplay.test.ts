import assert from 'node:assert/strict'
import test from 'node:test'

import type { AvalancheForecastFeature } from './avalancheForecast.ts'
import { formatAvalancheForecastSummary } from './avalancheForecastDisplay.ts'

function feature(overrides: Partial<AvalancheForecastFeature['properties']> = {}): AvalancheForecastFeature {
  return {
    type: 'Feature',
    geometry: { type: 'Polygon', coordinates: [[[0, 0], [1, 0], [1, 1], [0, 0]]] },
    properties: {
      zone_name: 'Test zone',
      status: 'rated',
      validity_status: 'current',
      danger_level: 2,
      danger_label: 'Moderate',
      ...overrides,
    },
  }
}

test('only a rated current level from 1 to 5 is presented as current danger', () => {
  assert.equal(formatAvalancheForecastSummary(feature()).dangerText, 'Official danger: Level 2 — Moderate')
  assert.match(formatAvalancheForecastSummary(feature({ status: 'information_only', danger_level: null })).dangerText, /Information available — no rating/)
  assert.match(formatAvalancheForecastSummary(feature({ validity_status: 'expired' })).dangerText, /Expired — last published rating/)
  assert.match(formatAvalancheForecastSummary(feature({ validity_status: 'missing' })).dangerText, /not verified as current/)
  assert.match(formatAvalancheForecastSummary(feature({ validity_status: 'invalid' })).dangerText, /not verified as current/)
  assert.equal(formatAvalancheForecastSummary(feature({ danger_level: 0 })).dangerText, 'Official danger rating unavailable.')
})

test('forecast validity labels distinguish current, expired, missing, and invalid dates', () => {
  assert.equal(formatAvalancheForecastSummary(feature()).validityText, 'Forecast validity: current')
  assert.equal(formatAvalancheForecastSummary(feature({ validity_status: 'expired' })).validityText, 'Forecast validity: expired')
  assert.equal(formatAvalancheForecastSummary(feature({ validity_status: 'missing' })).validityText, 'Forecast validity dates are missing')
  assert.equal(formatAvalancheForecastSummary(feature({ validity_status: 'invalid' })).validityText, 'Forecast validity dates are invalid')
})
