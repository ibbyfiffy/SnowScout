export type SlopeOverlayMode = 'selecting' | 'loading' | 'locked' | 'repositioning'

export function isLiveTerrainAreaPreviewMode(mode: SlopeOverlayMode): boolean {
  return mode !== 'loading'
}

export type SlopeSessionState = {
  hasAnalysis: boolean
  mode: SlopeOverlayMode
}

export type SlopeSessionAction =
  | 'start-analyze'
  | 'analysis-succeeded'
  | 'analysis-failed'
  | 'change-area'
  | 'cancel'

export const initialSlopeSessionState: SlopeSessionState = {
  hasAnalysis: false,
  mode: 'selecting',
}

export function reduceSlopeSessionState(
  state: SlopeSessionState,
  action: SlopeSessionAction,
): SlopeSessionState {
  switch (action) {
    case 'start-analyze':
      return {
        ...state,
        mode: 'loading',
      }
    case 'analysis-succeeded':
      return {
        hasAnalysis: true,
        mode: 'locked',
      }
    case 'analysis-failed':
      return state.hasAnalysis
        ? {
            hasAnalysis: true,
            mode: 'repositioning',
          }
        : {
            hasAnalysis: false,
            mode: 'selecting',
          }
    case 'change-area':
      return state.hasAnalysis
        ? {
            ...state,
            mode: 'repositioning',
          }
        : state
    case 'cancel':
      return state.hasAnalysis
        ? {
            ...state,
            mode: 'locked',
          }
        : initialSlopeSessionState
  }
}
