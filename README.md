
# SnowScout AI

### AI-Powered Mountain Weather and Terrain Exploration

**EGR404 Final Project** | **Status: Active Development**

**Tech Stack:** React · TypeScript · MapLibre GL JS · Python · FastAPI · OpenAI API

SnowScout AI is an interactive mountain exploration application that combines **3D topographic mapping, weather forecasts, snowfall visualization, terrain analysis, official avalanche information, and an AI-powered investigation assistant**.

Rather than simply answering questions about mountain conditions, SnowScout allows users to explore geographic data visually and use AI to investigate and compare mountain destinations.

> **The Goal:** Make mountain weather and terrain data more accessible through interactive mapping, deterministic analysis, and AI-driven geographic investigation.

> **Safety Disclaimer:** SnowScout is an educational prototype. It is not a navigation system, avalanche safety tool, or substitute for official forecasts and professional judgment.

---

## Project Preview

<!-- Add application screenshots here. -->
<!-- ![SnowScout Application](docs/images/snow-scout-map.png) -->

*Interactive application screenshot coming soon.*

---

## Current Features

| Feature | Description | Status |
|---------|-------------|--------|
| **Interactive 2D/3D Map** | Explore topographic terrain with adjustable camera controls, elevation visualization, and hillshade | Complete |
| **Point Weather Forecasts** | Retrieve location-specific temperature, snowfall, wind, and precipitation forecasts | Complete |
| **Regional Weather Sampling** | Query forecast data across bounded geographic areas | Complete |
| **72-Hour Snowfall Overlay** | Visualize cumulative forecast snowfall across the visible map | Complete |
| **Snowfall Timeline** | Adjust accumulation from 0–72 hours using cached forecast data | Complete |
| **Animated Weather Radar** | View recent precipitation using RainViewer radar imagery | Complete |
| **Terrain Slope Analysis** | Calculate terrain slope angles across a selected 5 × 5 km study area | Complete |
| **Interactive Slope Thresholds** | Highlight terrain exceeding a selected slope angle | Complete |
| **Terrain Statistics** | Display slope averages, maximums, analyzed area, and steep-terrain percentages | Complete |
| **Official Avalanche Forecasts** | Display regional avalanche danger ratings and forecast information | Complete |
| **Avalanche Danger Overlay** | Visualize official forecast zones and danger levels on the map | Complete |
| **AI Investigation Assistant** | Investigate mountain weather through natural-language requests | Complete |
| **Mountain Comparison** | Compare and rank supported mountain destinations using real forecast data | Complete |
| **AI Map Results** | Display investigation results as interactive mountain markers | Complete |

---

## 1. Interactive Mountain Mapping

SnowScout uses **MapLibre GL JS** to provide an interactive geographic environment.

### Capabilities

- 2D and 3D topographic visualization
- Camera rotation, pitch, and zoom controls
- Digital elevation model (DEM) terrain rendering
- Terrain hillshade
- Weather and terrain visualization layers
- Interactive location selection
- Collapsible control panels
- Map-based AI investigation results

The map is the central interface for exploring environmental data and understanding how conditions vary geographically.

### How It Works

MapLibre renders geographic tiles and terrain elevation data in the browser.

React manages the application controls, while FastAPI processes requests for weather information and terrain analysis.

The application combines geographic visualization with backend calculations to produce interactive map overlays.

---

## 2. Weather Forecasts

SnowScout integrates the **Open-Meteo API** to retrieve location-specific and regional weather forecasts.

### Available Weather Information

- Forecast snowfall
- Air temperature
- Wind speed
- Precipitation
- Date-specific mountain forecasts
- Multi-location weather comparisons

Weather data is retrieved from numerical weather prediction models through Open-Meteo.

### Regional Weather Sampling

SnowScout can sample weather information across a bounded geographic region.

This allows the application to compare conditions between locations rather than relying on a single forecast point.

**Important:** Sampling more geographic locations does not increase the underlying weather model's actual spatial resolution.

---

## 3. Snowfall Accumulation Overlay

SnowScout includes an interactive snowfall visualization that displays predicted accumulation across the visible map.

