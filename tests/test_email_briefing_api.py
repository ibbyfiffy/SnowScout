from __future__ import annotations

from datetime import datetime
from types import SimpleNamespace
import smtplib
from zoneinfo import ZoneInfo

from fastapi.testclient import TestClient

from backend.app.email_briefing_service import (
    EMAIL_ENABLED_ENV,
    EmailBriefingError,
    EmailBriefingService,
    ResolvedBriefingMountain,
    SelectedMountainPayload,
    _rolling_48_hour_summary,
    get_email_briefing_service,
    validate_recipient_email,
)
from backend.app.main import create_app
from backend.app.weather_models import (
    ForecastWindow,
    HourlyForecastEntry,
    MountainComparisonResponse,
    MountainForecastResult,
    RequestedCoordinates,
    ResolvedCoordinates,
    TemperatureSummary,
    WeatherPointResponse,
    WeatherUnits,
)


class FakeWeatherService:
    def get_point_forecast(self, *, lat: float, lon: float, hours: int) -> WeatherPointResponse:
        assert hours == 48
        hourly = [
            HourlyForecastEntry(
                time=f'2026-12-08T{hour:02d}:00',
                temperature_2m=20.0 + (hour / 10.0),
                snowfall=0.1,
                precipitation=0.05,
                wind_speed_10m=12.0 + hour,
                wind_direction_10m=180.0,
                wind_gusts_10m=20.0 + hour,
            )
            for hour in range(48)
        ]
        return WeatherPointResponse(
            requested_coordinates=RequestedCoordinates(latitude=lat, longitude=lon),
            resolved_coordinates=ResolvedCoordinates(latitude=lat, longitude=lon),
            forecast_window=ForecastWindow(
                hours_requested=48,
                start_time='2026-12-08T00:00',
                end_time='2026-12-09T23:00',
                timezone='America/New_York',
                utc_offset_seconds=-18000,
            ),
            source='Open-Meteo Forecast API',
            source_url='https://api.open-meteo.com/v1/forecast',
            timezone_note='Local time.',
            units=WeatherUnits(
                temperature='°F',
                precipitation='inch',
                wind_speed='mph',
                wind_direction='°',
                wind_gust='mph',
                snowfall='inch',
                snowfall_source='inch',
                time='iso8601',
            ),
            hourly=hourly,
            total_forecast_snowfall=4.8,
            peak_hourly_wind_speed=59.0,
            peak_hourly_wind_gust=67.0,
            temperature_summary=TemperatureSummary(minimum=20.0, maximum=24.7, average=22.35),
        )

    def compare_mountain_forecasts(self, **kwargs) -> MountainComparisonResponse:
        mountain = kwargs['mountains'][0]
        return MountainComparisonResponse(
            requested_start_date='2026-12-08',
            requested_end_date='2026-12-08',
            date_semantics='Inclusive mountain-local calendar dates.',
            rankings=[MountainForecastResult(
                mountain_id=mountain.id,
                name=mountain.name,
                state=mountain.state,
                latitude=mountain.latitude,
                longitude=mountain.longitude,
                requested_start_date='2026-12-08',
                requested_end_date='2026-12-08',
                actual_start_time='2026-12-08T00:00',
                actual_end_time='2026-12-08T23:00',
                timezone='America/New_York',
                snowfall_total_inches=2.0,
                precipitation_total_inches=1.0,
                peak_wind_mph=25.0,
                peak_gust_mph=35.0,
                temperature_min_f=18.0,
                temperature_max_f=29.0,
                daily_weather=[],
                source='Open-Meteo Forecast API',
                model=None,
                limitations=[],
                elevation_m=1917.0,
                destination_type='mountain_summit',
                coordinate_type='summit',
            )],
            failures=[],
        )


