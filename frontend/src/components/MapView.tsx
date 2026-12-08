import { useCallback, useEffect, useRef, useState } from 'react'
import { EMAIL_SNAPSHOT_REQUEST_EVENT, EMAIL_SNAPSHOT_RESULT_EVENT, buildSnapshotPadding } from '../lib/emailBriefing'
import { mapIsReadyForEmailSnapshot, renderEmailSnapshot, waitForMapSnapshotReady } from '../lib/emailSnapshot'
import maplibregl, { type GeoJSONSource, type Map } from 'maplibre-gl'
import type { RadarStatus, RadarTimelineFrame, SlopeOverlayStatus } from './ControlPanel'
import { calculateSlopeStatistics, type SlopeGridApiResponse } from '../lib/slopeOverlay'
import {
  ANALYSIS_AREA_WIDTH_M,
  buildTerrainAreaBoundaryCoordinates,
  fetchTerrainSlopeGrid,
  formatTerrainAreaCenterLabel,
  type TerrainCenter,
} from '../lib/terrainArea'
import { isLiveTerrainAreaPreviewMode, type SlopeSessionAction, type SlopeSessionState } from '../lib/slopeSession'
import { syncSlopeOverlaySource } from '../lib/slopeOverlayMap'
import { syncAvalancheOverlay } from '../lib/avalancheOverlay'
import { AVALANCHE_FILL_LAYER_ID } from '../lib/avalancheOverlay'
import { buildSnowfallImageUrl, createAsyncRequestGate, fetchSnowfallGrid, isSnowfallBoundsCovered, type SnowfallGrid, type SnowfallOverlayState } from '../lib/snowfallOverlay'
import {
  TRAILS_DEBOUNCE_MS,
  TRAILS_MIN_ZOOM,
  cacheTrails,
  fetchTrails,
  getCachedTrails,
  trailsStatusFromCollection,
  type TrailFeatureCollection,
  type TrailsBounds,
  type TrailsOverlayState,
} from '../lib/trailsOverlay'
import type { AvalancheForecastFeature } from '../lib/avalancheForecast'
import type { InvestigationLocation } from '../lib/investigation'
import {
  INVESTIGATION_CIRCLE_LAYER_ID,
  INVESTIGATION_LABEL_LAYER_ID,
  syncInvestigationOverlay,
} from '../lib/investigationOverlay'
import {
  basemapPaintOverrides,
  basemapStyleUrl,
  defaultViewState,
  hiddenBasemapLayerIds,
  terrainDemSource,
  terrainDemSourceId,
  terrainHillshadeLayer,
  terrainHillshadeLayerId,
  threeDViewState,
} from '../config/map'

type MapViewProps = {
  isTerrainEnabled: boolean
  isHillshadeVisible: boolean
  isRadarPlaying: boolean
  isRadarVisible: boolean
  isSlopeOverlayVisible: boolean
  isTrailsVisible: boolean
  avalancheFeatures: AvalancheForecastFeature[]
  investigationLocations: InvestigationLocation[]
  selectedInvestigationMountainId: string | null
  terrainAnalysisCenter: TerrainCenter | null
  isAvalancheOverlayVisible: boolean
  selectedRadarFrameIndex: number
  slopeAnalyzeRequestId: number
  slopeOverlayStatus: SlopeOverlayStatus
  slopeSession: SlopeSessionState
  slopeThresholdDegrees: number
  isSnowfallVisible: boolean
  snowfallHour: number
  onRadarStatusChange: (status: RadarStatus) => void
  onMapLocationSelect: (location: { latitude: number; longitude: number }) => void
  onInvestigationMountainSelect: (mountainId: string) => void
  onSlopeOverlayStatusChange: (status: SlopeOverlayStatus) => void
  onSlopeSessionAction: (action: SlopeSessionAction) => void
  onSnowfallStatusChange: (status: SnowfallOverlayState) => void
  onTrailsStatusChange: (status: TrailsOverlayState) => void
}

type RainViewerApiResponse = {
  generated: number
  host: string
  radar?: {
    past?: Array<{
      path: string
      time: number
    }>
  }
}

type RadarFrame = {
  observedAtLabel: string
  sourceAttribution: string
  sourceAttributionHref: string
  tileUrl: string
  time: number
}

const RAINVIEWER_ANIMATION_INTERVAL_MS = 850
const RAINVIEWER_CACHE_TTL_MS = 5 * 60 * 1000
const RAINVIEWER_LAYER_ID = 'rainviewer-radar-layer'
const RAINVIEWER_METADATA_URL = 'https://api.rainviewer.com/public/weather-maps.json'
const RAINVIEWER_SOURCE_ID = 'rainviewer-radar-source'
const TERRAIN_AREA_LAYER_ID = 'terrain-analysis-area-layer'
const TERRAIN_AREA_SOURCE_ID = 'terrain-analysis-area-source'
const SNOWFALL_LAYER_ID = 'snowfall-accumulation-layer'
const SNOWFALL_SOURCE_ID = 'snowfall-accumulation-source'
const TRAILS_SOURCE_ID = 'hiking-trails-source'
const TRAILS_LAYER_ID = 'hiking-trails-layer'
const TRAILS_LABEL_LAYER_ID = 'hiking-trails-label-layer'

function formatCoordinateLabel(latitude: number, longitude: number): string {
  const format = (value: number, positive: string, negative: string) => `${Math.abs(value).toFixed(3)}° ${value >= 0 ? positive : negative}`
  return `${format(latitude, 'N', 'S')} · ${format(longitude, 'E', 'W')}`
}

function buildMapFocusSummary(
  investigationLocations: InvestigationLocation[],
  selectedInvestigationMountainId: string | null,
  terrainAnalysisCenter: TerrainCenter | null,
  mapCenterLabel: string,
): { title: string; detail: string } {
  const selectedLocation = selectedInvestigationMountainId
    ? investigationLocations.find((item) => item.mountain_id === selectedInvestigationMountainId) ?? null
    : null

  if (selectedLocation) {
    return {
      title: `${selectedLocation.name}, ${selectedLocation.state}`,
      detail: formatCoordinateLabel(selectedLocation.latitude, selectedLocation.longitude),
    }
  }

  if (terrainAnalysisCenter) {
    return {
      title: 'Terrain analysis area',
      detail: formatCoordinateLabel(terrainAnalysisCenter.latitude, terrainAnalysisCenter.longitude),
    }
  }

  return {
    title: 'Current map view',
    detail: mapCenterLabel,
  }
}

function syncSnowfallOverlay(map: Map, grid: SnowfallGrid | null, visible: boolean, hour: number) {
  if (!grid || !visible) {
    if (map.getLayer(SNOWFALL_LAYER_ID)) map.setLayoutProperty(SNOWFALL_LAYER_ID, 'visibility', 'none')
    return
  }
  const b = grid.metadata.sampled_bounds
  const coordinates: [[number, number], [number, number], [number, number], [number, number]] = [[b.west,b.north],[b.east,b.north],[b.east,b.south],[b.west,b.south]]
  const url = buildSnowfallImageUrl(grid, hour)
  const source = map.getSource(SNOWFALL_SOURCE_ID)
  if (source && 'updateImage' in source) (source as { updateImage: (options: { url: string; coordinates: typeof coordinates }) => void }).updateImage({ url, coordinates })
  else map.addSource(SNOWFALL_SOURCE_ID, { type: 'image', url, coordinates })
  if (!map.getLayer(SNOWFALL_LAYER_ID)) {
    const layers = map.getStyle().layers ?? []
    const foreground = layers.find((layer) => [AVALANCHE_FILL_LAYER_ID, 'terrain-steepness-overlay-layer', INVESTIGATION_CIRCLE_LAYER_ID, INVESTIGATION_LABEL_LAYER_ID].includes(layer.id))
      ?? layers.find((layer) => layer.type === 'symbol')
    map.addLayer({ id: SNOWFALL_LAYER_ID, type: 'raster', source: SNOWFALL_SOURCE_ID, paint: { 'raster-opacity': 0.78, 'raster-resampling': 'linear' } }, foreground?.id)
  }
  map.setLayoutProperty(SNOWFALL_LAYER_ID, 'visibility', 'visible')
  map.triggerRepaint()
}

