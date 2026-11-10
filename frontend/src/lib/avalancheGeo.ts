import type { AvalancheForecastFeature, AvalanchePosition } from './avalancheForecast.ts'

export type AvalancheLocationMatch =
  | { status: 'none' }
  | { status: 'matched'; feature: AvalancheForecastFeature }
  | { status: 'ambiguous'; features: AvalancheForecastFeature[] }

export function matchAvalancheForecast(
  longitude: number,
  latitude: number,
  features: AvalancheForecastFeature[],
): AvalancheLocationMatch {
  const matches = features.filter((feature) => {
    const polygons = feature.geometry.type === 'Polygon'
      ? [feature.geometry.coordinates]
      : feature.geometry.coordinates
    return polygons.some((polygon) => pointInPolygon([longitude, latitude], polygon))
  })

  if (matches.length === 0) return { status: 'none' }
  if (matches.length === 1) return { status: 'matched', feature: matches[0] }
  return { status: 'ambiguous', features: matches }
}

function pointInPolygon(point: AvalanchePosition, rings: AvalanchePosition[][]): boolean {
  if (rings.length === 0 || !pointInRing(point, rings[0])) return false
  for (const hole of rings.slice(1)) {
    if (pointInRing(point, hole)) return false
  }
  return true
}

function pointInRing([longitude, latitude]: AvalanchePosition, ring: AvalanchePosition[]): boolean {
  const unwrappedRing = unwrapRingLongitudes(ring, longitude)
  let inside = false
  for (let i = 0, j = unwrappedRing.length - 1; i < unwrappedRing.length; j = i, i += 1) {
    const [xi, yi] = unwrappedRing[i]
    const [xj, yj] = unwrappedRing[j]
    if (isPointOnSegment(longitude, latitude, xi, yi, xj, yj)) return true

    const crossesLatitude = (yi > latitude) !== (yj > latitude)
    if (crossesLatitude && longitude < ((xj - xi) * (latitude - yi)) / (yj - yi) + xi) {
      inside = !inside
    }
  }
  return inside
}

function unwrapRingLongitudes(ring: AvalanchePosition[], referenceLongitude: number): AvalanchePosition[] {
  if (ring.length === 0) return ring
  const firstLongitude = shiftLongitudeNear(ring[0][0], referenceLongitude)
  const unwrapped: AvalanchePosition[] = [[firstLongitude, ring[0][1]]]
  for (const [longitude, latitude] of ring.slice(1)) {
    unwrapped.push([shiftLongitudeNear(longitude, unwrapped[unwrapped.length - 1][0]), latitude])
  }
  return unwrapped
}

function shiftLongitudeNear(longitude: number, referenceLongitude: number): number {
  let shifted = longitude
  while (shifted - referenceLongitude > 180) shifted -= 360
  while (shifted - referenceLongitude < -180) shifted += 360
  return shifted
}

function isPointOnSegment(
  longitude: number,
  latitude: number,
  x1: number,
  y1: number,
  x2: number,
  y2: number,
): boolean {
  const cross = (longitude - x1) * (y2 - y1) - (latitude - y1) * (x2 - x1)
  if (Math.abs(cross) > 1e-10) return false
  return longitude >= Math.min(x1, x2) - 1e-10
    && longitude <= Math.max(x1, x2) + 1e-10
    && latitude >= Math.min(y1, y2) - 1e-10
    && latitude <= Math.max(y1, y2) + 1e-10
}
