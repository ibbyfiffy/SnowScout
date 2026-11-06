import { useCallback, useEffect, useRef } from 'react'
import maplibregl, { type Map } from 'maplibre-gl'
import type { RadarStatus, RadarTimelineFrame } from './ControlPanel'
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
  selectedRadarFrameIndex: number
  onRadarStatusChange: (status: RadarStatus) => void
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
  selectedRadarFrameIndex,
  onRadarStatusChange,
}: MapViewProps) {
  const mapContainerRef = useRef<HTMLDivElement | null>(null)
  const mapRef = useRef<Map | null>(null)
  const hillshadeVisibleRef = useRef(isHillshadeVisible)
  const radarFetchedAtRef = useRef<number | null>(null)
  const radarFramesRef = useRef<RadarFrame[]>([])
  const radarPlayingRef = useRef(isRadarPlaying)
  const radarRequestRef = useRef<Promise<RadarFrame[]> | null>(null)
  const radarVisibleRef = useRef(isRadarVisible)
  const selectedRadarFrameIndexRef = useRef(selectedRadarFrameIndex)
  const terrainEnabledRef = useRef(isTerrainEnabled)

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
    })

    map.addControl(new maplibregl.NavigationControl({ showCompass: true }), 'top-right')
    map.addControl(
      new maplibregl.AttributionControl({ compact: false }),
      'bottom-right',
    )

    map.once('load', () => {
      ensureCustomTerrainLayers(map)
      applyBasemapTuning(map)
      syncHillshade(map, hillshadeVisibleRef.current)
      syncTerrainMode(map, terrainEnabledRef.current)
      syncRadarLayer(map, null, false)
    })

    mapRef.current = map

    const resizeObserver = new ResizeObserver(() => {
      map.resize()
    })

    resizeObserver.observe(mapContainerRef.current)

    return () => {
      resizeObserver.disconnect()
      map.remove()
      mapRef.current = null
    }
  }, [])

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

    if (!isRadarVisible) {
      syncRadarLayer(map, null, false)
      onRadarStatusChange({ isPlaying: false, state: 'idle' })
      return
    }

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

    void radarRequestRef.current
      .then((radarFrames) => {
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
  }, [isRadarPlaying, isRadarVisible, onRadarStatusChange, publishReadyStatus, selectedRadarFrameIndex])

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
  }, [isRadarPlaying, isRadarVisible, onRadarStatusChange, publishReadyStatus])

  return (
    <section className="map-shell" aria-label="SnowScout terrain map">
      <div className="map-overlay-card">
        <strong>Vermont focus</strong>
        <span>Use right-drag or the compass to rotate the map.</span>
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