function syncTrailsOverlay(map: Map, collection: TrailFeatureCollection | null, visible: boolean) {
  if (!collection || !visible) {
    if (map.getLayer(TRAILS_LAYER_ID)) map.setLayoutProperty(TRAILS_LAYER_ID, 'visibility', 'none')
    if (map.getLayer(TRAILS_LABEL_LAYER_ID)) map.setLayoutProperty(TRAILS_LABEL_LAYER_ID, 'visibility', 'none')
    return
  }

  const source = map.getSource(TRAILS_SOURCE_ID) as GeoJSONSource | undefined
  if (source && 'setData' in source) source.setData(collection)
  else if (!source) map.addSource(TRAILS_SOURCE_ID, { type: 'geojson', data: collection })

  const layers = map.getStyle().layers ?? []
  const foreground = layers.find((layer) => [AVALANCHE_FILL_LAYER_ID, 'terrain-steepness-overlay-layer', INVESTIGATION_CIRCLE_LAYER_ID, INVESTIGATION_LABEL_LAYER_ID].includes(layer.id))
    ?? layers.find((layer) => layer.type === 'symbol')

  if (!map.getLayer(TRAILS_LAYER_ID)) {
    map.addLayer({
      id: TRAILS_LAYER_ID,
      type: 'line',
      source: TRAILS_SOURCE_ID,
      layout: { 'line-cap': 'round', 'line-join': 'round' },
      paint: {
        'line-color': '#1f8a5b',
        'line-opacity': 0.92,
        'line-width': ['interpolate', ['linear'], ['zoom'], 11, 1.2, 14, 3.2],
      },
    }, foreground?.id)
  }

  if (!map.getLayer(TRAILS_LABEL_LAYER_ID)) {
    map.addLayer({
      id: TRAILS_LABEL_LAYER_ID,
      type: 'symbol',
      source: TRAILS_SOURCE_ID,
      layout: {
        'symbol-placement': 'line',
        'text-field': ['coalesce', ['get', 'name'], ''],
        'text-size': ['interpolate', ['linear'], ['zoom'], 11, 10, 14, 13],
      },
      paint: {
        'text-color': '#123b28',
        'text-halo-color': '#f6fbf7',
        'text-halo-width': 1.25,
      },
    }, foreground?.id)
  }

  map.setLayoutProperty(TRAILS_LAYER_ID, 'visibility', 'visible')
  map.setLayoutProperty(TRAILS_LABEL_LAYER_ID, 'visibility', 'visible')
}

function currentTrailsBounds(map: Map): TrailsBounds {
  const bounds = map.getBounds()
  return {
    west: bounds.getWest(),
    south: bounds.getSouth(),
    east: bounds.getEast(),
    north: bounds.getNorth(),
  }
}

function buildSnapshotBounds(center: TerrainCenter): maplibregl.LngLatBounds {
  const coordinates = buildTerrainAreaBoundaryCoordinates(center.latitude, center.longitude, ANALYSIS_AREA_WIDTH_M)
  const bounds = new maplibregl.LngLatBounds()
  for (const coordinate of coordinates) bounds.extend(coordinate as [number, number])
  return bounds
}

function focusInvestigationLocations(map: Map, locations: InvestigationLocation[]) {
  if (locations.length === 1) {
    const [location] = locations
    map.easeTo({ center: [location.longitude, location.latitude], zoom: 10.5, duration: 850 })
  } else if (locations.length > 1) {
    const bounds = new maplibregl.LngLatBounds()
    for (const location of locations) bounds.extend([location.longitude, location.latitude])
    const width = map.getContainer().clientWidth
    const height = map.getContainer().clientHeight
    map.fitBounds(bounds, {
      padding: {
        top: Math.min(110, height * 0.18),
        right: Math.min(100, width * 0.12),
        bottom: Math.min(80, height * 0.14),
        left: Math.min(320, width * 0.32),
      },
      maxZoom: 11,
      duration: 900,
    })
  }
}

function ensureCustomTerrainLayers(map: Map) {
  if (!map.getSource(terrainDemSourceId)) {
    map.addSource(terrainDemSourceId, terrainDemSource)
  }

  if (!map.getLayer(terrainHillshadeLayerId)) {
    const beforeLayerId = map.getLayer('relief_contour_shadow') ? 'relief_contour_shadow' : undefined
    map.addLayer(terrainHillshadeLayer, beforeLayerId)
  }
}

function applyBasemapTuning(map: Map) {
  for (const layerId of hiddenBasemapLayerIds) {
    if (map.getLayer(layerId)) {
      map.setLayoutProperty(layerId, 'visibility', 'none')
    }
  }

  for (const [layerId, paintProperties] of Object.entries(basemapPaintOverrides)) {
    if (!map.getLayer(layerId)) {
      continue
    }

    for (const [propertyName, propertyValue] of Object.entries(paintProperties)) {
      map.setPaintProperty(layerId, propertyName, propertyValue)
    }
  }
}

function syncHillshade(map: Map, isHillshadeVisible: boolean) {
  ensureCustomTerrainLayers(map)

  if (!map.getLayer(terrainHillshadeLayerId)) {
    return
  }

  map.setLayoutProperty(
    terrainHillshadeLayerId,
    'visibility',
    isHillshadeVisible ? 'visible' : 'none',
  )
}

function syncTerrainMode(map: Map, isTerrainEnabled: boolean) {
  ensureCustomTerrainLayers(map)

  if (isTerrainEnabled) {
    map.setTerrain({ source: terrainDemSourceId, exaggeration: 1.2 })
    map.easeTo({
      pitch: threeDViewState.pitch,
      duration: 900,
      essential: true,
    })
    return
  }

  map.setTerrain(null)
  map.easeTo({
    pitch: defaultViewState.pitch,
    duration: 900,
    essential: true,
  })
}

function buildRadarTileUrl(host: string, path: string): string {
  return `${host}${path}/256/{z}/{x}/{y}/2/1_1.png`
}

function formatObservedAt(unixSeconds: number): string {
  return new Intl.DateTimeFormat(undefined, {
    dateStyle: 'medium',
    timeStyle: 'short',
  }).format(new Date(unixSeconds * 1000))
}

function extractRadarFrames(payload: RainViewerApiResponse): RadarFrame[] {
  const frames = payload.radar?.past ?? []

  if (!payload.host) {
    return []
  }

  return frames.map((frame) => ({
    observedAtLabel: formatObservedAt(frame.time),
    sourceAttribution: 'Weather data by RainViewer',
    sourceAttributionHref: 'https://www.rainviewer.com/',
    tileUrl: buildRadarTileUrl(payload.host, frame.path),
    time: frame.time,
  }))
}

function toTimelineFrames(frames: RadarFrame[]): RadarTimelineFrame[] {
  return frames.map((frame) => ({ observedAtLabel: frame.observedAtLabel }))
}

