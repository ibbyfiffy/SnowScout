import assert from 'node:assert/strict'
import test from 'node:test'

import {
  cacheTrails,
  fetchTrails,
  getCachedTrails,
  trailBoundsKey,
  trailsStatusFromCollection,
  type TrailFeatureCollection,
} from './trailsOverlay.ts'

const bounds = { west: -71.31234, south: 44.25123, east: -71.20123, north: 44.33211 }
const collection: TrailFeatureCollection = {
  type: 'FeatureCollection',
  features: [
    {
      type: 'Feature',
      id: 'way/1',
      properties: { name: 'Tuckerman Ravine Trail', osm_type: 'way', osm_id: 1 },
      geometry: { type: 'LineString', coordinates: [[-71.31, 44.25], [-71.30, 44.26]] },
    },
    {
      type: 'Feature',
      id: 'way/2',
      properties: { name: null, osm_type: 'way', osm_id: 2 },
      geometry: { type: 'LineString', coordinates: [[-71.29, 44.26], [-71.28, 44.27]] },
    },
  ],
  metadata: { source: 'OpenStreetMap contributors', source_url: 'https://www.openstreetmap.org/copyright' },
}

test('trailBoundsKey rounds bounds for request caching', () => {
  assert.equal(trailBoundsKey(bounds), '-71.312:44.251:-71.201:44.332')
})

test('cacheTrails stores and expires by key', () => {
  cacheTrails(bounds, collection, 10_000)
  assert.deepEqual(getCachedTrails(bounds, 10_500), collection)
  assert.equal(getCachedTrails(bounds, 10_000 + 5 * 60 * 1000 + 1), null)
})

test('trailsStatusFromCollection summarizes count and named count', () => {
  assert.deepEqual(trailsStatusFromCollection(collection), {
    state: 'ready',
    label: '2 mapped trails loaded - 1 named',
    trailCount: 2,
  })
})

test('fetchTrails calls backend API and returns parsed geojson', async () => {
  let requestedUrl = ''
  const fetcher: typeof fetch = async (input) => {
    requestedUrl = String(input)
    return { ok: true, json: async () => collection } as Response
  }
  const result = await fetchTrails(bounds, undefined, fetcher)
  assert.match(requestedUrl, /\/api\/trails\?west=-71.31234/)
  assert.deepEqual(result, collection)
})

test('fetchTrails surfaces backend failure status', async () => {
  const fetcher: typeof fetch = async () => ({ ok: false, status: 503 } as Response)
  await assert.rejects(fetchTrails(bounds, undefined, fetcher), /503/)
})
