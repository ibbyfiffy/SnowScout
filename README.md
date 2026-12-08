# SnowScout AI

SnowScout AI is a portfolio-ready mountain conditions workspace for exploring forecast weather, terrain steepness, official avalanche products, hiking trails, nearby trailhead parking, and AI-assisted investigations in one map-first interface.

SnowScout combines deterministic backend services with a constrained LLM orchestration layer so the assistant can resolve destinations, choose the right tools, and present readable results without fabricating mountain data.

> Safety: SnowScout is an educational planning aid, not a navigation tool, avalanche forecast authority, or substitute for professional judgment and official local guidance.

## Release

- Current release: `v1.0.0`
- Repository: `https://github.com/ibbyfiffy/SnowScout.git`
- Verified release checks on December 8, 2026: `180` backend tests passed, `55` frontend tests passed, `235` total automated tests passed, frontend lint passed, and production build passed.

## Features

- Interactive 2D/3D mountain map with terrain, hillshade, weather, avalanche, slope, and trails overlays
- Point weather forecasts plus regional snowfall discovery and multi-destination comparisons
- 5 x 5 km terrain slope analysis with threshold highlighting and compact terrain statistics
- Official Avalanche.org bulletin retrieval, zone matching, links, validity windows, and safety disclaimers
- AI investigation assistant with intent classification, destination resolution, structured comparisons, and Markdown rendering
- OSM/Overpass hiking trails overlay and nearest mapped public trailhead parking lookup
- Email mountain briefing with recipient validation, cooldowns, duplicate-send protection, structured mountain summaries, and parking context
- Map snapshot capture for email briefings that centers the resolved summit, enables terrain and trails, includes the 5 x 5 km slope analysis overlay, and embeds the image inline while preserving a downloadable PNG attachment

## Architecture

```mermaid
flowchart LR
    U[User] --> F[React + TypeScript + Vite UI]
    F --> M[MapLibre GL JS]
    F --> B[FastAPI backend]
    B --> AI[OpenAI Responses API]
    B --> WX[Open-Meteo]
    B --> AV[Avalanche.org]
    B --> OSM[Overpass / OpenStreetMap]
    B --> D1[Local GNIS summit data]
    B --> D2[Local ski resort data]
    B --> T[Terrain slope service]
    B --> SMTP[Gmail SMTP]
    AI -->|structured intent + tool orchestration| B
    B -->|GeoJSON / JSON responses| F
    M -->|interactive overlays + snapshot source| F
```

## Technology Stack

- Frontend: React, TypeScript, Vite, MapLibre GL JS
- Backend: Python, FastAPI, httpx, Pillow, smtplib/email
- AI: OpenAI Responses API with server-side tool orchestration
- Testing: `pytest`, Node built-in test runner, `oxlint`

## External APIs and Data Sources

- Open-Meteo for point and grid forecast weather data
- Avalanche.org for official avalanche bulletin metadata and map-layer products
- Overpass / OpenStreetMap for hiking trails and nearby trailhead parking features
- RainViewer for radar imagery
- Local USGS GNIS summit data and local ski resort data for destination resolution
- Browser-rendered DEM terrain and hillshade sources configured in the existing map UI

The release development GNIS summit database contained `68,693` summit records across the 50 U.S. states. The imported GNIS Domestic Names summit dataset does not include elevations, so many summit elevations remain unavailable unless SnowScout can supply them from existing local destination data.

## Quick Installation — Windows

