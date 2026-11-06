# SnowScout AI

### 3D Mountain Weather & Agentic Terrain Explorer

**EGR404 ÃƒÆ’Ã‚Â¢ÃƒÂ¢Ã¢â‚¬Å¡Ã‚Â¬ÃƒÂ¢Ã¢â€šÂ¬Ã‚Â Building Tools with Generative AI | Final Project**  
**Developer:** Ibrahim Tahoun  
**Status:** Phases 1, 2A, 2B, and 2C completed; slope-angle overlay is the next milestone

SnowScout AI is an experimental, map-first mountain weather and terrain exploration application. It combines an interactive **2D/3D topographic map**, public weather forecasts, deterministic geospatial analysis, and an **OpenAI-powered tool-using agent**. Its objective is to let users ask complex geographic questions in natural language and see the matching areas highlighted directly on a mapÃƒÆ’Ã‚Â¢ÃƒÂ¢Ã¢â‚¬Å¡Ã‚Â¬ÃƒÂ¢Ã¢â€šÂ¬Ã‚Ânot merely receive a chatbot response or a list of ski resorts.

> **Example:** ÃƒÆ’Ã‚Â¢ÃƒÂ¢Ã¢â‚¬Å¡Ã‚Â¬Ãƒâ€¦Ã¢â‚¬Å“Highlight northwest-facing terrain above 3,000 feet where forecast snowfall exceeds 8 inches in the next 48 hours and winds remain below 25 mph. Explain which criteria matched and show any available official avalanche forecast coverage.ÃƒÆ’Ã‚Â¢ÃƒÂ¢Ã¢â‚¬Å¡Ã‚Â¬Ãƒâ€šÃ‚Â

SnowScout will translate requests like this into validated parameters, retrieve appropriate data, run Python analysis functions, and return **map-ready geographic results with traceable evidence and limitations**.

> **Safety and accuracy:** SnowScout is an educational prototype, not a navigation, avalanche-safety, or travel-decision system. Forecast overlays are estimates. Experimental weather/terrain indicators are **not** avalanche danger predictions. Official avalanche danger ratings are displayed only when available from an issuing forecast center; missing coverage must not be interpreted as low danger.

---

## Problem & Motivation

Mountain weather information is often fragmented across point forecasts, weather maps, topographic maps, and avalanche center bulletins. Comparing multiple locations and combining conditions such as snowfall, wind, elevation, slope, and aspect can require considerable manual work.

SnowScout explores whether an AI agent can make that investigation easier by **operating real geographic tools**, while keeping numerical calculations, data provenance, and map rendering outside the language model.

The primary product is a **geospatial investigation interface**. Resort discovery or rankings may be added as supporting features but are not the core objective.

## Project Goals

1. **Map-first experience:** Explore mountain regions on a navigable topographic map with actual 3D terrain.
2. **Forecast visualization:** Display geographically sampled and, where appropriate, interpolated snowfall, wind, and temperature layers over selected time windows.
3. **Terrain analysis:** Calculate elevation, slope angle, and aspect from digital elevation models (DEM) for map-based filtering.
4. **Agentic geographic search:** Translate natural-language goals into sequences of real retrieval, analysis, and map-filter operations.
5. **Evidence and uncertainty:** Show source data, time windows, spatial resolution, missing coverage, and distinctions between official information and experimental analysis.
6. **Evaluation:** Test the agent's tool selection, query interpretation, numeric filtering, geographic correctness, and refusal to invent unsupported data.

---

## Current Development Status

