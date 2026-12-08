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
    timezone: 'America/New_York', snowfall_total_inches: 4.25, precipitation_total_inches: 0.75,
    peak_wind_mph: 22, peak_gust_mph: 35, temperature_min_f: 12,
    temperature_max_f: 24, daily_weather: [], source: 'Open-Meteo Forecast API',
    source_url: null, model: null, limitations: [], provenance: null, elevation_m: null, weather_details_loaded: true,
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
  const collection = buildInvestigationCollection([location], location.mountain_id)
  assert.deepEqual(collection.features[0].geometry.coordinates, [-71.3033, 44.2706])
  assert.equal(collection.features[0].properties.label, 'Snowfall 4.25 in')
  assert.equal(collection.features[0].properties.selected, true)
  assert.deepEqual(buildInvestigationCollection([], null).features, [])
})


test('buildInvestigationCollection omits placeholder labels when no ranking is available', () => {
  const location: InvestigationLocation = {
    mountain_id: 'gnis-2', name: 'Mount Mansfield', state: 'VT',
    latitude: 44.5437, longitude: -72.8143, rank: null,
    ranked_metric: null, ranked_value: null,
    requested_start_date: null, requested_end_date: null,
    actual_start_time: null, actual_end_time: null,
    timezone: null, snowfall_total_inches: null, precipitation_total_inches: null,
    peak_wind_mph: null, peak_gust_mph: null, temperature_min_f: null,
    temperature_max_f: null, daily_weather: [], source: 'Open-Meteo Forecast API',
    source_url: null, model: null, limitations: [], provenance: null, elevation_m: null, weather_details_loaded: true,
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
  const collection = buildInvestigationCollection([location], null)
  assert.equal(collection.features[0].properties.label, '')
})
