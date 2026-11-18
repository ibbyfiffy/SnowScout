import assert from 'node:assert/strict'
import test from 'node:test'
import { initialWeatherOverlayState, toggleWeatherOverlay } from './weatherOverlayState.ts'

test('enabling snowfall switches radar off and preserves both timelines', () => {
  const radar = { ...initialWeatherOverlayState, radarVisible: true, radarPlaying: true, selectedRadarFrameIndex: 7, snowfallHour: 42 }
  const next = toggleWeatherOverlay(radar, 'snowfall')
  assert.equal(next.radarVisible, false)
  assert.equal(next.snowfallVisible, true)
  assert.equal(next.radarPlaying, false)
  assert.equal(next.selectedRadarFrameIndex, 7)
  assert.equal(next.snowfallHour, 42)
})

test('enabling radar switches snowfall off and keeps selected settings', () => {
  const snowfall = { ...initialWeatherOverlayState, snowfallVisible: true, snowfallHour: 63, selectedRadarFrameIndex: 4 }
  const next = toggleWeatherOverlay(snowfall, 'radar')
  assert.equal(next.radarVisible, true)
  assert.equal(next.snowfallVisible, false)
  assert.equal(next.radarPlaying, true)
  assert.equal(next.selectedRadarFrameIndex, 4)
  assert.equal(next.snowfallHour, 63)
})

test('turning off the active overlay leaves both overlays off', () => {
  const radarOff = toggleWeatherOverlay({ ...initialWeatherOverlayState, radarVisible: true }, 'radar')
  assert.equal(radarOff.radarVisible, false)
  assert.equal(radarOff.snowfallVisible, false)
  const snowfallOff = toggleWeatherOverlay({ ...initialWeatherOverlayState, snowfallVisible: true }, 'snowfall')
  assert.equal(snowfallOff.radarVisible, false)
  assert.equal(snowfallOff.snowfallVisible, false)
})
