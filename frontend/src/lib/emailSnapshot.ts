import type { Map } from 'maplibre-gl'

export async function renderEmailSnapshot(
  sourceCanvas: HTMLCanvasElement,
  slopeThresholdDegrees: number,
): Promise<string> {
  const snapshot = document.createElement('canvas')
  snapshot.width = sourceCanvas.width
  snapshot.height = sourceCanvas.height
  const context = snapshot.getContext('2d')
  if (!context) {
    throw new Error('Canvas 2D context is unavailable.')
  }
  context.drawImage(sourceCanvas, 0, 0)

  const panelPadding = 18
  const legendWidth = 250
  const legendHeight = 84
  context.fillStyle = 'rgba(248, 250, 245, 0.92)'
  context.strokeStyle = 'rgba(35, 51, 40, 0.18)'
  context.lineWidth = 1
  context.fillRect(snapshot.width - legendWidth - panelPadding, snapshot.height - legendHeight - panelPadding, legendWidth, legendHeight)
  context.strokeRect(snapshot.width - legendWidth - panelPadding, snapshot.height - legendHeight - panelPadding, legendWidth, legendHeight)
  context.fillStyle = '#233328'
  context.font = 'bold 16px Arial'
  context.fillText('SnowScout slope legend', snapshot.width - legendWidth - panelPadding + 14, snapshot.height - legendHeight - panelPadding + 24)
  context.fillStyle = 'rgba(255, 0, 0, 0.58)'
  context.fillRect(snapshot.width - legendWidth - panelPadding + 14, snapshot.height - legendHeight - panelPadding + 38, 28, 18)
  context.strokeStyle = 'rgba(40, 40, 40, 0.4)'
  context.strokeRect(snapshot.width - legendWidth - panelPadding + 14, snapshot.height - legendHeight - panelPadding + 38, 28, 18)
  context.fillStyle = '#233328'
  context.font = '14px Arial'
  context.fillText(`Slopes ≥ ${Math.round(slopeThresholdDegrees)}°`, snapshot.width - legendWidth - panelPadding + 54, snapshot.height - legendHeight - panelPadding + 52)
  context.fillStyle = '#4f5d53'
  context.font = '12px Arial'
  context.fillText('Maptoolkit base map · Elevation © Mapterhorn · OSM trails', snapshot.width - legendWidth - panelPadding + 14, snapshot.height - legendHeight - panelPadding + 72)

  return snapshot.toDataURL('image/png')
}

export async function waitForMapSnapshotReady(check: () => boolean, timeoutMs = 12000): Promise<void> {
  const start = Date.now()
  while (!check()) {
    if (Date.now() - start > timeoutMs) {
      throw new Error('Timed out while waiting for map layers to finish loading.')
    }
    await new Promise((resolve) => window.setTimeout(resolve, 100))
  }
}

export function mapIsReadyForEmailSnapshot(map: Map): boolean {
  return Boolean(map.isStyleLoaded() && map.areTilesLoaded())
}
