import { useMemo, useState } from 'react'
import { AccordionSection } from './components/AccordionSection'
import { ControlPanel } from './components/ControlPanel'
import { MapView } from './components/MapView'
import './App.css'

function App() {
  const [isTerrainEnabled, setIsTerrainEnabled] = useState(false)
  const [isHillshadeVisible, setIsHillshadeVisible] = useState(true)
  const [pitch, setPitch] = useState(55)

  const terrainSummary = useMemo(
    () => (isTerrainEnabled ? '3D terrain enabled' : '2D terrain disabled'),
    [isTerrainEnabled],
  )

  return (
    <div className="app-shell">
      <aside className="app-panel">
        <div className="app-panel-scroll">
          <div className="app-intro">
            <span className="eyebrow">SnowScout AI · Phase 1</span>
            <h1>Mountain mapping foundation for Vermont.</h1>
            <p>
              This starter app focuses on a clean topographic map, public terrain
              data, and a modular control surface that future forecast and AI
              tools can build on.
            </p>
          </div>

          <ControlPanel
            isTerrainEnabled={isTerrainEnabled}
            isHillshadeVisible={isHillshadeVisible}
            pitch={pitch}
            onHillshadeToggle={() => setIsHillshadeVisible((current) => !current)}
            onPitchChange={setPitch}
            onTerrainToggle={() => setIsTerrainEnabled((current) => !current)}
          />

          <AccordionSection
            title="Phase 1 Scope"
            subtitle="Current foundation work included in this milestone."
          >
            <ul className="info-list">
              <li>Interactive MapLibre GL JS map centered on Vermont.</li>
              <li>Topographic basemap with zoom, rotation, pitch, and layer UI.</li>
              <li>2D/3D terrain toggle backed by public raster DEM tiles.</li>
              <li>Future weather, avalanche, and AI tools intentionally deferred.</li>
            </ul>
          </AccordionSection>

          <AccordionSection
            title="Terrain Note"
            subtitle="Why the current terrain approach fits Phase 1."
            tone="muted"
          >
            <p>
              3D mode drapes the topographic raster basemap over a real elevation
              mesh. That keeps Phase 1 on documented, public sources without
              introducing paid APIs or invented terrain data.
            </p>
            <span className="status-pill">{terrainSummary}</span>
          </AccordionSection>
        </div>
      </aside>

      <main className="map-stage">
        <MapView
          isTerrainEnabled={isTerrainEnabled}
          isHillshadeVisible={isHillshadeVisible}
          pitch={pitch}
        />
      </main>
    </div>
  )
}

export default App