### Features

- Forecast accumulation from **0–72 hours**
- Default visualization at 24 hours
- Approximately **5 km target geographic sampling**
- Maximum of 96 forecast sample points per request
- Adaptive sampling resolution for larger map regions
- Buffered viewport coverage
- Automatic updates after map navigation
- Cached hourly forecast data
- Interactive accumulation timeline
- Fixed accumulation color scale
- Transparent display for missing data and zero accumulation

### Snowfall Color Scale

| Accumulation | Color |
|-------------|-------|
| 0 inches | Transparent |
| 3 inches | Light Blue |
| 6 inches | Blue |
| 9 inches | Violet |
| 12 inches | Deep Purple |
| 18 inches | Magenta / Red-Purple |
| 24+ inches | Red |

Colors interpolate smoothly between these thresholds.

The scale remains fixed, allowing users to compare different forecast periods without the colors changing meaning.

### How It Works

1. The frontend identifies the current map viewport.
2. FastAPI generates a bounded geographic sampling grid.
3. Open-Meteo supplies hourly snowfall forecasts for sampled coordinates.
4. The application calculates cumulative snowfall for each forecast hour.
5. Sampled values are interpolated into a colored raster overlay.
6. MapLibre displays the raster on the topographic map.
7. Moving the timeline slider updates the visualization using cached hourly values.

The backend automatically increases effective sample spacing when needed to respect its 96-point cap.

The interface reports effective spacing so users can understand the visualization's geographic detail.

**Limitation:** The overlay displays an interpolated model forecast, not measured snowfall or a high-resolution snow prediction.

---

## 4. Animated Weather Radar

SnowScout integrates **RainViewer** precipitation radar imagery.

### Features

- Recent precipitation radar imagery
- Animated radar timeline
- Timestamps for available frames
- Precipitation intensity legend
- Optional snow-oriented radar coloring
- Radar source attribution

### How It Works

RainViewer provides timestamped radar imagery through map tiles.

MapLibre displays these tiles over the geographic map, while React controls playback and timeline selection.

### Weather Overlay Management

Snowfall Accumulation and RainViewer radar are mutually exclusive.

Enabling either overlay automatically disables the other.

Each overlay preserves its previous timeline selection when switching.

This prevents overlapping weather layers from obscuring the underlying information.

---

## 5. Terrain Slope Analysis

SnowScout performs terrain calculations using digital elevation model data.

### Features

- Analyze a **5 × 5 km geographic study area**
- Calculate terrain slope angles
- Calculate aspect and elevation information
- Display calculated slope results directly on the map
- Adjust slope thresholds interactively
- Highlight terrain exceeding a selected threshold
- Recalculate terrain analysis for a new map location

### Terrain Statistics

The application provides:

- Average terrain slope
- Maximum terrain slope
- Valid analyzed area
- Total requested study area
- Area exceeding the selected slope threshold
- Percentage of analyzed terrain exceeding the threshold

### How It Works

1. The user selects an area on the map.
2. FastAPI retrieves digital elevation data.
3. Python calculates terrain characteristics using neighboring elevation values.
4. The backend returns geographic analysis results.
5. MapLibre displays a slope overlay.
6. React recalculates threshold-based visualization and statistics using cached analysis data.

Changing the slope threshold does not require another elevation-data request.

**Safety Limitation:** Terrain steepness alone does not establish avalanche danger or whether a slope is safe to travel.

---

## 6. Official Avalanche Forecast Integration

SnowScout integrates publicly available regional avalanche forecast information from **Avalanche.org**.

### Features

- Official avalanche forecast zone boundaries
- Regional danger ratings where available
- Avalanche forecast issuing centers
- Forecast validity information
- Bulletin source links
- Optional danger-level map overlay
- Interactive forecast-zone selection

### Avalanche Danger Levels

| Level | Rating |
|-------|--------|
| 1 | Low |
| 2 | Moderate |
| 3 | Considerable |
| 4 | High |
| 5 | Extreme |

Areas without valid current danger ratings are distinguished from areas with published ratings.

