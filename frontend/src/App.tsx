import { useCallback, useState } from 'react'
import { useEffect, useReducer } from 'react'
import { ControlPanel, type RadarStatus, type SlopeOverlayStatus } from './components/ControlPanel'
import { MapView } from './components/MapView'
import { getAvalancheForecasts } from './lib/avalancheForecast'
import {
  initialAvalancheSelectionState,
  reduceAvalancheSelection,
} from './lib/avalancheSelection'
import {
  initialSlopeSessionState,
  reduceSlopeSessionState,
  type SlopeSessionAction,
  type SlopeSessionState,
} from './lib/slopeSession'
import './App.css'

function App() {
  const [isTerrainEnabled, setIsTerrainEnabled] = useState(false)
  const [isHillshadeVisible, setIsHillshadeVisible] = useState(true)
  const [isRadarVisible, setIsRadarVisible] = useState(false)
  const [isRadarPlaying, setIsRadarPlaying] = useState(false)
  const [isSlopeOverlayVisible, setIsSlopeOverlayVisible] = useState(false)
  const [isAvalancheOverlayVisible, setIsAvalancheOverlayVisible] = useState(false)
  const [selectedRadarFrameIndex, setSelectedRadarFrameIndex] = useState(0)
  const [slopeThresholdDegrees, setSlopeThresholdDegrees] = useState(25)
  const [slopeAnalyzeRequestId, setSlopeAnalyzeRequestId] = useState(0)
  const [radarStatus, setRadarStatus] = useState<RadarStatus>({ state: 'idle' })
  const [slopeOverlayStatus, setSlopeOverlayStatus] = useState<SlopeOverlayStatus>({ state: 'idle' })
  const [slopeSession, setSlopeSession] = useState<SlopeSessionState>(initialSlopeSessionState)
  const [avalancheSelection, dispatchAvalancheSelection] = useReducer(
    reduceAvalancheSelection,
    initialAvalancheSelectionState,
  )

  useEffect(() => {
    let active = true
    getAvalancheForecasts().then(
      (collection) => {
        if (active) dispatchAvalancheSelection({ type: 'data-loaded', features: collection.features })
      },
      (error: unknown) => {
        if (active) {
          dispatchAvalancheSelection({
            type: 'data-failed',
            message: error instanceof Error ? error.message : 'Official avalanche forecast data is unavailable.',
          })
        }
      },
    )
    return () => { active = false }
  }, [])

  const handleMapLocationSelect = useCallback((location: { latitude: number; longitude: number }) => {
    dispatchAvalancheSelection({ type: 'location-selected', location })
  }, [])

  const handleRadarStatusChange = useCallback((nextStatus: RadarStatus) => {
    setRadarStatus(nextStatus)

    if (typeof nextStatus.selectedFrameIndex === 'number') {
      setSelectedRadarFrameIndex(nextStatus.selectedFrameIndex)
    }

    if (typeof nextStatus.isPlaying === 'boolean') {
      setIsRadarPlaying(nextStatus.isPlaying)
    }
  }, [])

  const handleRadarToggle = useCallback(() => {
    setIsRadarVisible((current) => {
      const next = !current
      setIsRadarPlaying(next)
      return next
    })
  }, [])

  const handleRadarPlaybackToggle = useCallback(() => {
    setIsRadarPlaying((current) => !current)
  }, [])

  const handleRadarFrameSelect = useCallback((nextFrameIndex: number) => {
    setSelectedRadarFrameIndex(nextFrameIndex)
    setIsRadarPlaying(false)
  }, [])

  const handleSlopeOverlayStatusChange = useCallback((nextStatus: SlopeOverlayStatus) => {
    setSlopeOverlayStatus(nextStatus)
  }, [])

  const dispatchSlopeSession = useCallback((action: SlopeSessionAction) => {
    setSlopeSession((current) => reduceSlopeSessionState(current, action))
  }, [])

  const handleSlopeOverlayToggle = useCallback(() => {
    setIsSlopeOverlayVisible((current) => {
      const next = !current
      if (!next) {
        setSlopeSession(initialSlopeSessionState)
        setSlopeOverlayStatus({ state: 'idle' })
      }
      return next
    })
  }, [])

  const handleAnalyzeArea = useCallback(() => {
    dispatchSlopeSession('start-analyze')
    setSlopeAnalyzeRequestId((current) => current + 1)
  }, [dispatchSlopeSession])

  return (
    <div className="app-shell">
      <aside className="app-panel">
        <div className="app-panel-scroll">
          <div className="app-intro">
            <span className="eyebrow">SnowScout AI</span>
            <h1 className="app-title">Terrain</h1>
          </div>

          <ControlPanel
            avalancheSelection={avalancheSelection}
            isAvalancheOverlayVisible={isAvalancheOverlayVisible}
            isTerrainEnabled={isTerrainEnabled}
            isHillshadeVisible={isHillshadeVisible}
            isRadarVisible={isRadarVisible}
            isRadarPlaying={isRadarPlaying}
            isSlopeOverlayVisible={isSlopeOverlayVisible}
            radarStatus={radarStatus}
            selectedRadarFrameIndex={selectedRadarFrameIndex}
            slopeOverlayStatus={slopeOverlayStatus}
            slopeSession={slopeSession}
            slopeThresholdDegrees={slopeThresholdDegrees}
            onAnalyzeArea={handleAnalyzeArea}
            onAvalancheOverlayToggle={() => setIsAvalancheOverlayVisible((current) => !current)}
            onHillshadeToggle={() => setIsHillshadeVisible((current) => !current)}
            onRadarFrameSelect={handleRadarFrameSelect}
            onRadarPlaybackToggle={handleRadarPlaybackToggle}
            onRadarToggle={handleRadarToggle}
            onSlopeOverlayToggle={handleSlopeOverlayToggle}
            onSlopeThresholdChange={setSlopeThresholdDegrees}
            onTerrainToggle={() => setIsTerrainEnabled((current) => !current)}
          />
        </div>
      </aside>

      <main className="map-stage">
        <MapView
          isTerrainEnabled={isTerrainEnabled}
          isHillshadeVisible={isHillshadeVisible}
          isRadarVisible={isRadarVisible}
          isRadarPlaying={isRadarPlaying}
          isSlopeOverlayVisible={isSlopeOverlayVisible}
          avalancheFeatures={avalancheSelection.features}
          isAvalancheOverlayVisible={isAvalancheOverlayVisible}
          selectedRadarFrameIndex={selectedRadarFrameIndex}
          slopeAnalyzeRequestId={slopeAnalyzeRequestId}
          slopeOverlayStatus={slopeOverlayStatus}
          slopeSession={slopeSession}
          slopeThresholdDegrees={slopeThresholdDegrees}
          onMapLocationSelect={handleMapLocationSelect}
          onRadarStatusChange={handleRadarStatusChange}
          onSlopeOverlayStatusChange={handleSlopeOverlayStatusChange}
          onSlopeSessionAction={dispatchSlopeSession}
        />
      </main>
    </div>
  )
}

export default App
