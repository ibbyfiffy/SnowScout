from __future__ import annotations

import base64
import hashlib
import logging
import os
import re
import smtplib
import socket
import ssl
import time
from dataclasses import dataclass, field
from datetime import datetime
from email.message import EmailMessage
from html import escape
from typing import Any, Callable
from zoneinfo import ZoneInfo

from .investigation_service import (
    InvestigationError,
    OpenAIInvestigationAgent,
    extract_explicit_destinations,
    infer_state_code,
)
from .mountain_registry import Mountain
from .osm_service import OverpassOsmService, get_osm_service
from .weather_models import WeatherPointResponse
from .weather_service import OpenMeteoWeatherService

EMAIL_ENABLED_ENV = 'EMAIL_BRIEFING_ENABLED'
SMTP_EMAIL_ENV = 'SMTP_EMAIL'
SMTP_PASSWORD_ENV = 'SMTP_APP_PASSWORD'
SMTP_HOST_ENV = 'SMTP_HOST'
SMTP_PORT_ENV = 'SMTP_PORT'
SMTP_SECURITY_ENV = 'SMTP_SECURITY'
SMTP_TIMEOUT_SECONDS_ENV = 'SMTP_TIMEOUT_SECONDS'
DEFAULT_SMTP_HOST = 'smtp.gmail.com'
DEFAULT_SMTP_SSL_PORT = 465
DEFAULT_SMTP_STARTTLS_PORT = 587
DEFAULT_SMTP_TIMEOUT_SECONDS = 20
MAX_EMAILS_PER_SESSION = 3
SESSION_COOLDOWN_SECONDS = 60
RECIPIENT_PATTERN = re.compile(r'\b[A-Z0-9._%+-]+@[A-Z0-9.-]+\.[A-Z]{2,}\b', re.IGNORECASE)
logger = logging.getLogger(__name__)


class EmailBriefingError(Exception):
    def __init__(self, message: str, *, status_code: int = 400) -> None:
        super().__init__(message)
        self.message = message
        self.status_code = status_code


class SmtpPhaseError(Exception):
    def __init__(self, phase: str, cause: Exception) -> None:
        super().__init__(phase)
        self.phase = phase
        self.cause = cause


@dataclass(frozen=True, slots=True)
class SelectedMountainPayload:
    mountain_id: str | None
    name: str
    state: str
    latitude: float
    longitude: float
    provenance: str
    elevation_m: float | None = None
    destination_type: str = 'mountain_summit'
    coordinate_type: str = 'summit'

    def to_mountain(self) -> Mountain:
        return Mountain(
            id=self.mountain_id or f'selected-{normalize_email_token(self.name)}-{self.state.casefold()}',
            name=self.name,
            latitude=self.latitude,
            longitude=self.longitude,
            state=self.state,
            provenance=self.provenance,
            elevation_m=self.elevation_m,
            destination_type=self.destination_type,
            coordinate_type=self.coordinate_type,
        )


@dataclass(frozen=True, slots=True)
class ResolvedBriefingMountain:
    mountain_id: str
    name: str
    state: str
    latitude: float
    longitude: float
    provenance: str
    elevation_m: float | None
    destination_type: str
    coordinate_type: str

    @classmethod
    def from_mountain(cls, mountain: Mountain) -> ResolvedBriefingMountain:
        return cls(
            mountain_id=mountain.id,
            name=mountain.name,
            state=mountain.state,
            latitude=mountain.latitude,
            longitude=mountain.longitude,
            provenance=mountain.provenance,
            elevation_m=mountain.elevation_m,
            destination_type=mountain.destination_type,
            coordinate_type=mountain.coordinate_type,
        )

    def to_mountain(self) -> Mountain:
        return Mountain(
            id=self.mountain_id,
            name=self.name,
            latitude=self.latitude,
            longitude=self.longitude,
            state=self.state,
            provenance=self.provenance,
            elevation_m=self.elevation_m,
            destination_type=self.destination_type,
            coordinate_type=self.coordinate_type,
        )


@dataclass(slots=True)
class BriefingSessionState:
    sent_count: int = 0
    last_sent_at: float | None = None
    sent_fingerprints: set[str] = field(default_factory=set)


@dataclass(frozen=True, slots=True)
class SmtpTransportConfig:
    host: str
    port: int
    security: str
    timeout_seconds: float


