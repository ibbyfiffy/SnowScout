# SnowScout AI

SnowScout AI is an EGR404 engineering project focused on mountain weather and terrain analysis. This Phase 1 foundation ships a React + TypeScript + Vite frontend with an interactive Vermont map, plus a FastAPI backend with a basic health check.

## Phase 1 deliverables

- `frontend/` with React, TypeScript, Vite, and `maplibre-gl`
- Vermont-centered topographic map with zoom, rotation, pitch, and layer controls
- 2D/3D terrain toggle backed by a public raster DEM source
- `backend/` with FastAPI and `GET /health`
- `requirements.txt`, `.gitignore`, and safe `.env.example` templates

## Project structure

```text
SnowScout/
├─ backend/
│  ├─ .env.example
│  └─ app/
│     ├─ __init__.py
│     └─ main.py
├─ frontend/
│  ├─ .env.example
│  ├─ src/
│  │  ├─ components/
│  │  └─ config/
│  └─ package.json
└─ requirements.txt
```

## Prerequisites

- Node.js 20+ with `npm`
- A working Python 3.11+ installation
- Windows PowerShell

## Frontend setup and run (PowerShell)

Open a PowerShell terminal in the repository root, then run:

```powershell
cd .\frontend
npm install
Copy-Item .env.example .env
npm run dev
```

Frontend dev server:

- App: `http://localhost:5173`

## Backend setup and run (PowerShell)

If your existing repository virtual environment already works, use it without changing it:

```powershell
.\.venv\Scripts\Activate.ps1
pip install -r .\requirements.txt
Copy-Item .\backend\.env.example .\backend\.env
uvicorn backend.app.main:app --reload
```

If the existing `.venv` is unavailable on your machine and you want a fallback without modifying it, create a separate environment:

```powershell
python -m venv .backend-venv
.\.backend-venv\Scripts\Activate.ps1
pip install -r .\requirements.txt
Copy-Item .\backend\.env.example .\backend\.env
uvicorn backend.app.main:app --reload
```

Backend dev server:

- API: `http://127.0.0.1:8000`
- Health check: `http://127.0.0.1:8000/health`
- Docs: `http://127.0.0.1:8000/docs`

## Launching in VS Code

1. Open the `SnowScout` folder in VS Code.
2. Open **Terminal > New Terminal**.
3. In terminal one, start the frontend:

   ```powershell
   cd .\frontend
   npm run dev
   ```

4. Open a second terminal.
5. In terminal two, activate Python and start FastAPI:

   ```powershell
   .\.venv\Scripts\Activate.ps1
   uvicorn backend.app.main:app --reload
   ```

6. Open `http://localhost:5173` in your browser.

## Notes for this phase

- The frontend currently uses a topographic raster basemap and a public terrain DEM.
- 3D mode is terrain draping, not a custom snow or forecast visualization.
- Weather overlays, avalanche products, agent tool calls, and API integrations are intentionally out of scope for Phase 1.
## Phase 2A weather backend

Run the backend locally:

```powershell
.\.venv\Scripts\Activate.ps1
pip install -r .\requirements.txt
uvicorn backend.app.main:app --reload
```

Test the point forecast endpoint locally:

```powershell
Invoke-RestMethod "http://127.0.0.1:8000/api/weather/point?lat=44.42&lon=-72.85&hours=48"
```

Run backend unit tests locally:

```powershell
python -m pytest .\tests
```

The weather endpoint uses the Open-Meteo Forecast API with explicit timezone handling, Fahrenheit temperatures, mph wind speeds, and snowfall normalized to inches in the SnowScout response.

## AI-02 investigation endpoint

The backend `POST /api/investigate` endpoint uses the OpenAI Responses API with server-side function tools for the curated mountain registry and date-aware Open-Meteo comparisons. Set `OPENAI_API_KEY` in the backend process environment; `OPENAI_MODEL` is optional and defaults to `gpt-4.1-mini`. The example variables are listed in `backend/.env.example`. The backend does not load `.env` files automatically, so do not put the secret in frontend configuration.

Conversation state is client-owned and request-scoped: send the returned `context` with the next request. A page refresh resets the conversation when the frontend clears that in-memory value. The agent currently covers the curated New Hampshire registry and uses `America/New_York` for relative calendar dates. Forecasts are Open-Meteo model estimates at registry coordinates, not observed summit conditions.

Example PowerShell setup and request:

```powershell
$env:OPENAI_API_KEY = "your-server-side-key"
$env:OPENAI_MODEL = "gpt-4.1-mini"
python -m uvicorn backend.app.main:app --reload

$body = @{ message = "Compare forecast snowfall on Mount Washington and Mount Adams this weekend" } | ConvertTo-Json
$result = Invoke-RestMethod -Method Post -Uri "http://127.0.0.1:8000/api/investigate" -ContentType "application/json" -Body $body
$result | ConvertTo-Json -Depth 8
```

For a follow-up, send the returned context with the next request:

```powershell
$followUp = @{ message = "Which of those mountains has the lowest sustained wind?"; context = $result.context } | ConvertTo-Json -Depth 12
Invoke-RestMethod -Method Post -Uri "http://127.0.0.1:8000/api/investigate" -ContentType "application/json" -Body $followUp
```
## Phase 2B weather grid endpoint

Test the bounded grid endpoint locally:

```powershell
Invoke-RestMethod "http://127.0.0.1:8000/api/weather/grid?north=44.6&south=44.2&east=-72.4&west=-72.9&hours=48&resolution=3"
```

Run the backend test suite with verbose output:

```powershell
python -m pytest .\tests -v
```

The grid endpoint returns bounded point samples as GeoJSON. Interpolation and continuous weather surfaces are not implemented yet, so the results are not a precise mountain-scale forecast.
