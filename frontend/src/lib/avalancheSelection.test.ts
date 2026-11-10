import assert from 'node:assert/strict'
import test from 'node:test'

import type { AvalancheForecastFeature } from './avalancheForecast.ts'
import {
  initialAvalancheSelectionState,
  reduceAvalancheSelection,
} from './avalancheSelection.ts'

const coveredFeature: AvalancheForecastFeature = {
  type: 'Feature',
  id: 7,
  geometry: {
    type: 'Polygon',
    coordinates: [[[0, 0], [2, 0], [2, 2], [0, 2], [0, 0]]],
  },
  properties: {
    zone_name: 'Covered zone',
    status: 'information_only',
    validity_status: 'missing',
  },
}

test('clicks during loading retain the newest coordinate and resolve when data arrives', () => {
  const firstClick = reduceAvalancheSelection(initialAvalancheSelectionState, {
    type: 'location-selected', location: { latitude: 1, longitude: 1 },
  })
  const latestClick = reduceAvalancheSelection(firstClick, {
    type: 'location-selected', location: { latitude: 3, longitude: 3 },
  })
  const loaded = reduceAvalancheSelection(latestClick, { type: 'data-loaded', features: [coveredFeature] })
  assert.deepEqual(loaded.location, { latitude: 3, longitude: 3 })
  assert.equal(loaded.match?.status, 'none')
})

test('data failures remain distinct from a successful no-coverage result', () => {
  const failed = reduceAvalancheSelection(initialAvalancheSelectionState, {
    type: 'data-failed', message: 'service unavailable',
  })
  const selected = reduceAvalancheSelection(failed, {
    type: 'location-selected', location: { latitude: 1, longitude: 1 },
  })
  assert.equal(selected.dataState, 'error')
  assert.equal(selected.match, null)
  assert.equal(selected.errorMessage, 'service unavailable')
})

test('a successful unrated zone is matched without becoming a rated forecast', () => {
  const ready = reduceAvalancheSelection(initialAvalancheSelectionState, {
    type: 'data-loaded', features: [coveredFeature],
  })
  const selected = reduceAvalancheSelection(ready, {
    type: 'location-selected', location: { latitude: 1, longitude: 1 },
  })
  assert.equal(selected.match?.status, 'matched')
  if (selected.match?.status === 'matched') {
    assert.equal(selected.match.feature.properties.status, 'information_only')
    assert.equal(selected.match.feature.properties.validity_status, 'missing')
  }
})
