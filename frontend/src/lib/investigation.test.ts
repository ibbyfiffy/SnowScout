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

const context: InvestigationContext = {
  selected_mountain_ids: ['nh-mount-washington'],
  state_filter: 'NH',
  name_filter: null,
  start_date: '2026-11-21',
  end_date: '2026-11-22',
  comparison_metric: 'snowfall',
  sort_direction: 'descending',
  top_n: 3,
  previous_tool_results: [],
}

const location: InvestigationLocation = {
  mountain_id: 'nh-mount-washington', name: 'Mount Washington', state: 'NH',
  latitude: 44.2706, longitude: -71.3033, rank: 1,
  ranked_metric: 'snowfall', ranked_value: 4.25,
  requested_start_date: '2026-11-21', requested_end_date: '2026-11-22',
  actual_start_time: '2026-11-21T00:00', actual_end_time: '2026-11-22T23:00',
  timezone: 'America/New_York', snowfall_total_inches: 4.25,
  peak_wind_mph: 22, peak_gust_mph: 35, temperature_min_f: 12,
  temperature_max_f: 24, source: 'Open-Meteo Forecast API',
  source_url: 'https://api.open-meteo.com/v1/forecast', model: null,
  limitations: [], provenance: null,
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
  assert.equal(investigationMetricText(nullLocation), 'Requested metric unavailable')
})
