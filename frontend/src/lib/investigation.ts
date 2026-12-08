export type InvestigationMetric = 'snowfall' | 'wind_speed' | 'wind_gust' | 'temperature_min' | 'temperature_max'
export type InvestigationTerrainMetric = 'average_slope' | 'maximum_slope' | 'valid_area' | 'threshold_area' | 'threshold_percent'

export type InvestigationContext = {
  selected_mountain_ids: string[]
  state_filter: string | null
  region_filter: string | null
  radius_miles: number | null
  name_filter: string | null
  start_date: string | null
  end_date: string | null
  comparison_metric: InvestigationMetric
  terrain_threshold_degrees: number | null
  terrain_metric: InvestigationTerrainMetric | null
  selection_mode: 'general' | 'ski_resort' | 'summit'
  sort_direction: 'ascending' | 'descending' | null
  top_n: number
  displayed_mountain_ids: string[]
  previous_tool_results: Array<Record<string, unknown>>
}

export type InvestigationLocation = {
  mountain_id: string
  name: string
  state: string
  latitude: number
  longitude: number
  rank: number | null
  ranked_metric: InvestigationMetric | null
  ranked_value: number | null
  requested_start_date: string | null
  requested_end_date: string | null
  actual_start_time: string | null
  actual_end_time: string | null
  timezone: string | null
  snowfall_total_inches: number | null
  precipitation_total_inches: number | null
  peak_wind_mph: number | null
  peak_gust_mph: number | null
  temperature_min_f: number | null
  temperature_max_f: number | null
  daily_weather: Array<Record<string, string | number | null>>
  source: string
  source_url: string | null
  model: string | null
  limitations: string[]
  provenance: string | null
  elevation_m: number | null
  weather_details_loaded: boolean
  destination_type: 'ski_resort' | 'mountain_summit'
  coordinate_type: 'summit' | 'representative_resort'
  terrain_analysis_status: 'not_requested' | 'complete' | 'incomplete' | 'unavailable'
  terrain_analysis_error: string | null
  terrain_threshold_degrees: number | null
  terrain_average_slope_degrees: number | null
  terrain_maximum_slope_degrees: number | null
  terrain_valid_area_km2: number | null
  terrain_study_area_km2: number | null
  terrain_threshold_area_km2: number | null
  terrain_threshold_percent: number | null
  terrain_coverage_percent: number | null
  terrain_rank_metric: InvestigationTerrainMetric | null
  avalanche_analysis_status: 'not_requested' | 'current' | 'expired' | 'missing' | 'invalid' | 'unrated' | 'out_of_coverage' | 'ambiguous' | 'unavailable'
  avalanche_analysis_error: string | null
  avalanche_zone_name: string | null
  avalanche_center_name: string | null
  avalanche_danger_level: number | null
  avalanche_danger_label: string | null
  avalanche_validity_status: 'current' | 'expired' | 'missing' | 'invalid' | null
  avalanche_issued_at: string | null
  avalanche_expires_at: string | null
  avalanche_bulletin_url: string | null
  avalanche_center_url: string | null
  avalanche_matching_zones: string[]
  avalanche_shared_dataset_retrieved_at: string | null
}

export type InvestigationResponse = {
  answer: string
  context: InvestigationContext
  locations: InvestigationLocation[]
  failures: Array<Record<string, string>>
}

export type InvestigationSession = {
  context: InvestigationContext | null
  locations: InvestigationLocation[]
}

export const initialInvestigationSession: InvestigationSession = {
  context: null,
  locations: [],
}

export function replaceInvestigationSession(
  _current: InvestigationSession,
  response: InvestigationResponse,
): InvestigationSession {
  return { context: response.context, locations: response.locations }
}

export async function postInvestigation(
  message: string,
  context: InvestigationContext | null,
  fetcher: typeof fetch = fetch,
): Promise<InvestigationResponse> {
  const response = await fetcher('/api/investigate', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ message, context }),
  })

  const payload: unknown = await response.json().catch(() => null)
  if (!response.ok) {
    const detail = typeof payload === 'object' && payload !== null && 'detail' in payload
      ? (payload as { detail?: unknown }).detail
      : null
    throw new Error(typeof detail === 'string' ? detail : `Investigation request failed (HTTP ${response.status}).`)
  }
  if (
    typeof payload !== 'object'
    || payload === null
    || typeof (payload as InvestigationResponse).answer !== 'string'
    || !Array.isArray((payload as InvestigationResponse).locations)
    || typeof (payload as InvestigationResponse).context !== 'object'
  ) {
    throw new Error('Investigation service returned an invalid response.')
  }
  return payload as InvestigationResponse
}

export async function postInvestigationWeatherDetails(
  mountainId: string,
  context: InvestigationContext,
  fetcher: typeof fetch = fetch,
): Promise<InvestigationLocation> {
  const response = await fetcher('/api/investigate/weather', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ mountain_id: mountainId, context }),
  })
  const payload: unknown = await response.json().catch(() => null)
  if (!response.ok) {
    const detail = typeof payload === 'object' && payload !== null && 'detail' in payload
      ? (payload as { detail?: unknown }).detail
      : null
    throw new Error(typeof detail === 'string' ? detail : `Weather detail request failed (HTTP ${response.status}).`)
  }
  return payload as InvestigationLocation
}
