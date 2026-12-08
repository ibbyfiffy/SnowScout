import { AccordionSection } from './AccordionSection'
import type { SlopeSessionState } from '../lib/slopeSession'

import type { AvalancheForecastFeature } from '../lib/avalancheForecast'
import type { AvalancheSelectionState } from '../lib/avalancheSelection'
import { useState, type ReactNode } from 'react'
import { AVALANCHE_OVERLAY_LEGEND, avalancheDangerColor } from '../lib/avalancheOverlay'
import { formatAvalancheForecastSummary } from '../lib/avalancheForecastDisplay'
import type { SnowfallOverlayState } from '../lib/snowfallOverlay'
import type { TrailsOverlayState } from '../lib/trailsOverlay'
import { SNOWFALL_RAMP, snowfallLegendGradient } from '../lib/snowfallOverlay'

export type RadarTimelineFrame = {
  observedAtLabel: string
}

function AvalancheForecastPanel({ selection }: { selection: AvalancheSelectionState }) {
  const { location, match } = selection

  return (
    <div className="control-group" aria-live="polite">
      {selection.dataState === 'loading' ? <p className="slope-meta">Loading official avalanche forecast data...</p> : null}
      {selection.dataState === 'error' ? (
        <p className="slope-meta">Official avalanche forecast data is unavailable. {selection.errorMessage}</p>
      ) : null}
      {location ? (
        <p className="slope-meta">Selected location: {location.latitude.toFixed(5)}, {location.longitude.toFixed(5)}</p>
      ) : selection.dataState !== 'loading' ? (
        <p className="slope-meta">Click the map to view an avalanche forecast.</p>
      ) : null}
      {selection.dataState === 'ready' && match?.status === 'none' ? (
        <p className="slope-meta">No official avalanche forecast available for this location.</p>
      ) : null}
      {selection.dataState === 'ready' && match?.status === 'ambiguous' ? (
        <div className="slope-meta">
          <p>Multiple official forecast regions cover this location:</p>
          <ul>
            {match.features.map((feature, index) => (
              <li key={`${feature.properties.center_id ?? feature.properties.center_name ?? 'center'}-${feature.id ?? index}`}>
                {feature.properties.zone_name} — {feature.properties.center_name ?? feature.properties.center_id ?? 'Unknown center'}
              </li>
            ))}
          </ul>
        </div>
      ) : null}
      {selection.dataState === 'ready' && match?.status === 'matched' ? <MatchedAvalancheForecast feature={match.feature} /> : null}
    </div>
  )
}

function AvalancheForecastSection({ children }: { children: ReactNode }) {
  const [isExpanded, setIsExpanded] = useState(true)

  return (
    <section className="accordion-section">
      <button
        type="button"
        className="accordion-summary avalanche-summary-button"
        aria-expanded={isExpanded}
        aria-controls="avalanche-forecast-content"
        onClick={() => setIsExpanded((expanded) => !expanded)}
      >
        <span className="accordion-summary-text"><span className="avalanche-section-title">Avalanche Forecast</span></span>
        <span className="accordion-indicator" aria-hidden="true" />
      </button>
      <div id="avalanche-forecast-content" className="accordion-content avalanche-forecast-content" hidden={!isExpanded}>
        {children}
      </div>
    </section>
  )
}

