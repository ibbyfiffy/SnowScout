import type { SlopeGridApiResponse } from './slopeOverlay'

const WGS84_A = 6378137.0

const WGS84_F = 1 / 298.257223563
const WGS84_E2 = WGS84_F * (2 - WGS84_F)
const UTM_SCALE_FACTOR = 0.9996
const UTM_FALSE_EASTING_M = 500000.0
const UTM_FALSE_NORTHING_M = 10000000.0

export const ANALYSIS_AREA_WIDTH_M = 5000

export type TerrainCenter = {
  latitude: number
  longitude: number
}

const terrainGridCache = new Map<string, SlopeGridApiResponse>()

export function clearTerrainGridCache(): void {
  terrainGridCache.clear()
}

export async function fetchTerrainSlopeGrid(
  center: TerrainCenter,
  signal?: AbortSignal,
  fetcher: typeof fetch = fetch,
): Promise<SlopeGridApiResponse> {
  const key = `${center.latitude.toFixed(6)},${center.longitude.toFixed(6)}`
  const cached = terrainGridCache.get(key)
  if (cached) return cached
  const response = await fetcher(buildSlopeGridUrl(center.latitude, center.longitude), { signal })
  if (!response.ok) {
    let detail = 'Terrain analysis request failed.'
    try {
      const payload = (await response.json()) as { detail?: string }
      if (payload.detail) detail = payload.detail
    } catch {
      // Preserve the fallback message if the server returned a non-JSON error.
    }
    throw new Error(detail)
  }
  const payload = await response.json() as SlopeGridApiResponse
  if (!payload.slope_degrees.some((row) => row.some((value) => typeof value === 'number'))) {
    throw new Error('No terrain coverage is available for the selected 5 km analysis area.')
  }
  terrainGridCache.set(key, payload)
  return payload
}

export function formatTerrainAreaCenterLabel(latitude: number, longitude: number): string {
  return `Center ${latitude.toFixed(4)}, ${longitude.toFixed(4)}`
}

export function buildSlopeGridUrl(latitude: number, longitude: number): string {
  const params = new URLSearchParams({
    center_latitude: latitude.toFixed(6),
    center_longitude: longitude.toFixed(6),
  })
  return `/api/terrain/slope-grid?${params.toString()}`
}

export function utmZoneFromLongitude(longitude: number): number {
  return Math.min(60, Math.max(1, Math.floor((longitude + 180.0) / 6.0) + 1))
}

export function latLonToUtm(
  latitude: number,
  longitude: number,
  zoneNumber: number,
  northernHemisphere: boolean,
): { eastingM: number; northingM: number } {
  const latitudeRadians = (latitude * Math.PI) / 180.0
  const longitudeRadians = (longitude * Math.PI) / 180.0
  const longitudeOriginRadians = ((-183.0 + (zoneNumber * 6.0)) * Math.PI) / 180.0
  const eccentricityPrimeSquared = WGS84_E2 / (1.0 - WGS84_E2)

  const sinLatitude = Math.sin(latitudeRadians)
  const cosLatitude = Math.cos(latitudeRadians)
  const tanLatitude = Math.tan(latitudeRadians)

  const radiusOfCurvature = WGS84_A / Math.sqrt(1.0 - (WGS84_E2 * sinLatitude * sinLatitude))
  const tanSquared = tanLatitude * tanLatitude
  const cosineTerm = eccentricityPrimeSquared * cosLatitude * cosLatitude
  const arc = cosLatitude * (longitudeRadians - longitudeOriginRadians)

  const meridionalArc = WGS84_A * (
    ((1.0 - (WGS84_E2 / 4.0) - (3.0 * (WGS84_E2 ** 2)) / 64.0 - (5.0 * (WGS84_E2 ** 3)) / 256.0) * latitudeRadians)
    - ((((3.0 * WGS84_E2) / 8.0) + ((3.0 * (WGS84_E2 ** 2)) / 32.0) + ((45.0 * (WGS84_E2 ** 3)) / 1024.0)) * Math.sin(2.0 * latitudeRadians))
    + ((((15.0 * (WGS84_E2 ** 2)) / 256.0) + ((45.0 * (WGS84_E2 ** 3)) / 1024.0)) * Math.sin(4.0 * latitudeRadians))
    - ((((35.0 * (WGS84_E2 ** 3)) / 3072.0)) * Math.sin(6.0 * latitudeRadians))
  )

  const eastingM = UTM_FALSE_EASTING_M + (
    UTM_SCALE_FACTOR
    * radiusOfCurvature
    * (
      arc
      + ((1.0 - tanSquared + cosineTerm) * (arc ** 3) / 6.0)
      + ((5.0 - (18.0 * tanSquared) + (tanSquared ** 2) + (72.0 * cosineTerm) - (58.0 * eccentricityPrimeSquared)) * (arc ** 5) / 120.0)
    )
  )

  let northingM = UTM_SCALE_FACTOR * (
    meridionalArc
    + radiusOfCurvature
    * tanLatitude
    * (
      ((arc ** 2) / 2.0)
      + (((5.0 - tanSquared + (9.0 * cosineTerm) + (4.0 * (cosineTerm ** 2))) * (arc ** 4)) / 24.0)
      + (((61.0 - (58.0 * tanSquared) + (tanSquared ** 2) + (600.0 * cosineTerm) - (330.0 * eccentricityPrimeSquared)) * (arc ** 6)) / 720.0)
    )
  )

  if (!northernHemisphere) {
    northingM += UTM_FALSE_NORTHING_M
  }

  return { eastingM, northingM }
}

