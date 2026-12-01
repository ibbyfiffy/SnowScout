import type { InvestigationLocation } from './investigation'
import type { TerrainCenter } from './terrainArea'

export type InvestigationTerrainSelection = {
  center: TerrainCenter
  thresholdDegrees: number
}

export function terrainSelectionForLocation(
  location: InvestigationLocation,
): InvestigationTerrainSelection | null {
  if (location.terrain_analysis_status !== 'complete' && location.terrain_analysis_status !== 'incomplete') {
    return null
  }
  return {
    center: { latitude: location.latitude, longitude: location.longitude },
    thresholdDegrees: Math.round(location.terrain_threshold_degrees ?? 30),
  }
}
