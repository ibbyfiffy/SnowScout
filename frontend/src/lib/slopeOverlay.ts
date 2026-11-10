export type SlopeGridApiResponse = {
  aspect_degrees: Array<Array<number | null>>
  boundary_coordinates: Array<[number, number]>
  bounds: {
    west: number
    south: number
    east: number
    north: number
  }
  elevation_m: Array<Array<number | null>>
  image_coordinates: [[number, number], [number, number], [number, number], [number, number]]
  metadata: {
    center_latitude: number
    center_longitude: number
    columns: number
    coverage_note: string
    experimental_note: string
    height_m: number
    map_crs: string
    nodata_value: null
    requested_resolution_m: number
    resolution_m: number
    rows: number
    source: string
    source_crs: string
    source_url: string
    source_zoom: number
    study_area_name: string
    width_m: number
  }
  slope_degrees: Array<Array<number | null>>
  type: 'SlopeGrid'
}

export type SlopeStatistics = {
  averageSlopeDegrees: number
  maxSlopeDegrees: number
  requestedAreaKm2: number
  thresholdCoveragePercent: number
  thresholdTerrainAreaKm2: number
  validAnalyzedAreaKm2: number
  validSampleCount: number
}

function clampSlopeThresholdDegrees(thresholdDegrees: number): number {
  return Math.max(0, Math.min(60, Math.round(thresholdDegrees)))
}

export function calculateSlopeStatistics(
  payload: SlopeGridApiResponse,
  thresholdDegrees: number,
): SlopeStatistics | null {
  const threshold = clampSlopeThresholdDegrees(thresholdDegrees)
  const { columns, height_m, resolution_m, rows, width_m } = payload.metadata

  let slopeSum = 0
  let maxSlopeDegrees = Number.NEGATIVE_INFINITY
  let validSampleCount = 0
  let thresholdSampleCount = 0

  for (let rowIndex = 0; rowIndex < rows; rowIndex += 1) {
    const slopeRow = payload.slope_degrees[rowIndex] ?? []
    for (let columnIndex = 0; columnIndex < columns; columnIndex += 1) {
      const slopeDegrees = slopeRow[columnIndex]
      if (typeof slopeDegrees !== 'number') {
        continue
      }

      validSampleCount += 1
      slopeSum += slopeDegrees
      maxSlopeDegrees = Math.max(maxSlopeDegrees, slopeDegrees)
      if (slopeDegrees >= threshold) {
        thresholdSampleCount += 1
      }
    }
  }

  if (validSampleCount === 0) {
    return null
  }

  const cellAreaKm2 = (resolution_m * resolution_m) / 1_000_000
  const validAnalyzedAreaKm2 = validSampleCount * cellAreaKm2
  const thresholdTerrainAreaKm2 = thresholdSampleCount * cellAreaKm2

  return {
    averageSlopeDegrees: slopeSum / validSampleCount,
    maxSlopeDegrees,
    requestedAreaKm2: (width_m * height_m) / 1_000_000,
    thresholdCoveragePercent: (thresholdSampleCount / validSampleCount) * 100,
    thresholdTerrainAreaKm2,
    validAnalyzedAreaKm2,
    validSampleCount,
  }
}

export function buildSlopeOverlayPixelData(
  payload: SlopeGridApiResponse,
  thresholdDegrees: number,
): Uint8ClampedArray {
  const threshold = clampSlopeThresholdDegrees(thresholdDegrees)
  const { columns, rows } = payload.metadata
  const pixelData = new Uint8ClampedArray(rows * columns * 4)

  for (let rowIndex = 0; rowIndex < rows; rowIndex += 1) {
    const slopeRow = payload.slope_degrees[rowIndex] ?? []
    for (let columnIndex = 0; columnIndex < columns; columnIndex += 1) {
      const pixelIndex = ((rowIndex * columns) + columnIndex) * 4
      const slopeDegrees = slopeRow[columnIndex]

      if (typeof slopeDegrees !== 'number' || slopeDegrees < threshold) {
        pixelData[pixelIndex] = 0
        pixelData[pixelIndex + 1] = 0
        pixelData[pixelIndex + 2] = 0
        pixelData[pixelIndex + 3] = 0
        continue
      }

      pixelData[pixelIndex] = 255
      pixelData[pixelIndex + 1] = 0
      pixelData[pixelIndex + 2] = 0
      pixelData[pixelIndex + 3] = 128
    }
  }

  return pixelData
}

