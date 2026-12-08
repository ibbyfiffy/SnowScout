# SnowScout Handoff

## Project Snapshot

SnowScout is a React + TypeScript + Vite frontend with a FastAPI backend for mountain-condition investigations. The current build includes weather, snowfall, terrain slope analysis, avalanche integration, AI investigations, trails, parking lookup, and email briefing delivery.

## Working Features

- `GET /health`
- `GET /api/weather/point`, `GET /api/weather/grid`, `GET /api/weather/snowfall-grid`, `GET /api/weather/mountains/compare`
- `GET /api/terrain/slope-grid`
- `GET /api/avalanche/forecasts`
- `GET /api/trails`, `GET /api/parking/nearest`
- `POST /api/investigate`, `POST /api/investigate/weather`
- `POST /api/email-briefing/prepare`, `POST /api/email-briefing/send`

## Operational Notes

- AI investigation requires server-side `OPENAI_API_KEY`; frontend never receives the key.
- Email briefing uses Gmail SMTP configuration and is gated by `EMAIL_BRIEFING_ENABLED`.
- Parking and trails use Overpass / OSM and can be unavailable or sparse by region.
- Avalanche information must preserve official source links, validity notices, and safety disclaimers.
- Snapshot capture temporarily changes map state and then restores the previous overlay and terrain-analysis settings.

## Latest Verification

- Backend: `173 passed`
- Frontend tests: `55 passed`
- Frontend lint: passed
- Frontend production build: passed

## Known Non-Blocking Issues

- Backend deprecation warnings from test dependencies/helpers
- Frontend Vite chunk-size warning during production build
- OSM and avalanche availability still depend on upstream services

## Safe Next Steps

- Manually verify browser flows for AI investigations, trails visibility, avalanche links, parking output, and email snapshot restoration
- Keep credentials in local/server environment configuration only
- Do not enable public email sending without deployment-side monitoring and abuse controls
