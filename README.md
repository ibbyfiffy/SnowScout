
# SnowScout AI

**Ibrahim Tahoun — EGR404 Final Project**

*An AI-powered mountain weather exploration platform combining interactive geographic mapping, weather forecast analysis, intelligent terrain filtering, and SMS recommendations.*

---

## Project Description

SnowScout AI is an interactive mountain weather exploration application that uses generative AI to investigate geographic weather conditions, generate map-based analyses, and identify ski resorts matching user-defined preferences.

Existing ski weather platforms often display forecasts for individual mountains, requiring users to manually compare conditions across multiple locations. Traditional weather maps provide geographic forecasts but may lack intuitive tools for investigating complex combinations of environmental conditions.

SnowScout AI addresses this problem by allowing users to interact with mountain weather data using natural-language requests.

Instead of simply asking a chatbot which ski resort has the best conditions, users can ask SnowScout to perform geographic investigations, generate custom weather overlays, identify areas matching specific environmental criteria, and rank nearby resorts.

The system combines **OpenAI agent tool calling, Python-based geographic analysis, interactive visualization, and Twilio SMS integration**.

### Example User Request

> "Show me areas in northern Vermont expected to receive more than 8 inches of snowfall over the next 72 hours. Highlight areas with favorable wind conditions, compare nearby ski resorts, and text me the top three recommendations."

SnowScout will interpret the request, retrieve relevant weather data, execute geographic analysis functions, generate an interactive map overlay, and produce a ranked comparison.

Users can then receive the results through SMS using Twilio.

---

## Problem & Motivation

Skiers and outdoor enthusiasts frequently rely on multiple sources to understand mountain weather conditions.

Current challenges include:

- Weather forecasts are often presented for individual resorts rather than across geographic regions.
- Comparing snowfall, wind, temperature, and elevation across multiple mountains can be time-consuming.
- Standard weather maps may not provide customizable filters for specific skiing preferences.
- Geographic relationships between mountain conditions can be difficult to interpret.
- Users may want concise recommendations without repeatedly checking weather websites.

**SnowScout AI aims to make mountain weather data more accessible through intelligent geographic analysis and interactive visualization.**

---

## Core Features

### 1. Interactive Mountain Weather Map

The primary interface will be an interactive geographic map built using Streamlit and Folium.

Features include:

- Interactive map navigation and zooming.
- Topographic base layers.
- Ski resort locations and geographic information.
- Selectable weather forecast overlays.
- User-defined geographic regions.
- Map-based exploration of mountain conditions.

The initial application will focus on Vermont and nearby Northeast US ski regions.

### 2. AI-Powered Geographic Investigation

SnowScout will use an OpenAI-powered agent to translate natural-language requests into geographic and analytical operations.

The agent will:

- Interpret requested geographic regions.
- Identify relevant weather parameters.
- Determine which data retrieval tools are required.
- Execute Python-based analysis functions.
- Apply numerical filters to geographic datasets.
- Generate structured results for visualization.
- Explain findings using retrieved weather information.

**The AI coordinates analytical tools rather than independently inventing weather data or performing numerical calculations.**

### 3. Custom Weather Overlays

SnowScout will generate interactive weather layers using public forecast data.

#### Forecast Snowfall Overlay

- Display forecast snowfall geographically.
- Support configurable forecast windows, including 24, 48, and 72 hours.
- Highlight locations exceeding selected snowfall thresholds.
- Identify regions with relatively high forecast snowfall.

#### Wind Conditions Overlay

- Display forecast wind speeds across the selected geographic region.
- Highlight areas meeting user-defined wind thresholds.
- Compare wind conditions near different ski resorts.

#### Topographic Overlay

- Display elevation and terrain information.
- Support geographic interpretation of mountain conditions.
- Provide a foundation for future slope and aspect calculations.

#### Derived Weather Analysis

The application will combine weather variables to generate calculated geographic classifications.

Examples include:

