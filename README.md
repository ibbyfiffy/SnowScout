
# SnowScout AI

### Explore Mountain Weather and Terrain in 3D

**EGR404 Final Project** | **Status: Active Development**

**Tech Stack:** React · TypeScript · MapLibre · Python · FastAPI

SnowScout AI is a map-first mountain exploration application combining interactive **3D terrain, weather forecasts, radar, and calculated slope data** in one interface.

The project aims to answer a more useful question than *"Which ski resort should I visit?"*

**Where are the mountain conditions I'm looking for, and what does the underlying data actually show?**

The next major feature is an **AI Investigation Assistant** capable of autonomously searching and comparing mountain locations using real data tools, explaining its findings, and connecting results directly to the map.

> **Project Disclaimer:** SnowScout is an educational prototype, not a navigation tool or avalanche safety system. Terrain steepness and weather conditions do not establish whether a slope is safe.

---

## Project Preview

<!-- Add an actual application screenshot here when available. -->
<!-- ![SnowScout Interactive Map](docs/images/snow-scout-map.png) -->

*Interactive application screenshot coming soon.*

---

## Current Features

| Feature | Description | Status |
|---------|-------------|--------|
| **2D/3D Topographic Map** | Interactive mountain terrain with adjustable camera, pitch, and terrain controls | Complete |
| **Weather Forecasts** | Location-specific snowfall, wind, and temperature forecasts using Open-Meteo | Complete |
| **Geographic Weather Sampling** | Retrieve weather data across bounded geographic regions | Complete |
| **Animated Weather Radar** | RainViewer radar animation with timeline, timestamps, legends, and optional snow coloring | Complete |
| **Terrain Slope Overlay** | Calculate and visualize terrain slope angles across a selected 5 × 5 km study area | Complete |
| **Interactive Slope Thresholds** | Highlight terrain exceeding a user-selected slope angle | Complete |
| **Terrain Statistics** | Average slope, maximum slope, analyzed area, steep-area coverage, and percentage above threshold | Complete |
| **AI Investigation Assistant** | Autonomous geographic search, data retrieval, analysis, and map-based results | Planned |
| **Official Avalanche Information** | Display sourced regional avalanche forecasts and coverage where available | Planned |

### Interactive Mountain Mapping

SnowScout uses **MapLibre GL JS** to provide an interactive topographic environment featuring:

- 2D and 3D terrain visualization
- Camera rotation, pitch, and zoom controls
- Selectable weather and terrain overlays
- Geographic exploration across mountain regions
- Collapsible control panels

The map serves as the central interface for weather visualization, terrain analysis, and future AI-generated geographic investigations.

### Weather Forecasts and Radar

SnowScout integrates **Open-Meteo** and **RainViewer** to provide:

- Location-specific snowfall forecasts
- Temperature and wind forecasts
- Bounded geographic weather sampling
- Animated recent precipitation radar
- Radar timestamps, legends, and source attribution

Weather forecasts are model estimates. Geographic sampling does not increase the underlying forecast model's spatial resolution.

### Terrain Slope Analysis

SnowScout calculates terrain slope angles using elevation data and deterministic geographic analysis.

Users can:

- Analyze terrain within a 5 × 5 km study area
- Visualize slope angles directly on the map
- Adjust steepness thresholds interactively
- View average and maximum slope angles
- Calculate analyzed terrain coverage
- Identify the percentage of analyzed terrain exceeding a selected threshold

Slope statistics update from cached calculations when thresholds change, avoiding unnecessary data requests and recalculation.

**Important:** Calculated terrain steepness is not an avalanche danger rating or a terrain-safety classification.

---

## Next Major Feature: AI Investigation Assistant

The next development milestone introduces an autonomous, tool-using AI assistant.

Unlike a traditional chatbot that simply summarizes information, SnowScout's assistant is intended to **operate geographic analysis tools, retrieve environmental data, compare locations, and return map-based results**.

### Example Investigations

> "Which mountains in New Hampshire are forecast to receive the most snow this weekend?"

> "Compare the snowfall and wind forecasts for several Northeast ski mountains."

> "Find steep terrain in this mapped region and explain the calculated slope characteristics."

### Planned Investigation Workflow

1. **Interpret the request:** Identify geographic regions, forecast periods, and user-defined constraints.
2. **Discover locations:** Identify relevant mountains or geographic areas without requiring manual map selection.
3. **Retrieve real data:** Query weather services and available geographic datasets.
4. **Analyze results:** Perform deterministic calculations, comparisons, and geographic filtering.
5. **Explain findings:** Generate grounded explanations supported by retrieved measurements.
6. **Update the map:** Display relevant locations and geographic analysis results.

The AI will coordinate tools rather than invent weather measurements, geographic values, or unsupported conclusions.

The long-term goal is to make complex geographic investigations accessible through natural language while maintaining transparent data sources and reproducible calculations.

---

## Technology Stack

| Component | Technology | Purpose |
|-----------|------------|---------|
| Frontend | React, TypeScript, Vite | Application interface |
| Mapping | MapLibre GL JS | Interactive 2D/3D terrain visualization |
| Backend | Python, FastAPI | API endpoints and data processing |
| Weather | Open-Meteo | Weather and snowfall forecasts |
| Radar | RainViewer | Animated precipitation radar |
| Terrain | Elevation data / DEM analysis | Slope calculations and geographic analysis |
| AI (Planned) | OpenAI API | Natural-language investigation and tool calling |
| Development | Git, GitHub | Version control and documentation |

