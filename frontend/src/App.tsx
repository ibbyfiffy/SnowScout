import { useCallback, useState } from 'react'
import { ControlPanel, type RadarStatus } from './components/ControlPanel'
import { MapView } from './components/MapView'
import './App.css'

function App() {
  const [isTerrainEnabled, setIsTerrainEnabled] = useState(false)
  const [isHillshadeVisible, setIsHillshadeVisible] = useState(true)
  const [isRadarVisible, setIsRadarVisible] = useState(false)
  const [isRadarPlaying, setIsRadarPlaying] = useState(false)
  const [selectedRadarFrameIndex, setSelectedRadarFrameIndex] = useState(0)
  const [radarStatus, setRadarStatus] = useState<RadarStatus>({ state: 'idle' })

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

  return (
    <div className="app-shell">
      <aside className="app-panel">
        <div className="app-panel-scroll">
          <div className="app-intro">
            <span className="eyebrow">SnowScout AI</span>
            <h1 className="app-title">Terrain</h1>
          </div>

          <ControlPanel
            isTerrainEnabled={isTerrainEnabled}
            isHillshadeVisible={isHillshadeVisible}
            isRadarVisible={isRadarVisible}
            isRadarPlaying={isRadarPlaying}
            radarStatus={radarStatus}
            selectedRadarFrameIndex={selectedRadarFrameIndex}
            onHillshadeToggle={() => setIsHillshadeVisible((current) => !current)}
            onRadarFrameSelect={handleRadarFrameSelect}
            onRadarPlaybackToggle={handleRadarPlaybackToggle}
            onRadarToggle={handleRadarToggle}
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
          selectedRadarFrameIndex={selectedRadarFrameIndex}
          onRadarStatusChange={handleRadarStatusChange}
        />
      </main>
    </div>
  )
}

export default App