export function utmToLatLon(
  eastingM: number,
  northingM: number,
  zoneNumber: number,
  northernHemisphere: boolean,
): TerrainCenter {
  const eccentricityPrimeSquared = WGS84_E2 / (1.0 - WGS84_E2)
  const e1 = (1.0 - Math.sqrt(1.0 - WGS84_E2)) / (1.0 + Math.sqrt(1.0 - WGS84_E2))

  const adjustedEasting = eastingM - UTM_FALSE_EASTING_M
  const adjustedNorthing = northernHemisphere ? northingM : northingM - UTM_FALSE_NORTHING_M
  const longitudeOriginRadians = ((-183.0 + (zoneNumber * 6.0)) * Math.PI) / 180.0

  const meridionalArc = adjustedNorthing / UTM_SCALE_FACTOR
  const mu = meridionalArc / (
    WGS84_A * (1.0 - (WGS84_E2 / 4.0) - (3.0 * (WGS84_E2 ** 2)) / 64.0 - (5.0 * (WGS84_E2 ** 3)) / 256.0)
  )

  const phi1Radians = mu
    + ((((3.0 * e1) / 2.0) - ((27.0 * (e1 ** 3)) / 32.0)) * Math.sin(2.0 * mu))
    + ((((21.0 * (e1 ** 2)) / 16.0) - ((55.0 * (e1 ** 4)) / 32.0)) * Math.sin(4.0 * mu))
    + ((((151.0 * (e1 ** 3)) / 96.0)) * Math.sin(6.0 * mu))
    + ((((1097.0 * (e1 ** 4)) / 512.0)) * Math.sin(8.0 * mu))

  const sinPhi1 = Math.sin(phi1Radians)
  const cosPhi1 = Math.cos(phi1Radians)
  const tanPhi1 = Math.tan(phi1Radians)

  const radiusOfCurvature1 = WGS84_A / Math.sqrt(1.0 - (WGS84_E2 * sinPhi1 * sinPhi1))
  const radiusOfMeridian1 = (WGS84_A * (1.0 - WGS84_E2)) / ((1.0 - (WGS84_E2 * sinPhi1 * sinPhi1)) ** 1.5)
  const tanSquared1 = tanPhi1 * tanPhi1
  const cosineTerm1 = eccentricityPrimeSquared * cosPhi1 * cosPhi1
  const d = adjustedEasting / (radiusOfCurvature1 * UTM_SCALE_FACTOR)

  const latitudeRadians = phi1Radians - (
    (radiusOfCurvature1 * tanPhi1 / radiusOfMeridian1)
    * (
      ((d ** 2) / 2.0)
      - (((5.0 + (3.0 * tanSquared1) + (10.0 * cosineTerm1) - (4.0 * (cosineTerm1 ** 2)) - (9.0 * eccentricityPrimeSquared)) * (d ** 4)) / 24.0)
      + (((61.0 + (90.0 * tanSquared1) + (298.0 * cosineTerm1) + (45.0 * (tanSquared1 ** 2)) - (252.0 * eccentricityPrimeSquared) - (3.0 * (cosineTerm1 ** 2))) * (d ** 6)) / 720.0)
    )
  )

  const longitudeRadians = longitudeOriginRadians + (
    (
      d
      - (((1.0 + (2.0 * tanSquared1) + cosineTerm1) * (d ** 3)) / 6.0)
      + (((5.0 - (2.0 * cosineTerm1) + (28.0 * tanSquared1) - (3.0 * (cosineTerm1 ** 2)) + (8.0 * eccentricityPrimeSquared) + (24.0 * (tanSquared1 ** 2))) * (d ** 5)) / 120.0)
    )
    / cosPhi1
  )

  return {
    latitude: (latitudeRadians * 180.0) / Math.PI,
    longitude: (longitudeRadians * 180.0) / Math.PI,
  }
}

export function buildTerrainAreaBoundaryCoordinates(
  centerLatitude: number,
  centerLongitude: number,
  widthM = ANALYSIS_AREA_WIDTH_M,
): Array<[number, number]> {
  const zoneNumber = utmZoneFromLongitude(centerLongitude)
  const northernHemisphere = centerLatitude >= 0.0
  const { eastingM, northingM } = latLonToUtm(centerLatitude, centerLongitude, zoneNumber, northernHemisphere)
  const halfSizeM = widthM / 2.0

  const corners = [
    utmToLatLon(eastingM - halfSizeM, northingM + halfSizeM, zoneNumber, northernHemisphere),
    utmToLatLon(eastingM + halfSizeM, northingM + halfSizeM, zoneNumber, northernHemisphere),
    utmToLatLon(eastingM + halfSizeM, northingM - halfSizeM, zoneNumber, northernHemisphere),
    utmToLatLon(eastingM - halfSizeM, northingM - halfSizeM, zoneNumber, northernHemisphere),
  ]

  return [
    [corners[0].longitude, corners[0].latitude],
    [corners[1].longitude, corners[1].latitude],
    [corners[2].longitude, corners[2].latitude],
    [corners[3].longitude, corners[3].latitude],
    [corners[0].longitude, corners[0].latitude],
  ]
}

export function buildTerrainAreaFeature(center: TerrainCenter, widthM = ANALYSIS_AREA_WIDTH_M) {
  return {
    type: 'FeatureCollection' as const,
    features: [
      {
        type: 'Feature' as const,
        properties: {
          width_m: widthM,
        },
        geometry: {
          type: 'Polygon' as const,
          coordinates: [buildTerrainAreaBoundaryCoordinates(center.latitude, center.longitude, widthM)],
        },
      },
    ],
  }
}
