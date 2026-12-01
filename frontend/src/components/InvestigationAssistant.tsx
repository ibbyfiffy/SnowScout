import { useEffect, useRef, useState, type FormEvent } from 'react'
import {
  initialInvestigationSession,
  postInvestigation,
  postInvestigationWeatherDetails,
  replaceInvestigationSession,
  type InvestigationLocation,
} from '../lib/investigation'
import { investigationMetricText } from '../lib/investigationDisplay'

type ChatMessage = { id: number; role: 'user' | 'assistant'; text: string }

type InvestigationAssistantProps = {
  selectedMountainId: string | null
  onResults: (locations: InvestigationLocation[]) => void
  onSelectMountain: (mountainId: string) => void
}

function formatMeasurements(location: InvestigationLocation): string[] {
  const measurements: string[] = []
  const number = (value: number) => new Intl.NumberFormat(undefined, { maximumFractionDigits: 2 }).format(value)
  if (location.ranked_metric !== 'snowfall' && location.snowfall_total_inches !== null) {
    measurements.push(`Snow ${number(location.snowfall_total_inches)} in`)
  }
  if (location.ranked_metric !== 'wind_speed' && location.peak_wind_mph !== null) {
    measurements.push(`Peak wind ${number(location.peak_wind_mph)} mph`)
  }
  if (location.ranked_metric !== 'wind_gust' && location.peak_gust_mph !== null) {
    measurements.push(`Gust ${number(location.peak_gust_mph)} mph`)
  }
  if (location.temperature_min_f !== null && location.temperature_max_f !== null) {
    measurements.push(`Temp ${number(location.temperature_min_f)}–${number(location.temperature_max_f)} °F`)
  }
  return measurements
}