class FakeOsmService:
    def __init__(self, available: bool = True) -> None:
        self.available = available

    def find_nearest_parking(self, *, latitude: float, longitude: float) -> dict[str, object]:
        if not self.available:
            return {
                'status': 'unavailable',
                'parking': None,
                'disclaimer': 'Mapped public trailhead parking only. Trail connectivity and parking availability are not verified.',
            }
        return {
            'status': 'ok',
            'parking': {
                'name': 'Pinkham Notch Trailhead Parking',
                'latitude': 44.257,
                'longitude': -71.253,
                'distance_m': 4300.2,
                'google_maps_url': 'https://www.google.com/maps/search/?api=1&query=44.257000,-71.253000',
            },
            'disclaimer': 'Mapped public trailhead parking only. Trail connectivity and parking availability are not verified.',
        }


class FakeSmtpClient:
    def __init__(self, *args, **kwargs) -> None:
        self.login_args = None
        self.sent_message = None
        self.events: list[str] = []

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, tb):
        return False

    def ehlo(self) -> None:
        self.events.append('ehlo')

    def starttls(self, *args, **kwargs) -> None:
        self.events.append('starttls')

    def login(self, email: str, password: str) -> None:
        self.events.append('login')
        self.login_args = (email, password)

    def send_message(self, message) -> None:
        self.events.append('send_message')
        self.sent_message = message


class PhaseFailingSmtpClient(FakeSmtpClient):
    def __init__(self, fail_phase: str) -> None:
        super().__init__()
        self.fail_phase = fail_phase

    def login(self, email: str, password: str) -> None:
        super().login(email, password)
        if self.fail_phase == 'auth_disconnect':
            raise smtplib.SMTPServerDisconnected('Connection unexpectedly closed')
        if self.fail_phase == 'auth_error':
            raise smtplib.SMTPAuthenticationError(535, b'auth failed')

    def send_message(self, message) -> None:
        self.events.append('send_message')
        if self.fail_phase == 'send_disconnect':
            raise smtplib.SMTPServerDisconnected('Connection unexpectedly closed')
        self.sent_message = message


class FakeResolver:
    def __init__(self) -> None:
        self.resolved = ResolvedBriefingMountain(
            mountain_id='gnis-1',
            name='Mount Washington',
            state='NH',
            latitude=44.2706,
            longitude=-71.3033,
            provenance='USGS GNIS summit',
            elevation_m=1917.0,
            destination_type='mountain_summit',
            coordinate_type='summit',
        )

    def _resolve_named_destination(self, name: str, *, state: str | None, summit_only: bool):
        assert summit_only is True
        assert name == 'Mount Washington'
        assert state == 'NH'
        return self.resolved.to_mountain()

    def _with_known_elevation(self, mountain):
        return mountain


def build_service(*, parking_available: bool = True) -> tuple[EmailBriefingService, FakeSmtpClient]:
    smtp_client = FakeSmtpClient()
    service = EmailBriefingService(
        FakeWeatherService(),
        osm_service=FakeOsmService(available=parking_available),
        investigation_agent=FakeResolver(),
        smtp_factory=lambda *args, **kwargs: smtp_client,
        now_provider=lambda: datetime(2026, 12, 8, 10, 0, tzinfo=ZoneInfo('America/New_York')),
    )
    return service, smtp_client


def sample_mountain() -> ResolvedBriefingMountain:
    return ResolvedBriefingMountain(
        mountain_id='gnis-1',
        name='Mount Washington',
        state='NH',
        latitude=44.2706,
        longitude=-71.3033,
        provenance='USGS GNIS summit',
        elevation_m=1917.0,
        destination_type='mountain_summit',
        coordinate_type='summit',
    )


def test_validate_recipient_email_rejects_invalid_values() -> None:
    assert validate_recipient_email('person@example.com') == 'person@example.com'
    try:
        validate_recipient_email('not-an-email')
    except EmailBriefingError as exc:
        assert exc.status_code == 422
    else:
        raise AssertionError('Expected invalid email to be rejected.')