def _parse_smtp_port(raw_value: str) -> int | None:
    candidate = raw_value.strip()
    if not candidate:
        return None
    try:
        port = int(candidate)
    except ValueError as exc:
        raise EmailBriefingError('SnowScout SMTP port configuration is invalid.', status_code=500) from exc
    if port <= 0:
        raise EmailBriefingError('SnowScout SMTP port configuration is invalid.', status_code=500)
    return port


def _smtp_timeout_seconds() -> float:
    candidate = os.getenv(SMTP_TIMEOUT_SECONDS_ENV, '').strip()
    if not candidate:
        return float(DEFAULT_SMTP_TIMEOUT_SECONDS)
    try:
        timeout = float(candidate)
    except ValueError as exc:
        raise EmailBriefingError('SnowScout SMTP timeout configuration is invalid.', status_code=500) from exc
    if timeout <= 0:
        raise EmailBriefingError('SnowScout SMTP timeout configuration is invalid.', status_code=500)
    return timeout


def _smtp_transport_candidates() -> list[SmtpTransportConfig]:
    host = os.getenv(SMTP_HOST_ENV, '').strip() or DEFAULT_SMTP_HOST
    configured_port = _parse_smtp_port(os.getenv(SMTP_PORT_ENV, ''))
    configured_security = os.getenv(SMTP_SECURITY_ENV, '').strip().casefold()
    if configured_security and configured_security not in {'ssl', 'starttls'}:
        raise EmailBriefingError('SnowScout SMTP security must be ssl or starttls.', status_code=500)
    timeout_seconds = _smtp_timeout_seconds()
    if configured_security:
        security = configured_security
    elif configured_port == DEFAULT_SMTP_STARTTLS_PORT:
        security = 'starttls'
    else:
        security = 'ssl'
    primary_port = configured_port or (DEFAULT_SMTP_SSL_PORT if security == 'ssl' else DEFAULT_SMTP_STARTTLS_PORT)
    candidates = [SmtpTransportConfig(host=host, port=primary_port, security=security, timeout_seconds=timeout_seconds)]
    if configured_port is None and not configured_security:
        alternate_security = 'starttls' if security == 'ssl' else 'ssl'
        alternate_port = DEFAULT_SMTP_STARTTLS_PORT if alternate_security == 'starttls' else DEFAULT_SMTP_SSL_PORT
        candidates.append(SmtpTransportConfig(host=host, port=alternate_port, security=alternate_security, timeout_seconds=timeout_seconds))
    return candidates


def normalize_email_token(value: str) -> str:
    return '-'.join(re.findall(r'[a-z0-9]+', value.casefold())) or 'mountain'


def validate_recipient_email(value: str) -> str:
    candidate = value.strip()
    if not RECIPIENT_PATTERN.fullmatch(candidate):
        raise EmailBriefingError('Please provide a valid recipient email address.', status_code=422)
    return candidate


def _format_number(value: float | None, suffix: str, *, digits: int = 1) -> str:
    if value is None:
        return 'Unavailable'
    return f'{value:.{digits}f} {suffix}'


def _format_temperature_range(minimum: float | None, maximum: float | None) -> str:
    if minimum is None or maximum is None:
        return 'Unavailable'
    return f'{minimum:.1f} °F to {maximum:.1f} °F'


def _format_local_timestamp(value: str, timezone_name: str) -> str:
    try:
        timestamp = datetime.fromisoformat(value)
    except ValueError:
        return value
    try:
        timezone = ZoneInfo(timezone_name)
    except Exception:
        timezone = ZoneInfo('America/New_York')
    if timestamp.tzinfo is None:
        timestamp = timestamp.replace(tzinfo=timezone)
    else:
        timestamp = timestamp.astimezone(timezone)
    return timestamp.strftime('%b %d, %Y at %I:%M %p %Z')


def _format_local_window(start_time: str, end_time: str, timezone_name: str) -> str:
    return f'{_format_local_timestamp(start_time, timezone_name)} to {_format_local_timestamp(end_time, timezone_name)}'


def _format_incomplete_value(value: str, *, incomplete: bool) -> str:
    if value == 'Unavailable':
        return value
    if incomplete:
        return f'{value} (incomplete)'
    return value