export function InvestigationAssistant({
  selectedMountainId,
  onResults,
  onSelectMountain,
}: InvestigationAssistantProps) {
  const [isExpanded, setIsExpanded] = useState(true)
  const [messages, setMessages] = useState<ChatMessage[]>([])
  const [session, setSession] = useState(initialInvestigationSession)
  const { locations } = session
  const [draft, setDraft] = useState('')
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [failedMessage, setFailedMessage] = useState<string | null>(null)
  const [hasSuccessfulResponse, setHasSuccessfulResponse] = useState(false)
  const [loadingDetailIds, setLoadingDetailIds] = useState<string[]>([])
  const nextMessageId = useRef(0)
  const feedRef = useRef<HTMLDivElement | null>(null)
  const requestSequenceRef = useRef(0)

  useEffect(() => {
    if (feedRef.current) feedRef.current.scrollTop = feedRef.current.scrollHeight
  }, [messages, locations, loading, error])

  async function send(message: string, addUserMessage: boolean) {
    if (loading) return
    const requestSequence = ++requestSequenceRef.current
    setLoading(true)
    setError(null)
    setFailedMessage(null)
    if (addUserMessage) {
      setMessages((current) => [...current, { id: nextMessageId.current++, role: 'user', text: message }])
    }

    try {
      const response = await postInvestigation(message, session.context)
      if (requestSequence !== requestSequenceRef.current) return
      const nextSession = replaceInvestigationSession(session, response)
      setSession(nextSession)
      setHasSuccessfulResponse(true)
      setMessages((current) => [...current, {
        id: nextMessageId.current++, role: 'assistant', text: response.answer,
      }])
      setDraft('')
      onResults(nextSession.locations)
    } catch (requestError) {
      if (requestSequence !== requestSequenceRef.current) return
      setError(requestError instanceof Error ? requestError.message : 'The investigation request failed.')
      setFailedMessage(message)
    } finally {
      if (requestSequence === requestSequenceRef.current) setLoading(false)
    }
  }

  async function loadWeatherDetails(location: InvestigationLocation) {
    if (location.weather_details_loaded || loadingDetailIds.includes(location.mountain_id) || !session.context) return
    setLoadingDetailIds((current) => [...current, location.mountain_id])
    try {
      const detailed = await postInvestigationWeatherDetails(location.mountain_id, session.context)
      setSession((current) => ({
        ...current,
        locations: current.locations.map((item) => item.mountain_id === detailed.mountain_id ? detailed : item),
      }))
    } catch (detailError) {
      setError(detailError instanceof Error ? detailError.message : 'Weather details could not be loaded.')
    } finally {
      setLoadingDetailIds((current) => current.filter((id) => id !== location.mountain_id))
    }
  }

  function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    const message = draft.trim()
    if (!message || loading) return
    void send(message, true)
  }

  const latestSource = locations.find((location) => location.source_url)
  const dateWindow = locations.find((location) => location.requested_start_date)
  const hasSkiResorts = locations.some((location) => location.destination_type === 'ski_resort')

  return (
    <section className={`investigation-section${hasSuccessfulResponse ? ' has-response' : ''}`} aria-label="AI Investigation Assistant">
      <button
        className="investigation-heading"
        type="button"
        aria-expanded={isExpanded}
        aria-controls="investigation-assistant-content"
        onClick={() => setIsExpanded((expanded) => !expanded)}
      >
        <span>AI Investigation Assistant</span>
        <span className="investigation-heading-status">{loading ? 'Investigating…' : isExpanded ? '−' : '+'}</span>
      </button>

      {isExpanded ? (
        <div id="investigation-assistant-content" className="investigation-content">
          <div ref={feedRef} className="investigation-feed" aria-live="polite" aria-busy={loading}>
            {messages.length === 0 ? (
              <p className="investigation-empty">Ask about mountain forecasts in a US region or within a radius.</p>
            ) : messages.map((message) => (
              <article className={`investigation-message ${message.role}`} key={message.id}>
                <span className="investigation-message-role">{message.role === 'user' ? 'You' : 'SnowScout'}</span>
                <p>{message.text}</p>
              </article>
            ))}
            {loading ? <p className="investigation-loading">Working on your investigation…</p> : null}
            {locations.length > 0 ? (
              <div className="investigation-results" aria-label="Structured mountain results">
                {dateWindow?.requested_start_date ? (
                  <p className="investigation-result-meta">
                    {dateWindow.requested_start_date === dateWindow.requested_end_date
                      ? dateWindow.requested_start_date
                      : `${dateWindow.requested_start_date} – ${dateWindow.requested_end_date}`}
                    {dateWindow.timezone ? ` · ${dateWindow.timezone}` : ''}
                  </p>
                ) : null}
                {locations.map((location) => (
                  <button
                    type="button"
                    key={location.mountain_id}
                    className={`investigation-result-row${selectedMountainId === location.mountain_id ? ' selected' : ''}`}
                    aria-pressed={selectedMountainId === location.mountain_id}
                    onClick={() => {
                      onSelectMountain(location.mountain_id)
                      void loadWeatherDetails(location)
                    }}
                  >
                    <span className="investigation-result-main">
                      <strong>{location.rank !== null ? `${location.rank}. ` : ''}{location.name}</strong>
                      <span>{location.destination_type === 'ski_resort' ? 'Ski Resort' : 'Mountain Summit'} · {location.coordinate_type === 'summit' ? 'Summit coordinates' : 'Representative resort coordinates'}</span>
                      {location.elevation_m !== null ? <span>Elevation {Math.round(location.elevation_m * 3.28084).toLocaleString()} ft</span> : null}
                      <span>{investigationMetricText(location)}</span>
                      {location.terrain_analysis_status === 'complete' || location.terrain_analysis_status === 'incomplete' ? (
                        <>
                          <span>Terrain: average slope {location.terrain_average_slope_degrees?.toFixed(2)}°, maximum {location.terrain_maximum_slope_degrees?.toFixed(2)}°</span>
                          <span>Valid terrain {location.terrain_valid_area_km2?.toFixed(2)} km² of {location.terrain_study_area_km2?.toFixed(2)} km²</span>
                          <span>≥ {location.terrain_threshold_degrees}°: {location.terrain_threshold_area_km2?.toFixed(2)} km² ({location.terrain_threshold_percent?.toFixed(2)}% of valid area)</span>
                          {location.terrain_analysis_status === 'incomplete' ? <span>Incomplete elevation coverage: {location.terrain_coverage_percent?.toFixed(2)}% valid</span> : null}
                        </>
                      ) : null}
                      {location.terrain_analysis_status === 'unavailable' ? <span>Terrain analysis unavailable: {location.terrain_analysis_error}</span> : null}
                      {!location.weather_details_loaded ? <span>{loadingDetailIds.includes(location.mountain_id) ? 'Loading full forecast…' : 'Select to load full forecast'}</span> : null}
                      {formatMeasurements(location).length ? <span>{formatMeasurements(location).join(' · ')}</span> : null}
                    </span>
                    <span className="investigation-result-coordinates">{location.latitude.toFixed(3)}, {location.longitude.toFixed(3)}</span>
                    {location.limitations.length ? <span className="investigation-result-limitation">{location.limitations.join(' ')}</span> : null}
                  </button>
                ))}
                <p className="investigation-attribution">
                  {latestSource?.source ?? 'USGS GNIS and OpenSkiData'}
                  {latestSource?.source_url ? <> · <a href={latestSource.source_url} target="_blank" rel="noreferrer">Source</a></> : null}
                  {latestSource?.model ? ` · Model: ${latestSource.model}` : null}
                  {dateWindow?.requested_start_date ? ' · Forecast estimates use the displayed summit or representative resort coordinates; local conditions may differ.' : null}
                  {dateWindow?.requested_start_date ? ' · Best among analyzed candidates.' : null}
                  {hasSkiResorts ? <> · Ski-area data from <a href="https://www.openskidata.org/" target="_blank" rel="noreferrer">OpenSkiData / OpenSkiMap.org</a>, © <a href="https://www.openstreetmap.org/copyright" target="_blank" rel="noreferrer">OpenStreetMap contributors (ODbL)</a>, Skimap.org, Who&apos;s On First, and Mapterhorn.</> : null}
                </p>
              </div>
            ) : hasSuccessfulResponse && messages.length > 0 ? (
              <p className="investigation-empty-results">No structured mountain locations were returned for this response.</p>
            ) : null}
          </div>

          {error ? (
            <div className="investigation-error" role="alert">
              <span>{error}</span>
              {failedMessage ? (
                <button type="button" className="investigation-retry" disabled={loading} onClick={() => void send(failedMessage, false)}>
                  Retry
                </button>
              ) : null}
            </div>
          ) : null}

          <form className="investigation-form" onSubmit={handleSubmit}>
            <label className="visually-hidden" htmlFor="investigation-message">Ask a mountain weather question</label>
            <textarea
              id="investigation-message"
              rows={3}
              maxLength={2000}
              placeholder="Ask about mountain weather…"
              value={draft}
              disabled={loading}
              onChange={(event) => setDraft(event.target.value)}
              onKeyDown={(event) => {
                if (event.key === 'Enter' && !event.shiftKey) {
                  event.preventDefault()
                  event.currentTarget.form?.requestSubmit()
                }
              }}
            />
            <button className="investigation-submit" type="submit" disabled={loading || !draft.trim()}>
              {loading ? 'Investigating…' : 'Investigate'}
            </button>
          </form>
        </div>
      ) : null}
    </section>
  )
}