Expired, missing, and otherwise unavailable forecasts are not treated as low danger.

### How It Works

FastAPI retrieves forecast-zone information from Avalanche.org and normalizes the geographic data.

The frontend uses the resulting polygons to identify which forecast region contains a selected map location.

MapLibre can optionally display the official danger levels using the published danger classifications.

The backend caches successful avalanche forecast responses to reduce unnecessary requests.

**Important:** These ratings originate from official avalanche forecasting organizations. SnowScout does not use AI to independently predict avalanche danger.

---

## 7. AI Investigation Assistant

SnowScout includes a natural-language investigation assistant built using the **OpenAI Responses API and function calling**.

Unlike a traditional chatbot, the assistant can invoke backend tools to retrieve and compare geographic weather information.

### Example Investigations

> Which mountains in New Hampshire are forecast to receive the most snow this weekend?

> Compare the snowfall forecasts for several New Hampshire ski destinations.

> Which supported mountains have the strongest forecast winds next week?

> What about the following weekend?

### Capabilities

- Interpret natural-language weather questions
- Identify requested forecast dates and locations
- Discover supported mountain destinations
- Call backend weather comparison tools
- Compare multiple mountain forecasts
- Rank destinations using actual retrieved values
- Generate explanations grounded in tool results
- Display geographic investigation results on the map
- Handle conversational follow-up questions

### How It Works

```text
USER QUESTION
     |
     v
REACT AI ASSISTANT
     |
     v
FASTAPI /api/investigate
     |
     v
OPENAI RESPONSES API
     |
     v
TOOL SELECTION
     |
     +-----------------------+
     |                       |
     v                       v
MOUNTAIN DISCOVERY      WEATHER COMPARISON
     |                       |
     v                       v
CURATED REGISTRY        OPEN-METEO API
     |                       |
     +-----------+-----------+
                 |
                 v
        DETERMINISTIC RESULTS
                 |
                 v
         OPENAI EXPLANATION
                 |
                 v
       RESPONSE + MAP LOCATIONS
                 |
                 v
       INTERACTIVE MAP MARKERS
```

### AI vs. Deterministic Calculations

**AI is responsible for:**

- Interpreting natural-language requests
- Selecting the appropriate available tools
- Understanding follow-up questions
- Explaining retrieved results

**Backend services are responsible for:**

- Retrieving forecast values
- Filtering supported mountains
- Computing snowfall totals
- Comparing and ranking destinations
- Returning geographic coordinates

The assistant is designed to explain data retrieved from actual services rather than inventing weather measurements.

### Current Limitations

- Mountain discovery currently uses a curated registry of **13 New Hampshire destinations**.
- The assistant does not independently browse the entire internet for arbitrary mountains.
- Weather comparisons use Open-Meteo model forecasts.
- Forecast values may not precisely represent summit conditions.
- Conversation context is stored temporarily in React memory and resets when the page refreshes.

### AI API Requirements

The investigation assistant requires an OpenAI API key configured on the backend.

OpenAI requests are billed according to API usage.

The weather, radar, terrain, and avalanche features do not require OpenAI to operate.

---

## 8. Technology Stack

| Component | Technology | Purpose |
|-----------|------------|---------|
| Frontend | React + TypeScript | User interface and application state |
| Build Tool | Vite | Frontend development and bundling |
| Mapping | MapLibre GL JS | Interactive maps and overlays |
| Backend | Python + FastAPI | API endpoints and data processing |
| Weather Data | Open-Meteo | Forecast retrieval |
| Radar Data | RainViewer | Precipitation radar |
| Elevation Data | MapLibre-compatible DEM sources | Terrain visualization and analysis |
| Avalanche Data | Avalanche.org | Official regional avalanche forecasts |
| AI | OpenAI Responses API | Tool orchestration and natural-language explanations |
| Version Control | Git + GitHub | Source management |

---

## 9. System Architecture

