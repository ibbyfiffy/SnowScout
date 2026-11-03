import { AccordionSection } from './AccordionSection'

type ControlPanelProps = {
  isTerrainEnabled: boolean
  isHillshadeVisible: boolean
  pitch: number
  onHillshadeToggle: () => void
  onPitchChange: (pitch: number) => void
  onTerrainToggle: () => void
}

const pitchOptions = [35, 55, 75]

export function ControlPanel({
  isTerrainEnabled,
  isHillshadeVisible,
  pitch,
  onHillshadeToggle,
  onPitchChange,
  onTerrainToggle,
}: ControlPanelProps) {
  return (
    <div className="control-stack" aria-label="Map controls">
      <AccordionSection
        title="Terrain & Camera"
        subtitle="Switch terrain modes and adjust the camera pitch."
        defaultOpen
      >
        <div className="control-group">
          <div>
            <h3>Terrain mode</h3>
            <p>Switch between a flat planning view and a pitched 3D terrain view.</p>
          </div>

          <button
            type="button"
            className={`toggle-button ${isTerrainEnabled ? 'is-active' : ''}`}
            onClick={onTerrainToggle}
            aria-pressed={isTerrainEnabled}
          >
            {isTerrainEnabled ? '3D terrain on' : '2D terrain on'}
          </button>
        </div>

        <div className="control-group">
          <div>
            <h3>Pitch presets</h3>
            <p>Preset camera angles for ridgeline and basin inspection.</p>
          </div>

          <div className="segmented-control" role="group" aria-label="Pitch presets">
            {pitchOptions.map((pitchOption) => (
              <button
                key={pitchOption}
                type="button"
                className={pitch === pitchOption ? 'is-selected' : ''}
                onClick={() => onPitchChange(pitchOption)}
                disabled={!isTerrainEnabled}
              >
                {pitchOption}°
              </button>
            ))}
          </div>
        </div>
      </AccordionSection>

      <AccordionSection
        title="Layers"
        subtitle="Toggle available map overlays without changing the basemap."
      >
        <div className="control-group">
          <div>
            <h3>Layer controls</h3>
            <p>Toggle the hillshade overlay while keeping the topographic basemap visible.</p>
          </div>

          <label className="checkbox-row">
            <input
              type="checkbox"
              checked={isHillshadeVisible}
              onChange={onHillshadeToggle}
            />
            <span>Hillshade overlay</span>
          </label>
        </div>
      </AccordionSection>
    </div>
  )
}