def _summarize_total(values: list[float | None], suffix: str) -> str:
    present = [value for value in values if value is not None]
    if not present:
        return 'Unavailable'
    total = round(sum(present), 3)
    return _format_incomplete_value(
        _format_number(total, suffix),
        incomplete=len(present) != len(values),
    )


def _summarize_peak(values: list[float | None], suffix: str) -> str:
    present = [value for value in values if value is not None]
    if not present:
        return 'Unavailable'
    return _format_incomplete_value(
        _format_number(max(present), suffix),
        incomplete=len(present) != len(values),
    )


def _summarize_temperature_range(values: list[float | None]) -> str:
    present = [value for value in values if value is not None]
    if not present:
        return 'Unavailable'
    return _format_incomplete_value(
        _format_temperature_range(min(present), max(present)),
        incomplete=len(present) != len(values),
    )


def _rolling_48_hour_summary(forecast: WeatherPointResponse) -> dict[str, Any]:
    entries = forecast.hourly[:48]
    if not entries:
        return {
            'temperature_range': 'Unavailable',
            'snowfall_total': 'Unavailable',
            'precipitation_total': 'Unavailable',
            'peak_wind': 'Unavailable',
            'peak_gust': 'Unavailable',
            'start_time': forecast.forecast_window.start_time,
            'end_time': forecast.forecast_window.end_time,
        }
    temperatures = [getattr(item, 'temperature_2m', None) for item in entries]
    snowfall_values = [getattr(item, 'snowfall', None) for item in entries]
    precipitation_values = [getattr(item, 'precipitation', None) for item in entries]
    wind_values = [getattr(item, 'wind_speed_10m', None) for item in entries]
    gust_values = [getattr(item, 'wind_gusts_10m', None) for item in entries]
    return {
        'temperature_range': _summarize_temperature_range(temperatures),
        'snowfall_total': _summarize_total(snowfall_values, 'in'),
        'precipitation_total': _summarize_total(precipitation_values, 'in'),
        'peak_wind': _summarize_peak(wind_values, 'mph'),
        'peak_gust': _summarize_peak(gust_values, 'mph'),
        'start_time': entries[0].time,
        'end_time': entries[-1].time,
    }


def extract_email_destination_names(message: str) -> list[str]:
    names = extract_explicit_destinations(message)
    if names:
        return names
    match = re.search(r'\b(?:email|e-mail|mail|send)\b\s+(.+?)(?:\s+to\s+' + RECIPIENT_PATTERN.pattern + r')?[.?!]*$', message, re.IGNORECASE)
    if not match:
        return []
    candidate = match.group(1).strip()
    candidate = re.sub(r'^\b(?:me|this|that)\b\s+', '', candidate, flags=re.IGNORECASE)
    candidate = re.sub(r'\b(?:briefing|report|forecast|map|snapshot)\b', '', candidate, flags=re.IGNORECASE)
    return extract_explicit_destinations(f'Analyze {candidate.strip()}')