```text
                      USER
                       |
                       v
            REACT + TYPESCRIPT
                       |
       +---------------+---------------+
       |               |               |
       v               v               v
    MAPLIBRE       MAP CONTROLS    AI CHAT PANEL
    2D / 3D        AND OVERLAYS         |
       |               |               |
       +---------------+---------------+
                       |
                       v
                 FASTAPI BACKEND
                       |
       +---------------+---------------+
       |               |               |
       v               v               v
   WEATHER         TERRAIN          AI AGENT
   SERVICES        ANALYSIS         SERVICES
       |               |               |
       v               v               v
   OPEN-METEO       DEM DATA        OPENAI API
       |               |               |
       +---------------+---------------+
                       |
                       v
            STRUCTURED API RESULTS
                       |
                       v
           REACT + MAPLIBRE DISPLAY


          ADDITIONAL DATA SOURCES

        RAINVIEWER      AVALANCHE.ORG
             |                |
             v                v
        RADAR TILES      OFFICIAL ZONES
             |                |
             +--------+-------+
                      |
                      v
              MAP VISUALIZATION
```

---

## 10. Running SnowScout Locally

### Prerequisites

- Node.js and npm
- Python 3.13 or a compatible version
- Git
- OpenAI API key for AI investigation functionality

### Clone the Repository

```powershell
git clone https://github.com/ibbyfiffy/SnowScout.git
cd SnowScout
```

### Start the Backend

Create and activate a Python virtual environment:

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
```

Install dependencies:

```powershell
python -m pip install -r requirements.txt
```

Configure the backend environment variables for AI functionality:

```env
OPENAI_API_KEY=your_api_key_here
OPENAI_MODEL=gpt-4.1-mini
```

Keep credentials in a local environment file or environment configuration excluded from Git.

Start FastAPI:

```powershell
python -m uvicorn backend.app.main:app --reload
```

Backend health endpoint:

`http://127.0.0.1:8000/health`

### Start the Frontend

In a second terminal:

```powershell
cd frontend
npm install
npm run dev
```

Open the local development URL printed by Vite, typically:

`http://localhost:5173`

### Run Tests

Backend:

```powershell
.\.venv\Scripts\python.exe -m pytest tests -q
```

Frontend:

```powershell
cd frontend
npm test -- --run
```

Frontend lint:

```powershell
npm run lint
```

Production build:

```powershell
npm run build
```

---

## 11. API Keys and Usage Costs

| Service | API Key | Usage Cost |
|---------|---------|------------|
| OpenAI | Required for AI assistant | Paid usage-based API |
| Open-Meteo | Not required for noncommercial API access | Free within applicable limits |
| RainViewer | Not required for current integration | Free-access service, subject to terms |
| Avalanche.org | Not required for current integration | Public forecast data |
| MapLibre GL JS | Not required | Free open-source software |
| Terrain / Map Tile Providers | No application key currently configured | Subject to provider usage terms |
| React / FastAPI | Not required | Free open-source software |

**Only the AI Investigation Assistant currently requires a paid API service.**

External data services may impose request limits, licensing conditions, or restrictions on commercial usage. Hosting and deployment costs are separate.

---

## 12. Development Progress

### Completed Milestones

- [x] **Phase 1 — Mapping Foundation**
  - React and FastAPI application architecture
  - MapLibre 2D/3D mapping
  - Terrain elevation and hillshade
  - Interactive camera and map controls

- [x] **Phase 2A — Point Weather**
  - Open-Meteo integration
  - Location-specific forecast retrieval
  - Temperature, wind, and snowfall information

- [x] **Phase 2B — Geographic Weather Sampling**
  - Bounded regional forecast sampling
  - Geographic weather comparisons

- [x] **Phase 2C — Weather Radar**
  - RainViewer integration
  - Animated radar timeline
  - Timestamps, legends, and source attribution

- [x] **Terrain Slope Analysis**
  - DEM-based slope calculations
  - Adjustable slope overlay
  - Terrain statistics
  - Cached threshold updates

- [x] **AV-01 through AV-04 — Avalanche Integration**
  - Official forecast retrieval
  - Avalanche zone mapping
  - Danger-level visualization
  - Bulletin and validity information

