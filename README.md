
# SnowScout AI

**Ibrahim Tahoun — EGR404 Project Proposal**

*An AI-powered ski resort research and forecast analysis platform combining intelligent mountain comparisons, weather forecasts, historical snowfall analysis, and interactive visualization.*

---

## Description

SnowScout AI is a skier-focused web application that uses a generative AI agent to investigate mountain conditions, compare ski resorts, and evaluate historical snowfall forecast performance.

Skiers often need to consult multiple websites to compare resort conditions, interpret weather forecasts, and determine which mountain best matches their preferences. Weather forecasts may also vary in reliability depending on location, forecast lead time, and weather patterns.

SnowScout AI simplifies this process by allowing users to ask natural-language questions about ski resorts and receive data-driven comparisons based on current forecasts, historical weather information, and user-defined priorities.

Unlike a traditional chatbot, SnowScout AI uses **AI agent tool calling** to retrieve information, execute analytical functions, and generate structured recommendations supported by real data.

The initial application will focus on a selection of Northeast US ski resorts, with the ability to expand to additional regions.

---

## Core Features

### 1. Natural-Language Resort Search

- Users describe desired skiing conditions and resort preferences through natural-language prompts.
- AI interprets priorities such as snowfall, wind, temperature, geographic location, and terrain difficulty.
- The agent searches a curated resort database to identify matching mountains.

### 2. Autonomous Snow & Weather Research

- The AI agent retrieves relevant weather forecasts through external API tool calls.
- Available information includes predicted snowfall, temperature, wind, and precipitation.
- Forecasts are associated with specific resort locations and forecast periods.

### 3. Historical Snowfall Forecast Accuracy Analysis

- Retrieve archived snowfall forecasts and historical reference weather data.
- Compare previous predictions with corresponding historical conditions.
- Calculate forecast error metrics, including:
  - **Mean Absolute Error (MAE)**
  - **Mean Bias Error (MBE)**
- Investigate how forecast performance changes with lead time and location.
- Use AI to interpret calculated statistics and communicate uncertainty.

**Note:** Historical modeled reference data will be distinguished from actual observed snowfall measurements. Observational validation may be added where reliable records are available.

### 4. Intelligent Ski Resort Comparison & Ranking

- Compare multiple ski resorts based on forecast conditions and user preferences.
- Assign configurable weights to snowfall, wind, temperature, and resort characteristics.
- Calculate rankings using transparent Python-based scoring functions.
- Use AI to explain ranking results, tradeoffs, and relevant forecast limitations.

### 5. Interactive Data Visualization

- Display ski resort locations using an interactive map.
- Generate snowfall forecasts and historical accuracy charts.
- Present resort comparison tables and numerical rankings.
- Provide AI-generated research summaries supported by retrieved data and timestamps.

---

## Generative AI Implementation

SnowScout AI will use an **OpenAI-powered research agent with function calling** rather than a conventional question-answering chatbot.

The agent will:

1. Interpret user requests and identify required information.
2. Select appropriate Python tools and external data sources.
3. Retrieve and organize location-specific mountain conditions.
4. Trigger historical forecast analysis and resort ranking functions.
5. Generate evidence-based explanations and respond to follow-up questions.

### Planned AI Agent Tools

| Function | Purpose |
|---|---|
| `search_resorts()` | Identify resorts matching geographic and user-defined criteria |
| `get_weather_forecast()` | Retrieve mountain weather and snowfall forecasts |
| `get_forecast_history()` | Retrieve historical forecasts and reference data |
| `calculate_forecast_errors()` | Calculate statistical forecast error metrics |
| `rank_resorts()` | Generate weighted resort rankings based on user preferences |

**Important:** Numerical calculations and ranking scores will be performed through deterministic Python functions. Generative AI will coordinate these functions and explain their results rather than inventing weather measurements or predictions.

---

## Impact

SnowScout AI demonstrates how generative AI can act as an intelligent interface to real-world environmental data and analytical software.

The project aims to:

- Simplify ski resort research and comparison.
- Help users understand predicted mountain weather conditions.
- Make historical forecast performance easier to investigate.
- Demonstrate autonomous AI tool selection and data retrieval.
- Combine traditional statistical analysis with generative AI explanations.
- Provide transparent, customizable resort comparisons.

The primary innovation is the integration of **agentic AI workflows with environmental data analysis**, allowing users to investigate questions that would otherwise require multiple websites and manual comparisons.

---

## Resources / Technology Stack

### Open-Source Libraries and Frameworks