function clampFrameIndex(frameIndex: number, frameCount: number): number {
  if (frameCount <= 0) {
    return 0
  }

  return Math.min(Math.max(frameIndex, 0), frameCount - 1)
}

function hasSlopeGridCoverage(payload: SlopeGridApiResponse): boolean {
  if (payload.metadata.rows <= 0 || payload.metadata.columns <= 0) {
    return false
  }

  return payload.slope_degrees.some((row) => row.some((value) => typeof value === 'number'))
}

function buildTerrainAreaSourceData(boundaryCoordinates: Array<[number, number]>) {
  return {
    type: 'FeatureCollection' as const,
    features: [
      {
        type: 'Feature' as const,
        properties: {},
        geometry: {
          type: 'Polygon' as const,
          coordinates: [boundaryCoordinates],
        },
      },
    ],
  }
}

function syncTerrainAreaBoundary(
  map: Map,
  boundaryCoordinates: Array<[number, number]> | null,
  isVisible: boolean,
) {
  if (!boundaryCoordinates || !isVisible) {
    if (map.getLayer(TERRAIN_AREA_LAYER_ID)) {
      map.setLayoutProperty(TERRAIN_AREA_LAYER_ID, 'visibility', 'none')
    }
    return
  }

  const existingSource = map.getSource(TERRAIN_AREA_SOURCE_ID) as GeoJSONSource | undefined
  const data = buildTerrainAreaSourceData(boundaryCoordinates)

  if (existingSource && 'setData' in existingSource) {
    existingSource.setData(data)
  } else if (!existingSource) {
    map.addSource(TERRAIN_AREA_SOURCE_ID, {
      type: 'geojson',
      data,
    })
  }

  if (!map.getLayer(TERRAIN_AREA_LAYER_ID)) {
    map.addLayer({
      id: TERRAIN_AREA_LAYER_ID,
      type: 'line',
      source: TERRAIN_AREA_SOURCE_ID,
      paint: {
        'line-color': '#ff4d4d',
        'line-opacity': 0.95,
        'line-width': 2,
      },
    })
  }

  map.setLayoutProperty(TERRAIN_AREA_LAYER_ID, 'visibility', 'visible')
}

function syncRadarLayer(map: Map, radarFrame: RadarFrame | null, isRadarVisible: boolean) {
  if (!radarFrame) {
    if (map.getLayer(RAINVIEWER_LAYER_ID)) {
      map.setLayoutProperty(RAINVIEWER_LAYER_ID, 'visibility', 'none')
    }
    return
  }

  const existingSource = map.getSource(RAINVIEWER_SOURCE_ID)
  const existingSourceTileUrl =
    existingSource && 'tiles' in existingSource && Array.isArray(existingSource.tiles)
      ? existingSource.tiles[0]
      : null

  if (existingSourceTileUrl && existingSourceTileUrl !== radarFrame.tileUrl) {
    if (map.getLayer(RAINVIEWER_LAYER_ID)) {
      map.removeLayer(RAINVIEWER_LAYER_ID)
    }

    map.removeSource(RAINVIEWER_SOURCE_ID)
  }

  if (!map.getSource(RAINVIEWER_SOURCE_ID)) {
    map.addSource(RAINVIEWER_SOURCE_ID, {
      type: 'raster',
      tiles: [radarFrame.tileUrl],
      tileSize: 256,
      maxzoom: 7,
    })
  }

  if (!map.getLayer(RAINVIEWER_LAYER_ID)) {
    map.addLayer({
      id: RAINVIEWER_LAYER_ID,
      type: 'raster',
      source: RAINVIEWER_SOURCE_ID,
      paint: {
        'raster-opacity': 0.55,
        'raster-resampling': 'linear',
      },
    })
  }

  map.setLayoutProperty(RAINVIEWER_LAYER_ID, 'visibility', isRadarVisible ? 'visible' : 'none')
}

