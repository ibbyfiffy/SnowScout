import type { InvestigationLocation } from './investigation'
import { formatInvestigationMetric } from './investigationOverlay.ts'

export function investigationMetricText(location: InvestigationLocation): string {
  if (location.ranked_metric === null && location.requested_start_date === null) {
    return 'No forecast requested'
  }
  if (typeof location.ranked_value !== 'number' || !Number.isFinite(location.ranked_value) || location.ranked_metric === null) {
    return 'Requested ranking metric unavailable'
  }
  return formatInvestigationMetric(location)
}
