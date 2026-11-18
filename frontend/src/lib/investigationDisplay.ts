import type { InvestigationLocation } from './investigation'
import { formatInvestigationMetric } from './investigationOverlay.ts'

export function investigationMetricText(location: InvestigationLocation): string {
  if (typeof location.ranked_value !== 'number' || !Number.isFinite(location.ranked_value) || location.ranked_metric === null) {
    return 'Requested metric unavailable'
  }
  return formatInvestigationMetric(location)
}