| Area | Status | Notes |
| --- | --- | --- |
| React + TypeScript + Vite frontend | **Implemented - Phase 1** | Locally running frontend |
| MapLibre map and topographic basemap | **Implemented - Phase 1** | Initial Vermont-focused map |
| 2D/3D terrain and camera controls | **Implemented - Phase 1** | Interactive terrain viewer tested locally |
| Independent-scroll, collapsible control sidebar | **Implemented - Phase 1** | Refined during UI testing |
| Python FastAPI backend | **Implemented - Phase 1** | Weather endpoints and frontend/backend integration in place |
| Open-Meteo forecast retrieval | **Implemented - Phase 2A** | Point forecasts for snowfall, wind, and temperature |
| Geographic forecast sampling | **Implemented - Phase 2B** | Bounded geographic weather sampling with resolution labeling |
| RainViewer radar overlay and animation | **Implemented - Phase 2C** | Observed radar timeline with timestamps, legend, attribution, and snow-color option |
| DEM-derived elevation, slope, and aspect | **Next milestone** | Build the slope-angle overlay from DEM data |
| OpenAI tool-using analysis agent | **Future** | Multi-step tool orchestration and map highlighting |
| Official avalanche forecast coverage layer | **Future** | Regional forecast zones and official five-level danger scale where available |
| Experimental weather/terrain indicators | **Future** | Not avalanche danger ratings |
| Resort comparison, historical verification, SMS | **Optional / stretch** | Not required for the core MVP |

**Completed milestones:** Phase 1 mapping foundation, Phase 2A point forecasts, Phase 2B bounded geographic sampling, and Phase 2C RainViewer radar animation.

---

## Core Features

### 1. Interactive 2D/3D Mountain Map

- **React + MapLibre GL JS** interface focused initially on Vermont and nearby Northeast mountain regions.
- Topographic basemap, zoom, pan, rotation, pitch, and interactive camera controls.
- 2D/3D terrain toggle backed by elevation tiles where a compatible source is available.
- Collapsible sidebar sections with independent scrolling so the map stays in view.
- Future GeoJSON/raster overlays for forecast conditions, computed terrain attributes, and query results.

**Important:** A visual 3D terrain model is not itself a computed slope/aspect dataset. Terrain analysis will use documented DEM processing functions with known resolution and coordinate systems.

### 2. Geographic Weather Forecast Overlays

Use **Open-Meteo** and documented public data to visualize:

- Forecast snowfall accumulation for **24-, 48-, and 72-hour** windows.
- Wind speed and, where useful, direction/gusts.
- Temperature and other selected winter-weather variables.
- User-adjustable thresholds, geographic bounds, and time windows.
- Continuous color surfaces interpolated between sampled forecast locations when suitable.

Interpolation is a visualization and estimation technique; it does **not** increase the underlying model's actual spatial resolution or guarantee local accuracy. Overlays will disclose source, forecast time, model/grid limitations, and missing data. Elevation-aware refinements and comparisons across forecast models are later research opportunities.

### 3. Elevation, Slope, and Aspect Analysis

Use digital elevation models and deterministic Python computations to:

- Filter terrain by elevation range.
- Calculate terrain slope angle in degrees.
- Classify aspect (N, NE, E, SE, S, SW, W, NW) or numerical bearings.
- Highlight geographic cells or polygons meeting combined terrain and weather criteria.
- Show the analysis resolution and avoid claiming slope-scale forecast precision when the weather grid is much coarser.

The first version will operate on a **limited, manageable study region** and sampled cells; broader and higher-resolution geographic coverage comes later.

### 4. AI-Powered Geographic Investigation

The AI agent will **select and call real application tools**, not fabricate forecast values or perform unverified arithmetic in prose.

An investigation can involve multiple steps:

1. Interpret a user's region, time window, weather thresholds, and terrain constraints.
2. Validate units, bounds, and requested analysis scope.
3. Fetch forecast and geographic data using backend tools.
4. Compute terrain characteristics and apply deterministic filters.
5. Compare candidate areas and, if necessary, request additional data.
6. Return structured map features, supporting values, explanation, and uncertainty notes.
7. Highlight the results in the interactive 2D/3D map.

**Example queries:**