def test_prepare_email_briefing_resolves_named_destination() -> None:
    service, _ = build_service()
    mountain = service.resolve_destination(message='Email Mount Washington, NH to skier@example.com')
    assert mountain.name == 'Mount Washington'
    assert mountain.state == 'NH'


def test_prepare_email_briefing_uses_selected_mountain_when_no_name_present() -> None:
    service, _ = build_service()
    mountain = service.resolve_destination(
        message='Email this mountain briefing to skier@example.com',
        selected_mountain=SelectedMountainPayload(
            mountain_id='selected-1',
            name='Mount Washington',
            state='NH',
            latitude=44.2706,
            longitude=-71.3033,
            provenance='USGS GNIS summit',
            elevation_m=1917.0,
        ),
    )
    assert mountain.name == 'Mount Washington'


def test_send_email_briefing_sends_inline_snapshot(monkeypatch) -> None:
    monkeypatch.setenv(EMAIL_ENABLED_ENV, 'true')
    monkeypatch.setenv('SMTP_EMAIL', 'sender@example.com')
    monkeypatch.setenv('SMTP_APP_PASSWORD', 'app-password')
    service, smtp_client = build_service()
    result = service.send_briefing(
        session_id='session-1',
        recipient_email='recipient@example.com',
        mountain=sample_mountain(),
        snapshot_png_base64='iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO7ZQ8kAAAAASUVORK5CYII=',
    )
    assert result['status'] == 'accepted'
    assert result['image_included'] is True
    assert smtp_client.sent_message['To'] == 'recipient@example.com'
    assert smtp_client.sent_message.get_content_type() == 'multipart/mixed'
    html_part = smtp_client.sent_message.get_body(preferencelist=('html',))
    assert html_part is not None
    assert 'cid:snowscout-map' in html_part.get_content()
    related_parts = [
        part for part in smtp_client.sent_message.walk()
        if part.get_content_disposition() == 'inline' and part.get_content_type() == 'image/png'
    ]
    assert any(part['Content-ID'] == '<snowscout-map>' for part in related_parts)
    attachment_names = [part.get_filename() for part in smtp_client.sent_message.iter_attachments()]
    assert 'snowscout-map.png' in attachment_names


def test_send_email_briefing_allows_missing_parking(monkeypatch) -> None:
    monkeypatch.setenv(EMAIL_ENABLED_ENV, 'true')
    monkeypatch.setenv('SMTP_EMAIL', 'sender@example.com')
    monkeypatch.setenv('SMTP_APP_PASSWORD', 'app-password')
    service, smtp_client = build_service(parking_available=False)
    result = service.send_briefing(
        session_id='session-2',
        recipient_email='recipient@example.com',
        mountain=sample_mountain(),
    )
    assert result['status'] == 'accepted'
    assert 'Unavailable' in smtp_client.sent_message.get_body(preferencelist=('plain',)).get_content()


def test_send_email_briefing_enforces_cooldown_and_duplicate_rules(monkeypatch) -> None:
    monkeypatch.setenv(EMAIL_ENABLED_ENV, 'true')
    monkeypatch.setenv('SMTP_EMAIL', 'sender@example.com')
    monkeypatch.setenv('SMTP_APP_PASSWORD', 'app-password')
    service, _ = build_service()
    times = iter([0.0, 0.0, 10.0, 70.0, 70.0])
    service.monotonic = lambda: next(times)
    service.send_briefing(session_id='cooldown', recipient_email='recipient@example.com', mountain=sample_mountain())
    try:
        service.send_briefing(session_id='cooldown', recipient_email='another@example.com', mountain=sample_mountain())
    except EmailBriefingError as exc:
        assert exc.status_code == 429
    else:
        raise AssertionError('Expected cooldown enforcement.')
    try:
        service.send_briefing(session_id='cooldown', recipient_email='recipient@example.com', mountain=sample_mountain())
    except EmailBriefingError as exc:
        assert exc.status_code == 409
    else:
        raise AssertionError('Expected duplicate protection.')


