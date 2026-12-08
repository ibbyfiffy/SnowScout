import assert from 'node:assert/strict'
import test from 'node:test'

import {
  initialInvestigationSession,
  postInvestigation,
  replaceInvestigationSession,
  type InvestigationContext,
  type InvestigationLocation,
  type InvestigationResponse,
} from './investigation.ts'
import { investigationMetricText } from './investigationDisplay.ts'
import { avalancheSelectionForLocation, investigationAvalancheSummary } from './investigationAvalanche.ts'
import { terrainSelectionForLocation } from './investigationTerrain.ts'

const context: InvestigationContext = {
  selected_mountain_ids: ['nh-mount-washington'],
  state_filter: 'NH',
  region_filter: 'NH',
  radius_miles: null,
  name_filter: null,
  start_date: '2026-11-21',
  end_date: '2026-11-22',
  comparison_metric: 'snowfall',
  terrain_threshold_degrees: null,
  terrain_metric: null,
  selection_mode: 'general',
  sort_direction: 'descending',
  top_n: 3,
  displayed_mountain_ids: ['nh-mount-washington'],
  previous_tool_results: [],
}

const location: InvestigationLocation = {
  mountain_id: 'nh-mount-washington', name: 'Mount Washington', state: 'NH',
  latitude: 44.2706, longitude: -71.3033, rank: 1,
  ranked_metric: 'snowfall', ranked_value: 4.25,
  requested_start_date: '2026-11-21', requested_end_date: '2026-11-22',
  actual_start_time: '2026-11-21T00:00', actual_end_time: '2026-11-22T23:00',
  timezone: 'America/New_York', snowfall_total_inches: 4.25, precipitation_total_inches: 0.75,
  peak_wind_mph: 22, peak_gust_mph: 35, temperature_min_f: 12,
  temperature_max_f: 24, daily_weather: [], source: 'Open-Meteo Forecast API',
  source_url: 'https://api.open-meteo.com/v1/forecast', model: null,
  limitations: [], provenance: null, elevation_m: null, weather_details_loaded: true,
  destination_type: 'mountain_summit', coordinate_type: 'summit',
  terrain_analysis_status: 'not_requested', terrain_analysis_error: null,
  terrain_threshold_degrees: null, terrain_average_slope_degrees: null,
  terrain_maximum_slope_degrees: null, terrain_valid_area_km2: null,
  terrain_study_area_km2: null, terrain_threshold_area_km2: null,
  terrain_threshold_percent: null, terrain_coverage_percent: null,
  terrain_rank_metric: null,
  avalanche_analysis_status: 'not_requested', avalanche_analysis_error: null,
  avalanche_zone_name: null, avalanche_center_name: null,
  avalanche_danger_level: null, avalanche_danger_label: null,
  avalanche_validity_status: null, avalanche_issued_at: null,
  avalanche_expires_at: null, avalanche_bulletin_url: null,
  avalanche_center_url: null, avalanche_matching_zones: [],
  avalanche_shared_dataset_retrieved_at: null,
}

function response(locations: InvestigationLocation[] = [location]): InvestigationResponse {
  return { answer: 'Forecast comparison.', context, locations, failures: [] }
}

test('investigation client sends null initially and reuses returned context on follow-up', async () => {
  const bodies: Array<{ message: string; context: InvestigationContext | null }> = []
  const fetcher: typeof fetch = async (_input, init) => {
    bodies.push(JSON.parse(String(init?.body)) as { message: string; context: InvestigationContext | null })
    const payload = bodies.length === 1 ? response() : response([])
    return { ok: true, status: 200, json: async () => payload } as Response
  }

  const first = await postInvestigation('Snowfall this weekend?', null, fetcher)
  const firstSession = replaceInvestigationSession(initialInvestigationSession, first)
  const second = await postInvestigation('What about next weekend?', firstSession.context, fetcher)
  const secondSession = replaceInvestigationSession(firstSession, second)

  assert.equal(bodies[0].context, null)
  assert.equal(bodies[0].message, 'Snowfall this weekend?')
  assert.deepEqual(bodies[1].context, context)
  assert.equal(secondSession.context?.start_date, '2026-11-21')
  assert.deepEqual(secondSession.locations, [])
})

test('failed investigation requests expose backend detail for retry feedback', async () => {
  const fetcher: typeof fetch = async () => ({
    ok: false, status: 503, json: async () => ({ detail: 'OPENAI_API_KEY is not configured.' }),
  } as Response)
  await assert.rejects(postInvestigation('Check weather', null, fetcher), /OPENAI_API_KEY/)
})

test('API zero metric survives session replacement and renders as snowfall instead of unavailable', async () => {
  const zeroLocation = { ...location, rank: 1, ranked_metric: 'snowfall' as const, ranked_value: 0, snowfall_total_inches: 0 }
  const apiPayload = response([zeroLocation])
  const fetcher: typeof fetch = async () => ({
    ok: true, status: 200, json: async () => apiPayload,
  } as Response)

  const received = await postInvestigation('Show snowfall', null, fetcher)
  const session = replaceInvestigationSession(initialInvestigationSession, received)
  assert.equal(session.locations[0].ranked_value, 0)
  assert.equal(investigationMetricText(session.locations[0]), 'Snowfall 0 in')

  const nullLocation = { ...zeroLocation, ranked_value: null }
  assert.equal(investigationMetricText(nullLocation), 'Requested ranking metric unavailable')
})

test('discovery and deferred detail states do not claim that a forecast is missing', () => {
  const discovered = {
    ...location,
    ranked_metric: null,
    ranked_value: null,
    requested_start_date: null,
    requested_end_date: null,
    weather_details_loaded: false,
    terrain_analysis_status: 'not_requested' as const,
  }
  assert.equal(investigationMetricText(discovered), 'No forecast requested')

  const deferred = { ...location, weather_details_loaded: false }
  assert.equal(investigationMetricText(deferred), 'Snowfall 4.25 in')
})

test('terrain result selection activates its exact center and investigation threshold only when terrain exists', () => {
  const analyzed = {
    ...location,
    terrain_analysis_status: 'complete' as const,
    terrain_threshold_degrees: 35,
  }
  assert.deepEqual(terrainSelectionForLocation(analyzed), {
    center: { latitude: location.latitude, longitude: location.longitude },
    thresholdDegrees: 35,
  })
  assert.equal(terrainSelectionForLocation(location), null)
})


test('avalanche result selection and summary reuse official bulletin states', () => {
  const current = {
    ...location,
    avalanche_analysis_status: 'current' as const,
    avalanche_zone_name: 'Mount Washington Avalanche Center',
    avalanche_center_name: 'MWAC',
    avalanche_danger_level: 3,
    avalanche_danger_label: 'Considerable',
    avalanche_validity_status: 'current' as const,
    avalanche_bulletin_url: 'https://example.test/bulletin',
  }
  assert.deepEqual(avalancheSelectionForLocation(current), {
    location: { latitude: location.latitude, longitude: location.longitude },
  })
  const summary = investigationAvalancheSummary(current)
  assert.equal(summary?.headline, 'Official danger: Level 3 — Considerable')
  assert.match(summary?.detail ?? '', /current/)

  const outOfCoverage = { ...location, avalanche_analysis_status: 'out_of_coverage' as const }
  assert.deepEqual(avalancheSelectionForLocation(outOfCoverage), {
    location: { latitude: location.latitude, longitude: location.longitude },
  })
  assert.match(investigationAvalancheSummary(outOfCoverage)?.headline ?? '', /No official avalanche forecast zone/)
})