function MatchedAvalancheForecast({ feature }: { feature: AvalancheForecastFeature }) {
  const { properties } = feature
  const summary = formatAvalancheForecastSummary(feature)

  return (
    <div className="slope-meta">
      <p><strong>{properties.zone_name}</strong></p>
      <p>Issuing center: {properties.center_name ?? properties.center_id ?? 'Not provided'}</p>
      <p className="avalanche-danger-summary">
        <span className="avalanche-danger-indicator" style={{ backgroundColor: avalancheDangerColor(feature) }} aria-hidden="true" />
        {summary.dangerText}
      </p>
      <p>{summary.validityText}</p>
      {properties.bulletin_url ? <p><a href={properties.bulletin_url} target="_blank" rel="noreferrer">View Official Forecast</a></p> : null}
    </div>
  )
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

export type TrailsStatus = TrailsOverlayState

export type SlopeOverlayStatus = {
  areaLabel?: string
  coverageLabel?: string
  hasAnalysis?: boolean
  label?: string
  statistics?: {
    averageSlopeDegrees: number
    maxSlopeDegrees: number
    requestedAreaKm2: number
    thresholdCoveragePercent: number
    thresholdTerrainAreaKm2: number
    validAnalyzedAreaKm2: number
  }
  state: 'idle' | 'loading' | 'ready' | 'error' | 'unavailable'
}

type ControlPanelProps = {
  avalancheSelection: AvalancheSelectionState
  isAvalancheOverlayVisible: boolean
  isTerrainEnabled: boolean
  isHillshadeVisible: boolean
  isRadarPlaying: boolean
  isRadarVisible: boolean
  isSlopeOverlayVisible: boolean
  isTrailsVisible: boolean
  radarStatus: RadarStatus
  selectedRadarFrameIndex: number
  slopeOverlayStatus: SlopeOverlayStatus
  slopeSession: SlopeSessionState
  slopeThresholdDegrees: number
  isSnowfallVisible: boolean
  snowfallHour: number
  snowfallStatus: SnowfallOverlayState
  trailsStatus: TrailsOverlayState
  onAnalyzeArea: () => void
  onAvalancheOverlayToggle: () => void
  onHillshadeToggle: () => void
  onRadarFrameSelect: (nextFrameIndex: number) => void
  onRadarPlaybackToggle: () => void
  onRadarToggle: () => void
  onSlopeOverlayToggle: () => void
  onSlopeThresholdChange: (nextThresholdDegrees: number) => void
  onTerrainToggle: () => void
  onTrailsToggle: () => void
  onSnowfallToggle: () => void
  onSnowfallHourChange: (hour: number) => void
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

function TrailsMeta({ isTrailsVisible, trailsStatus }: { isTrailsVisible: boolean; trailsStatus: TrailsOverlayState }) {
  if (!isTrailsVisible) {
    return null
  }

  if (trailsStatus.state === 'loading' || trailsStatus.state === 'error' || trailsStatus.state === 'zoomed-out') {
    return <p className="radar-meta">{trailsStatus.label}</p>
  }

  if (trailsStatus.state !== 'ready') {
    return null
  }

  return <p className="radar-meta">{trailsStatus.label} - OpenStreetMap contributors</p>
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

function SlopeOverlayMeta({
  isSlopeOverlayVisible,
  slopeOverlayStatus,
  slopeSession,
}: {
  isSlopeOverlayVisible: boolean
  slopeOverlayStatus: SlopeOverlayStatus
  slopeSession: SlopeSessionState
}) {
  if (!isSlopeOverlayVisible) {
    return <p className="slope-meta">Terrain Slope only; not avalanche danger.</p>
  }

  if (slopeOverlayStatus.state === 'loading') {
    return <p className="slope-meta">{slopeOverlayStatus.label ?? 'Calculating the current 5 km terrain area...'}</p>
  }

  if (slopeOverlayStatus.state === 'error' || slopeOverlayStatus.state === 'unavailable') {
    return <p className="slope-meta">{slopeOverlayStatus.label}</p>
  }

  const guidance = !slopeSession.hasAnalysis
    ? 'Pan or zoom, then calculate the current 5 km terrain area.'
    : 'Terrain Slope only; not avalanche danger.'

  return (
    <p className="slope-meta">
      <span>{slopeOverlayStatus.label ?? guidance}</span>
      {slopeOverlayStatus.areaLabel ? <span> · {slopeOverlayStatus.areaLabel}</span> : null}
      {slopeOverlayStatus.coverageLabel ? <span> · {slopeOverlayStatus.coverageLabel}</span> : null}
    </p>
  )
}

function formatSlopeStatisticValue(value: number, digits = 1): string {
  return value.toFixed(digits)
}

function SlopeOverlayStatistics({
  isSlopeOverlayVisible,
  slopeOverlayStatus,
}: {
  isSlopeOverlayVisible: boolean
  slopeOverlayStatus: SlopeOverlayStatus
}) {
  if (!isSlopeOverlayVisible || !slopeOverlayStatus.statistics) {
    return null
  }

  const statistics = slopeOverlayStatus.statistics
  const coverageDiffKm2 = Math.max(0, statistics.requestedAreaKm2 - statistics.validAnalyzedAreaKm2)

  return (
    <div className="slope-stats" aria-label="Terrain slope statistics">
      <div className="slope-stats-grid">
        <div className="slope-stats-item">
          <span className="slope-stats-label">Average slope</span>
          <strong className="slope-stats-value">{formatSlopeStatisticValue(statistics.averageSlopeDegrees)}°</strong>
        </div>
        <div className="slope-stats-item">
          <span className="slope-stats-label">Maximum slope</span>
          <strong className="slope-stats-value">{formatSlopeStatisticValue(statistics.maxSlopeDegrees)}°</strong>
        </div>
        <div className="slope-stats-item">
          <span className="slope-stats-label">Analyzed area</span>
          <strong className="slope-stats-value">{formatSlopeStatisticValue(statistics.validAnalyzedAreaKm2, 2)} km²</strong>
        </div>
        <div className="slope-stats-item">
          <span className="slope-stats-label">Above threshold</span>
          <strong className="slope-stats-value">{formatSlopeStatisticValue(statistics.thresholdCoveragePercent)}%</strong>
        </div>
      </div>
      <p className="slope-stats-meta">
        Requested area: {formatSlopeStatisticValue(statistics.requestedAreaKm2, 2)} km² · Steep terrain: {formatSlopeStatisticValue(statistics.thresholdTerrainAreaKm2, 2)} km²
      </p>
      {coverageDiffKm2 > 0.005 ? (
        <p className="slope-stats-meta">
          Valid terrain coverage is {formatSlopeStatisticValue(statistics.validAnalyzedAreaKm2, 2)} km², {formatSlopeStatisticValue(coverageDiffKm2, 2)} km² less than the requested 5 × 5 km area.
        </p>
      ) : null}
    </div>
  )
}

function SlopeOverlayActions({
  isSlopeOverlayVisible,
  slopeSession,
  onAnalyzeArea,
}: {
  isSlopeOverlayVisible: boolean
  slopeSession: SlopeSessionState
  onAnalyzeArea: () => void
}) {
  if (!isSlopeOverlayVisible) {
    return null
  }

  const label = slopeSession.mode === 'loading'
    ? 'Calculating...'
    : (slopeSession.hasAnalysis ? 'Re-calculate' : 'Calculate')

  return (
    <div className="slope-action-row">
      <button type="button" className="slope-action-button" onClick={onAnalyzeArea} disabled={slopeSession.mode === 'loading'}>
        {label}
      </button>
    </div>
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
  avalancheSelection,
  isAvalancheOverlayVisible,
  isTerrainEnabled,
  isHillshadeVisible,
  isRadarPlaying,
  isRadarVisible,
  isSlopeOverlayVisible,
  isTrailsVisible,
  radarStatus,
  selectedRadarFrameIndex,
  slopeOverlayStatus,
  slopeSession,
  slopeThresholdDegrees,
  isSnowfallVisible,
  snowfallHour,
  snowfallStatus,
  trailsStatus,
  onAnalyzeArea,
  onAvalancheOverlayToggle,
  onHillshadeToggle,
  onRadarFrameSelect,
  onRadarPlaybackToggle,
  onRadarToggle,
  onSlopeOverlayToggle,
  onSlopeThresholdChange,
  onTerrainToggle,
  onTrailsToggle,
  onSnowfallToggle,
  onSnowfallHourChange,
}: ControlPanelProps) {
  return (
    <div className="control-stack" aria-label="Map controls">
      <AvalancheForecastSection>
        <AvalancheForecastPanel selection={avalancheSelection} />
        <div className="control-group">
          <SwitchRow
            label="Avalanche Forecast Overlay"
            checked={isAvalancheOverlayVisible}
            onToggle={onAvalancheOverlayToggle}
          />
          {isAvalancheOverlayVisible ? (
            <div className="avalanche-legend" aria-label="Official avalanche danger legend">
              {AVALANCHE_OVERLAY_LEGEND.map((item) => (
                <div className="avalanche-legend-item" key={item.label}>
                  <span className="avalanche-legend-swatch" style={{ backgroundColor: item.color }} aria-hidden="true" />
                  <span>{item.label}</span>
                </div>
              ))}
            </div>
          ) : null}
          {isAvalancheOverlayVisible && avalancheSelection.dataState === 'error' ? (
            <p className="slope-meta">Avalanche regions could not be loaded; no polygons are shown.</p>
          ) : null}
          {isAvalancheOverlayVisible && avalancheSelection.dataState === 'ready' && avalancheSelection.features.length === 0 ? (
            <p className="slope-meta">No forecast regions are available to display.</p>
          ) : null}
        </div>
      </AvalancheForecastSection>
      <AccordionSection title="Terrain" defaultOpen>
        <div className="control-group">
          <div className="control-subgroup">
            <p className="control-subgroup-title">Base map</p>
            <SwitchRow label="3D view" checked={isTerrainEnabled} onToggle={onTerrainToggle} />
            <SwitchRow
              label="Hill shading"
              checked={isHillshadeVisible}
              onToggle={onHillshadeToggle}
            />
            <SwitchRow label="Trails" checked={isTrailsVisible} onToggle={onTrailsToggle} />
            <TrailsMeta isTrailsVisible={isTrailsVisible} trailsStatus={trailsStatus} />
          </div>

          <div className="control-subgroup">
            <p className="control-subgroup-title">Terrain analysis</p>
            <SwitchRow
              label="Terrain slope"
              checked={isSlopeOverlayVisible}
              onToggle={onSlopeOverlayToggle}
            />
            {isSlopeOverlayVisible ? (
              <div className="slope-threshold-block">
                <div className="slope-threshold-row">
                  <span className="switch-row-label">Slope angle</span>
                  <span className="slope-threshold-value">≥ {slopeThresholdDegrees}°</span>
                </div>
                <input
                  className="slope-threshold-slider"
                  type="range"
                  min={0}
                  max={60}
                  step={1}
                  value={slopeThresholdDegrees}
                  onChange={(event) => onSlopeThresholdChange(Number(event.target.value))}
                  aria-label="Slope angle threshold in degrees"
                  aria-valuemin={0}
                  aria-valuemax={60}
                  aria-valuenow={slopeThresholdDegrees}
                  aria-valuetext={`${slopeThresholdDegrees} degrees`}
                />
              </div>
            ) : null}
            <SlopeOverlayActions
              isSlopeOverlayVisible={isSlopeOverlayVisible}
              slopeSession={slopeSession}
              onAnalyzeArea={onAnalyzeArea}
            />
            <SlopeOverlayMeta
              isSlopeOverlayVisible={isSlopeOverlayVisible}
              slopeOverlayStatus={slopeOverlayStatus}
              slopeSession={slopeSession}
            />
            <SlopeOverlayStatistics
              isSlopeOverlayVisible={isSlopeOverlayVisible}
              slopeOverlayStatus={slopeOverlayStatus}
            />
          </div>

          <div className="control-subgroup">
            <p className="control-subgroup-title">Weather overlays</p>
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
            <SwitchRow label="Snowfall accumulation" checked={isSnowfallVisible} onToggle={onSnowfallToggle} />
            {isSnowfallVisible ? (
              <div className="snowfall-controls">
                <label className="switch-row-label" htmlFor="snowfall-hour">Accumulation through hour {snowfallHour}</label>
                <input
                  id="snowfall-hour"
                  className="radar-slider"
                  type="range"
                  min={0}
                  max={72}
                  step={1}
                  value={snowfallHour}
                  onChange={(event) => onSnowfallHourChange(Number(event.target.value))}
                  aria-label="Snowfall accumulation forecast hour"
                />
                <div className="snowfall-legend" aria-label="Snowfall accumulation legend in inches">
                  <div className="snowfall-legend-bar" style={{ background: snowfallLegendGradient() }} />
                  <div className="radar-legend-labels">{SNOWFALL_RAMP.map((stop) => <span key={stop.value}>{stop.label}</span>)}</div>
                </div>
                <p className="radar-meta">Interpolated Open-Meteo model forecast; not an observation or high-resolution prediction.</p>
                {snowfallStatus.state === 'loading' ? <p className="radar-meta" role="status">Loading regional snowfall forecast…</p> : null}
                {['empty', 'error', 'rate-limited'].includes(snowfallStatus.state) ? <p className="radar-meta" role="status">{snowfallStatus.label}</p> : null}
                {snowfallStatus.state === 'ready' ? <p className="radar-meta" role="status">{snowfallStatus.resolutionKm} km effective spacing · {snowfallStatus.source}{snowfallStatus.model ? ` · ${snowfallStatus.model}` : ''}{snowfallStatus.failedPoints ? ` · ${snowfallStatus.failedPoints} unavailable samples` : ''}</p> : null}
              </div>
            ) : null}
          </div>
        </div>
      </AccordionSection>
    </div>
  )
}