### System Architecture

```text
                 USER
                   |
                   v
       REACT + TYPESCRIPT FRONTEND
                   |
       +-----------+-----------+
       |           |           |
       v           v           v
    MAPLIBRE    WEATHER     TERRAIN
    2D / 3D    CONTROLS    CONTROLS
       |           |           |
       +-----------+-----------+
                   |
               HTTP / JSON
                   |
                   v
             FASTAPI BACKEND
                   |
       +-----------+-----------+
       |           |           |
       v           v           v
   OPEN-METEO   GEOGRAPHIC   TERRAIN
   FORECASTS    SAMPLING     ANALYSIS
                   |
                   v
          MAP-READY RESULTS


          PLANNED EXTENSION
                   |
                   v
         OPENAI INVESTIGATION
              ASSISTANT
                   |
           TOOL ORCHESTRATION
                   |
       +-----------+-----------+
       |           |           |
       v           v           v
    LOCATION     WEATHER     TERRAIN
    DISCOVERY    RETRIEVAL   ANALYSIS
       |           |           |
       +-----------+-----------+
                   |
                   v
          GROUNDED RESPONSES
          + MAP HIGHLIGHTING
```

---

## Development Progress

### Completed Milestones

- [x] **Phase 1 — Mapping Foundation**
  - React, TypeScript, and Vite frontend
  - MapLibre 2D/3D terrain visualization
  - Interactive camera and map controls
  - Collapsible control sidebar
  - Python FastAPI backend

- [x] **Phase 2A — Point Weather Forecasts**
  - Open-Meteo integration
  - Snowfall, temperature, and wind forecasts
  - Location-specific forecast retrieval

- [x] **Phase 2B — Geographic Weather Sampling**
  - Bounded regional weather sampling
  - Geographic forecast data retrieval
  - Forecast resolution context

- [x] **Phase 2C — Weather Radar**
  - RainViewer radar integration
  - Animated radar timeline
  - Timestamps and legends
  - Optional snow-oriented radar coloring

- [x] **AV-01 through AV-04 — Terrain Slope Analysis**
  - Slope-angle calculations
  - Geographic slope overlay
  - Adjustable steepness threshold
  - Cached terrain statistics
  - Map reset behavior fixes and verification

### Upcoming Development

- [ ] **AI Investigation Assistant**
  - Autonomous location discovery
  - OpenAI tool calling
  - Weather and geographic data retrieval
  - Multi-location comparisons
  - Data-grounded explanations
  - Interactive map results

- [ ] **Official Avalanche Information**
  - Regional avalanche forecast coverage
  - Official danger ratings where available
  - Bulletin source and validity information
  - Clear distinction between official information and experimental analysis

- [ ] **Testing and Refinement**
  - Geographic accuracy verification
  - API failure handling
  - AI response grounding
  - Performance optimization
  - Demonstration and project documentation

### Optional Future Extensions

- Ski resort comparison and ranking
- Historical forecast-versus-observed snowfall analysis
- Saved geographic investigations
- SMS summaries using Twilio
- Expanded geographic coverage

---

## Running SnowScout Locally

### Prerequisites

- Node.js and npm
- Python 3.13 or a compatible version
- Git

SnowScout uses separate frontend and backend development servers.

### 1. Start the Backend

Open PowerShell in the repository root:

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1

python -m pip install -r requirements.txt

python -m uvicorn backend.app.main:app --reload
```

The backend health endpoint is available at:

`http://127.0.0.1:8000/health`

### 2. Start the Frontend

Open a second PowerShell terminal from the repository root:

```powershell
cd frontend

npm install

npm run dev
```

Open the local development address printed by Vite, typically:

`http://localhost:5173`

### API Keys and Environment Variables

Keep private credentials in local environment files excluded from Git.

- Do not commit `.env` files containing credentials.
- Never expose private API keys through frontend environment variables.
- Store future OpenAI credentials on the backend.
- Review staged changes for sensitive information before pushing to GitHub.

---

## Data Sources and Limitations

SnowScout uses public weather and geographic datasets for educational exploration.

**Current data sources:**

- **Open-Meteo:** Weather forecasts and meteorological variables
- **RainViewer:** Recent precipitation radar imagery
- **MapLibre-compatible terrain and map sources:** Geographic visualization and elevation information

**Planned data sources:**

- Official regional avalanche forecast centers
- Additional geographic and terrain datasets where necessary

### Important Limitations

- Weather forecasts represent model predictions rather than guaranteed conditions.
- Radar imagery and predicted snowfall represent different types of information.
- Terrain slope accuracy depends on elevation data resolution and processing methods.
- Forecast sampling cannot provide weather precision beyond the underlying model.
- Avalanche forecasts are regional and time-dependent.
- Missing official avalanche coverage must never be interpreted as low danger.

**SnowScout is not intended for navigation, avalanche hazard prediction, or backcountry safety decisions.**

---

## About the Project

SnowScout AI was developed for **EGR404 — Building Tools with Generative AI**.

The project explores the intersection of:

- Full-stack application development
- Interactive geographic visualization
- Environmental data integration
- Deterministic terrain analysis
- AI-powered tool orchestration
- Natural-language geographic investigation

Rather than building a chatbot that simply describes mountain conditions, SnowScout aims to demonstrate how generative AI can interact with real software tools and produce **transparent, data-grounded geographic results**.

The project is actively evolving, with autonomous AI-assisted geographic investigation as its next major development milestone.