- [x] **AI-01 — Mountain Discovery and Comparison**
  - Curated New Hampshire mountain registry
  - Date-specific mountain weather comparisons
  - Deterministic forecast ranking

- [x] **AI-02 — Investigation Agent**
  - OpenAI Responses API integration
  - Backend function calling
  - Grounded weather investigations
  - Conversational context

- [x] **AI-03 — Interactive AI Frontend**
  - Sidebar investigation interface
  - Conversation follow-ups
  - Interactive map results
  - Mountain markers and map navigation

- [x] **Snowfall Accumulation Visualization**
  - 0–72-hour forecast accumulation
  - 5 km target geographic sampling
  - Buffered map coverage
  - 0–24+ inch color scale
  - Cached timeline updates
  - Mutually exclusive radar and snowfall overlays

### Latest Reported Verification

| Check | Result |
|-------|--------|
| Backend Tests | 69 passed, 12 warnings |
| Frontend Tests | 38 passed |
| Frontend Lint | Passed |
| Frontend Production Build | Passed |
| Git Diff Validation | Passed |

The production build currently reports a non-blocking JavaScript chunk-size warning.

---

## 13. Upcoming Development

### Priority 1 — Expanded Mountain Discovery

- [ ] Expand supported destinations beyond New Hampshire
- [ ] Prioritize ski resorts for skiing-related requests
- [ ] Support non-resort peaks for backcountry and mountaineering questions
- [ ] Investigate geographic discovery datasets
- [ ] Improve discovery scalability and caching

### Priority 2 — Improved Mountain Forecasts

- [ ] Investigate elevation-adjusted summit forecasts
- [ ] Better communicate forecast model elevation limitations
- [ ] Compare summit and base-area conditions where practical
- [ ] Evaluate available mountain weather observations

### Priority 3 — Resort Snow Reports

- [ ] Research authorized resort snowfall data sources
- [ ] Compare model forecasts with reported snowfall totals
- [ ] Display recent observed/reported snowfall where available
- [ ] Clearly distinguish forecasts from measured or reported conditions

### Future Enhancements

- [ ] Expanded geographic investigation tools
- [ ] Historical forecast accuracy analysis
- [ ] Improved visualization performance
- [ ] Persistent investigation history
- [ ] Additional terrain analysis capabilities
- [ ] Deployment and demonstration improvements

---

## 14. Data Sources and Limitations

SnowScout integrates independent environmental data services.

**Open-Meteo** supplies numerical weather forecasts.

**RainViewer** supplies recent precipitation radar imagery.

**Avalanche.org** supplies official regional avalanche forecast information.

**Digital elevation models** support terrain rendering and calculations.

**OpenAI** provides natural-language interpretation and tool orchestration.

### Important Limitations

- Weather forecasts are predictions, not guaranteed future conditions.
- Radar imagery is not equivalent to forecast snowfall.
- Snowfall overlay values are interpolated from model forecast samples.
- Geographic sampling does not improve underlying model accuracy.
- Summit weather can differ substantially from model-grid forecasts.
- Terrain calculations depend on the quality and resolution of elevation data.
- Avalanche forecast zones may have missing, outdated, or unavailable ratings.
- Steepness alone does not determine avalanche safety.
- AI-generated explanations should be evaluated alongside their underlying data sources.

> **SnowScout is not intended for navigation, avalanche hazard prediction, or making backcountry safety decisions. Always consult current official information and appropriate professionals before mountain travel.**

---

## About the Project

SnowScout AI was developed for **EGR404 — Building Tools with Generative AI**.

The project explores the intersection of:

- Full-stack software engineering
- Geographic information visualization
- Weather data integration
- Terrain and elevation analysis
- API development
- Generative AI tool calling
- Deterministic data analysis
- Interactive human-AI interfaces

SnowScout demonstrates how generative AI can work alongside traditional software and external data services to perform useful geographic investigations.

The objective is not to replace established forecasting and analysis methods, but to make their results easier to access, compare, and understand through an interactive interface.

---

**Built with React, TypeScript, Python, FastAPI, MapLibre, Open-Meteo, and OpenAI.**