**[Download SnowScout Windows Setup (ZIP)](https://github.com/ibbyfiffy/SnowScout/raw/refs/heads/main/installers/SnowScout_Windows_Setup.zip)**

1. Extract the ZIP, then open the `SnowScout_Setup` folder.
2. Double-click `Install-SnowScout.cmd` (not the PowerShell launcher).
3. Enter your optional OpenAI API key and Gmail sender address / Google app password, or leave those fields blank.
4. Click **Install and launch**. Setup downloads the v1.0.0 source, installs dependencies, builds the frontend and imports the GNIS and OpenSkiData geographic indexes.
5. Use the **SnowScout AI** desktop shortcut for subsequent launches. Keep the launcher console open; press Enter in it to stop the local server.

**Requirements:** Windows 10/11, internet access, Python 3.12 and Node.js 22.12+ (setup attempts to install missing prerequisites using Windows App Installer / winget). Dependency installation may prompt for elevation. No Git or manual server startup is required.

The installer runs SnowScout on your own computer, using a loopback address and an available local port. AI and email are optional; each user supplies their own credentials and pays for their own API usage. Credentials are stored in plaintext in your local `%LOCALAPPDATA%\SnowScout\app\.env` file, not uploaded to GitHub. Edit that file and restart to change settings. Never share it.

**Uninstall:** Stop the local server, delete `%LOCALAPPDATA%\SnowScout`, and remove the desktop shortcut. Shared Python and Node.js installations are not removed. Setup does not overwrite an existing installation.

**Status:** Unsigned scripted installer preview, successfully tested on the project author's Windows PC. Independent clean-machine testing remains pending. Review the scripts before running. No permanent PowerShell execution-policy change is required. Fresh dataset imports may yield different record counts.

## Local Setup

### Prerequisites

- Node.js 22.12+
- Python 3.11+
- Windows PowerShell

### Install

```powershell
npm install --prefix .\frontend
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r .\requirements.txt
Copy-Item .\.env.example .\.env
Copy-Item .\frontend\.env.example .\frontend\.env
```

SnowScout loads backend configuration from a local root `.env` file at startup. Existing process environment variables still take precedence. For manual source installation, generate the local geographic databases using the import instructions in [backend/data/DATASETS.md](backend/data/DATASETS.md) and the [GNIS importer](backend/scripts/import_gnis_summits.py). The Windows wizard performs these imports automatically.

### Development start

Backend:

```powershell
.\.venv\Scripts\Activate.ps1
uvicorn backend.app.main:app --reload --host 127.0.0.1 --port 8000
```

Frontend:

```powershell
npm run dev --prefix .\frontend
```

Open `http://localhost:5173`. Vite proxies relative `/api` requests to the local FastAPI server.

### Production build and start

Build the frontend:

```powershell
npm run build --prefix .\frontend
```

Start FastAPI:

```powershell
.\.venv\Scripts\Activate.ps1
uvicorn backend.app.main:app --host 127.0.0.1 --port 8000
```

Open `http://127.0.0.1:8000` in the browser. When `frontend/dist` exists, FastAPI serves the React app at `/` and keeps all `/api/*`, `/docs`, `/redoc`, and `/openapi.json` routes available. The frontend uses relative API requests in production, while preserving the existing Vite development workflow.

## Environment Variables

Use placeholders only. Keep secrets server-side.

### Root `.env` for backend

```dotenv
APP_ENV=development
APP_HOST=127.0.0.1
APP_PORT=8000
OPENAI_API_KEY=
OPENAI_MODEL=gpt-4.1-mini
EMAIL_BRIEFING_ENABLED=false
SMTP_EMAIL=
SMTP_APP_PASSWORD=
SMTP_HOST=smtp.gmail.com
SMTP_PORT=465
SMTP_SECURITY=ssl
SMTP_TIMEOUT_SECONDS=20
```

### `frontend/.env`

```dotenv
VITE_API_BASE_URL=/api
```

## Optional Service Setup

### OpenAI setup

`OPENAI_API_KEY` is only required for AI investigation endpoints. Weather, terrain, avalanche, trails, parking, and map features remain available without it. If the key is missing, AI investigation requests return a clear server configuration error.

- OpenAI API key setup: [OpenAI Help Center — Where do I find my OpenAI API Key?](https://help.openai.com/en/articles/4936850-where-do-i-find-my-openai-api-key)
- OpenAI key safety guidance: [OpenAI Help Center — Keeping your OpenAI account secure](https://help.openai.com/en/articles/8304786-keeping-your-openai-account-secure)

### Gmail SMTP setup

Email briefing is optional and disabled by default. To enable it, set `EMAIL_BRIEFING_ENABLED=true` and provide `SMTP_EMAIL` plus `SMTP_APP_PASSWORD`. If email is disabled or credentials are missing, SnowScout returns a clear optional-feature error instead of affecting the rest of the app.

- Gmail App Password setup: [Google Account Help — Sign in with app passwords](https://support.google.com/accounts/answer/185833?hl=en)
- Gmail App Password troubleshooting: [Google Account Help — Use or fix App password](https://support.google.com/accounts/answer/2461835?hl=en)

### Costs and credentials

SnowScout does not bundle paid provider access. Each user is responsible for supplying and funding their own OpenAI API key and, if they enable email delivery, their own Gmail account credentials and app password. OpenAI API usage may incur token-based charges, and email delivery depends on the limits and policies of the configured Google account.

## Example Prompts

- `What's the weather at Mount Washington, NH?`
- `Analyze weather, terrain, and avalanche conditions at Mt Washington, NH.`
- `Compare Mount Washington and Mount Lafayette in NH.`
- `Find 3 mountains in New Hampshire with the most snowfall this weekend.`
- `Email me a briefing for Mount Mansfield, VT at name@example.com.`

## Testing

Backend:

```powershell
.\.venv\Scripts\Activate.ps1
python -m pytest -q
```

Frontend:

```powershell
npm test --prefix .\frontend
npm run lint --prefix .\frontend
npm run build --prefix .\frontend
```

Verified on December 8, 2026:

- Backend: `180 passed`
- Frontend tests: `55 passed`
- Total automated tests: `235 passed`
- Frontend lint: passed
- Frontend production build: passed

## Known Limitations and Safety

- Weather values are forecast model outputs, not guaranteed observed summit conditions.
- Terrain analysis is limited to the existing 5 x 5 km slope engine and only runs when explicitly requested.
- Avalanche coverage depends on official bulletin availability, validity, and geographic zone coverage.
- Trails and parking are mapped OSM features; SnowScout does not verify access, connectivity, or real-time availability.
- Email sending is optional and disabled by default.
- Many GNIS summit records do not include elevations in the source dataset, so some destination elevations remain unavailable.
- Regional discovery and ranking results represent the best results among analyzed candidates, not exhaustive statewide or nationwide coverage.
- Large frontend bundles currently trigger a non-blocking Vite chunk-size warning during production build.

## Data Attribution

SnowScout surfaces third-party data and should preserve source links and disclaimers in the UI:

- Forecasts: Open-Meteo
- Avalanche bulletins: Avalanche.org and linked forecast centers
- Trails and parking: OpenStreetMap contributors via Overpass
- Radar: RainViewer

## Public Deployment Security Requirements

- Keep `OPENAI_API_KEY` and SMTP credentials server-side only.
- Leave `EMAIL_BRIEFING_ENABLED=false` until abuse controls, rate limiting, and monitoring are configured for the deployment target.
- Restrict CORS to trusted origins.
- Validate and sanitize all user input and rendered Markdown.
- Do not expose raw provider errors, secrets, or internal logs to clients.
- Review outbound email policies, cooldowns, and duplicate-send protections before enabling public email delivery.

## Future Development

- Expanded destination coverage and more nuanced regional discovery
- Smaller frontend bundles and additional deployment hardening
- Signed Windows installer, independent clean-machine testing and graphical credential management
