import { useEffect, useRef, useState, type FormEvent } from 'react'
import {
  initialInvestigationSession,
  postInvestigation,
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
  if (location.ranked_metric !== 'snowfall' && location.snowfall_total_inches !== null) {
    measurements.push(`Snow ${location.snowfall_total_inches} in`)
  }
  if (location.ranked_metric !== 'wind_speed' && location.peak_wind_mph !== null) {
    measurements.push(`Peak wind ${location.peak_wind_mph} mph`)
  }
  if (location.ranked_metric !== 'wind_gust' && location.peak_gust_mph !== null) {
    measurements.push(`Gust ${location.peak_gust_mph} mph`)
  }
  if (location.temperature_min_f !== null && location.temperature_max_f !== null) {
    measurements.push(`Temp ${location.temperature_min_f}–${location.temperature_max_f} °F`)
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

  function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    const message = draft.trim()
    if (!message || loading) return
    void send(message, true)
  }

  const latestSource = locations.find((location) => location.source_url)
  const dateWindow = locations.find((location) => location.requested_start_date)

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
              <p className="investigation-empty">Ask about forecast snowfall, wind, or temperatures at New Hampshire mountains.</p>
            ) : messages.map((message) => (
              <article className={`investigation-message ${message.role}`} key={message.id}>
                <span className="investigation-message-role">{message.role === 'user' ? 'You' : 'SnowScout'}</span>
                <p>{message.text}</p>
              </article>
            ))}
            {loading ? <p className="investigation-loading">Checking mountain forecasts…</p> : null}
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
                    onClick={() => onSelectMountain(location.mountain_id)}
                  >
                    <span className="investigation-result-main">
                      <strong>{location.rank !== null ? `${location.rank}. ` : ''}{location.name}</strong>
                      <span>{investigationMetricText(location)}</span>
                      {formatMeasurements(location).length ? <span>{formatMeasurements(location).join(' · ')}</span> : null}
                    </span>
                    <span className="investigation-result-coordinates">{location.latitude.toFixed(3)}, {location.longitude.toFixed(3)}</span>
                    {location.limitations.length ? <span className="investigation-result-limitation">{location.limitations.join(' ')}</span> : null}
                  </button>
                ))}
                <p className="investigation-attribution">
                  {latestSource?.source ?? 'SnowScout mountain registry'}
                  {latestSource?.source_url ? <> · <a href={latestSource.source_url} target="_blank" rel="noreferrer">Source</a></> : null}
                  {latestSource?.model ? ` · Model: ${latestSource.model}` : null}
                  {dateWindow?.requested_start_date ? ' · Forecast estimates at registry coordinates; summit conditions may differ.' : null}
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
