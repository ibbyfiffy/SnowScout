# SnowScout AI — Final Project Report

**EGR404: Building Tools with GenAI | December 8, 2026 | Release v1.0.0**

## 1. Problem

Planning a mountain trip requires gathering information from multiple sources: weather forecasts, topographic maps, terrain steepness, avalanche bulletins, hiking trails and parking. These sources have different interfaces, geographic coverage and update schedules. Comparing destinations or preparing a trip briefing can therefore be time-consuming. SnowScout addresses this fragmentation by combining relevant information in one map-first workspace, without attempting to replace professional avalanche assessments or navigation tools.

## 2. Solution

SnowScout AI is a locally hosted, full-stack mountain exploration and planning application. Users can explore an interactive 2D/3D map, select a location, toggle weather and geographic overlays, or ask the AI assistant to investigate named mountains, compare destinations and discover locations by forecast snowfall. The application indexes 68,693 US mountain summits alongside ski resort records. Its terrain engine calculates slope statistics and highlights terrain exceeding a configurable threshold within a 5 × 5 km area. Official avalanche bulletins are matched geographically and displayed with validity information and source links.

The final release also supports mapped hiking trails, nearby public trailhead parking and automated mountain briefings by email. Briefings include current model-derived conditions, a rolling 48-hour forecast, parking coordinates and a map link, and an embedded mountain-centered 3D snapshot with trails and slopes of 30° or greater. Users can configure their own OpenAI and Gmail credentials; email is optional and disabled by default. A graphical Windows setup preview now automates installation from the public GitHub repository and launches the local application through a desktop shortcut.

## 3. Technology stack and architecture

| Layer | Technologies and responsibilities |
|---|---|
| Frontend | React, TypeScript, Vite, MapLibre GL JS; map rendering, controls, chat, structured results and PNG snapshots |
| Backend | Python, FastAPI, Uvicorn, Pydantic, httpx and Pillow; request validation, orchestration and processing |
| AI | OpenAI Responses API; intent classification, selective LLM refinement and tool orchestration |
| Geographic data | SQLite, USGS GNIS, OpenSkiData, digital elevation data; destination lookup and terrain calculations |
| Live services | Open-Meteo, Avalanche.org, OpenStreetMap/Overpass and RainViewer; weather, bulletins, trails, parking and radar |
| Email | Python smtplib/email, Gmail SMTP, SSL/STARTTLS and app passwords |
| Development and QA | Git, GitHub, VS Code, Codex, pytest, Node test runner and oxlint |

The assistant interprets requests and routes them to relevant services. Deterministic backend functions resolve destinations, aggregate forecast values, rank analyzed candidates and match geographic regions. Results return to the frontend as structured data and readable Markdown. The map renderer also supplies snapshots for the email service. The production React build is served by FastAPI through a single local URL, with credentials maintained server-side.

## 4. Changes since the proposal

The initial October proposal focused on an interactive ski terrain and snow conditions explorer using Streamlit/Folium, topography, weather, official avalanche information and a sourced AI assistant. A subsequent proposal explored resort comparison, personalized ranking and historical forecast reliability. The completed project returned to a broader map-first mountain exploration workflow while retaining destination comparisons.

The implementation moved to React/TypeScript and MapLibre with a separate FastAPI service layer to support richer map interactions and modular integration. Local GNIS and ski resort databases replaced reliance on dynamic mountain discovery queries, improving destination resolution. Slope analysis remained a terrain-only indicator rather than an experimental avalanche danger prediction. Historical forecast-error analysis and personalized ranking were not implemented in this release. Instead, the project added trail and parking lookup, email briefings, embedded 3D snapshots, optional user credentials unified local hosting and a downloadable Windows setup wizard. These changes prioritized a demonstrable, useful and maintainable product.

## 5. Evaluation and test results

