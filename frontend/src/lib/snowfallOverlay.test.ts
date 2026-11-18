import assert from 'node:assert/strict'
import test from 'node:test'
import { buildSnowfallPixelData, createAsyncRequestGate, cumulativeSnowfall, isSnowfallBoundsCovered, snowfallColorAt, snowfallLegendGradient, SNOWFALL_RAMP, snowfallGridValues, type SnowfallGrid } from './snowfallOverlay.ts'

function grid(values: Array<number | null>): SnowfallGrid {
  return {
    metadata: { sampled_bounds: { north: 2, south: 0, east: 2, west: 0 }, rows: 2, columns: 2, effective_spacing_km: 5, successful_points: 4, usable_points: 4, failed_points_count: 0, failed_points: [], source: 'Open-Meteo Forecast API', source_url: 'https://example.test', model: null },
    samples: values.map((value, index) => ({ row: Math.floor(index / 2), column: index % 2, hourly_times: Array(73).fill('2026-01-01T00:00'), hourly_snowfall_inches: Array(73).fill(value) })),
  }
}

test('cumulative snowfall includes hour zero through selected hour and preserves missing values', () => {
  assert.equal(cumulativeSnowfall([0.25, 0.5, 1], 0), 0.25)
  assert.equal(cumulativeSnowfall([0.25, 0.5, 1], 2), 1.75)
  assert.equal(cumulativeSnowfall([0.25, null, 1], 2), null)
  assert.equal(cumulativeSnowfall([0.25, 0.5, 1], 2, ['00:00', null, '02:00']), null)
  assert.equal(cumulativeSnowfall([0, 0, 0], 2), 0)
})

test('grid aggregation leaves missing points transparent and zero accumulation transparent', () => {
  const payload = grid([0, 0, 0, 0])
  assert.deepEqual(snowfallGridValues(payload, 24), [[0, 0], [0, 0]])
  assert.equal(buildSnowfallPixelData(payload, 24).pixels[3], 0)
  const partial = grid([1, 1, 1, null])
  assert.equal(buildSnowfallPixelData(partial, 24).pixels[3], 0)
})

test('cached hourly grid updates selected accumulation and checks buffered coverage', () => {
  const payload = grid([0.1, 0.1, 0.1, 0.1])
  const first = buildSnowfallPixelData(payload, 24)
  payload.samples.forEach((sample) => { sample.hourly_snowfall_inches[25] = 1 })
  const later = buildSnowfallPixelData(payload, 25)
  assert.notDeepEqual(first.pixels, later.pixels)
  assert.equal(isSnowfallBoundsCovered(payload, { north: 1.9, south: 0.1, east: 1.8, west: 0.2 }), true)
  assert.equal(isSnowfallBoundsCovered(payload, { north: 2.1, south: 0.1, east: 1.8, west: 0.2 }), false)
})

test('stale snowfall requests cannot be treated as current', () => {
  const requests = createAsyncRequestGate()
  const oldRequest = requests.next()
  const newestRequest = requests.next()
  assert.equal(requests.isCurrent(oldRequest), false)
  assert.equal(requests.isCurrent(newestRequest), true)
  requests.invalidate()
  assert.equal(requests.isCurrent(newestRequest), false)
})

test('fixed accumulation ramp preserves zero transparency and required stop colors', () => {
  assert.deepEqual(snowfallColorAt(0), [0, 0, 0, 0])
  assert.deepEqual(snowfallColorAt(12), [0x48, 0x21, 0x8e, SNOWFALL_RAMP[4].alpha])
  assert.deepEqual(snowfallColorAt(18), [0xa2, 0x2f, 0x79, SNOWFALL_RAMP[5].alpha])
  assert.deepEqual(snowfallColorAt(24), [0xdc, 0x30, 0x3c, SNOWFALL_RAMP[6].alpha])
  assert.deepEqual(snowfallColorAt(40), snowfallColorAt(24))
  assert.notDeepEqual(snowfallColorAt(15), snowfallColorAt(12))
  assert.notDeepEqual(snowfallColorAt(15), snowfallColorAt(18))
  assert.deepEqual(SNOWFALL_RAMP.map((stop) => stop.label), ['0 in', '3 in', '6 in', '9 in', '12 in', '18 in', '24+ in'])
  assert.match(snowfallLegendGradient(), /128, 198, 245/)
  assert.ok(snowfallLegendGradient().includes(`rgba(220, 48, 60, ${SNOWFALL_RAMP[6].alpha / 255}) 100%`))
})