- ÃƒÆ’Ã‚Â¢ÃƒÂ¢Ã¢â‚¬Å¡Ã‚Â¬Ãƒâ€¦Ã¢â‚¬Å“Show the areas of northern Vermont forecast to get the most snow over the next 48 hours.ÃƒÆ’Ã‚Â¢ÃƒÂ¢Ã¢â‚¬Å¡Ã‚Â¬Ãƒâ€šÃ‚Â
- ÃƒÆ’Ã‚Â¢ÃƒÂ¢Ã¢â‚¬Å¡Ã‚Â¬Ãƒâ€¦Ã¢â‚¬Å“Highlight north- and northwest-facing terrain above 3,000 feet with at least 6 inches of new snow and winds below 20 mph.ÃƒÆ’Ã‚Â¢ÃƒÂ¢Ã¢â‚¬Å¡Ã‚Â¬Ãƒâ€šÃ‚Â
- ÃƒÆ’Ã‚Â¢ÃƒÂ¢Ã¢â‚¬Å¡Ã‚Â¬Ãƒâ€¦Ã¢â‚¬Å“Compare two mountain regions using snowfall, temperature, and wind forecasts; explain the tradeoffs.ÃƒÆ’Ã‚Â¢ÃƒÂ¢Ã¢â‚¬Å¡Ã‚Â¬Ãƒâ€šÃ‚Â
- ÃƒÆ’Ã‚Â¢ÃƒÂ¢Ã¢â‚¬Å¡Ã‚Â¬Ãƒâ€¦Ã¢â‚¬Å“Show which of these areas has current official avalanche forecast coverage and display its published danger rating.ÃƒÆ’Ã‚Â¢ÃƒÂ¢Ã¢â‚¬Å¡Ã‚Â¬Ãƒâ€šÃ‚Â

The agent's distinctive value is **tool orchestration and map control**, not a conversational summary alone. A single well-designed agent is preferable to adding unnecessary multiple agents.

### 5. Avalanche and Environmental Information ÃƒÆ’Ã‚Â¢ÃƒÂ¢Ã¢â‚¬Å¡Ã‚Â¬ÃƒÂ¢Ã¢â€šÂ¬Ã‚Â Separate Layers

SnowScout will distinguish three sources of information:

| Layer | Source / method | Meaning |
| --- | --- | --- |
| **Official avalanche danger** | Issuing avalanche forecast center, where available | Official regional danger level (1ÃƒÆ’Ã‚Â¢ÃƒÂ¢Ã¢â‚¬Å¡Ã‚Â¬ÃƒÂ¢Ã¢â€šÂ¬Ã…â€œ5), associated geographic coverage, issue/expiry metadata, and links to the original bulletin |
| **Terrain properties** | DEM calculations | Elevation, slope angle, aspect, and related geometry; **not** a danger rating |
| **Experimental environmental indicators** | Weather forecasts + deterministic/experimental analysis | Conditions such as forecast snowfall, wind, and temperature changes; **not** an official or AI-generated avalanche danger score |

The official North American avalanche danger categories are **1 Low, 2 Moderate, 3 Considerable, 4 High, 5 Extreme**. The application must not assign these ratings to individual slopes using an unvalidated AI or weather-only model. Where no current official rating exists, the UI will show **ÃƒÆ’Ã‚Â¢ÃƒÂ¢Ã¢â‚¬Å¡Ã‚Â¬Ãƒâ€¦Ã¢â‚¬Å“No official rating availableÃƒÆ’Ã‚Â¢ÃƒÂ¢Ã¢â‚¬Å¡Ã‚Â¬Ãƒâ€šÃ‚Â**, not assume low risk.

Official forecasts are regional and time-dependent, and do not establish the safety of a particular slope. Experimental overlays must remain visually and verbally distinct from the official forecast layer.

### 6. Optional Supporting Features

If the core system is reliable and time remains:

- Ski resort/location comparisons and deterministic user-weighted rankings.
- Historical forecast-versus-observation comparison or model performance evaluation.
- Saved geographic searches and query history.
- User-confirmed Twilio SMS summaries (no unsolicited messaging).
- Extended coverage beyond the initial Northeast study area.

---

## System Architecture