The final v1.0.0 release reported **180 passing backend tests and 55 passing frontend tests (235 total)**. Frontend lint and production build passed; the staged credential audit reported no exposed credentials or generated artifacts.

| Evaluation | Result |
|---|---|
| Natural-language requests | Verified location clarification, mountain name normalization, single-location weather, comparisons and regional discovery |
| Terrain and avalanche | Verified slope summaries and live Avalanche.org retrieval; Mount Washington matched the Presidential Range; unrated and uncovered conditions handled without inventing ratings |
| Trails and parking | Verified live Overpass retrieval and visible trails; parking lookup returned mapped trailhead candidates |
| Email | Verified Gmail delivery, current and 48-hour weather, parking link, readable timestamps and inline PNG rendering; cooldown observed |
| Production | Verified the single-server local build through FastAPI; frontend and backend operate under one origin |
| Distribution | Windows setup wizard successfully installed and launched SnowScout on the project author’s PC; independent clean-machine testing remains pending |

Development testing identified and corrected destination parsing failures, misleading single-mountain rankings, missing precipitation aggregation, Overpass connectivity issues, SMTP setup problems and inline email image formatting. The final release was pushed to GitHub with annotated tag `v1.0.0` and commit `86ff5c7ccc16d3d2b2da9791e2ed7ff0cbb06518`. A subsequent README-only update (`d358bbb`) corrected release documentation without moving the tag. The public repository subsequently received the Windows setup ZIP and quick-install documentation (`f9732fc`), without changing the v1.0.0 tag. Test counts and live checks are reported development results, not a new independent benchmark.

## 6. Known limitations and future work

- Forecasts are model estimates, not observed summit conditions; some values and summit elevations may be unavailable.
- Regional rankings are limited to analyzed candidates and are not necessarily exhaustive statewide searches.
- Terrain analysis is restricted to a 25 km² area; incomplete elevation coverage is disclosed. Slope thresholds do not establish avalanche danger or route safety.
- Official avalanche bulletins may be unrated, expired, unavailable or outside geographic coverage. Weather and bulletin validity are independent.
- Trails and parking depend on OSM coverage and public Overpass availability; access, trail connectivity and real-time parking availability are not verified.
- Live services require internet access. OpenAI usage is billed to the configured account; email requires optional Gmail credentials. Public hosting would require stronger authentication and abuse controls.
- A non-blocking Vite bundle-size warning remains. The Windows installer is an unsigned scripted preview, not a native desktop executable or MSI. Credentials are stored in a local plaintext `.env` file; broader clean-machine testing and secure credential storage remain future work. Other priorities include broader elevation coverage and token-usage measurement.

## 7. Distribution and installation

The Windows setup wizard uses PowerShell, Windows Forms and Windows App Installer (winget) where prerequisites are missing. It downloads the pinned v1.0.0 source from GitHub, creates a Python virtual environment, installs Python and Node dependencies, builds the React frontend, and imports fresh GNIS and OpenSkiData indexes. The setup form accepts optional personal OpenAI and Gmail credentials. A desktop shortcut launches the FastAPI server on a loopback address and opens the application in the default browser. No public hosting or author-owned API credentials are required. Live services still require an internet connection, and the user's OpenAI account pays for its own usage.

Installation was successfully demonstrated on the project author's Windows PC. This does not establish compatibility with every clean Windows system. The installer and manual setup instructions are available in the public repository. Fresh dataset imports may differ from the original release's indexed summit count.

**Windows installer:** https://github.com/ibbyfiffy/SnowScout/raw/refs/heads/main/installers/SnowScout_Windows_Setup.zip

## Conclusion

SnowScout demonstrates practical generative AI tool orchestration combined with deterministic geospatial processing, live APIs and a tested user interface. The final release is a documented, independently configurable local application intended for educational trip-planning support.

**Repository:** https://github.com/ibbyfiffy/SnowScout  
**Versioned source:** https://github.com/ibbyfiffy/SnowScout/tree/v1.0.0
