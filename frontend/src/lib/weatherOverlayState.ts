export type WeatherOverlayState = {
  radarVisible: boolean
  snowfallVisible: boolean
  selectedRadarFrameIndex: number
  snowfallHour: number
  radarPlaying: boolean
}

export const initialWeatherOverlayState: WeatherOverlayState = {
  radarVisible: false,
  snowfallVisible: false,
  selectedRadarFrameIndex: 0,
  snowfallHour: 24,
  radarPlaying: false,
}

export function toggleWeatherOverlay(
  state: WeatherOverlayState,
  overlay: 'radar' | 'snowfall',
): WeatherOverlayState {
  const enabling = overlay === 'radar' ? !state.radarVisible : !state.snowfallVisible
  return {
    ...state,
    radarVisible: overlay === 'radar' && enabling,
    snowfallVisible: overlay === 'snowfall' && enabling,
    radarPlaying: overlay === 'radar' && enabling,
  }
}
