import { useEffect, useRef } from 'react'
import maplibregl, { type Map } from 'maplibre-gl'
import { defaultViewState, mapStyle, threeDViewState } from '../config/map'

type MapViewProps = {
  isTerrainEnabled: boolean
  isHillshadeVisible: boolean
  pitch: number
}

export function MapView({
  isTerrainEnabled,
  isHillshadeVisible,
  pitch,
}: MapViewProps) {
  const mapContainerRef = useRef<HTMLDivElement | null>(null)
  const mapRef = useRef<Map | null>(null)

  useEffect(() => {
    if (!mapContainerRef.current || mapRef.current) {
      return
    }

    const map = new maplibregl.Map({
      container: mapContainerRef.current,
      style: mapStyle,
      center: defaultViewState.center,
      zoom: defaultViewState.zoom,
      pitch: defaultViewState.pitch,
      bearing: defaultViewState.bearing,
      minZoom: 5.5,
      maxZoom: 15,
      maxPitch: 85,
      hash: true,
      cooperativeGestures: true,
    })

    map.addControl(new maplibregl.NavigationControl({ showCompass: true }), 'top-right')
    map.addControl(
      new maplibregl.AttributionControl({ compact: false }),
      'bottom-right',
    )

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

    if (!map) {
      return
    }

    const applyHillshade = () => {
      if (!map.getLayer('terrain-hillshade')) {
        return
      }

      map.setLayoutProperty(
        'terrain-hillshade',
        'visibility',
        isHillshadeVisible ? 'visible' : 'none',
      )
    }

    if (map.isStyleLoaded()) {
      applyHillshade()
      return
    }

    map.once('load', applyHillshade)
  }, [isHillshadeVisible])

  useEffect(() => {
    const map = mapRef.current

    if (!map) {
      return
    }

    const applyTerrain = () => {
      if (isTerrainEnabled) {
        map.setTerrain({ source: 'terrain-dem', exaggeration: 1.2 })
        map.easeTo({
          bearing: threeDViewState.bearing,
          pitch,
          duration: 900,
        })
        return
      }

      map.setTerrain(null)
      map.easeTo({
        bearing: defaultViewState.bearing,
        pitch: defaultViewState.pitch,
        duration: 900,
      })
    }

    if (map.isStyleLoaded()) {
      applyTerrain()
      return
    }

    map.once('load', applyTerrain)
  }, [isTerrainEnabled, pitch])

  return (
    <section className="map-shell" aria-label="SnowScout terrain map">
      <div className="map-overlay-card">
        <strong>Vermont focus</strong>
        <span>Use right-drag or the compass to rotate, and the panel to pitch into terrain.</span>
      </div>
      <div ref={mapContainerRef} className="map-canvas" />
    </section>
  )
}