```text
                         USER
                          |
                          v
              REACT + TYPESCRIPT UI (VITE)
          Controls | AI Query | 2D/3D MapLibre
                          |
                    HTTP / JSON
                          |
                          v
                    FASTAPI BACKEND
                          |
           +--------------+---------------+
           |              |               |
           v              v               v
       OPENAI AGENT    DATA SERVICES   GEO ANALYSIS
       Tool calling    Open-Meteo      DEM / slope
       Query plans     Terrain data    Aspect / filters
       Explanation    Official avy     Interpolation
           |          bulletins            |
           +--------------+---------------+
                          |
                          v
              VALIDATED MAP-READY RESULTS
          GeoJSON/features | values | sources
                          |
                          v
               MAPLIBRE VISUALIZATION
       Forecast layers | terrain | highlighted cells
```

### Technology Stack

| Component | Technology | Role |
| --- | --- | --- |
| Frontend | **React, TypeScript, Vite** | Interactive controls and application UI |
| Mapping | **MapLibre GL JS** | 2D/3D terrain rendering, map layers, camera controls |
| Backend | **Python, FastAPI** | API routes, data retrieval, geospatial workflows |
| Weather | **Open-Meteo** | Geographic forecasts and weather variables |
| Terrain | **DEM tiles / documented elevation datasets** | Visual 3D terrain and separately computed terrain attributes |
| Avalanche | **Official regional avalanche forecast sources** | Official ratings, polygons, validity metadata where provided |
| AI | **OpenAI API with function/tool calling** | Natural-language interpretation and multi-step tool orchestration |
| Numeric processing | **NumPy / Pandas; additional geospatial tools as needed** | Deterministic processing, filtering, validation |
| Geo output | **GeoJSON / JSON** | Backend-to-map analysis results |
| Version control | **Git / GitHub** | Milestone commits, documentation, reproducibility |
| Optional messaging | **Twilio** | User-confirmed SMS summaries (stretch goal) |

No permanent database or additional agent framework is required for the first MVP. Introduce caching, raster tooling, or higher-performance rendering only when a demonstrated feature requires it.

### Planned Agent Tool Interfaces

Provisional tools (exact names and schemas may change during implementation):

| Tool | Purpose |
| --- | --- |
| `get_map_region()` | Resolve and validate geographic bounds |
| `fetch_weather_grid()` | Retrieve forecast values and associated timestamps/source metadata |
| `load_terrain_data()` | Access DEM coverage in the requested area |
| `calculate_terrain_properties()` | Compute elevation, slope angle, and aspect |
| `filter_geographic_cells()` | Apply validated weather/terrain constraints |
| `build_map_overlay()` | Return map-ready geographic features and styling metadata |
| `get_official_avalanche_forecast()` | Retrieve available official danger information for a forecast zone |
| `compare_candidate_areas()` | Deterministic comparisons grounded in retrieved values |

Tool results will be validated before they are displayed or summarized. The language model should not invent coordinates, measurements, rankings, official danger levels, or missing coverage.

---

## Development Roadmap ÃƒÆ’Ã‚Â¢ÃƒÂ¢Ã¢â‚¬Å¡Ã‚Â¬ÃƒÂ¢Ã¢â€šÂ¬Ã‚Â 4ÃƒÆ’Ã‚Â¢ÃƒÂ¢Ã¢â‚¬Å¡Ã‚Â¬ÃƒÂ¢Ã¢â€šÂ¬Ã…â€œ5 Weeks

The goal is to reach an initial working MVP within **approximately two weeks of active development**, with the remaining time for advanced analysis, testing, and refinement. This is a development target, not a guarantee.

### Week 1 ÃƒÆ’Ã‚Â¢ÃƒÂ¢Ã¢â‚¬Å¡Ã‚Â¬ÃƒÂ¢Ã¢â€šÂ¬Ã‚Â Foundation and Weather Data

