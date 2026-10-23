
# SnowScout AI

**Ibrahim Tahoun — EGR404 Project Proposal**

*An AI-powered snow terrain exploration tool that combines interactive topographic mapping, public forecasts, and mountain data.*

---

## Description

SnowScout AI is a skier-focused web application that brings topographic terrain, snow forecasts, and official avalanche bulletins into one interactive map.

Existing tools often require users to switch between multiple sites to understand a mountain area. SnowScout will help users explore both marked trails and off-trail terrain, investigate conditions at selected coordinates, and ask natural-language questions grounded in retrieved data.

## Features

- **Interactive Map:** A Streamlit/Folium map with selectable topographic and trail layers.
- **Location Selection:** Click anywhere on the map to investigate terrain and conditions.
- **Avalanche Forecasts:** Display official avalanche forecast boundaries and validity information.
- **Weather and Snowfall:** Retrieve mountain weather forecasts, including snowfall, temperature, and wind.
- **Experimental Terrain Overlay:** Visualize terrain-only slope and exposure classifications derived from publicly available elevation data.
- **AI Assistant:** An OpenAI-powered assistant that uses tool calls to retrieve relevant conditions, explain terrain factors, and provide sourced summaries and conversational follow-ups.

## Impact

The project combines geospatial visualization with transparent terrain calculations and generative AI explanations.

Users can compare the experimental terrain classification with official regional avalanche information while keeping these distinct: **terrain steepness is not an avalanche-danger prediction.**

The application will clearly label experimental outputs and will not certify terrain.

---

## Resources / Technology Stack

### Open-Source Libraries and Frameworks

- **Python** — Primary programming language
- **Streamlit** — Web application interface (Lab 1+2, chatbots and UI development)
- **Folium / Leaflet** — Interactive mapping and geographic visualization
- **Rasterio, NumPy, and GeoPandas** — Terrain analysis and geospatial data processing
- **OpenAI Python SDK** — AI assistant integration and tool calling (Lab 3 AI agents + tool calling)
- **SQLite** — Local storage of forecasts and historical data

### Public Data Sources and APIs

- **OpenStreetMap** — Trail networks, geographic features, and map data
- **OpenTopoMap** — Topographic map visualization
- **USGS 3DEP** — Digital elevation data for slope-angle and terrain analysis
- **Open-Meteo API** — Snowfall, temperature, wind, and weather forecasts (lab 4 RAG)
- **Avalanche.org** — Official avalanche danger ratings and forecast regions
- **Mount Washington Avalanche Center** — Regional avalanche forecasts and observations

---

## Deliverables

### Milestone 1: Interactive Topographic Map

Working interactive topographic map focused initially on Mount Washington, NH, with location selection and trail visibility.

### Milestone 2: Terrain and Forecast Integration

Terrain-only experimental overlay, official avalanche layers, and live weather/snowfall integration.

### Milestone 3: AI Assistant

AI assistant with grounded location briefings, follow-up questions, and source/forecast timestamps.

### Final Deliverables

- Runnable web application demonstration
- Documented GitHub repository and README
- Setup and user instructions
- Test results for map interactions, API failures, forecast validity, and AI response grounding

---

## Potential Future Features

- AI-powered ski resort comparisons and recommendations
- Snowfall forecast accuracy analysis using observed snowfall data
- Dynamic avalanche hazard estimates incorporating weather and snowpack information

---

## Disclaimer

SnowScout AI is an experimental educational application. Terrain classifications and AI-generated explanations are not substitutes for official avalanche forecasts, professional guidance, or on-site snowpack assessment. The application must not be used to determine whether terrain is actually safe for travel.
