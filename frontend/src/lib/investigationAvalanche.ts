import type { AvalancheForecastFeature } from './avalancheForecast.ts'
import { formatAvalancheForecastSummary } from './avalancheForecastDisplay.ts'
import { avalancheDangerColor } from './avalancheOverlay.ts'
import type { InvestigationLocation } from './investigation.ts'

export type InvestigationAvalancheSelection = {
  location: { latitude: number; longitude: number }
}

function featureForLocation(location: InvestigationLocation): AvalancheForecastFeature | null {
  if (!location.avalanche_validity_status && location.avalanche_analysis_status !== 'unrated') return null
  if (location.avalanche_analysis_status === 'out_of_coverage' || location.avalanche_analysis_status === 'ambiguous' || location.avalanche_analysis_status === 'unavailable' || location.avalanche_analysis_status === 'not_requested') {
    return null
  }
  return {
    type: 'Feature',
    geometry: { type: 'Polygon', coordinates: [] },
    properties: {
      zone_name: location.avalanche_zone_name ?? 'Official forecast region',
      center_name: location.avalanche_center_name,
      danger_level: location.avalanche_danger_level,
      danger_label: location.avalanche_danger_label,
      status: location.avalanche_analysis_status === 'unrated' ? 'information_only' : 'rated',
      validity_status: location.avalanche_validity_status ?? 'missing',
      issued_at: location.avalanche_issued_at,
      expires_at: location.avalanche_expires_at,
      bulletin_url: location.avalanche_bulletin_url,
      center_url: location.avalanche_center_url,
    },
  }
}

export function avalancheSelectionForLocation(location: InvestigationLocation): InvestigationAvalancheSelection | null {
  if (location.avalanche_analysis_status === 'not_requested' || location.avalanche_analysis_status === 'unavailable') {
    return null
  }
  return { location: { latitude: location.latitude, longitude: location.longitude } }
}

export function investigationAvalancheSummary(location: InvestigationLocation): { color: string | null; headline: string; detail: string | null } | null {
  if (location.avalanche_analysis_status === 'not_requested') return null
  if (location.avalanche_analysis_status === 'unavailable') {
    return { color: null, headline: `Avalanche bulletin unavailable: ${location.avalanche_analysis_error ?? 'Service unavailable.'}`, detail: null }
  }
  if (location.avalanche_analysis_status === 'out_of_coverage') {
    return { color: null, headline: 'No official avalanche forecast zone covers these coordinates.', detail: null }
  }
  if (location.avalanche_analysis_status === 'ambiguous') {
    return { color: null, headline: 'Multiple official avalanche forecast zones cover this location.', detail: location.avalanche_matching_zones.join(' · ') || null }
  }
  const feature = featureForLocation(location)
  if (!feature) return null
  const summary = formatAvalancheForecastSummary(feature)
  const detail = [location.avalanche_zone_name, location.avalanche_center_name, summary.validityText].filter(Boolean).join(' · ')
  return {
    color: avalancheDangerColor(feature),
    headline: summary.dangerText,
    detail: detail || null,
  }
}
