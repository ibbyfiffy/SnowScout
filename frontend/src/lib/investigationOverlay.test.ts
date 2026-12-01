import assert from 'node:assert/strict'
import test from 'node:test'

import { buildInvestigationCollection } from './investigationOverlay.ts'
import type { InvestigationLocation } from './investigation.ts'

test('buildInvestigationCollection uses backend coordinates and includes metric labels and selection', () => {
  const location: InvestigationLocation = {
    mountain_id: 'nh-mount-washington', name: 'Mount Washington', state: 'NH',
    latitude: 44.2706, longitude: -71.3033, rank: 1,
    ranked_metric: 'snowfall', ranked_value: 4.25,
    requested_start_date: '2026-11-21', requested_end_date: '2026-11-22',
    actual_start_time: '2026-11-21T00:00', actual_end_time: '2026-11-22T23:00',
    timezone: 'America/New_York', snowfall_total_inches: 4.25,
    peak_wind_mph: 22, peak_gust_mph: 35, temperature_min_f: 12,
    temperature_max_f: 24, source: 'Open-Meteo Forecast API',
    source_url: null, model: null, limitations: [], provenance: null, elevation_m: null, weather_details_loaded: true,
    destination_type: 'mountain_summit', coordinate_type: 'summit',
    terrain_analysis_status: 'not_requested', terrain_analysis_error: null,
    terrain_threshold_degrees: null, terrain_average_slope_degrees: null,
    terrain_maximum_slope_degrees: null, terrain_valid_area_km2: null,
    terrain_study_area_km2: null, terrain_threshold_area_km2: null,
    terrain_threshold_percent: null, terrain_coverage_percent: null,
    terrain_rank_metric: null,
  }
  const collection = buildInvestigationCollection([location], location.mountain_id)
  assert.deepEqual(collection.features[0].geometry.coordinates, [-71.3033, 44.2706])
  assert.equal(collection.features[0].properties.label, 'Snowfall 4.25 in')
  assert.equal(collection.features[0].properties.selected, true)
  assert.deepEqual(buildInvestigationCollection([], null).features, [])
})
