import { buildSlopeOverlayPixelData, type SlopeGridApiResponse } from './slopeOverlay.ts'

export const SLOPE_OVERLAY_LAYER_ID = 'terrain-steepness-overlay-layer'
export const SLOPE_OVERLAY_SOURCE_ID = 'terrain-steepness-overlay-source'

export type SlopeOverlayImageSourceLike = {
  updateImage: (options: {
    coordinates: [[number, number], [number, number], [number, number], [number, number]]
    url: string
  }) => void
}

export type SlopeOverlayMapLike = {
  addLayer: (layer: {
    id: string
    paint: Record<string, number | string>
    source: string
    type: 'raster'
  }, beforeLayerId?: string) => void
  addSource: (sourceId: string, source: {
    coordinates: [[number, number], [number, number], [number, number], [number, number]]
    type: 'image'
    url: string
  }) => void
  getLayer: (layerId: string) => unknown
  getSource: (sourceId: string) => unknown
  getStyle: () => {
    layers?: Array<{ id: string; type?: string }>
  }
  setLayoutProperty: (layerId: string, propertyName: string, value: string) => void
  triggerRepaint: () => void
}

export function buildSlopeOverlayImageUrl(payload: SlopeGridApiResponse, thresholdDegrees: number): string {
  const canvas = document.createElement('canvas')
  canvas.width = payload.metadata.columns
  canvas.height = payload.metadata.rows

  const context = canvas.getContext('2d')
  if (!context) {
    throw new Error('Canvas 2D context is unavailable for the slope overlay.')
  }

  const pixelData = buildSlopeOverlayPixelData(payload, thresholdDegrees)
  const imageData = new ImageData(Uint8ClampedArray.from(pixelData), payload.metadata.columns, payload.metadata.rows)
  context.putImageData(imageData, 0, 0)

  return canvas.toDataURL('image/png')
}

export function syncSlopeOverlaySource(
  map: SlopeOverlayMapLike,
  slopePayload: SlopeGridApiResponse | null,
  isVisible: boolean,
  thresholdDegrees: number,
  imageUrlBuilder: (payload: SlopeGridApiResponse, thresholdDegrees: number) => string = buildSlopeOverlayImageUrl,
) {
  if (!slopePayload || !isVisible) {
    if (map.getLayer(SLOPE_OVERLAY_LAYER_ID)) {
      map.setLayoutProperty(SLOPE_OVERLAY_LAYER_ID, 'visibility', 'none')
    }
    return
  }

  const imageUrl = imageUrlBuilder(slopePayload, thresholdDegrees)
  const coordinates = slopePayload.image_coordinates
  const existingSource = map.getSource(SLOPE_OVERLAY_SOURCE_ID)

  if (existingSource && typeof existingSource === 'object' && 'updateImage' in existingSource) {
    ;(existingSource as SlopeOverlayImageSourceLike).updateImage({
      url: imageUrl,
      coordinates,
    })
  } else {
    map.addSource(SLOPE_OVERLAY_SOURCE_ID, {
      type: 'image',
      url: imageUrl,
      coordinates,
    })
  }

  map.triggerRepaint()

  if (!map.getLayer(SLOPE_OVERLAY_LAYER_ID)) {
    const firstSymbolLayer = map.getStyle().layers?.find((layer) => layer.type === 'symbol')
    map.addLayer(
      {
        id: SLOPE_OVERLAY_LAYER_ID,
        type: 'raster',
        source: SLOPE_OVERLAY_SOURCE_ID,
        paint: {
          'raster-opacity': 1,
          'raster-resampling': 'nearest',
        },
      },
      firstSymbolLayer?.id,
    )
  }

  map.setLayoutProperty(SLOPE_OVERLAY_LAYER_ID, 'visibility', 'visible')
}