- [x] Create React + TypeScript + Vite frontend.
- [x] Create MapLibre 2D/3D topographic viewer.
- [x] Add terrain controls and collapsible, independently scrolling sidebar.
- [x] Scaffold FastAPI backend with a health endpoint.
- [ ] Connect frontend to backend for data-driven overlays.
- [x] Retrieve actual Open-Meteo forecasts for point requests and bounded sampled regions.
- [ ] Display initial sampled snowfall data and forecast time selector.
- [ ] Generate a labeled geographic snowfall overlay.

**Milestone:** Interactive mountain map displaying real forecast data.

### Week 2 ÃƒÆ’Ã‚Â¢ÃƒÂ¢Ã¢â‚¬Å¡Ã‚Â¬ÃƒÂ¢Ã¢â€šÂ¬Ã‚Â Agentic Geographic Filtering

- [ ] Implement typed backend tools for weather retrieval and geographic filtering.
- [ ] Add OpenAI tool calling and validated structured parameters.
- [ ] Support multi-constraint natural-language requests.
- [ ] Highlight matching geographic cells/areas on MapLibre.
- [ ] Return grounded results, tool traces, and missing-data warnings.
- [ ] Implement a small set of repeatable agent evaluation queries.

**Milestone:** The AI agent performs verifiable geographic work and controls the map.

### Week 3 ÃƒÆ’Ã‚Â¢ÃƒÂ¢Ã¢â‚¬Å¡Ã‚Â¬ÃƒÂ¢Ã¢â€šÂ¬Ã‚Â Terrain Intelligence and Avalanche Data

- [ ] Build the next milestone: a DEM-derived slope-angle overlay within a limited study region.
- [ ] Combine terrain and weather filters without conflating their resolutions.
- [ ] Integrate official avalanche forecast coverage and danger ratings where available.
- [ ] Display official rating source, date/expiry, and coverage boundaries.
- [ ] Add clearly separate experimental weather/terrain indicators if feasible.

**Milestone:** Interactive mountain analysis with distinct weather, terrain, and official-information layers.

### Week 4 ÃƒÆ’Ã‚Â¢ÃƒÂ¢Ã¢â‚¬Å¡Ã‚Â¬ÃƒÂ¢Ã¢â€šÂ¬Ã‚Â Reliability, Evaluation, and Presentation

- [ ] Verify coordinate systems, numerical outputs, and layer placement.
- [ ] Test API failures, unavailable forecasts, unsupported regions, and expired bulletins.
- [ ] Evaluate agent query parsing, tool choices, grounding, and spatial results.
- [ ] Improve responsive UI and map performance.
- [ ] Document limitations, credits, dependencies, and reproducible demonstration steps.
- [ ] Prepare the final EGR404 report and presentation.

### Week 5 ÃƒÆ’Ã‚Â¢ÃƒÂ¢Ã¢â‚¬Å¡Ã‚Â¬ÃƒÂ¢Ã¢â€šÂ¬Ã‚Â Buffer and Optional Enhancements

- [ ] Cumulative snowfall forecast or additional weather models.
- [ ] Resort comparison and deterministic ranking.
- [ ] User-confirmed SMS summaries.
- [ ] Saved queries or additional mountain regions.

---

## Evaluation Plan

A successful demonstration must do more than show an attractive map. It should provide evidence that the AI reliably uses tools and that the calculations agree with independently verifiable expectations.

| Evaluation area | Proposed verification |
| --- | --- |
| Natural-language interpretation | Test approximately 20 varied requests with expected parameter sets |
| Tool orchestration | Confirm the agent selects the appropriate weather, terrain, and map operations |
| Geographic filtering | Compare highlighted features with deterministic Python reference results |
| Weather grounding | Trace displayed values to retrieved source data, timestamps, and forecast windows |
| Missing-data handling | Verify clear behavior for unsupported regions, absent data, and expired forecasts |
| Avalanche separation | Verify official danger information cannot be confused with experimental indicators |
| Frontend/backend behavior | Test map controls, overlay toggles, HTTP errors, and responsive layout |