def test_send_email_briefing_route_returns_accepted_response(monkeypatch) -> None:
    monkeypatch.setenv(EMAIL_ENABLED_ENV, 'true')
    monkeypatch.setenv('SMTP_EMAIL', 'sender@example.com')
    monkeypatch.setenv('SMTP_APP_PASSWORD', 'app-password')
    app = create_app()
    service, _ = build_service()
    app.dependency_overrides[get_email_briefing_service] = lambda: service
    response = TestClient(app).post('/api/email-briefing/send', json={
        'session_id': 'api-session',
        'recipient_email': 'recipient@example.com',
        'mountain': {
            'mountain_id': sample_mountain().mountain_id,
            'name': sample_mountain().name,
            'state': sample_mountain().state,
            'latitude': sample_mountain().latitude,
            'longitude': sample_mountain().longitude,
            'provenance': sample_mountain().provenance,
            'elevation_m': sample_mountain().elevation_m,
            'destination_type': sample_mountain().destination_type,
            'coordinate_type': sample_mountain().coordinate_type,
        },
        'snapshot_png_base64': None,
        'snapshot_note': None,
    })
    app.dependency_overrides.clear()
    assert response.status_code == 200
    assert response.json()['status'] == 'accepted'



def build_forecast_with_values(
    *,
    temperatures: list[float | None],
    snowfall: list[float | None],
    precipitation: list[float | None],
    wind: list[float | None],
    gusts: list[float | None],
):
    count = len(temperatures)
    assert count == len(snowfall) == len(precipitation) == len(wind) == len(gusts)
    hourly = [
        SimpleNamespace(
            time=f'2026-12-08T{hour:02d}:00',
            temperature_2m=temperatures[hour],
            snowfall=snowfall[hour],
            precipitation=precipitation[hour],
            wind_speed_10m=wind[hour],
            wind_direction_10m=180.0,
            wind_gusts_10m=gusts[hour],
        )
        for hour in range(count)
    ]
    return SimpleNamespace(
        hourly=hourly,
        forecast_window=SimpleNamespace(
            start_time='2026-12-08T00:00',
            end_time='2026-12-09T23:00',
            timezone='America/New_York',
        ),
    )


def test_rolling_48_hour_summary_marks_partial_totals_incomplete() -> None:
    forecast = build_forecast_with_values(
        temperatures=[20.0, None, 24.0],
        snowfall=[0.0, None, 1.2],
        precipitation=[0.0, None, 0.3],
        wind=[12.0, None, 18.0],
        gusts=[20.0, None, 30.0],
    )
    summary = _rolling_48_hour_summary(forecast)
    assert summary['temperature_range'] == '20.0 °F to 24.0 °F (incomplete)'
    assert summary['snowfall_total'] == '1.2 in (incomplete)'
    assert summary['precipitation_total'] == '0.3 in (incomplete)'
    assert summary['peak_wind'] == '18.0 mph (incomplete)'
    assert summary['peak_gust'] == '30.0 mph (incomplete)'



def test_rolling_48_hour_summary_marks_missing_metrics_unavailable() -> None:
    forecast = build_forecast_with_values(
        temperatures=[None, None],
        snowfall=[None, None],
        precipitation=[None, None],
        wind=[None, None],
        gusts=[None, None],
    )
    summary = _rolling_48_hour_summary(forecast)
    assert summary['temperature_range'] == 'Unavailable'
    assert summary['snowfall_total'] == 'Unavailable'
    assert summary['precipitation_total'] == 'Unavailable'
    assert summary['peak_wind'] == 'Unavailable'
    assert summary['peak_gust'] == 'Unavailable'


class ExplodingWeatherService(FakeWeatherService):
    def get_point_forecast(self, *, lat: float, lon: float, hours: int) -> WeatherPointResponse:
        raise ValueError('raw failure details')



