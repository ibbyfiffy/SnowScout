export type AvalanchePosition = [number, number]

export type AvalancheGeometry =
  | { type: 'Polygon'; coordinates: AvalanchePosition[][] }
  | { type: 'MultiPolygon'; coordinates: AvalanchePosition[][][] }

export type AvalancheForecastFeature = {
  type: 'Feature'
  id?: number | string | null
  geometry: AvalancheGeometry
  properties: {
    zone_name: string
    center_name?: string | null
    center_id?: string | null
    danger_level?: number | null
    danger_label?: string | null
    status: 'rated' | 'information_only'
    validity_status: 'current' | 'expired' | 'missing' | 'invalid'
    issued_at?: string | null
    expires_at?: string | null
    bulletin_url?: string | null
    center_url?: string | null
  }
}

export type AvalancheForecastCollection = {
  type: 'FeatureCollection'
  features: AvalancheForecastFeature[]
  metadata: {
    name: string
    url: string
    retrieved_at: string
  }
}

let forecastRequest: Promise<AvalancheForecastCollection> | null = null

export function getAvalancheForecasts(): Promise<AvalancheForecastCollection> {
  if (!forecastRequest) {
    forecastRequest = fetch('/api/avalanche/forecasts')
      .then(async (response) => {
        if (!response.ok) {
          throw new Error(`Avalanche forecast request failed with HTTP ${response.status}.`)
        }
        const payload = await response.json() as AvalancheForecastCollection
        if (payload.type !== 'FeatureCollection' || !Array.isArray(payload.features)) {
          throw new Error('Avalanche forecast service returned unusable data.')
        }
        return payload
      })
      .catch((error: unknown) => {
        forecastRequest = null
        throw error
      })
  }
  return forecastRequest
}
