import { AccordionSection } from './AccordionSection'

export type RadarTimelineFrame = {
  observedAtLabel: string
}

export type RadarStatus = {
  attributionHref?: string
  attributionLabel?: string
  frames?: RadarTimelineFrame[]
  isPlaying?: boolean
  label?: string
  observedAtLabel?: string
  selectedFrameIndex?: number
  state: 'idle' | 'loading' | 'ready' | 'error' | 'unavailable'
}

type ControlPanelProps = {
  isTerrainEnabled: boolean
  isHillshadeVisible: boolean
  isRadarPlaying: boolean
  isRadarVisible: boolean
  radarStatus: RadarStatus
  selectedRadarFrameIndex: number
  onHillshadeToggle: () => void
  onRadarFrameSelect: (nextFrameIndex: number) => void
  onRadarPlaybackToggle: () => void
  onRadarToggle: () => void
  onTerrainToggle: () => void
}

type SwitchRowProps = {
  checked: boolean
  label: string
  onToggle: () => void
}

function SwitchRow({ checked, label, onToggle }: SwitchRowProps) {
  return (
    <div className="switch-row">
      <span className="switch-row-label">{label}</span>
      <button
        type="button"
        className={`switch ${checked ? 'is-on' : 'is-off'}`}
        onClick={onToggle}
        role="switch"
        aria-checked={checked}
        aria-label={`${label} ${checked ? 'on' : 'off'}`}
      >
        <span className="switch-track" aria-hidden="true">
          <span className="switch-thumb" />
        </span>
      </button>
    </div>
  )
}

function RadarMeta({ isRadarVisible, radarStatus }: { isRadarVisible: boolean; radarStatus: RadarStatus }) {
  if (!isRadarVisible) {
    return null
  }

  if (radarStatus.state === 'loading') {
    return <p className="radar-meta">Loading RainViewer radar history...</p>
  }

  if (radarStatus.state === 'error' || radarStatus.state === 'unavailable') {
    return <p className="radar-meta">{radarStatus.label}</p>
  }

  if (radarStatus.state !== 'ready') {
    return null
  }

  return (
    <p className="radar-meta">
      <span>{radarStatus.label}</span>
      {radarStatus.observedAtLabel ? <span> · {radarStatus.observedAtLabel}</span> : null}
      {radarStatus.attributionHref && radarStatus.attributionLabel ? (
        <>
          <span> · </span>
          <a href={radarStatus.attributionHref} target="_blank" rel="noreferrer">
            {radarStatus.attributionLabel}
          </a>
        </>
      ) : null}
    </p>
  )
}

function RadarTimeline({
  isRadarPlaying,
  radarStatus,
  selectedRadarFrameIndex,
  onRadarFrameSelect,
  onRadarPlaybackToggle,
}: {
  isRadarPlaying: boolean
  radarStatus: RadarStatus
  selectedRadarFrameIndex: number
  onRadarFrameSelect: (nextFrameIndex: number) => void
  onRadarPlaybackToggle: () => void
}) {
  if (radarStatus.state !== 'ready' || !radarStatus.frames || radarStatus.frames.length === 0) {
    return null
  }

  const maxFrameIndex = radarStatus.frames.length - 1
  const clampedFrameIndex = Math.min(Math.max(selectedRadarFrameIndex, 0), maxFrameIndex)

  return (
    <div className="radar-stack">
      <div className="radar-controls-row">
        <button
          type="button"
          className="radar-playback-button"
          onClick={onRadarPlaybackToggle}
          aria-label={isRadarPlaying ? 'Pause radar animation' : 'Play radar animation'}
        >
          {isRadarPlaying ? 'Pause' : 'Play'}
        </button>
        <span className="radar-frame-label">
          {radarStatus.observedAtLabel ?? radarStatus.frames[clampedFrameIndex]?.observedAtLabel}
        </span>
      </div>

      <input
        className="radar-slider"
        type="range"
        min={0}
        max={maxFrameIndex}
        step={1}
        value={clampedFrameIndex}
        onChange={(event) => onRadarFrameSelect(Number(event.target.value))}
        aria-label="Radar timeline"
        aria-valuemin={0}
        aria-valuemax={maxFrameIndex}
        aria-valuenow={clampedFrameIndex}
        aria-valuetext={radarStatus.frames[clampedFrameIndex]?.observedAtLabel}
      />

      <div className="radar-legend" aria-label="Radar reflectivity intensity legend">
        <div className="radar-legend-bar" />
        <div className="radar-legend-labels">
          <span>Light</span>
          <span>Moderate</span>
          <span>Heavy</span>
        </div>
        <p className="radar-meta">
          Snow areas may appear blue/lavender; precipitation type is estimated by RainViewer.
        </p>
      </div>
    </div>
  )
}

export function ControlPanel({
  isTerrainEnabled,
  isHillshadeVisible,
  isRadarPlaying,
  isRadarVisible,
  radarStatus,
  selectedRadarFrameIndex,
  onHillshadeToggle,
  onRadarFrameSelect,
  onRadarPlaybackToggle,
  onRadarToggle,
  onTerrainToggle,
}: ControlPanelProps) {
  return (
    <div className="control-stack" aria-label="Map controls">
      <AccordionSection title="Terrain" defaultOpen>
        <div className="control-group">
          <SwitchRow label="3D view" checked={isTerrainEnabled} onToggle={onTerrainToggle} />
          <SwitchRow
            label="Hill shading"
            checked={isHillshadeVisible}
            onToggle={onHillshadeToggle}
          />
          <SwitchRow
            label="Precipitation radar"
            checked={isRadarVisible}
            onToggle={onRadarToggle}
          />
          <RadarMeta isRadarVisible={isRadarVisible} radarStatus={radarStatus} />
          <RadarTimeline
            isRadarPlaying={isRadarPlaying}
            radarStatus={radarStatus}
            selectedRadarFrameIndex={selectedRadarFrameIndex}
            onRadarFrameSelect={onRadarFrameSelect}
            onRadarPlaybackToggle={onRadarPlaybackToggle}
          />
        </div>
      </AccordionSection>
    </div>
  )
}