def test_send_email_briefing_sanitizes_unexpected_failures(monkeypatch) -> None:
    monkeypatch.setenv(EMAIL_ENABLED_ENV, 'true')
    monkeypatch.setenv('SMTP_EMAIL', 'sender@example.com')
    monkeypatch.setenv('SMTP_APP_PASSWORD', 'app-password')
    service = EmailBriefingService(
        ExplodingWeatherService(),
        osm_service=FakeOsmService(),
        investigation_agent=FakeResolver(),
        smtp_factory=lambda *args, **kwargs: FakeSmtpClient(),
        now_provider=lambda: datetime(2026, 12, 8, 10, 0, tzinfo=ZoneInfo('America/New_York')),
    )
    try:
        service.send_briefing(
            session_id='session-error',
            recipient_email='recipient@example.com',
            mountain=sample_mountain(),
        )
    except EmailBriefingError as exc:
        assert exc.status_code == 500
        assert exc.message == 'SnowScout could not finish building the email briefing.'
    else:
        raise AssertionError('Expected sanitized email briefing failure.')



def test_send_email_briefing_uses_starttls_for_plain_text(monkeypatch) -> None:
    monkeypatch.setenv(EMAIL_ENABLED_ENV, 'true')
    monkeypatch.setenv('SMTP_EMAIL', 'sender@example.com')
    monkeypatch.setenv('SMTP_APP_PASSWORD', 'app-password')
    monkeypatch.setenv('SMTP_SECURITY', 'starttls')
    monkeypatch.setenv('SMTP_PORT', '587')
    smtp_client = FakeSmtpClient()
    service = EmailBriefingService(
        FakeWeatherService(),
        osm_service=FakeOsmService(),
        investigation_agent=FakeResolver(),
        smtp_factory=lambda *args, **kwargs: FakeSmtpClient(),
        smtp_starttls_factory=lambda *args, **kwargs: smtp_client,
        now_provider=lambda: datetime(2026, 12, 8, 10, 0, tzinfo=ZoneInfo('America/New_York')),
    )
    result = service.send_briefing(
        session_id='smtp-starttls',
        recipient_email='recipient@example.com',
        mountain=sample_mountain(),
    )
    assert result['status'] == 'accepted'
    assert smtp_client.events == ['ehlo', 'starttls', 'ehlo', 'login', 'send_message']
    assert 'cid:snowscout-map' not in smtp_client.sent_message.as_string()



def test_send_email_briefing_falls_back_before_send_phase(monkeypatch, caplog) -> None:
    monkeypatch.setenv(EMAIL_ENABLED_ENV, 'true')
    monkeypatch.setenv('SMTP_EMAIL', 'sender@example.com')
    monkeypatch.setenv('SMTP_APP_PASSWORD', 'app-password')
    monkeypatch.delenv('SMTP_SECURITY', raising=False)
    monkeypatch.delenv('SMTP_PORT', raising=False)
    ssl_client = PhaseFailingSmtpClient('auth_disconnect')
    starttls_client = FakeSmtpClient()
    service = EmailBriefingService(
        FakeWeatherService(),
        osm_service=FakeOsmService(),
        investigation_agent=FakeResolver(),
        smtp_factory=lambda *args, **kwargs: ssl_client,
        smtp_starttls_factory=lambda *args, **kwargs: starttls_client,
        now_provider=lambda: datetime(2026, 12, 8, 10, 0, tzinfo=ZoneInfo('America/New_York')),
    )
    with caplog.at_level('INFO'):
        result = service.send_briefing(
            session_id='smtp-fallback',
            recipient_email='recipient@example.com',
            mountain=sample_mountain(),
        )
    assert result['status'] == 'accepted'
    assert ssl_client.events == ['ehlo', 'login']
    assert starttls_client.events == ['ehlo', 'starttls', 'ehlo', 'login', 'send_message']
    assert 'Retrying alternate SMTP transport before message acceptance.' in caplog.text
    assert 'app-password' not in caplog.text



