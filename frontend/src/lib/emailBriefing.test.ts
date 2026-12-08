import assert from 'node:assert/strict'
import test from 'node:test'

import {
  buildSnapshotPadding,
  dataUrlToBase64,
  parseEmailBriefingIntent,
  toSelectedMountainRequest,
} from './emailBriefing.ts'

test('parseEmailBriefingIntent detects explicit email request and recipient', () => {
  assert.deepEqual(parseEmailBriefingIntent('Email this mountain briefing to skier@example.com'), {
    isEmailRequest: true,
    recipientEmail: 'skier@example.com',
    wantsSelectedMountain: true,
  })
})

test('parseEmailBriefingIntent ignores non-email investigation prompts', () => {
  assert.deepEqual(parseEmailBriefingIntent('What\'s the weather at Mount Washington, NH?'), {
    isEmailRequest: false,
    recipientEmail: null,
    wantsSelectedMountain: false,
  })
})

test('toSelectedMountainRequest maps investigation location fields', () => {
  const mapped = toSelectedMountainRequest({
    mountain_id: 'gnis-1',
    name: 'Mount Washington',
    state: 'NH',
    latitude: 44.2706,
    longitude: -71.3033,
    rank: null,
    ranked_metric: null,
    ranked_value: null,
    requested_start_date: null,
    requested_end_date: null,
    actual_start_time: null,
    actual_end_time: null,
    timezone: null,
    snowfall_total_inches: null,
    precipitation_total_inches: null,
    peak_wind_mph: null,
    peak_gust_mph: null,
    temperature_min_f: null,
    temperature_max_f: null,
    daily_weather: [],
    source: 'Open-Meteo Forecast API',
    source_url: null,
    model: null,
    limitations: [],
    provenance: 'USGS GNIS summit',
    elevation_m: 1917,
    weather_details_loaded: true,
    destination_type: 'mountain_summit',
    coordinate_type: 'summit',
    terrain_analysis_status: 'not_requested',
    terrain_analysis_error: null,
    terrain_threshold_degrees: null,
    terrain_average_slope_degrees: null,
    terrain_maximum_slope_degrees: null,
    terrain_valid_area_km2: null,
    terrain_study_area_km2: null,
    terrain_threshold_area_km2: null,
    terrain_threshold_percent: null,
    terrain_coverage_percent: null,
    terrain_rank_metric: null,
    avalanche_analysis_status: 'not_requested',
    avalanche_analysis_error: null,
    avalanche_zone_name: null,
    avalanche_center_name: null,
    avalanche_danger_level: null,
    avalanche_danger_label: null,
    avalanche_validity_status: null,
    avalanche_issued_at: null,
    avalanche_expires_at: null,
    avalanche_bulletin_url: null,
    avalanche_center_url: null,
    avalanche_matching_zones: [],
    avalanche_shared_dataset_retrieved_at: null,
  })
  assert.equal(mapped?.name, 'Mount Washington')
  assert.equal(mapped?.provenance, 'USGS GNIS summit')
})

test('buildSnapshotPadding keeps the analysis square around half the image area', () => {
  assert.deepEqual(buildSnapshotPadding(1000, 800), {
    top: 117,
    right: 146,
    bottom: 117,
    left: 146,
  })
})

test('dataUrlToBase64 strips the prefix', () => {
  assert.equal(dataUrlToBase64('data:image/png;base64,abc123'), 'abc123')
})