- Areas meeting both snowfall and wind thresholds.
- Regions with favorable combinations of forecast conditions.
- Geographic comparisons between nearby mountains.
- Experimental terrain-weather indices if suitable data becomes available.

Derived overlays will be clearly labeled and distinguished from official weather model outputs.

**Important:** Weather forecasts have finite spatial resolution. SnowScout will not claim that mapped conditions represent precise measurements at every point on a mountain.

### 4. Weather-Informed Ski Resort Ranking

SnowScout will identify and compare ski resorts using geographic analysis results.

Rankings may consider:

- Forecast snowfall accumulation.
- Forecast wind speed.
- Temperature.
- Geographic location.
- User-defined preferences and scoring weights.

A deterministic Python scoring system will calculate the rankings.

The AI agent will explain the results and describe relevant tradeoffs.

Resort rankings will be a supporting output of the geographic investigation rather than the application's primary function.

### 5. Twilio SMS Recommendations

SnowScout will integrate the Twilio Messaging API to deliver completed analyses to users.

After a geographic investigation, users can request an SMS containing:

- Top-ranked ski resorts.
- Relevant snowfall forecasts.
- Wind conditions.
- Forecast time window.
- A concise explanation of the recommendations.

#### Example SMS

SnowScout AI — Weekend Ski Report

Top resorts for your preferences:

1. Jay Peak — 10" forecast snow
2. Stowe — 8" forecast snow
3. Sugarbush — 6" forecast snow

Forecast window: Next 72 hours.

*Example values are illustrative.*

SMS delivery will require user confirmation and an approved recipient number.

The initial implementation will focus on user-requested outbound messages rather than automated alerts or conversational SMS.

---

## Generative AI Implementation

SnowScout AI will use an **OpenAI research agent with function calling**.

Unlike a conventional chatbot, the agent will coordinate data retrieval, geographic processing, weather filtering, and resort comparisons through specialized Python functions.

### Planned AI Agent Tools

| Function | Purpose |
|---|---|
| `get_map_region()` | Identify geographic bounds and selected areas |
| `fetch_weather_grid()` | Retrieve forecast data for geographic sampling points |
| `generate_weather_overlay()` | Produce geographic weather layers |
| `filter_map_conditions()` | Identify areas meeting requested weather thresholds |
| `rank_nearby_resorts()` | Rank resorts using calculated weather conditions |
| `send_sms_summary()` | Send user-approved analysis results through Twilio |

### AI Workflow

1. A user submits a natural-language request.
2. The OpenAI agent interprets geographic and weather requirements.
3. The agent selects and invokes the appropriate Python tools.
4. Weather data is retrieved from external APIs.
5. Python calculates geographic filters and resort scores.
6. The application generates interactive map overlays.
7. The AI summarizes findings using retrieved results.
8. The user may request an SMS containing the recommendations.

### Generative AI Concepts Demonstrated

- **Agentic AI:** Selecting and executing tools based on user requests.
- **Function Calling:** Connecting the language model to Python analysis functions.
- **Retrieval-Grounded Generation:** Generating explanations based on external weather data.
- **Structured Outputs:** Producing geographic filters, comparison results, and map-ready data.
- **Contextual Reasoning:** Interpreting user preferences and conversational follow-up requests.
- **AI Evaluation:** Testing tool selection, parameter extraction, and response grounding.

Numerical weather calculations will be performed using Python rather than generated directly by the language model.

---

## System Architecture

```text
                   USER
                    |
                    v
          STREAMLIT APPLICATION
       Interactive Map + AI Interface
                    |
                    v
             OPENAI AI AGENT
       Natural Language Interpretation
              + Tool Calling
                    |
          +---------+---------+
          |                   |
          v                   v
    WEATHER DATA          GEOGRAPHIC
      RETRIEVAL            ANALYSIS
          |                   |
          v                   v
     OPEN-METEO          PYTHON TOOLS
     FORECAST API      NumPy / Pandas
          |                   |
          +---------+---------+
                    |
                    v
           PROCESSED WEATHER
             + MAP DATA
                    |
                    v
        FOLIUM INTERACTIVE MAP
         Weather Overlays + Filters
                    |
                    v
           RESORT COMPARISON
              + RANKING
                    |
          +---------+---------+
          |                   |
          v                   v
     AI RESEARCH         TWILIO SMS
       SUMMARY         (User Approved)
```

