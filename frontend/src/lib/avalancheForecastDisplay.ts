import type { AvalancheForecastFeature } from './avalancheForecast.ts'

const dangerLevelLabels: Record<number, string> = {
  1: 'Low',
  2: 'Moderate',
  3: 'Considerable',
  4: 'High',
  5: 'Extreme',
}

export function formatAvalancheForecastSummary(feature: AvalancheForecastFeature) {
  const { danger_level: dangerLevel, danger_label: dangerLabel, status, validity_status: validityStatus } = feature.properties
  const hasOfficialDangerLevel = dangerLevel === 1 || dangerLevel === 2 || dangerLevel === 3 || dangerLevel === 4 || dangerLevel === 5
  const label = hasOfficialDangerLevel ? (dangerLabel || dangerLevelLabels[dangerLevel]) : null

  let dangerText: string
  if (status === 'information_only') {
    dangerText = 'Information available — no rating.'
  } else if (status === 'rated' && validityStatus === 'current' && hasOfficialDangerLevel) {
    dangerText = `Official danger: Level ${dangerLevel} — ${label}`
  } else if (status === 'rated' && hasOfficialDangerLevel && validityStatus === 'expired') {
    dangerText = `Expired — last published rating: Level ${dangerLevel} — ${label}`
  } else if (status === 'rated' && hasOfficialDangerLevel) {
    dangerText = `Rating not verified as current: Level ${dangerLevel} — ${label}`
  } else {
    dangerText = 'Official danger rating unavailable.'
  }

  const validityText = {
    current: 'Forecast validity: current',
    expired: 'Forecast validity: expired',
    missing: 'Forecast validity dates are missing',
    invalid: 'Forecast validity dates are invalid',
  }[validityStatus]

  return { dangerText, validityText }
}
