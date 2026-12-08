import { useCallback, useEffect, useReducer, useState } from 'react'
import { ControlPanel, type RadarStatus, type SlopeOverlayStatus } from './components/ControlPanel'
import { MapView } from './components/MapView'
import { InvestigationAssistant } from './components/InvestigationAssistant'
import { getAvalancheForecasts } from './lib/avalancheForecast'
import {
  dataUrlToBase64,
  EMAIL_SNAPSHOT_REQUEST_EVENT,
  EMAIL_SNAPSHOT_RESULT_EVENT,
  type ResolvedBriefingMountain,
} from './lib/emailBriefing'
import type { InvestigationLocation } from './lib/investigation'
import { avalancheSelectionForLocation } from './lib/investigationAvalanche'
import { terrainSelectionForLocation } from './lib/investigationTerrain'
import type { TerrainCenter } from './lib/terrainArea'
import type { SnowfallOverlayState } from './lib/snowfallOverlay'
import type { TrailsOverlayState } from './lib/trailsOverlay'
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
  const [trailsStatus, setTrailsStatus] = useState<TrailsOverlayState>({ state: 'idle' })
  const [isAvalancheOverlayVisible, setIsAvalancheOverlayVisible] = useState(false)
  const [isTrailsVisible, setIsTrailsVisible] = useState(false)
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
  const selectedInvestigationLocation = selectedInvestigationMountainId
    ? investigationLocations.find((item) => item.mountain_id === selectedInvestigationMountainId) ?? null
    : null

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
    const avalancheMatch = avalancheSelectionForLocation(location)
    if (avalancheMatch) {
      dispatchAvalancheSelection({ type: 'location-selected', location: avalancheMatch.location })
      setIsAvalancheOverlayVisible(true)
    }
    const terrainSelection = terrainSelectionForLocation(location)
    if (!terrainSelection) return
    setTerrainAnalysisCenter(terrainSelection.center)
    setSlopeThresholdDegrees(terrainSelection.thresholdDegrees)
    setIsSlopeOverlayVisible(true)
    dispatchSlopeSession('start-analyze')
    setSlopeAnalyzeRequestId((current) => current + 1)
  }, [dispatchSlopeSession, investigationLocations])

  const handleCaptureEmailSnapshot = useCallback(async (mountain: ResolvedBriefingMountain) => {
    const restoreState = {
      isTerrainEnabled,
      isHillshadeVisible,
      weatherOverlayState,
      isSlopeOverlayVisible,
      isAvalancheOverlayVisible,
      isTrailsVisible,
      slopeThresholdDegrees,
      slopeSession,
      terrainAnalysisCenter,
      selectedInvestigationMountainId,
    }
    try {
      setIsTerrainEnabled(true)
      setIsHillshadeVisible(true)
      setWeatherOverlayState((current) => ({ ...current, radarVisible: false, radarPlaying: false, snowfallVisible: false }))
      setIsAvalancheOverlayVisible(false)
      setIsTrailsVisible(true)
      setSlopeThresholdDegrees(30)
      setTerrainAnalysisCenter({ latitude: mountain.latitude, longitude: mountain.longitude })
      setIsSlopeOverlayVisible(true)
      setSlopeSession((current) => reduceSlopeSessionState(current, 'start-analyze'))
      setSlopeAnalyzeRequestId((current) => current + 1)

      const requestId = `snapshot-${Date.now()}-${Math.round(Math.random() * 1_000_000)}`
      const result = await new Promise<{ snapshotDataUrl: string | null; error: string | null }>((resolve) => {
        const listener = (event: Event) => {
          const detail = (event as CustomEvent<{ requestId: string; snapshotDataUrl: string | null; error?: string }>).detail
          if (!detail || detail.requestId !== requestId) return
          window.removeEventListener(EMAIL_SNAPSHOT_RESULT_EVENT, listener as EventListener)
          resolve({ snapshotDataUrl: detail.snapshotDataUrl, error: detail.error ?? null })
        }
        window.addEventListener(EMAIL_SNAPSHOT_RESULT_EVENT, listener as EventListener)
        window.setTimeout(() => {
          window.dispatchEvent(new CustomEvent(EMAIL_SNAPSHOT_REQUEST_EVENT, {
            detail: { requestId, mountain, slopeThresholdDegrees: 30 },
          }))
        }, 0)
      })
      return {
        snapshotPngBase64: result.snapshotDataUrl ? dataUrlToBase64(result.snapshotDataUrl) : null,
        snapshotNote: result.error ? `Map snapshot unavailable: ${result.error}` : null,
      }
    } finally {
      setIsTerrainEnabled(restoreState.isTerrainEnabled)
      setIsHillshadeVisible(restoreState.isHillshadeVisible)
      setWeatherOverlayState(restoreState.weatherOverlayState)
      setIsSlopeOverlayVisible(restoreState.isSlopeOverlayVisible)
      setIsAvalancheOverlayVisible(restoreState.isAvalancheOverlayVisible)
      setIsTrailsVisible(restoreState.isTrailsVisible)
      setSlopeThresholdDegrees(restoreState.slopeThresholdDegrees)
      setSlopeSession(restoreState.slopeSession)
      setTerrainAnalysisCenter(restoreState.terrainAnalysisCenter)
      setSelectedInvestigationMountainId(restoreState.selectedInvestigationMountainId)
    }
  }, [
    isAvalancheOverlayVisible,
    isHillshadeVisible,
    isSlopeOverlayVisible,
    isTerrainEnabled,
    isTrailsVisible,
    selectedInvestigationMountainId,
    slopeSession,
    slopeThresholdDegrees,
    terrainAnalysisCenter,
    weatherOverlayState,
  ])

  return (
    <div className="app-shell">
      <aside className="app-panel">
        <div className="app-panel-scroll">
          <div className="app-sidebar-sections">
            <div className="app-intro">
              <span className="eyebrow">SnowScout AI</span>
              <h1 className="app-title">Mountain conditions workspace</h1>
              <p className="app-subtitle">Compare forecasts, inspect terrain, and prepare briefings without leaving the map.</p>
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
            isTrailsVisible={isTrailsVisible}
            snowfallHour={snowfallHour}
            snowfallStatus={snowfallStatus}
            trailsStatus={trailsStatus}
            onAnalyzeArea={handleAnalyzeArea}
            onAvalancheOverlayToggle={() => setIsAvalancheOverlayVisible((current) => !current)}
            onHillshadeToggle={() => setIsHillshadeVisible((current) => !current)}
            onRadarFrameSelect={handleRadarFrameSelect}
            onRadarPlaybackToggle={handleRadarPlaybackToggle}
            onRadarToggle={handleRadarToggle}
            onSlopeOverlayToggle={handleSlopeOverlayToggle}
            onSlopeThresholdChange={setSlopeThresholdDegrees}
            onTerrainToggle={() => setIsTerrainEnabled((current) => !current)}
            onTrailsToggle={() => setIsTrailsVisible((current) => !current)}
            onSnowfallToggle={() => setWeatherOverlayState((current) => toggleWeatherOverlay(current, 'snowfall'))}
            onSnowfallHourChange={(nextSnowfallHour) => setWeatherOverlayState((current) => ({ ...current, snowfallHour: nextSnowfallHour }))}
          />
          </div>
          <InvestigationAssistant
            selectedMountainId={selectedInvestigationMountainId}
            selectedLocation={selectedInvestigationLocation}
            onCaptureEmailSnapshot={handleCaptureEmailSnapshot}
            onResults={(locations) => {
              setInvestigationLocations(locations)
              setSelectedInvestigationMountainId(null)
            }}
            onSelectMountain={handleInvestigationMountainSelect}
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
          isTrailsVisible={isTrailsVisible}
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
          onTrailsStatusChange={setTrailsStatus}
        />
      </main>
    </div>
  )
}

export default App