---

## Resources / Technology Stack

### Programming & Application Framework

- **Python** — Main programming language and backend processing.
- **Streamlit** — Web application framework and interactive user interface.
- **OpenAI Python SDK** — AI agent implementation and function calling.

### Geographic Mapping & Visualization

- **Folium / Leaflet** — Interactive maps and geographic visualization.
- **OpenStreetMap** — Geographic features and base map information.
- **OpenTopoMap** — Topographic map visualization.
- **Plotly** — Interactive weather charts and numerical comparisons.

### Weather & Geographic Data

- **Open-Meteo Forecast API** — Weather forecasts, snowfall, wind, and temperature.
- **USGS 3DEP** — Digital elevation data for optional terrain analysis.
- **NumPy / Pandas** — Weather data processing, filtering, and calculations.

### Communication & Storage

- **Twilio Python SDK** — SMS delivery of analysis results.
- **JSON / CSV** — Resort metadata and cached geographic data.
- **SQLite** — Optional storage for analysis history.
- **GitHub** — Version control and project documentation.

The project will prioritize publicly available data sources and low-cost tools.

---

## Development Timeline — 2 Weeks

### Week 1: Mapping & Weather Integration

**Goal:** Build a working interactive map capable of displaying and filtering real weather forecast data.

#### Days 1–2: Application Setup

- Establish the Python project and GitHub repository.
- Create the Streamlit application.
- Implement a Folium map focused on Vermont.
- Add initial ski resort locations.

#### Days 3–4: Weather Data Integration

- Connect the Open-Meteo Forecast API.
- Retrieve snowfall, wind, and temperature forecasts.
- Implement geographic weather sampling.
- Generate an initial snowfall forecast overlay.

#### Days 5–7: Geographic Analysis

- Implement weather threshold filtering.
- Add forecast window selection.
- Develop deterministic resort rankings.
- Test weather data retrieval and map rendering.

**Week 1 Milestone:** A functional interactive weather map with snowfall overlays, geographic filtering, and preliminary resort comparisons.

### Week 2: AI Integration, Twilio & Testing

**Goal:** Enable natural-language control of map analysis and SMS delivery of results.

#### Days 8–9: OpenAI Agent

- Integrate OpenAI function calling.
- Implement weather retrieval and geographic analysis tools.
- Enable natural-language weather filters.
- Generate AI explanations grounded in retrieved results.

#### Day 10: Twilio Integration

- Configure Twilio credentials.
- Implement user-confirmed outbound SMS.
- Generate concise resort recommendation messages.
- Test message delivery using an authorized number.

#### Days 11–12: Refinement

- Improve interactive map overlays.
- Add one additional derived weather analysis if feasible.
- Validate numerical calculations.
- Test AI tool selection and API error handling.

#### Days 13–14: Finalization

- Complete application testing.
- Improve user interface and visualization.
- Document configuration and setup instructions.
- Complete README and final project report.
- Prepare the final application demonstration.

**Week 2 Milestone:** A working AI-powered geographic weather analysis application capable of producing map overlays, ranking resorts, and sending recommendations by SMS.

---

## Minimum Viable Product (MVP)

The initial release will prioritize:

- [ ] Working Streamlit application.
- [ ] Interactive Folium map.
- [ ] Initial Northeast ski resort dataset.
- [ ] Open-Meteo weather API integration.
- [ ] Geographic snowfall forecast overlay.
- [ ] Weather threshold filtering.
- [ ] OpenAI agent with tool calling.
- [ ] AI-controlled geographic weather analysis.
- [ ] Weather-informed resort ranking.
- [ ] User-confirmed Twilio SMS delivery.
- [ ] Basic error handling and testing.
- [ ] GitHub documentation and final demonstration.