def test_send_email_briefing_does_not_retry_after_send_disconnect(monkeypatch, caplog) -> None:
    monkeypatch.setenv(EMAIL_ENABLED_ENV, 'true')
    monkeypatch.setenv('SMTP_EMAIL', 'sender@example.com')
    monkeypatch.setenv('SMTP_APP_PASSWORD', 'app-password')
    monkeypatch.delenv('SMTP_SECURITY', raising=False)
    monkeypatch.delenv('SMTP_PORT', raising=False)
    ssl_client = PhaseFailingSmtpClient('send_disconnect')
    starttls_client = FakeSmtpClient()
    service = EmailBriefingService(
        FakeWeatherService(),
        osm_service=FakeOsmService(),
        investigation_agent=FakeResolver(),
        smtp_factory=lambda *args, **kwargs: ssl_client,
        smtp_starttls_factory=lambda *args, **kwargs: starttls_client,
        now_provider=lambda: datetime(2026, 12, 8, 10, 0, tzinfo=ZoneInfo('America/New_York')),
    )
    with caplog.at_level('WARNING'):
        try:
            service.send_briefing(
                session_id='smtp-send-fail',
                recipient_email='recipient@example.com',
                mountain=sample_mountain(),
            )
        except EmailBriefingError as exc:
            assert exc.status_code == 502
            assert exc.message == 'Email sending failed during send.'
        else:
            raise AssertionError('Expected SMTP send failure.')
    assert ssl_client.events == ['ehlo', 'login', 'send_message']
    assert starttls_client.events == []
    assert 'phase=send' in caplog.text
    assert 'app-password' not in caplog.text



def test_send_email_briefing_formats_human_readable_timestamps(monkeypatch) -> None:
    monkeypatch.setenv(EMAIL_ENABLED_ENV, 'true')
    monkeypatch.setenv('SMTP_EMAIL', 'sender@example.com')
    monkeypatch.setenv('SMTP_APP_PASSWORD', 'app-password')
    service, smtp_client = build_service()
    service.send_briefing(
        session_id='session-time',
        recipient_email='recipient@example.com',
        mountain=sample_mountain(),
    )
    plain = smtp_client.sent_message.get_body(preferencelist=('plain',)).get_content()
    html = smtp_client.sent_message.get_body(preferencelist=('html',)).get_content()
    assert 'Dec 08, 2026 at 12:00 AM EST' in plain
    assert 'Dec 09, 2026 at 11:00 PM EST' in plain
    assert 'generated Dec 08, 2026 at 10:00 AM EST' in plain
    assert 'Dec 08, 2026 at 12:00 AM EST' in html


def test_send_email_briefing_reports_disabled_feature(monkeypatch) -> None:
    monkeypatch.delenv(EMAIL_ENABLED_ENV, raising=False)
    monkeypatch.delenv('SMTP_EMAIL', raising=False)
    monkeypatch.delenv('SMTP_APP_PASSWORD', raising=False)
    service, _ = build_service()
    try:
        service.send_briefing(
            session_id='disabled-session',
            recipient_email='recipient@example.com',
            mountain=sample_mountain(),
        )
    except EmailBriefingError as exc:
        assert exc.status_code == 503
        assert exc.message == 'Email briefing is disabled on this server.'
    else:
        raise AssertionError('Expected disabled email briefing error.')



def test_send_email_briefing_reports_missing_credentials(monkeypatch) -> None:
    monkeypatch.setenv(EMAIL_ENABLED_ENV, 'true')
    monkeypatch.delenv('SMTP_EMAIL', raising=False)
    monkeypatch.delenv('SMTP_APP_PASSWORD', raising=False)
    service, _ = build_service()
    try:
        service.send_briefing(
            session_id='missing-creds',
            recipient_email='recipient@example.com',
            mountain=sample_mountain(),
        )
    except EmailBriefingError as exc:
        assert exc.status_code == 503
        assert exc.message == 'SnowScout email credentials are not configured on the server.'
    else:
        raise AssertionError('Expected missing credentials error.')
