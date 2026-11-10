import assert from 'node:assert/strict'
import test from 'node:test'

import { getAvalancheForecasts } from './avalancheForecast.ts'

test('reuses the in-flight and completed forecast request', async () => {
  let requestCount = 0
  const originalFetch = globalThis.fetch
  globalThis.fetch = (async () => {
    requestCount += 1
    return new Response(JSON.stringify({ type: 'FeatureCollection', features: [], metadata: {} }), {
      status: 200,
      headers: { 'Content-Type': 'application/json' },
    })
  }) as typeof fetch

  try {
    const [first, second] = await Promise.all([getAvalancheForecasts(), getAvalancheForecasts()])
    assert.equal(first, second)
    assert.equal(requestCount, 1)
  } finally {
    globalThis.fetch = originalFetch
  }
})