### Stretch Goals

- [ ] Elevation and terrain slope analysis.
- [ ] Terrain aspect overlay.
- [ ] Experimental wind exposure classification.
- [ ] Historical snowfall forecast error mapping.
- [ ] Multiple weather forecast model comparisons.
- [ ] Official avalanche forecast integration.
- [ ] Automated weather alerts and scheduled SMS notifications.
- [ ] Expansion to additional mountain regions.

---

## Technical Challenges & Risk Mitigation

### 1. Weather Data Resolution

Weather forecast models represent conditions across geographic grid cells and may not capture small-scale mountain weather differences.

**Mitigation:** Use appropriate geographic sampling intervals, document forecast resolution, and avoid presenting interpolated values as precise local measurements.

### 2. Geographic Data Processing

Generating overlays from multiple forecast points may introduce computational complexity.

**Mitigation:** Begin with a limited Vermont study area, use manageable sampling grids, and cache weather data where appropriate.

### 3. AI Reliability

Generative AI may select incorrect tools, misunderstand geographic filters, or produce unsupported explanations.

**Mitigation:** Validate tool arguments, perform numerical calculations through Python, and ground AI explanations in retrieved datasets.

### 4. Twilio Messaging Requirements

SMS delivery may depend on sender verification, account permissions, and messaging compliance.

**Mitigation:** Verify Twilio messaging capabilities early and limit the MVP to user-requested messages sent to authorized recipients.

### 5. Development Timeline

Integrating geographic visualization, weather APIs, AI agents, and SMS messaging within two weeks creates scheduling constraints.

**Mitigation:** Prioritize weather mapping and AI-controlled filtering before implementing more advanced terrain calculations.

---

## Testing & Validation

The project will evaluate both traditional software functionality and AI agent performance.

### Functional Tests

- Weather API retrieval and error handling.
- Geographic coordinate and sampling accuracy.
- Map overlay generation.
- Weather threshold calculations.
- Resort scoring consistency.
- Twilio message delivery.

### AI Agent Tests

- Correct interpretation of geographic requests.
- Appropriate selection of Python tools.
- Accurate extraction of weather thresholds.
- Consistency between retrieved data and AI explanations.
- Handling of unavailable or incomplete weather information.
- Proper confirmation before sending SMS messages.

### Example Test Request

> "Highlight areas in northern Vermont forecast to receive more than 6 inches of snow over the next 48 hours, find nearby resorts with winds below 20 mph, and prepare a text message with the top three."

**Expected Result:**

1. The agent identifies the requested region and forecast period.
2. The application retrieves the appropriate weather data.
3. Python applies the snowfall and wind filters.
4. The map displays the matching forecast areas.
5. Nearby ski resorts are ranked using the selected criteria.
6. The AI produces a grounded explanation.
7. An SMS is sent only after user confirmation.

---

## Expected Impact

SnowScout AI demonstrates how generative AI can operate as an intelligent interface for geographic data analysis.

Rather than simply summarizing weather forecasts, the application allows users to perform customized geographic investigations using natural language.

The project combines:

- Interactive weather visualization.
- Geographic data processing.
- AI agent tool orchestration.
- Weather-informed decision support.
- SMS communication through Twilio.

The resulting application can serve as a foundation for more advanced mountain weather exploration, outdoor trip planning, and terrain analysis tools.

---

## Potential Future Features

- Detailed mountain slope-angle and aspect mapping.
- Elevation-aware weather comparisons.
- Wind exposure and snow accumulation modeling.
- Official avalanche forecast and boundary overlays.
- Historical snowfall forecast accuracy analysis.
- User-defined geographic polygons.
- Saved analysis history and personalized preferences.
- Automated snowfall notifications through Twilio.
- Expansion to mountain regions beyond the Northeast.

---

## Disclaimer

SnowScout AI is an experimental educational application developed for EGR404.



Users should consult official weather forecasts, ski resort reports, avalanche forecast centers, and appropriate professional guidance before making mountain travel decisions.
