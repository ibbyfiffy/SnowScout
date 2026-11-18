export type SnowfallGrid = {
  metadata: {
    sampled_bounds: { north: number; south: number; east: number; west: number }
    rows: number
    columns: number
    effective_spacing_km: number
    successful_points: number
    usable_points: number
    failed_points_count: number
    failed_points: Array<{ status_code: number }>
    source: string
    source_url: string
    model: string | null
  }
  samples: Array<{ row: number; column: number; hourly_times: Array<string | null>; hourly_snowfall_inches: Array<number | null> }>
}

export const SNOWFALL_RAMP = [
  { value: 0, color: '#80C6F5', alpha: 0, label: '0 in' },
  { value: 3, color: '#80C6F5', alpha: 155, label: '3 in' },
  { value: 6, color: '#438CDD', alpha: 170, label: '6 in' },
  { value: 9, color: '#7157C9', alpha: 185, label: '9 in' },
  { value: 12, color: '#48218E', alpha: 195, label: '12 in' },
  { value: 18, color: '#A22F79', alpha: 205, label: '18 in' },
  { value: 24, color: '#DC303C', alpha: 215, label: '24+ in' },
] as const

function rgbFromHex(hex: string): [number, number, number] {
  return [1, 3, 5].map((index) => Number.parseInt(hex.slice(index, index + 2), 16)) as [number, number, number]
}

export function snowfallLegendGradient(): string {
  return `linear-gradient(90deg, ${SNOWFALL_RAMP.map((stop) => {
    const [red, green, blue] = rgbFromHex(stop.color)
    return `rgba(${red}, ${green}, ${blue}, ${stop.alpha / 255}) ${stop.value / 24 * 100}%`
  }).join(', ')})`
}

export function cumulativeSnowfall(hourly: Array<number | null>, hour: number, times?: Array<string | null>): number | null {
  if (!Number.isInteger(hour) || hour < 0 || hour > 72 || hourly.length <= hour) return null
  let total = 0
  for (let index = 0; index <= hour; index += 1) {
    if (times && (typeof times[index] !== 'string' || times[index]!.length === 0)) return null
    const value = hourly[index]
    if (typeof value !== 'number' || !Number.isFinite(value) || value < 0) return null
    total += value
  }
  return total
}

export function isSnowfallBoundsCovered(grid: SnowfallGrid, bounds: { north: number; south: number; east: number; west: number }): boolean {
  const sampled = grid.metadata.sampled_bounds
  return bounds.north <= sampled.north && bounds.south >= sampled.south && bounds.east <= sampled.east && bounds.west >= sampled.west
}

export function snowfallGridValues(grid: SnowfallGrid, hour: number): Array<Array<number | null>> {
  const values = Array.from({ length: grid.metadata.rows }, () => Array<number | null>(grid.metadata.columns).fill(null))
  for (const sample of grid.samples) values[sample.row][sample.column] = cumulativeSnowfall(sample.hourly_snowfall_inches, hour, sample.hourly_times)
  return values
}

export function snowfallColorAt(value: number): [number, number, number, number] {
  const ramp = SNOWFALL_RAMP
  if (value <= 0) return [0, 0, 0, 0]
  if (value >= 24) {
    const [red, green, blue] = rgbFromHex(ramp[ramp.length - 1].color)
    return [red, green, blue, ramp[ramp.length - 1].alpha]
  }
  const upper = ramp.findIndex((stop) => stop.value >= value)
  const right = ramp[upper]
  const left = ramp[Math.max(0, upper - 1)]
  const portion = Math.max(0, Math.min(1, (value - left.value) / (right.value - left.value)))
  const leftRgb = rgbFromHex(left.color)
  const rightRgb = rgbFromHex(right.color)
  return [
    Math.round(leftRgb[0] + (rightRgb[0] - leftRgb[0]) * portion),
    Math.round(leftRgb[1] + (rightRgb[1] - leftRgb[1]) * portion),
    Math.round(leftRgb[2] + (rightRgb[2] - leftRgb[2]) * portion),
    Math.round(left.alpha + (right.alpha - left.alpha) * portion),
  ]
}

export function buildSnowfallPixelData(grid: SnowfallGrid, hour: number, scale = 4): { width: number; height: number; pixels: number[] } {
  const source = snowfallGridValues(grid, hour)
  const width = Math.max(1, (grid.metadata.columns - 1) * scale + 1)
  const height = Math.max(1, (grid.metadata.rows - 1) * scale + 1)
  const pixels = Array<number>(width * height * 4).fill(0)
  for (let y = 0; y < height; y += 1) {
    const gy = y / scale
    const row = Math.min(grid.metadata.rows - 2, Math.floor(gy))
    const fy = grid.metadata.rows === 1 ? 0 : gy - row
    for (let x = 0; x < width; x += 1) {
      const gx = x / scale
      const col = Math.min(grid.metadata.columns - 2, Math.floor(gx))
      const fx = grid.metadata.columns === 1 ? 0 : gx - col
      const corners = [source[row]?.[col], source[row]?.[col + 1], source[row + 1]?.[col], source[row + 1]?.[col + 1]]
      if (corners.some((value) => value === null || value === undefined)) continue
      const value = (corners[0]! * (1 - fx) * (1 - fy)) + (corners[1]! * fx * (1 - fy)) + (corners[2]! * (1 - fx) * fy) + (corners[3]! * fx * fy)
      const rgba = snowfallColorAt(value)
      pixels.splice((y * width + x) * 4, 4, ...rgba)
    }
  }
  return { width, height, pixels }
}

export function buildSnowfallImageUrl(grid: SnowfallGrid, hour: number): string {
  const image = buildSnowfallPixelData(grid, hour)
  const canvas = document.createElement('canvas')
  canvas.width = image.width
  canvas.height = image.height
  const context = canvas.getContext('2d')
  if (!context) throw new Error('Canvas 2D context is unavailable for the snowfall overlay.')
  context.putImageData(new ImageData(Uint8ClampedArray.from(image.pixels), image.width, image.height), 0, 0)
  return canvas.toDataURL('image/png')
}

export async function fetchSnowfallGrid(bounds: { north: number; south: number; east: number; west: number }, signal?: AbortSignal): Promise<SnowfallGrid> {
  const params = new URLSearchParams(Object.entries(bounds).map(([key, value]) => [key, String(value)]))
  const response = await fetch(`/api/weather/snowfall-grid?${params}`, { signal })
  if (!response.ok) {
    const error = new Error(`Snowfall forecast request failed (${response.status}).`) as Error & { status?: number }
    error.status = response.status
    throw error
  }
  return response.json() as Promise<SnowfallGrid>
}

export type SnowfallOverlayState = { state: 'idle' | 'loading' | 'ready' | 'empty' | 'rate-limited' | 'error'; label?: string; resolutionKm?: number; source?: string; model?: string | null; failedPoints?: number }

export function createAsyncRequestGate() {
  let generation = 0
  return {
    next: () => { generation += 1; return generation },
    invalidate: () => { generation += 1 },
    isCurrent: (request: number) => request === generation,
  }
}
