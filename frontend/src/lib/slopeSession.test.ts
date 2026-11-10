import assert from 'node:assert/strict'
import test from 'node:test'

import {
  initialSlopeSessionState,
  isLiveTerrainAreaPreviewMode,
  reduceSlopeSessionState,
} from './slopeSession.ts'

test('initialSlopeSessionState represents a cleared terrain slope session', () => {
  assert.deepEqual(initialSlopeSessionState, {
    hasAnalysis: false,
    mode: 'selecting',
  })
})

test('reduceSlopeSessionState locks analysis after success and reopens repositioning on change', () => {
  const lockedState = reduceSlopeSessionState(
    reduceSlopeSessionState(initialSlopeSessionState, 'start-analyze'),
    'analysis-succeeded',
  )

  assert.deepEqual(lockedState, {
    hasAnalysis: true,
    mode: 'locked',
  })

  assert.deepEqual(reduceSlopeSessionState(lockedState, 'change-area'), {
    hasAnalysis: true,
    mode: 'repositioning',
  })
})

test('reduceSlopeSessionState cancel restores the locked analysis area', () => {
  const repositioningState = {
    hasAnalysis: true,
    mode: 'repositioning',
  } as const

  assert.deepEqual(reduceSlopeSessionState(repositioningState, 'cancel'), {
    hasAnalysis: true,
    mode: 'locked',
  })
})

test('isLiveTerrainAreaPreviewMode keeps the preview active for every non-loading state', () => {
  assert.equal(isLiveTerrainAreaPreviewMode('selecting'), true)
  assert.equal(isLiveTerrainAreaPreviewMode('repositioning'), true)
  assert.equal(isLiveTerrainAreaPreviewMode('locked'), true)
  assert.equal(isLiveTerrainAreaPreviewMode('loading'), false)
})
