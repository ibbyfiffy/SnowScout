export type TrailFeature = {
  type: 'Feature'
  id: string
  properties: {
    name: string | null
    osm_type: 'way'
    osm_id: number
  }
  geometry: {
    type: 'LineString'
    coordinates: Array<[number, number]>
  }
}

export type TrailFeatureCollection = {
  type: 'FeatureCollection'
  features: TrailFeature[]
  metadata: {
    source: string
    source_url: string
  }
}

export type TrailsBounds = {
  west: number
  south: number
  east: number
  north: number
}

export type TrailsOverlayState = {
  state: 'idle' | 'loading' | 'ready' | 'zoomed-out' | 'error'
  label?: string
  trailCount?: number
}

export const TRAILS_MIN_ZOOM = 11
export const TRAILS_DEBOUNCE_MS = 300
const TRAILS_CACHE_TTL_MS = 5 * 60 * 1000
const trailsCache = new Map<string, { storedAt: number; collection: TrailFeatureCollection }>()

export function trailBoundsKey(bounds: TrailsBounds): string {
  return [bounds.west, bounds.south, bounds.east, bounds.north].map((value) => value.toFixed(3)).join(':')
}

export function getCachedTrails(bounds: TrailsBounds, now = Date.now()): TrailFeatureCollection | null {
  const key = trailBoundsKey(bounds)
  const cached = trailsCache.get(key)
  if (!cached) {
    return null
  }
  if (now - cached.storedAt > TRAILS_CACHE_TTL_MS) {
    trailsCache.delete(key)
    return null
  }
  return cached.collection
}

export function cacheTrails(bounds: TrailsBounds, collection: TrailFeatureCollection, now = Date.now()): void {
  trailsCache.set(trailBoundsKey(bounds), { storedAt: now, collection })
}

export function trailsStatusFromCollection(collection: TrailFeatureCollection): TrailsOverlayState {
  const trailCount = collection.features.length
  const namedCount = collection.features.filter((feature) => typeof feature.properties.name === 'string' && feature.properties.name.length > 0).length
  const label = trailCount === 0
    ? 'No mapped hiking trails were found in this view.'
    : namedCount > 0
      ? `${trailCount} mapped trails loaded - ${namedCount} named`
      : `${trailCount} mapped trails loaded`
  return { state: 'ready', label, trailCount }
}

export async function fetchTrails(
  bounds: TrailsBounds,
  signal?: AbortSignal,
  fetcher: typeof fetch = fetch,
): Promise<TrailFeatureCollection> {
  const params = new URLSearchParams(Object.entries(bounds).map(([key, value]) => [key, String(value)]))
  const response = await fetcher(`/api/trails?${params}`, { signal })
  if (!response.ok) {
    throw new Error(response.status === 429 ? 'Hiking trails are temporarily rate-limited.' : `Hiking trails request failed (${response.status}).`)
  }
  return response.json() as Promise<TrailFeatureCollection>
}