export function MapView({
  isTerrainEnabled,
  isHillshadeVisible,
  isRadarPlaying,
  isRadarVisible,
  isSlopeOverlayVisible,
  isTrailsVisible,
  avalancheFeatures,
  investigationLocations,
  selectedInvestigationMountainId,
  terrainAnalysisCenter,
  isAvalancheOverlayVisible,
  selectedRadarFrameIndex,
  slopeAnalyzeRequestId,
  slopeOverlayStatus,
  slopeSession,
  slopeThresholdDegrees,
  isSnowfallVisible,
  snowfallHour,
  onRadarStatusChange,
  onMapLocationSelect,
  onInvestigationMountainSelect,
  onSlopeOverlayStatusChange,
  onSlopeSessionAction,
  onSnowfallStatusChange,
  onTrailsStatusChange,
}: MapViewProps) {
  const mapContainerRef = useRef<HTMLDivElement | null>(null)
  const mapRef = useRef<Map | null>(null)
  const [mapCenterLabel, setMapCenterLabel] = useState(() => {
    const center = maplibregl.LngLat.convert(defaultViewState.center)
    return formatCoordinateLabel(center.lat, center.lng)
  })
  const hillshadeVisibleRef = useRef(isHillshadeVisible)
  const radarFetchedAtRef = useRef<number | null>(null)
  const radarFramesRef = useRef<RadarFrame[]>([])
  const radarPlayingRef = useRef(isRadarPlaying)
  const radarRequestRef = useRef<Promise<RadarFrame[]> | null>(null)
  const radarRequestGateRef = useRef(createAsyncRequestGate())
  const radarVisibleRef = useRef(isRadarVisible)
  const selectedRadarFrameIndexRef = useRef(selectedRadarFrameIndex)
  const slopeOverlayDataRef = useRef<SlopeGridApiResponse | null>(null)
  const avalancheFeaturesRef = useRef(avalancheFeatures)
  const avalancheOverlayVisibleRef = useRef(isAvalancheOverlayVisible)
  const investigationLocationsRef = useRef(investigationLocations)
  const selectedInvestigationMountainIdRef = useRef(selectedInvestigationMountainId)
  const previousInvestigationLocationsRef = useRef(investigationLocations)
  const slopeOverlayVisibleRef = useRef(isSlopeOverlayVisible)
  const slopeSessionRef = useRef(slopeSession)
  const slopeThresholdRef = useRef(slopeThresholdDegrees)
  const terrainEnabledRef = useRef(isTerrainEnabled)
  const draftTerrainCenterRef = useRef<TerrainCenter | null>(null)
  const submittedTerrainCenterRef = useRef<TerrainCenter | null>(null)
  const slopeRequestSequenceRef = useRef(0)
  const slopeAbortControllerRef = useRef<AbortController | null>(null)
  const slopeErrorLabelRef = useRef<string | null>(null)
  const snowfallVisibleRef = useRef(isSnowfallVisible)
  const snowfallHourRef = useRef(snowfallHour)
  const snowfallGridRef = useRef<SnowfallGrid | null>(null)
  const snowfallAbortRef = useRef<AbortController | null>(null)
  const trailsAbortRef = useRef<AbortController | null>(null)
  const snowfallRequestGateRef = useRef(createAsyncRequestGate())
  const trailsRequestGateRef = useRef(createAsyncRequestGate())
  const snowfallTimerRef = useRef<ReturnType<typeof setTimeout> | null>(null)
  const trailsTimerRef = useRef<ReturnType<typeof setTimeout> | null>(null)
  const loadSnowfallRef = useRef<(force?: boolean) => Promise<void>>(async () => {})
  const trailsVisibleRef = useRef(isTrailsVisible)
  const trailsDataRef = useRef<TrailFeatureCollection | null>(null)
  const loadTrailsRef = useRef<(force?: boolean) => Promise<void>>(async () => {})
  const trailPopupRef = useRef<maplibregl.Popup | null>(null)

  const loadVisibleSnowfall = useCallback(async (force = false) => {
    const map = mapRef.current
    if (!map || !snowfallVisibleRef.current || !map.isStyleLoaded()) return
    const bounds = map.getBounds()
    const visibleBounds = { north: bounds.getNorth(), south: bounds.getSouth(), east: bounds.getEast(), west: bounds.getWest() }
    const cached = snowfallGridRef.current
    if (!force && cached && isSnowfallBoundsCovered(cached, visibleBounds)) {
      syncSnowfallOverlay(map, cached, true, snowfallHourRef.current)
      return
    }
    const sequence = snowfallRequestGateRef.current.next()
    snowfallAbortRef.current?.abort()
    const controller = new AbortController()
    snowfallAbortRef.current = controller
    onSnowfallStatusChange({ state: 'loading', label: 'Loading regional snowfall forecast…' })
    try {
      const grid = await fetchSnowfallGrid(visibleBounds, controller.signal)
      if (controller.signal.aborted || !snowfallRequestGateRef.current.isCurrent(sequence) || !snowfallVisibleRef.current) return
      snowfallGridRef.current = grid
      syncSnowfallOverlay(map, grid, true, snowfallHourRef.current)
      if (grid.metadata.usable_points === 0) {
        onSnowfallStatusChange({ state: 'empty', label: 'No usable hourly snowfall forecasts are available in this area.' })
      } else {
        onSnowfallStatusChange({ state: 'ready', resolutionKm: grid.metadata.effective_spacing_km, source: grid.metadata.source, model: grid.metadata.model, failedPoints: grid.metadata.failed_points_count })
      }
    } catch (error) {
      if (controller.signal.aborted || !snowfallRequestGateRef.current.isCurrent(sequence)) return
      const status = (error as Error & { status?: number }).status
      const isRateLimited = status === 429
      onSnowfallStatusChange({ state: isRateLimited ? 'rate-limited' : 'error', label: isRateLimited ? 'Forecast service rate limit reached. Try again shortly.' : (error instanceof Error ? error.message : 'Regional snowfall forecast is unavailable.') })
    }
  }, [onSnowfallStatusChange])

  const loadVisibleTrails = useCallback(async (force = false) => {
    const map = mapRef.current
    if (!map || !map.isStyleLoaded()) {
      return
    }

    if (!trailsVisibleRef.current) {
      syncTrailsOverlay(map, trailsDataRef.current, false)
      onTrailsStatusChange({ state: 'idle' })
      return
    }

    if (map.getZoom() < TRAILS_MIN_ZOOM) {
      trailsAbortRef.current?.abort()
      syncTrailsOverlay(map, trailsDataRef.current, false)
      trailPopupRef.current?.remove()
      onTrailsStatusChange({ state: 'zoomed-out', label: `Zoom in to ${TRAILS_MIN_ZOOM}+ to load hiking trails.` })
      return
    }

    const bounds = currentTrailsBounds(map)
    if (!force) {
      const cached = getCachedTrails(bounds)
      if (cached) {
        trailsDataRef.current = cached
        const stillVisible = trailsVisibleRef.current
        syncTrailsOverlay(map, cached, stillVisible)
        onTrailsStatusChange(stillVisible ? trailsStatusFromCollection(cached) : { state: 'idle' })
        return
      }
    }

    trailsAbortRef.current?.abort()
    const abortController = new AbortController()
    trailsAbortRef.current = abortController
    const requestId = trailsRequestGateRef.current.next()
    onTrailsStatusChange({ state: 'loading', label: 'Loading hiking trails from OpenStreetMap...' })

    try {
      const collection = await fetchTrails(bounds, abortController.signal)
      if (abortController.signal.aborted || !trailsRequestGateRef.current.isCurrent(requestId)) {
        return
      }
      cacheTrails(bounds, collection)
      trailsDataRef.current = collection
      const stillVisible = trailsVisibleRef.current
      syncTrailsOverlay(map, collection, stillVisible)
      onTrailsStatusChange(stillVisible ? trailsStatusFromCollection(collection) : { state: 'idle' })
    } catch (error) {
      if (abortController.signal.aborted || !trailsRequestGateRef.current.isCurrent(requestId)) {
        return
      }
      const stillVisible = trailsVisibleRef.current
      syncTrailsOverlay(map, trailsDataRef.current, stillVisible && Boolean(trailsDataRef.current))
      onTrailsStatusChange(stillVisible
        ? {
            state: 'error',
            label: error instanceof Error ? error.message : 'Hiking trails are unavailable right now.',
          }
        : { state: 'idle' })
    }
  }, [onTrailsStatusChange])

  useEffect(() => { trailsVisibleRef.current = isTrailsVisible }, [isTrailsVisible])
  useEffect(() => { loadTrailsRef.current = loadVisibleTrails }, [loadVisibleTrails])

  useEffect(() => {
    const handleSnapshotRequest = async (event: Event) => {
      const map = mapRef.current
      const detail = (event as CustomEvent<{
        requestId: string
        mountain: { latitude: number; longitude: number }
        slopeThresholdDegrees: number
      }>).detail
      if (!map || !detail) return

      const previousView = {
        center: map.getCenter(),
        zoom: map.getZoom(),
        bearing: map.getBearing(),
        pitch: map.getPitch(),
      }

      try {
        const center = { latitude: detail.mountain.latitude, longitude: detail.mountain.longitude }
        const bounds = buildSnapshotBounds(center)
        const container = map.getContainer()
        const padding = buildSnapshotPadding(container.clientWidth, container.clientHeight)
        const nextCamera = map.cameraForBounds(bounds, {
          padding,
          pitch: 45,
          bearing: map.getBearing(),
          maxZoom: 13.5,
        })
        if (nextCamera) {
          map.jumpTo(nextCamera)
        } else {
          map.easeTo({ center: [center.longitude, center.latitude], pitch: 45, duration: 0 })
        }
        if (trailsVisibleRef.current) {
          await loadVisibleTrails(true)
        }
        await waitForMapSnapshotReady(() => {
          const trailsReady = !trailsVisibleRef.current || map.getZoom() < TRAILS_MIN_ZOOM || trailsDataRef.current !== null
          const slopeReady = !slopeOverlayVisibleRef.current || slopeOverlayDataRef.current !== null
          return mapIsReadyForEmailSnapshot(map) && trailsReady && slopeReady
        })
        const snapshotDataUrl = await renderEmailSnapshot(map.getCanvas(), detail.slopeThresholdDegrees)
        window.dispatchEvent(new CustomEvent(EMAIL_SNAPSHOT_RESULT_EVENT, {
          detail: { requestId: detail.requestId, snapshotDataUrl },
        }))
      } catch (error) {
        window.dispatchEvent(new CustomEvent(EMAIL_SNAPSHOT_RESULT_EVENT, {
          detail: {
            requestId: detail.requestId,
            snapshotDataUrl: null,
            error: error instanceof Error ? error.message : 'Snapshot capture failed.',
          },
        }))
      } finally {
        map.easeTo({
          center: previousView.center,
          zoom: previousView.zoom,
          bearing: previousView.bearing,
          pitch: previousView.pitch,
          duration: 0,
        })
      }
    }

    window.addEventListener(EMAIL_SNAPSHOT_REQUEST_EVENT, handleSnapshotRequest as EventListener)
    return () => {
      window.removeEventListener(EMAIL_SNAPSHOT_REQUEST_EVENT, handleSnapshotRequest as EventListener)
    }
  }, [loadVisibleTrails])

  useEffect(() => { snowfallVisibleRef.current = isSnowfallVisible }, [isSnowfallVisible])
  useEffect(() => { snowfallHourRef.current = snowfallHour }, [snowfallHour])
  useEffect(() => { loadSnowfallRef.current = loadVisibleSnowfall }, [loadVisibleSnowfall])
  useEffect(() => {
    const map = mapRef.current
    if (!map?.isStyleLoaded()) return
    syncSnowfallOverlay(map, snowfallGridRef.current, isSnowfallVisible, snowfallHour)
  }, [isSnowfallVisible, snowfallHour])
  useEffect(() => {
    if (!isSnowfallVisible) {
      snowfallAbortRef.current?.abort()
      trailsAbortRef.current?.abort()
      snowfallRequestGateRef.current.invalidate()
      onSnowfallStatusChange({ state: 'idle' })
      return
    }
    void loadVisibleSnowfall()
  }, [isSnowfallVisible, loadVisibleSnowfall, onSnowfallStatusChange])

  const publishReadyStatus = useCallback(
    (frameIndex: number, playing: boolean) => {
      const radarFrames = radarFramesRef.current
      const selectedFrame = radarFrames[frameIndex]

      if (!selectedFrame) {
        return
      }

      onRadarStatusChange({
        attributionHref: selectedFrame.sourceAttributionHref,
        attributionLabel: selectedFrame.sourceAttribution,
        frames: toTimelineFrames(radarFrames),
        isPlaying: playing,
        label: 'Radar reflectivity',
        observedAtLabel: selectedFrame.observedAtLabel,
        selectedFrameIndex: frameIndex,
        state: 'ready',
      })
    },
    [onRadarStatusChange],
  )

  const updateDraftTerrainCenterFromMap = useCallback((map: Map): TerrainCenter => {
    const center = map.getCenter()
    const draftCenter = {
      latitude: center.lat,
      longitude: center.lng,
    }
    draftTerrainCenterRef.current = draftCenter
    return draftCenter
  }, [])

  const ensureDraftTerrainCenter = useCallback((): TerrainCenter | null => {
    const map = mapRef.current
    if (!map) {
      return null
    }

    return draftTerrainCenterRef.current ?? updateDraftTerrainCenterFromMap(map)
  }, [updateDraftTerrainCenterFromMap])

  const getDisplayedBoundaryCoordinates = useCallback((): Array<[number, number]> | null => {
    if (!isSlopeOverlayVisible) {
      return null
    }

    const center = slopeSessionRef.current.mode === 'loading'
      ? submittedTerrainCenterRef.current
      : ensureDraftTerrainCenter()

    if (!center) {
      return null
    }

    return buildTerrainAreaBoundaryCoordinates(center.latitude, center.longitude, ANALYSIS_AREA_WIDTH_M)
  }, [ensureDraftTerrainCenter, isSlopeOverlayVisible])

  const syncCurrentTerrainBoundary = useCallback(() => {
    const map = mapRef.current
    if (!map || !map.isStyleLoaded()) {
      return
    }

    syncTerrainAreaBoundary(map, getDisplayedBoundaryCoordinates(), isSlopeOverlayVisible)
  }, [getDisplayedBoundaryCoordinates, isSlopeOverlayVisible])

  const syncCurrentSlopeOverlay = useCallback((thresholdDegrees: number) => {
    const map = mapRef.current
    if (!map || !map.isStyleLoaded()) {
      return
    }

    syncSlopeOverlaySource(map, slopeOverlayDataRef.current, isSlopeOverlayVisible, thresholdDegrees)
  }, [isSlopeOverlayVisible])

  const publishSlopeOverlayStatus = useCallback(() => {
    if (!isSlopeOverlayVisible) {
      onSlopeOverlayStatusChange({
        state: 'idle',
        hasAnalysis: slopeOverlayDataRef.current !== null,
      })
      return
    }

    const activePayload = slopeOverlayDataRef.current
    const activeStatistics = activePayload ? calculateSlopeStatistics(activePayload, slopeThresholdRef.current) : null
    const mode = slopeSessionRef.current.mode
    const areaCenter = mode === 'loading' ? submittedTerrainCenterRef.current : ensureDraftTerrainCenter()
    const areaLabel = areaCenter
      ? formatTerrainAreaCenterLabel(areaCenter.latitude, areaCenter.longitude)
      : undefined

    if (mode === 'loading') {
      onSlopeOverlayStatusChange({
        areaLabel,
        coverageLabel: activePayload?.metadata.coverage_note,
        hasAnalysis: activePayload !== null,
        label: 'Calculating the current 5 km terrain area...',
        statistics: activeStatistics
          ? {
              averageSlopeDegrees: activeStatistics.averageSlopeDegrees,
              maxSlopeDegrees: activeStatistics.maxSlopeDegrees,
              requestedAreaKm2: activeStatistics.requestedAreaKm2,
              thresholdCoveragePercent: activeStatistics.thresholdCoveragePercent,
              thresholdTerrainAreaKm2: activeStatistics.thresholdTerrainAreaKm2,
              validAnalyzedAreaKm2: activeStatistics.validAnalyzedAreaKm2,
            }
          : undefined,
        state: 'loading',
      })
      return
    }

    if (slopeSessionRef.current.mode === 'locked') {
      slopeErrorLabelRef.current = null
    }

    if (slopeErrorLabelRef.current) {
      onSlopeOverlayStatusChange({
        areaLabel,
        coverageLabel: activePayload?.metadata.coverage_note,
        hasAnalysis: activePayload !== null,
        label: slopeErrorLabelRef.current,
        statistics: activeStatistics
          ? {
              averageSlopeDegrees: activeStatistics.averageSlopeDegrees,
              maxSlopeDegrees: activeStatistics.maxSlopeDegrees,
              requestedAreaKm2: activeStatistics.requestedAreaKm2,
              thresholdCoveragePercent: activeStatistics.thresholdCoveragePercent,
              thresholdTerrainAreaKm2: activeStatistics.thresholdTerrainAreaKm2,
              validAnalyzedAreaKm2: activeStatistics.validAnalyzedAreaKm2,
            }
          : undefined,
        state: 'error',
      })
      return
    }

    if (activePayload) {
      onSlopeOverlayStatusChange({
        areaLabel,
        coverageLabel: activePayload.metadata.coverage_note,
        hasAnalysis: true,
        label: `Terrain Slope >= ${Math.round(slopeThresholdRef.current)}°`,
        statistics: activeStatistics
          ? {
              averageSlopeDegrees: activeStatistics.averageSlopeDegrees,
              maxSlopeDegrees: activeStatistics.maxSlopeDegrees,
              requestedAreaKm2: activeStatistics.requestedAreaKm2,
              thresholdCoveragePercent: activeStatistics.thresholdCoveragePercent,
              thresholdTerrainAreaKm2: activeStatistics.thresholdTerrainAreaKm2,
              validAnalyzedAreaKm2: activeStatistics.validAnalyzedAreaKm2,
            }
          : undefined,
        state: 'ready',
      })
      return
    }

    onSlopeOverlayStatusChange({
      areaLabel,
      hasAnalysis: false,
      label: 'Pan or zoom, then calculate the current 5 km terrain area.',
      state: 'idle',
    })
  }, [ensureDraftTerrainCenter, isSlopeOverlayVisible, onSlopeOverlayStatusChange])

  const syncTerrainBoundaryRef = useRef(syncCurrentTerrainBoundary)
  const syncSlopeOverlayRef = useRef(syncCurrentSlopeOverlay)
  const publishSlopeOverlayStatusRef = useRef(publishSlopeOverlayStatus)

  useEffect(() => {
    syncTerrainBoundaryRef.current = syncCurrentTerrainBoundary
    syncSlopeOverlayRef.current = syncCurrentSlopeOverlay
    publishSlopeOverlayStatusRef.current = publishSlopeOverlayStatus
  }, [publishSlopeOverlayStatus, syncCurrentSlopeOverlay, syncCurrentTerrainBoundary])

  useEffect(() => {
    hillshadeVisibleRef.current = isHillshadeVisible
  }, [isHillshadeVisible])

  useEffect(() => {
    radarPlayingRef.current = isRadarPlaying
  }, [isRadarPlaying])

  useEffect(() => {
    radarVisibleRef.current = isRadarVisible
  }, [isRadarVisible])

  useEffect(() => {
    selectedRadarFrameIndexRef.current = selectedRadarFrameIndex
  }, [selectedRadarFrameIndex])

  useEffect(() => {
    slopeOverlayVisibleRef.current = isSlopeOverlayVisible
  }, [isSlopeOverlayVisible])

  useEffect(() => {
    slopeSessionRef.current = slopeSession
  }, [slopeSession])

  useEffect(() => {
    slopeThresholdRef.current = slopeThresholdDegrees
  }, [slopeThresholdDegrees])

  useEffect(() => {
    avalancheFeaturesRef.current = avalancheFeatures
    avalancheOverlayVisibleRef.current = isAvalancheOverlayVisible
    const map = mapRef.current
    if (map?.isStyleLoaded()) {
      syncAvalancheOverlay(map, avalancheFeatures, isAvalancheOverlayVisible)
    }
  }, [avalancheFeatures, isAvalancheOverlayVisible])

  useEffect(() => {
    const locationsChanged = previousInvestigationLocationsRef.current !== investigationLocations
    previousInvestigationLocationsRef.current = investigationLocations
    investigationLocationsRef.current = investigationLocations
    selectedInvestigationMountainIdRef.current = selectedInvestigationMountainId
    const map = mapRef.current
    if (!map?.isStyleLoaded()) return

    syncInvestigationOverlay(map, investigationLocations, selectedInvestigationMountainId)
    if (locationsChanged) {
      focusInvestigationLocations(map, investigationLocations)
      return
    }
    if (selectedInvestigationMountainId) {
      const location = investigationLocations.find((item) => item.mountain_id === selectedInvestigationMountainId)
      if (location) {
        map.easeTo({
          center: [location.longitude, location.latitude],
          zoom: Math.min(11, Math.max(9.5, map.getZoom())),
          duration: 750,
        })
      }
    }
  }, [investigationLocations, selectedInvestigationMountainId])

  useEffect(() => {
    terrainEnabledRef.current = isTerrainEnabled
  }, [isTerrainEnabled])

  useEffect(() => {
    if (!mapContainerRef.current || mapRef.current) {
      return
    }

    const map = new maplibregl.Map({
      container: mapContainerRef.current,
      style: basemapStyleUrl,
      center: defaultViewState.center,
      zoom: defaultViewState.zoom,
      pitch: defaultViewState.pitch,
      bearing: defaultViewState.bearing,
      minZoom: 5.5,
      maxZoom: 15,
      maxPitch: 85,
      hash: true,
      cooperativeGestures: true,
      attributionControl: false,
      canvasContextAttributes: { preserveDrawingBuffer: true },
    })

    map.addControl(new maplibregl.NavigationControl({ showCompass: true }), 'top-right')
    map.addControl(new maplibregl.AttributionControl({ compact: false }), 'bottom-right')

    const handleMoveEnd = () => {
      trailPopupRef.current?.remove()
      if (snowfallVisibleRef.current) {
        if (snowfallTimerRef.current) clearTimeout(snowfallTimerRef.current)
        snowfallTimerRef.current = setTimeout(() => { void loadSnowfallRef.current() }, 250)
      }
      if (trailsVisibleRef.current) {
        if (trailsTimerRef.current) clearTimeout(trailsTimerRef.current)
        trailsTimerRef.current = setTimeout(() => { void loadTrailsRef.current() }, TRAILS_DEBOUNCE_MS)
      }
      if (!slopeOverlayVisibleRef.current) {
        return
      }

      const mode = slopeSessionRef.current.mode
      if (!isLiveTerrainAreaPreviewMode(mode)) {
        return
      }

      slopeErrorLabelRef.current = null
      updateDraftTerrainCenterFromMap(map)
      syncTerrainBoundaryRef.current()
      publishSlopeOverlayStatusRef.current()
    }

    const handleMove = () => {
      if (!slopeOverlayVisibleRef.current) {
        return
      }

      const mode = slopeSessionRef.current.mode
      if (!isLiveTerrainAreaPreviewMode(mode)) {
        return
      }

      updateDraftTerrainCenterFromMap(map)
      syncTerrainBoundaryRef.current()
    }

    const handleMapClick = (event: maplibregl.MapMouseEvent) => {
      const trailLayers = [TRAILS_LAYER_ID, TRAILS_LABEL_LAYER_ID].filter((layerId) => map.getLayer(layerId))
      const trailFeatures = trailLayers.length
        ? map.queryRenderedFeatures(event.point, { layers: trailLayers })
        : []
      const trailName = trailFeatures[0]?.properties?.name
      if (typeof trailName === 'string' && trailName.trim().length > 0) {
        event.preventDefault()
        trailPopupRef.current?.remove()
        trailPopupRef.current = new maplibregl.Popup({ closeButton: false, offset: 12 })
          .setLngLat(event.lngLat)
          .setText(trailName)
          .addTo(map)
        return
      }

      const markerLayers = [INVESTIGATION_CIRCLE_LAYER_ID, INVESTIGATION_LABEL_LAYER_ID]
        .filter((layerId) => map.getLayer(layerId))
      const markerFeatures = markerLayers.length
        ? map.queryRenderedFeatures(event.point, { layers: markerLayers })
        : []
      const markerId = markerFeatures[0]?.properties?.mountain_id
      if (typeof markerId === 'string') {
        event.preventDefault()
        onInvestigationMountainSelect(markerId)
        return
      }
      onMapLocationSelect({
        latitude: event.lngLat.lat,
        longitude: event.lngLat.lng,
      })
    }

    map.once('load', () => {
      ensureCustomTerrainLayers(map)
      applyBasemapTuning(map)
      syncHillshade(map, hillshadeVisibleRef.current)
      syncTerrainMode(map, terrainEnabledRef.current)
      syncRadarLayer(map, null, false)
      syncAvalancheOverlay(map, avalancheFeaturesRef.current, avalancheOverlayVisibleRef.current)
      syncInvestigationOverlay(
        map,
        investigationLocationsRef.current,
        selectedInvestigationMountainIdRef.current,
      )
      focusInvestigationLocations(map, investigationLocationsRef.current)
      draftTerrainCenterRef.current = updateDraftTerrainCenterFromMap(map)
      setMapCenterLabel(formatCoordinateLabel(map.getCenter().lat, map.getCenter().lng))
      syncTerrainBoundaryRef.current()
      syncSlopeOverlayRef.current(slopeThresholdRef.current)
      publishSlopeOverlayStatusRef.current()
      if (snowfallVisibleRef.current) void loadSnowfallRef.current()
      if (trailsVisibleRef.current) void loadTrailsRef.current()
    })

    map.on('move', handleMove)
    map.on('moveend', handleMoveEnd)
    map.on('click', handleMapClick)
    mapRef.current = map

    const resizeObserver = new ResizeObserver(() => {
      map.resize()
    })

    resizeObserver.observe(mapContainerRef.current)

    return () => {
      resizeObserver.disconnect()
      map.off('move', handleMove)
      map.off('moveend', handleMoveEnd)
      map.off('click', handleMapClick)
      slopeAbortControllerRef.current?.abort()
      snowfallAbortRef.current?.abort()
      trailsAbortRef.current?.abort()
      if (snowfallTimerRef.current) clearTimeout(snowfallTimerRef.current)
      if (trailsTimerRef.current) clearTimeout(trailsTimerRef.current)
      trailPopupRef.current?.remove()
      map.remove()
      mapRef.current = null
    }
  }, [onMapLocationSelect, onInvestigationMountainSelect, updateDraftTerrainCenterFromMap])

  useEffect(() => {
    const map = mapRef.current

    if (!isSlopeOverlayVisible) {
      slopeAbortControllerRef.current?.abort()
      slopeOverlayDataRef.current = null
      submittedTerrainCenterRef.current = null
      draftTerrainCenterRef.current = null
      slopeErrorLabelRef.current = null

      if (map && map.isStyleLoaded()) {
        syncCurrentSlopeOverlay(slopeThresholdRef.current)
        syncCurrentTerrainBoundary()
      }
      return
    }

    if (!map || !map.isStyleLoaded()) {
      return
    }

    draftTerrainCenterRef.current = updateDraftTerrainCenterFromMap(map)
  }, [isSlopeOverlayVisible, syncCurrentSlopeOverlay, syncCurrentTerrainBoundary, updateDraftTerrainCenterFromMap])

  useEffect(() => {
    const map = mapRef.current

    if (!map || !map.isStyleLoaded()) {
      return
    }

    if (!isTrailsVisible) {
      trailPopupRef.current?.remove()
      syncTrailsOverlay(map, trailsDataRef.current, false)
      onTrailsStatusChange({ state: 'idle' })
      return
    }

    void loadVisibleTrails()
  }, [isTrailsVisible, loadVisibleTrails, onTrailsStatusChange])

  useEffect(() => {
    const map = mapRef.current

    if (!map || !map.isStyleLoaded()) {
      return
    }

    syncHillshade(map, isHillshadeVisible)
  }, [isHillshadeVisible])

  useEffect(() => {
    const map = mapRef.current

    if (!map || !map.isStyleLoaded()) {
      return
    }

    syncTerrainMode(map, isTerrainEnabled)
  }, [isTerrainEnabled])

  useEffect(() => {
    const map = mapRef.current

    if (!map || !map.isStyleLoaded()) {
      return
    }

    if (isSlopeOverlayVisible && isLiveTerrainAreaPreviewMode(slopeSession.mode)) {
      draftTerrainCenterRef.current = updateDraftTerrainCenterFromMap(map)
    } else if (isSlopeOverlayVisible && !draftTerrainCenterRef.current) {
      draftTerrainCenterRef.current = updateDraftTerrainCenterFromMap(map)
    }

    syncCurrentTerrainBoundary()
    syncCurrentSlopeOverlay(slopeThresholdDegrees)
    publishSlopeOverlayStatus()
  }, [
    isSlopeOverlayVisible,
  isTrailsVisible,
    publishSlopeOverlayStatus,
    slopeSession,
    slopeThresholdDegrees,
    syncCurrentSlopeOverlay,
    syncCurrentTerrainBoundary,
    updateDraftTerrainCenterFromMap,
  ])

  useEffect(() => {
    if (slopeAnalyzeRequestId <= 0 || !isSlopeOverlayVisible) {
      return
    }

    const center = terrainAnalysisCenter ?? ensureDraftTerrainCenter()
    if (!center) {
      return
    }

    if (terrainAnalysisCenter) {
      const previousCenter = submittedTerrainCenterRef.current
      if (!previousCenter || previousCenter.latitude !== center.latitude || previousCenter.longitude !== center.longitude) {
        slopeOverlayDataRef.current = null
      }
      draftTerrainCenterRef.current = center
      submittedTerrainCenterRef.current = center
      mapRef.current?.easeTo({ center: [center.longitude, center.latitude], zoom: Math.max(mapRef.current.getZoom(), 9.5), duration: 500 })
    }

    slopeErrorLabelRef.current = null
    submittedTerrainCenterRef.current = center
    slopeRequestSequenceRef.current += 1
    const requestSequence = slopeRequestSequenceRef.current

    slopeAbortControllerRef.current?.abort()
    const abortController = new AbortController()
    slopeAbortControllerRef.current = abortController

    syncCurrentTerrainBoundary()
    publishSlopeOverlayStatus()

    void fetchTerrainSlopeGrid(center, abortController.signal)
      .then((payload) => {
        if (abortController.signal.aborted || requestSequence !== slopeRequestSequenceRef.current) {
          return
        }

        if (!hasSlopeGridCoverage(payload)) {
          throw new Error('No terrain coverage is available for the selected 5 km analysis area.')
        }

        slopeOverlayDataRef.current = payload
        slopeErrorLabelRef.current = null
        submittedTerrainCenterRef.current = {
          latitude: payload.metadata.center_latitude,
          longitude: payload.metadata.center_longitude,
        }
        draftTerrainCenterRef.current = submittedTerrainCenterRef.current

        syncCurrentSlopeOverlay(slopeThresholdRef.current)
        syncCurrentTerrainBoundary()
        onSlopeSessionAction('analysis-succeeded')
        const statistics = calculateSlopeStatistics(payload, slopeThresholdRef.current)
        onSlopeOverlayStatusChange({
          areaLabel: formatTerrainAreaCenterLabel(payload.metadata.center_latitude, payload.metadata.center_longitude),
          coverageLabel: payload.metadata.coverage_note,
          hasAnalysis: true,
          label: `Terrain Slope >= ${Math.round(slopeThresholdRef.current)}°`,
          statistics: statistics
            ? {
                averageSlopeDegrees: statistics.averageSlopeDegrees,
                maxSlopeDegrees: statistics.maxSlopeDegrees,
                requestedAreaKm2: statistics.requestedAreaKm2,
                thresholdCoveragePercent: statistics.thresholdCoveragePercent,
                thresholdTerrainAreaKm2: statistics.thresholdTerrainAreaKm2,
                validAnalyzedAreaKm2: statistics.validAnalyzedAreaKm2,
              }
            : undefined,
          state: 'ready',
        })
      })
      .catch((error: unknown) => {
        if (abortController.signal.aborted || requestSequence !== slopeRequestSequenceRef.current) {
          return
        }

        slopeErrorLabelRef.current = error instanceof Error
          ? error.message
          : 'Terrain analysis is temporarily unavailable.'
        syncCurrentSlopeOverlay(slopeThresholdRef.current)
        syncCurrentTerrainBoundary()
        onSlopeSessionAction('analysis-failed')
        publishSlopeOverlayStatus()
      })

    return () => {
      abortController.abort()
    }
  }, [
    ensureDraftTerrainCenter,
    isSlopeOverlayVisible,
  isTrailsVisible,
    onSlopeOverlayStatusChange,
    onSlopeSessionAction,
    publishSlopeOverlayStatus,
    slopeAnalyzeRequestId,
    terrainAnalysisCenter,
    syncCurrentSlopeOverlay,
    syncCurrentTerrainBoundary,
  ])

  useEffect(() => {
    const map = mapRef.current

    if (!isRadarVisible) {
      radarRequestGateRef.current.invalidate()
      if (map?.isStyleLoaded()) syncRadarLayer(map, null, false)
      onRadarStatusChange({ isPlaying: false, state: 'idle' })
      return
    }

    if (!map || !map.isStyleLoaded()) return

    const now = Date.now()
    if (
      radarFramesRef.current.length > 0 &&
      radarFetchedAtRef.current !== null &&
      now - radarFetchedAtRef.current < RAINVIEWER_CACHE_TTL_MS
    ) {
      const nextFrameIndex = clampFrameIndex(
        selectedRadarFrameIndexRef.current,
        radarFramesRef.current.length,
      )
      syncRadarLayer(map, radarFramesRef.current[nextFrameIndex], true)
      publishReadyStatus(nextFrameIndex, radarPlayingRef.current)
      return
    }

    onRadarStatusChange({ isPlaying: radarPlayingRef.current, state: 'loading' })

    if (!radarRequestRef.current) {
      radarRequestRef.current = fetch(RAINVIEWER_METADATA_URL)
        .then((response) => {
          if (!response.ok) {
            throw new Error(`RainViewer metadata request failed with HTTP ${response.status}.`)
          }

          return response.json() as Promise<RainViewerApiResponse>
        })
        .then((payload) => extractRadarFrames(payload))
        .finally(() => {
          radarRequestRef.current = null
        })
    }

    const requestId = radarRequestGateRef.current.next()
    void radarRequestRef.current
      .then((radarFrames) => {
        if (!radarRequestGateRef.current.isCurrent(requestId) || !radarVisibleRef.current) return
        if (!mapRef.current || !mapRef.current.isStyleLoaded()) {
          return
        }

        if (radarFrames.length === 0) {
          radarFramesRef.current = []
          radarFetchedAtRef.current = Date.now()
          syncRadarLayer(mapRef.current, null, false)
          onRadarStatusChange(
            radarVisibleRef.current
              ? {
                  isPlaying: false,
                  label: 'RainViewer did not return observed radar frames.',
                  state: 'unavailable',
                }
              : { isPlaying: false, state: 'idle' },
          )
          return
        }

        const hadRadarFrames = radarFramesRef.current.length > 0
        radarFramesRef.current = radarFrames
        radarFetchedAtRef.current = Date.now()

        const nextFrameIndex = hadRadarFrames
          ? clampFrameIndex(selectedRadarFrameIndexRef.current, radarFrames.length)
          : radarFrames.length - 1

        selectedRadarFrameIndexRef.current = nextFrameIndex
        syncRadarLayer(mapRef.current, radarFrames[nextFrameIndex], radarVisibleRef.current)
        onRadarStatusChange(
          radarVisibleRef.current
            ? {
                attributionHref: radarFrames[nextFrameIndex].sourceAttributionHref,
                attributionLabel: radarFrames[nextFrameIndex].sourceAttribution,
                frames: toTimelineFrames(radarFrames),
                isPlaying: radarPlayingRef.current,
                label: 'Radar reflectivity',
                observedAtLabel: radarFrames[nextFrameIndex].observedAtLabel,
                selectedFrameIndex: nextFrameIndex,
                state: 'ready',
              }
            : { isPlaying: false, state: 'idle' },
        )
      })
      .catch(() => {
        if (!radarRequestGateRef.current.isCurrent(requestId) || !radarVisibleRef.current) return
        if (!mapRef.current) {
          return
        }

        syncRadarLayer(mapRef.current, null, false)
        onRadarStatusChange(
          radarVisibleRef.current
            ? {
                isPlaying: false,
                label: 'RainViewer radar is temporarily unavailable.',
                state: 'error',
              }
            : { isPlaying: false, state: 'idle' },
        )
      })
  }, [isRadarVisible, onRadarStatusChange, publishReadyStatus])

  useEffect(() => {
    const map = mapRef.current
    const radarFrames = radarFramesRef.current

    if (!map || !map.isStyleLoaded() || !isRadarVisible || radarFrames.length === 0) {
      return
    }

    const nextFrameIndex = clampFrameIndex(selectedRadarFrameIndex, radarFrames.length)
    selectedRadarFrameIndexRef.current = nextFrameIndex
    syncRadarLayer(map, radarFrames[nextFrameIndex], true)
    publishReadyStatus(nextFrameIndex, isRadarPlaying)
  }, [isRadarPlaying, isRadarVisible, publishReadyStatus, selectedRadarFrameIndex])

  useEffect(() => {
    if (!isRadarVisible || !isRadarPlaying || radarFramesRef.current.length < 2) {
      return
    }

    const intervalId = window.setInterval(() => {
      const radarFrames = radarFramesRef.current
      const map = mapRef.current

      if (
        !map ||
        !map.isStyleLoaded() ||
        !radarPlayingRef.current ||
        !radarVisibleRef.current ||
        radarFrames.length < 2
      ) {
        return
      }

      const currentFrameIndex = clampFrameIndex(selectedRadarFrameIndexRef.current, radarFrames.length)
      const nextFrameIndex = currentFrameIndex >= radarFrames.length - 1 ? 0 : currentFrameIndex + 1

      selectedRadarFrameIndexRef.current = nextFrameIndex
      syncRadarLayer(map, radarFrames[nextFrameIndex], true)
      publishReadyStatus(nextFrameIndex, true)
    }, RAINVIEWER_ANIMATION_INTERVAL_MS)

    return () => {
      window.clearInterval(intervalId)
    }
  }, [isRadarPlaying, isRadarVisible, publishReadyStatus])

  const focusSummary = buildMapFocusSummary(
    investigationLocations,
    selectedInvestigationMountainId,
    terrainAnalysisCenter,
    mapCenterLabel,
  )
  const activeOverlayLabels = [
    isTerrainEnabled ? '3D' : null,
    isHillshadeVisible ? 'Hillshade' : null,
    isTrailsVisible ? 'Trails' : null,
    isSlopeOverlayVisible ? `Slope ≥ ${Math.round(slopeThresholdDegrees)}°` : null,
    isAvalancheOverlayVisible ? 'Avalanche' : null,
    isRadarVisible ? 'Radar' : null,
    isSnowfallVisible ? 'Snowfall' : null,
  ].filter((value): value is string => Boolean(value))

  return (
    <section className="map-shell" aria-label="SnowScout terrain map">
      <div className="map-overlay-card">
        <strong>{focusSummary.title}</strong>
        <span>{focusSummary.detail}</span>
        <span>Use right-drag or the compass to rotate the map.</span>
        {activeOverlayLabels.length ? <div className="map-overlay-badges">{activeOverlayLabels.map((label) => <span key={label} className="map-overlay-badge">{label}</span>)}</div> : null}
        {isSlopeOverlayVisible ? (
          <span>
            {slopeSession.mode === 'locked'
              ? `Terrain slope analysis centered on the active area · slopes ≥ ${Math.round(slopeThresholdDegrees)}°`
              : 'Terrain slope preview stays centered while you pan and zoom.'}
          </span>
        ) : null}
        {isSlopeOverlayVisible && slopeOverlayStatus.areaLabel ? <span>{slopeOverlayStatus.areaLabel}</span> : null}
      </div>
      <a
        className="map-provider-logo"
        href="https://www.maptoolkit.org/"
        target="_blank"
        rel="noreferrer"
        aria-label="Maptoolkit"
      >
        <img
          src="https://www.maptoolkit.org/assets/maptoolkit-attribution.png"
          alt="Maptoolkit"
        />
      </a>
      <div ref={mapContainerRef} className="map-canvas" />
    </section>
  )
}



