import { matchAvalancheForecast, type AvalancheLocationMatch } from './avalancheGeo.ts'
import type { AvalancheForecastFeature } from './avalancheForecast.ts'

export type SelectedMapLocation = { latitude: number; longitude: number }
export type AvalancheDataState = 'loading' | 'ready' | 'error'

export type AvalancheSelectionState = {
  dataState: AvalancheDataState
  errorMessage?: string
  features: AvalancheForecastFeature[]
  location: SelectedMapLocation | null
  match: AvalancheLocationMatch | null
}

export type AvalancheSelectionAction =
  | { type: 'data-loaded'; features: AvalancheForecastFeature[] }
  | { type: 'data-failed'; message: string }
  | { type: 'location-selected'; location: SelectedMapLocation }

export const initialAvalancheSelectionState: AvalancheSelectionState = {
  dataState: 'loading',
  features: [],
  location: null,
  match: null,
}

export function reduceAvalancheSelection(
  state: AvalancheSelectionState,
  action: AvalancheSelectionAction,
): AvalancheSelectionState {
  if (action.type === 'data-failed') {
    return { ...state, dataState: 'error', errorMessage: action.message, match: null }
  }
  if (action.type === 'data-loaded') {
    return {
      ...state,
      dataState: 'ready',
      errorMessage: undefined,
      features: action.features,
      match: state.location
        ? matchAvalancheForecast(state.location.longitude, state.location.latitude, action.features)
        : null,
    }
  }
  return {
    ...state,
    location: action.location,
    match: state.dataState === 'ready'
      ? matchAvalancheForecast(action.location.longitude, action.location.latitude, state.features)
      : null,
  }
}