These are **planned test criteria**, not current performance claims.

---

## Local Development

The repository contains separate frontend and backend projects. Start each in its own terminal from the repository root.

### Prerequisites

- Node.js and npm
- Python 3.13 (or a version compatible with the project's pinned dependencies)
- Git

### Frontend ÃƒÆ’Ã‚Â¢ÃƒÂ¢Ã¢â‚¬Å¡Ã‚Â¬ÃƒÂ¢Ã¢â€šÂ¬Ã‚Â React / Vite

```powershell
cd frontend
npm install
npm run dev
```

Open the local address printed by Vite (often `http://localhost:5173`).

### Backend ÃƒÆ’Ã‚Â¢ÃƒÂ¢Ã¢â‚¬Å¡Ã‚Â¬ÃƒÂ¢Ã¢â€šÂ¬Ã‚Â FastAPI

From the repository root, in a separate terminal:

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
python -m uvicorn backend.app.main:app --reload
```

The initial health route is typically available at `http://127.0.0.1:8000/health`.

> The Python virtual environment only needs to be created once. Check `DEVELOPMENT.md` for additional setup notes when that file is present.

### Credentials and GitHub Safety

- Never commit real `.env` files, API keys, access tokens, private audio, or personal data.
- Use `.env.example`, `frontend/.env.example`, and `backend/.env.example` for safe placeholders.
- Keep `.venv/`, `node_modules/`, build outputs, and caches out of version control.
- API secrets belong on the Python backend; do not place private keys in browser-exposed Vite environment variables.
- Review staged Git changes for secrets before committing or pushing.

---

## Data Sources, Attribution, and Limitations

SnowScout intends to use public or appropriately licensed map, terrain, weather, and avalanche-forecast data. Provider terms, coverage, attribution requirements, rate limits, and validity windows must be verified before publishing or scaling the application.

Potential sources include:

- **OpenStreetMap / OpenTopoMap** ÃƒÆ’Ã‚Â¢ÃƒÂ¢Ã¢â‚¬Å¡Ã‚Â¬ÃƒÂ¢Ã¢â€šÂ¬Ã‚Â map features and topographic visualization.
- **DEM terrain source / USGS elevation data where appropriate** ÃƒÆ’Ã‚Â¢ÃƒÂ¢Ã¢â‚¬Å¡Ã‚Â¬ÃƒÂ¢Ã¢â€šÂ¬Ã‚Â 3D terrain and geometric analysis.
- **Open-Meteo** ÃƒÆ’Ã‚Â¢ÃƒÂ¢Ã¢â‚¬Å¡Ã‚Â¬ÃƒÂ¢Ã¢â€šÂ¬Ã‚Â forecast snowfall, wind, and temperature.
- **Regional avalanche forecast centers / Avalanche.org** ÃƒÆ’Ã‚Â¢ÃƒÂ¢Ã¢â‚¬Å¡Ã‚Â¬ÃƒÂ¢Ã¢â€šÂ¬Ã‚Â official forecast zones and danger ratings where coverage exists.

Specific sources may vary by region and implementation stage. **No official avalanche rating will be inferred for areas without a valid official forecast.** Weather overlays are predictions, and interpolated values are not measurements of each individual slope.

## Educational Disclaimer

SnowScout AI is an experimental EGR404 project for visualizing and investigating mountain weather and terrain. It is **not an avalanche prediction system, backcountry route validator, or substitute for official forecasts, field observations, training, and professional judgment**. Conditions can change rapidly, data can be incomplete, and neither a favorable forecast nor a low regional danger rating establishes that an individual location is safe.

---

## Project Direction

**Primary deliverable:** A real 3D mountain mapping application where a tool-using AI agent interprets natural-language requests, retrieves external data, performs deterministic geographic analysis, and highlights verifiable results on the map.

**Secondary/optional deliverables:** Resort comparisons, forecast verification, saved analyses, and SMS messages after the main mapping and agent workflow has been demonstrated and evaluated.
