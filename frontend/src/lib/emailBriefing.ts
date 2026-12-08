import type { InvestigationLocation } from './investigation'

export type SelectedMountainRequest = {
  mountain_id: string | null
  name: string
  state: string
  latitude: number
  longitude: number
  provenance: string
  elevation_m: number | null
  destination_type: 'ski_resort' | 'mountain_summit'
  coordinate_type: 'summit' | 'representative_resort'
}

export type ResolvedBriefingMountain = {
  mountain_id: string
  name: string
  state: string
  latitude: number
  longitude: number
  provenance: string
  elevation_m: number | null
  destination_type: string
  coordinate_type: string
}

export type EmailPrepareResponse = {
  mountain: ResolvedBriefingMountain
}

export type EmailSendResponse = {
  status: 'accepted'
  recipient_email: string
  mountain_name: string
  mountain_state: string
  image_included: boolean
  message: string
}

export type EmailIntent = {
  isEmailRequest: boolean
  recipientEmail: string | null
  wantsSelectedMountain: boolean
}

export type SnapshotPadding = {
  top: number
  right: number
  bottom: number
  left: number
}

export const EMAIL_SNAPSHOT_REQUEST_EVENT = 'snowscout-email-snapshot-request'
export const EMAIL_SNAPSHOT_RESULT_EVENT = 'snowscout-email-snapshot-result'
const RECIPIENT_PATTERN = /\b[A-Z0-9._%+-]+@[A-Z0-9.-]+\.[A-Z]{2,}\b/i

export function parseEmailBriefingIntent(message: string): EmailIntent {
  const recipientEmail = message.match(RECIPIENT_PATTERN)?.[0] ?? null
  const isEmailRequest = /\b(?:email|e-mail|mail|send)\b/i.test(message)
    && (recipientEmail !== null || /\b(?:briefing|report|forecast|map|snapshot|this|selected|current)\b/i.test(message))
  const wantsSelectedMountain = /\b(?:this|selected|current|that)\s+mountain\b/i.test(message)
    || /\bemail\s+(?:this|that|selected|current)\b/i.test(message)
  return { isEmailRequest, recipientEmail, wantsSelectedMountain }
}

export function toSelectedMountainRequest(location: InvestigationLocation | null): SelectedMountainRequest | null {
  if (!location) return null
  return {
    mountain_id: location.mountain_id,
    name: location.name,
    state: location.state,
    latitude: location.latitude,
    longitude: location.longitude,
    provenance: location.provenance ?? location.source,
    elevation_m: location.elevation_m,
    destination_type: location.destination_type,
    coordinate_type: location.coordinate_type,
  }
}

export function extractRecipientEmail(message: string): string | null {
  return message.match(RECIPIENT_PATTERN)?.[0] ?? null
}

export function buildSnapshotPadding(width: number, height: number): SnapshotPadding {
  const targetSideRatio = Math.sqrt(0.5)
  const horizontalPad = Math.max(36, Math.round((width * (1 - targetSideRatio)) / 2))
  const verticalPad = Math.max(36, Math.round((height * (1 - targetSideRatio)) / 2))
  return {
    top: verticalPad,
    right: horizontalPad,
    bottom: verticalPad,
    left: horizontalPad,
  }
}

export function dataUrlToBase64(dataUrl: string): string {
  const parts = dataUrl.split(',', 2)
  return parts.length === 2 ? parts[1] : dataUrl
}

export async function prepareEmailBriefing(
  message: string,
  selectedMountain: SelectedMountainRequest | null,
  fetcher: typeof fetch = fetch,
): Promise<EmailPrepareResponse> {
  const response = await fetcher('/api/email-briefing/prepare', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ message, selected_mountain: selectedMountain }),
  })
  const payload: unknown = await response.json().catch(() => null)
  if (!response.ok) {
    const detail = typeof payload === 'object' && payload !== null && 'detail' in payload
      ? (payload as { detail?: unknown }).detail
      : null
    throw new Error(typeof detail === 'string' ? detail : `Email briefing preparation failed (HTTP ${response.status}).`)
  }
  return payload as EmailPrepareResponse
}

export async function sendEmailBriefing(
  sessionId: string,
  recipientEmail: string,
  mountain: ResolvedBriefingMountain,
  snapshotPngBase64: string | null,
  snapshotNote: string | null,
  fetcher: typeof fetch = fetch,
): Promise<EmailSendResponse> {
  const response = await fetcher('/api/email-briefing/send', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({
      session_id: sessionId,
      recipient_email: recipientEmail,
      mountain,
      snapshot_png_base64: snapshotPngBase64,
      snapshot_note: snapshotNote,
    }),
  })
  const payload: unknown = await response.json().catch(() => null)
  if (!response.ok) {
    const detail = typeof payload === 'object' && payload !== null && 'detail' in payload
      ? (payload as { detail?: unknown }).detail
      : null
    throw new Error(typeof detail === 'string' ? detail : `Email briefing send failed (HTTP ${response.status}).`)
  }
  return payload as EmailSendResponse
}