- **Python** — Primary programming language and analytical backend.
- **Streamlit** — Web application interface (EGR404 Labs 1–2).
- **Folium / Leaflet** — Interactive ski resort mapping and geographic visualization.
- **Pandas / NumPy** — Weather data processing, forecast verification, and resort scoring.
- **Plotly** — Interactive weather charts and statistical visualizations.
- **OpenAI Python SDK** — AI agent implementation and function calling (EGR404 Lab 3).
- **JSON / CSV** — Resort metadata and cached analytical datasets.
- **SQLite** — Optional persistent storage for forecasts and historical analysis.
- **Pytest** — Validation of analytical functions and application behavior.

### Public Data Sources and APIs

- **Open-Meteo Forecast API** — Current and upcoming mountain weather forecasts.
- **Open-Meteo Previous Runs API** — Archived weather forecasts at different lead times.
- **Open-Meteo Historical Weather API** — Historical modeled weather data for reference comparisons.
- **OpenStreetMap** — Geographic information and resort mapping.
- **OpenTopoMap** — Optional topographic visualization.
- **Curated Resort Dataset** — Resort coordinates, elevations, locations, and relevant characteristics.

The project will prioritize free or noncommercial-access data sources, subject to API usage restrictions.

### Generative AI Concepts Demonstrated

- **AI Agents and Function Calling:** Autonomous selection and execution of analytical tools.
- **Retrieval-Grounded Generation:** Producing explanations using retrieved weather and resort data.
- **Structured Outputs:** Generating organized resort comparisons and analysis reports.
- **Contextual Reasoning:** Interpreting preferences and handling conversational follow-up requests.
- **AI Evaluation:** Testing tool selection, factual grounding, and numerical accuracy.

---

## Development Timeline — 2 Weeks

### Week 1: Application Development & AI Integration

- Establish the Python project structure and GitHub repository.
- Develop the Streamlit interface and basic interactive resort map.
- Create a curated dataset of Northeast ski resorts.
- Integrate Open-Meteo weather and snowfall forecasts.
- Implement OpenAI function calling for resort discovery and weather retrieval.
- Develop initial resort comparison and weighted ranking functions.
- Validate access to archived forecast data.

**Milestone 1:** Functional AI-powered resort comparison system capable of retrieving weather forecasts and generating personalized rankings.

### Week 2: Forecast Verification, Testing & Finalization

- Retrieve historical weather forecast and reference datasets.
- Implement snowfall forecast error calculations (MAE and MBE).
- Integrate historical forecast analysis into the AI agent.
- Develop forecast accuracy charts and resort comparison visualizations.
- Test AI tool selection, numerical calculations, and response grounding.
- Refine the Streamlit interface and error handling.
- Complete GitHub documentation, setup instructions, and final demonstration.

**Milestone 2:** Completed SnowScout AI prototype with intelligent resort comparisons, historical forecast analysis, and interactive visualizations.

---

## Final Deliverables

- [ ] Runnable Streamlit web application.
- [ ] OpenAI-powered research agent with functioning analytical tools.
- [ ] Interactive ski resort map and comparison dashboard.
- [ ] Weather and snowfall forecast API integration.
- [ ] Historical forecast error analysis for selected resorts.
- [ ] Personalized resort rankings with transparent scoring.
- [ ] Documented GitHub repository and README.
- [ ] Application setup and user instructions.
- [ ] Test results for API retrieval, numerical accuracy, agent tool selection, and AI response grounding.
- [ ] Final EGR404 project demonstration.

---

## Technical Challenges & Risk Mitigation

### Historical Forecast Data Availability

Archived snowfall forecasts and comparable reference data may have limitations in availability and coverage.

**Mitigation:** Validate historical data APIs early, begin with one weather model and a limited geographic region, and expand only after successful retrieval.

### Forecast Accuracy & Data Interpretation

Historical weather reanalysis does not necessarily represent actual snowfall measured at a ski resort. Elevation differences and spatial resolution can affect comparisons.

**Mitigation:** Distinguish forecast-to-reference agreement from observed forecast accuracy, document reference sources, and align forecast periods and units before analysis.

### Generative AI Reliability

AI-generated explanations may misinterpret measurements or produce unsupported conclusions.

**Mitigation:** Perform calculations through Python functions, require grounded results, and test outputs against known analytical results.

### Development Scope

Integrating multiple APIs, agent workflows, and data visualizations within two weeks presents scheduling challenges.

**Mitigation:** Prioritize a working resort comparison agent, limit the initial resort dataset, and progressively add historical analysis and visualization features.

---

## Disclaimer

SnowScout AI is an experimental educational application developed for EGR404.