@dataclass(slots=True)
class EmailBriefingService:
    weather_service: OpenMeteoWeatherService
    osm_service: OverpassOsmService = field(default_factory=get_osm_service)
    investigation_agent: OpenAIInvestigationAgent | None = None
    smtp_factory: Callable[..., Any] = smtplib.SMTP_SSL
    smtp_starttls_factory: Callable[..., Any] = smtplib.SMTP
    monotonic: Callable[[], float] = time.monotonic
    now_provider: Callable[[], datetime] = lambda: datetime.now(ZoneInfo('America/New_York'))
    sessions: dict[str, BriefingSessionState] = field(default_factory=dict)

    def __post_init__(self) -> None:
        if self.investigation_agent is None:
            self.investigation_agent = OpenAIInvestigationAgent(self.weather_service)

    def resolve_destination(
        self,
        *,
        message: str,
        selected_mountain: SelectedMountainPayload | None = None,
    ) -> ResolvedBriefingMountain:
        names = extract_email_destination_names(message)
        state_message = re.sub(r'\s+to\s+' + RECIPIENT_PATTERN.pattern + r'[.?!]*$', '', message, flags=re.IGNORECASE)
        state = infer_state_code(state_message) or infer_state_code(message)
        if len(names) > 1:
            raise EmailBriefingError('Please request an email briefing for one mountain at a time.', status_code=422)
        if names:
            try:
                mountain = self.investigation_agent._resolve_named_destination(names[0], state=state, summit_only=True)
            except InvestigationError as exc:
                raise EmailBriefingError(exc.message, status_code=exc.status_code) from exc
            return ResolvedBriefingMountain.from_mountain(mountain)
        if selected_mountain is None:
            raise EmailBriefingError('Which mountain should I email a briefing for?', status_code=422)
        selected = selected_mountain.to_mountain()
        try:
            resolved = self.investigation_agent._resolve_named_destination(selected.name, state=selected.state, summit_only=True)
            return ResolvedBriefingMountain.from_mountain(resolved)
        except InvestigationError:
            enriched = self.investigation_agent._with_known_elevation(selected)
            return ResolvedBriefingMountain.from_mountain(enriched)

    def send_briefing(
        self,
        *,
        session_id: str,
        recipient_email: str,
        mountain: ResolvedBriefingMountain,
        snapshot_png_base64: str | None = None,
        snapshot_note: str | None = None,
    ) -> dict[str, Any]:
        try:
            self._ensure_enabled()
            if not session_id.strip():
                raise EmailBriefingError('A briefing session identifier is required.', status_code=422)
            recipient = validate_recipient_email(recipient_email)
            self._enforce_send_limits(session_id=session_id, recipient_email=recipient, mountain_id=mountain.mountain_id)
            report = self._build_report(mountain)
            message = self._build_message(
                recipient_email=recipient,
                mountain=mountain,
                report=report,
                snapshot_png_base64=snapshot_png_base64,
                snapshot_note=snapshot_note,
            )
            smtp_email = os.getenv(SMTP_EMAIL_ENV, '').strip()
            smtp_password = os.getenv(SMTP_PASSWORD_ENV, '').strip()
            if not smtp_email or not smtp_password:
                raise EmailBriefingError('SnowScout email credentials are not configured on the server.', status_code=503)
            self._send_via_smtp(message=message, smtp_email=smtp_email, smtp_password=smtp_password)
        except EmailBriefingError:
            raise
        except Exception as exc:
            logger.exception('Unexpected email briefing failure mountain=%s state=%s', mountain.name, mountain.state)
            raise EmailBriefingError('SnowScout could not finish building the email briefing.', status_code=500) from exc
        self._record_send(session_id=session_id, recipient_email=recipient, mountain_id=mountain.mountain_id)
        return {
            'status': 'accepted',
            'recipient_email': recipient,
            'mountain_name': mountain.name,
            'mountain_state': mountain.state,
            'image_included': bool(snapshot_png_base64),
            'message': f'Email accepted for {recipient}.',
        }

    def _ensure_enabled(self) -> None:
        enabled = os.getenv(EMAIL_ENABLED_ENV, '').strip().casefold()
        if enabled not in {'1', 'true', 'yes', 'on'}:
            raise EmailBriefingError('Email briefing is disabled on this server.', status_code=503)

    def _session_state(self, session_id: str) -> BriefingSessionState:
        return self.sessions.setdefault(session_id, BriefingSessionState())

    def _fingerprint(self, recipient_email: str, mountain_id: str) -> str:
        return hashlib.sha256(f'{recipient_email.casefold()}::{mountain_id}'.encode('utf-8')).hexdigest()

    def _enforce_send_limits(self, *, session_id: str, recipient_email: str, mountain_id: str) -> None:
        state = self._session_state(session_id)
        now = self.monotonic()
        if state.sent_count >= MAX_EMAILS_PER_SESSION:
            raise EmailBriefingError('This SnowScout session has already sent three emails.', status_code=429)
        if state.last_sent_at is not None and (now - state.last_sent_at) < SESSION_COOLDOWN_SECONDS:
            remaining = int(SESSION_COOLDOWN_SECONDS - (now - state.last_sent_at))
            raise EmailBriefingError(f'Please wait about {max(1, remaining)} seconds before sending another email.', status_code=429)
        if self._fingerprint(recipient_email, mountain_id) in state.sent_fingerprints:
            raise EmailBriefingError('This mountain briefing was already sent to that recipient in this session.', status_code=409)

    def _record_send(self, *, session_id: str, recipient_email: str, mountain_id: str) -> None:
        state = self._session_state(session_id)
        state.sent_count += 1
        state.last_sent_at = self.monotonic()
        state.sent_fingerprints.add(self._fingerprint(recipient_email, mountain_id))

    def _log_smtp_diagnostic(self, *, config: SmtpTransportConfig, phase: str, outcome: str, exc: Exception | None = None) -> None:
        details = {'host': config.host, 'port': config.port, 'security': config.security, 'phase': phase, 'outcome': outcome}
        if exc is None:
            logger.info('SMTP diagnostic host=%s port=%s security=%s phase=%s outcome=%s', details['host'], details['port'], details['security'], details['phase'], details['outcome'])
            return
        logger.warning(
            'SMTP diagnostic host=%s port=%s security=%s phase=%s outcome=%s error_type=%s',
            details['host'],
            details['port'],
            details['security'],
            details['phase'],
            details['outcome'],
            exc.__class__.__name__,
        )

    def _send_with_transport(
        self,
        *,
        config: SmtpTransportConfig,
        smtp_email: str,
        smtp_password: str,
        message: EmailMessage,
        use_starttls: bool,
    ) -> None:
        phase = 'connect'
        factory = self.smtp_starttls_factory if use_starttls else self.smtp_factory
        try:
            with factory(config.host, config.port, timeout=config.timeout_seconds) as client:
                if hasattr(client, 'ehlo'):
                    client.ehlo()
                if use_starttls:
                    phase = 'tls'
                    try:
                        client.starttls(context=ssl.create_default_context())
                    except TypeError:
                        client.starttls()
                    if hasattr(client, 'ehlo'):
                        client.ehlo()
                phase = 'auth'
                client.login(smtp_email, smtp_password)
                phase = 'send'
                client.send_message(message)
                self._log_smtp_diagnostic(config=config, phase=phase, outcome='success')
        except smtplib.SMTPAuthenticationError:
            raise
        except (smtplib.SMTPServerDisconnected, smtplib.SMTPConnectError, smtplib.SMTPHeloError, smtplib.SMTPResponseException, TimeoutError, socket.timeout, OSError, ssl.SSLError) as exc:
            raise SmtpPhaseError(phase, exc) from exc

    def _send_via_smtp(self, *, message: EmailMessage, smtp_email: str, smtp_password: str) -> None:
        transports = _smtp_transport_candidates()
        last_error: EmailBriefingError | None = None
        for index, config in enumerate(transports):
            try:
                self._send_with_transport(
                    config=config,
                    smtp_email=smtp_email,
                    smtp_password=smtp_password,
                    message=message,
                    use_starttls=(config.security == 'starttls'),
                )
                return
            except smtplib.SMTPAuthenticationError as exc:
                self._log_smtp_diagnostic(config=config, phase='auth', outcome='failed', exc=exc)
                raise EmailBriefingError('Email authentication failed. Check the configured Gmail app password.', status_code=502) from exc
            except SmtpPhaseError as exc:
                phase = exc.phase
                self._log_smtp_diagnostic(config=config, phase=phase, outcome='failed', exc=exc.cause)
                is_pre_send_failure = phase != 'send'
                has_fallback = index + 1 < len(transports) and is_pre_send_failure
                if has_fallback:
                    logger.info('Retrying alternate SMTP transport before message acceptance.')
                    continue
                last_error = EmailBriefingError(f'Email sending failed during {phase}.', status_code=502)
                raise last_error from exc.cause
        if last_error is not None:
            raise last_error
        raise EmailBriefingError('Email sending failed during connect.', status_code=502)

    def _build_report(self, mountain: ResolvedBriefingMountain) -> dict[str, Any]:
        point_forecast = self.weather_service.get_point_forecast(lat=mountain.latitude, lon=mountain.longitude, hours=48)
        comparison = self.weather_service.compare_mountain_forecasts(
            start_date=self.now_provider().date(),
            end_date=self.now_provider().date(),
            mountains=[mountain.to_mountain()],
            metric='snowfall',
        )
        summary = next(iter(comparison.rankings), None)
        if summary is None:
            failure = comparison.failures[0]['error'] if comparison.failures else 'Forecast unavailable.'
            raise EmailBriefingError(failure, status_code=502)
        parking_result = self.osm_service.find_nearest_parking(latitude=mountain.latitude, longitude=mountain.longitude)
        return {
            'point_forecast': point_forecast,
            'daily_summary': summary,
            'rolling_48h': _rolling_48_hour_summary(point_forecast),
            'parking_result': parking_result,
            'generated_at': self.now_provider().isoformat(),
        }

    def _build_message(
        self,
        *,
        recipient_email: str,
        mountain: ResolvedBriefingMountain,
        report: dict[str, Any],
        snapshot_png_base64: str | None,
        snapshot_note: str | None,
    ) -> EmailMessage:
        point_forecast: WeatherPointResponse = report['point_forecast']
        daily_summary = report['daily_summary']
        rolling_48h = report['rolling_48h']
        parking_result = report['parking_result']
        current = point_forecast.hourly[0] if point_forecast.hourly else None
        parking = parking_result.get('parking') if isinstance(parking_result, dict) else None
        limitations = list(daily_summary.limitations)
        if snapshot_note:
            limitations.append(snapshot_note)
        if isinstance(parking_result, dict) and parking_result.get('status') != 'ok':
            limitations.append('Mapped public trailhead parking was unavailable for this destination.')
        disclaimer = parking_result.get('disclaimer') if isinstance(parking_result, dict) else None
        if disclaimer:
            limitations.append(str(disclaimer))

        text_lines = [
            f'SnowScout briefing for {mountain.name}, {mountain.state}',
            '',
            'Current conditions',
            f'- Temperature: {_format_number(current.temperature_2m if current else None, "°F")}',
            f'- Wind: {_format_number(current.wind_speed_10m if current else None, "mph")}',
            f'- Precipitation: {_format_number(current.precipitation if current else None, "in")}',
            f'- Snowfall: {_format_number(current.snowfall if current else None, "in")}',
            '',
            'Rolling 48-hour forecast',
            f'- Window: {_format_local_window(rolling_48h["start_time"], rolling_48h["end_time"], point_forecast.forecast_window.timezone)}',
            f'- Temperature range: {rolling_48h["temperature_range"]}',
            f'- Snowfall total: {rolling_48h["snowfall_total"]}',
            f'- Precipitation total: {rolling_48h["precipitation_total"]}',
            f'- Peak wind: {rolling_48h["peak_wind"]}',
            f'- Peak gust: {rolling_48h["peak_gust"]}',
            '',
            'Nearest mapped public trailhead parking',
        ]
        if parking:
            text_lines.extend([
                f'- Name: {parking["name"]}',
                f'- Coordinates: {parking["latitude"]:.6f}, {parking["longitude"]:.6f}',
                f'- Straight-line distance: {_format_number(parking["distance_m"] / 1000.0, "km")}',
                f'- Google Maps: {parking["google_maps_url"]}',
            ])
        else:
            text_lines.append('- Unavailable')
        text_lines.extend([
            '',
            'Sources and timestamps',
            f'- Weather: {point_forecast.source} ({_format_local_window(point_forecast.forecast_window.start_time, point_forecast.forecast_window.end_time, point_forecast.forecast_window.timezone)})',
            f'- Parking: OpenStreetMap / Overpass, generated {_format_local_timestamp(report["generated_at"], point_forecast.forecast_window.timezone)}',
        ])
        if limitations:
            text_lines.append('')
            text_lines.append('Limitations')
            text_lines.extend(f'- {item}' for item in dict.fromkeys(limitations))
        text_content = '\n'.join(text_lines)

        mountain_label = escape(f'{mountain.name}, {mountain.state}')
        if parking:
            parking_html = (
                f'<p><strong>{escape(str(parking["name"]))}</strong><br>'
                f'{parking["latitude"]:.6f}, {parking["longitude"]:.6f}<br>'
                f'Straight-line distance: {_format_number(parking["distance_m"] / 1000.0, "km")}<br>'
                f'<a href="{escape(str(parking["google_maps_url"]))}">Open in Google Maps</a></p>'
            )
        else:
            parking_html = '<p>Unavailable.</p>'
        image_reference = (
            '<p><img src="cid:snowscout-map" alt="SnowScout map snapshot" '
            'style="width:100%;max-width:880px;border-radius:14px;border:1px solid #d8dfd9"></p>'
            if snapshot_png_base64 else ''
        )
        html_limitations = ''.join(f'<li>{escape(item)}</li>' for item in dict.fromkeys(limitations))
        html_content = (
            '<html><body style="margin:0;padding:24px;background:#f4f7f3;font-family:Arial,sans-serif;color:#203227">'
            '<div style="max-width:900px;margin:0 auto;background:#ffffff;border-radius:18px;padding:24px 28px;box-shadow:0 12px 28px rgba(29,45,35,0.10)">'
            '<p style="margin:0 0 8px;font-size:12px;letter-spacing:0.12em;text-transform:uppercase;color:#5b7866">SnowScout</p>'
            f'<h1 style="margin:0 0 16px;font-size:28px;line-height:1.15">{mountain_label}</h1>'
            f'{image_reference}'
            '<h2 style="font-size:18px;margin:18px 0 10px">Current conditions</h2>'
            '<table style="width:100%;border-collapse:collapse"><tr>'
            f'<td style="padding:8px 0"><strong>Temperature</strong><br>{escape(_format_number(current.temperature_2m if current else None, "°F"))}</td>'
            f'<td style="padding:8px 0"><strong>Wind</strong><br>{escape(_format_number(current.wind_speed_10m if current else None, "mph"))}</td>'
            f'<td style="padding:8px 0"><strong>Precipitation</strong><br>{escape(_format_number(current.precipitation if current else None, "in"))}</td>'
            f'<td style="padding:8px 0"><strong>Snowfall</strong><br>{escape(_format_number(current.snowfall if current else None, "in"))}</td>'
            '</tr></table>'
            '<h2 style="font-size:18px;margin:20px 0 10px">Rolling 48-hour forecast</h2>'
            '<ul style="padding-left:18px;margin:0 0 12px">'
            f'<li><strong>Window:</strong> {escape(_format_local_window(rolling_48h["start_time"], rolling_48h["end_time"], point_forecast.forecast_window.timezone))}</li>'
            f'<li><strong>Temperature range:</strong> {escape(rolling_48h["temperature_range"])} </li>'
            f'<li><strong>Snowfall total:</strong> {escape(rolling_48h["snowfall_total"])} </li>'
            f'<li><strong>Precipitation total:</strong> {escape(rolling_48h["precipitation_total"])} </li>'
            f'<li><strong>Peak wind:</strong> {escape(rolling_48h["peak_wind"])} </li>'
            f'<li><strong>Peak gust:</strong> {escape(rolling_48h["peak_gust"])} </li>'
            '</ul>'
            '<h2 style="font-size:18px;margin:20px 0 10px">Nearest mapped public trailhead parking</h2>'
            f'{parking_html}'
            '<h2 style="font-size:18px;margin:20px 0 10px">Sources and timestamps</h2>'
            '<ul style="padding-left:18px;margin:0 0 12px">'
            f'<li><strong>Weather:</strong> {escape(point_forecast.source)} ({escape(_format_local_window(point_forecast.forecast_window.start_time, point_forecast.forecast_window.end_time, point_forecast.forecast_window.timezone))})</li>'
            f'<li><strong>Parking:</strong> OpenStreetMap / Overpass, generated {escape(_format_local_timestamp(report["generated_at"], point_forecast.forecast_window.timezone))}</li>'
            '</ul>'
            + (f'<h2 style="font-size:18px;margin:20px 0 10px">Limitations</h2><ul style="padding-left:18px;margin:0">{html_limitations}</ul>' if html_limitations else '')
            + '</div></body></html>'
        )

        message = EmailMessage()
        message['Subject'] = f'SnowScout briefing: {mountain.name}, {mountain.state}'
        message['From'] = os.getenv(SMTP_EMAIL_ENV, '').strip()
        message['To'] = recipient_email
        message.set_content(text_content)
        message.add_alternative(html_content, subtype='html')
        if snapshot_png_base64:
            snapshot_bytes = base64.b64decode(snapshot_png_base64)
            html_part = message.get_body(preferencelist=('html',))
            if html_part is not None:
                html_part.add_related(
                    snapshot_bytes,
                    maintype='image',
                    subtype='png',
                    cid='<snowscout-map>',
                    filename='snowscout-map-inline.png',
                    disposition='inline',
                )
            message.make_mixed()
            message.add_attachment(
                snapshot_bytes,
                maintype='image',
                subtype='png',
                filename='snowscout-map.png',
            )
        return message


_email_briefing_service = EmailBriefingService(OpenMeteoWeatherService())


def get_email_briefing_service() -> EmailBriefingService:
    return _email_briefing_service
