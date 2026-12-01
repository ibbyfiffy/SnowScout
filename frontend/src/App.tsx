import { useCallback, useState } from 'react'
import { useEffect, useReducer } from 'react'
import { ControlPanel, type RadarStatus, type SlopeOverlayStatus } from './components/ControlPanel'
import { MapView } from './components/MapView'
import { InvestigationAssistant } from './components/InvestigationAssistant'
import { getAvalancheForecasts } from './lib/avalancheForecast'
import type { InvestigationLocation } from './lib/investigation'
import { terrainSelectionForLocation } from './lib/investigationTerrain'
import type { TerrainCenter } from './lib/terrainArea'
import type { SnowfallOverlayState } from './lib/snowfallOverlay'
import { initialWeatherOverlayState, toggleWeatherOverlay } from './lib/weatherOverlayState'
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
  const [weatherOverlayState, setWeatherOverlayState] = useState(initialWeatherOverlayState)
  const [isSlopeOverlayVisible, setIsSlopeOverlayVisible] = useState(false)
  const [snowfallStatus, setSnowfallStatus] = useState<SnowfallOverlayState>({ state: 'idle' })
  const [isAvalancheOverlayVisible, setIsAvalancheOverlayVisible] = useState(false)
  const [slopeThresholdDegrees, setSlopeThresholdDegrees] = useState(25)
  const [slopeAnalyzeRequestId, setSlopeAnalyzeRequestId] = useState(0)
  const [radarStatus, setRadarStatus] = useState<RadarStatus>({ state: 'idle' })
  const [slopeOverlayStatus, setSlopeOverlayStatus] = useState<SlopeOverlayStatus>({ state: 'idle' })
  const [slopeSession, setSlopeSession] = useState<SlopeSessionState>(initialSlopeSessionState)
  const [investigationLocations, setInvestigationLocations] = useState<InvestigationLocation[]>([])
  const [selectedInvestigationMountainId, setSelectedInvestigationMountainId] = useState<string | null>(null)
  const [terrainAnalysisCenter, setTerrainAnalysisCenter] = useState<TerrainCenter | null>(null)
  const [avalancheSelection, dispatchAvalancheSelection] = useReducer(
    reduceAvalancheSelection,
    initialAvalancheSelectionState,
  )
  const { isRadarVisible, isRadarPlaying, isSnowfallVisible, snowfallHour, selectedRadarFrameIndex } = {
    isRadarVisible: weatherOverlayState.radarVisible,
    isRadarPlaying: weatherOverlayState.radarPlaying,
    isSnowfallVisible: weatherOverlayState.snowfallVisible,
    snowfallHour: weatherOverlayState.snowfallHour,
    selectedRadarFrameIndex: weatherOverlayState.selectedRadarFrameIndex,
  }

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
    setWeatherOverlayState((current) => ({
      ...current,
      selectedRadarFrameIndex: typeof nextStatus.selectedFrameIndex === 'number' ? nextStatus.selectedFrameIndex : current.selectedRadarFrameIndex,
      radarPlaying: typeof nextStatus.isPlaying === 'boolean' ? nextStatus.isPlaying && current.radarVisible : current.radarPlaying,
    }))
  }, [])

  const handleRadarToggle = useCallback(() => {
    setWeatherOverlayState((current) => toggleWeatherOverlay(current, 'radar'))
  }, [])

  const handleRadarPlaybackToggle = useCallback(() => {
    setWeatherOverlayState((current) => ({ ...current, radarPlaying: current.radarVisible && !current.radarPlaying }))
  }, [])

  const handleRadarFrameSelect = useCallback((nextFrameIndex: number) => {
    setWeatherOverlayState((current) => ({ ...current, selectedRadarFrameIndex: nextFrameIndex, radarPlaying: false }))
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
        setTerrainAnalysisCenter(null)
        setSlopeSession(initialSlopeSessionState)
        setSlopeOverlayStatus({ state: 'idle' })
      }
      return next
    })
  }, [])

  const handleAnalyzeArea = useCallback(() => {
    setTerrainAnalysisCenter(null)
    dispatchSlopeSession('start-analyze')
    setSlopeAnalyzeRequestId((current) => current + 1)
  }, [dispatchSlopeSession])

  const handleInvestigationMountainSelect = useCallback((mountainId: string) => {
    setSelectedInvestigationMountainId(mountainId)
    const location = investigationLocations.find((item) => item.mountain_id === mountainId)
    if (!location) return
    const terrainSelection = terrainSelectionForLocation(location)
    if (!terrainSelection) return
    setTerrainAnalysisCenter(terrainSelection.center)
    setSlopeThresholdDegrees(terrainSelection.thresholdDegrees)
    setIsSlopeOverlayVisible(true)
    dispatchSlopeSession('start-analyze')
    setSlopeAnalyzeRequestId((current) => current + 1)
  }, [dispatchSlopeSession, investigationLocations])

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
            isSnowfallVisible={isSnowfallVisible}
            snowfallHour={snowfallHour}
            snowfallStatus={snowfallStatus}
            onAnalyzeArea={handleAnalyzeArea}
            onAvalancheOverlayToggle={() => setIsAvalancheOverlayVisible((current) => !current)}
            onHillshadeToggle={() => setIsHillshadeVisible((current) => !current)}
            onRadarFrameSelect={handleRadarFrameSelect}
            onRadarPlaybackToggle={handleRadarPlaybackToggle}
            onRadarToggle={handleRadarToggle}
            onSlopeOverlayToggle={handleSlopeOverlayToggle}
            onSlopeThresholdChange={setSlopeThresholdDegrees}
            onTerrainToggle={() => setIsTerrainEnabled((current) => !current)}
            onSnowfallToggle={() => setWeatherOverlayState((current) => toggleWeatherOverlay(current, 'snowfall'))}
            onSnowfallHourChange={(snowfallHour) => setWeatherOverlayState((current) => ({ ...current, snowfallHour }))}
          />
          <InvestigationAssistant
            selectedMountainId={selectedInvestigationMountainId}
            onResults={(locations) => {
              setInvestigationLocations(locations)
              setSelectedInvestigationMountainId(null)
            }}
            onSelectMountain={setSelectedInvestigationMountainId}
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
          investigationLocations={investigationLocations}
          selectedInvestigationMountainId={selectedInvestigationMountainId}
          terrainAnalysisCenter={terrainAnalysisCenter}
          isAvalancheOverlayVisible={isAvalancheOverlayVisible}
          selectedRadarFrameIndex={selectedRadarFrameIndex}
          slopeAnalyzeRequestId={slopeAnalyzeRequestId}
          slopeOverlayStatus={slopeOverlayStatus}
          slopeSession={slopeSession}
          slopeThresholdDegrees={slopeThresholdDegrees}
          isSnowfallVisible={isSnowfallVisible}
          snowfallHour={snowfallHour}
          onMapLocationSelect={handleMapLocationSelect}
          onInvestigationMountainSelect={handleInvestigationMountainSelect}
          onRadarStatusChange={handleRadarStatusChange}
          onSlopeOverlayStatusChange={handleSlopeOverlayStatusChange}
          onSlopeSessionAction={dispatchSlopeSession}
          onSnowfallStatusChange={setSnowfallStatus}
        />
      </main>
    </div>
  )
}

export default App
