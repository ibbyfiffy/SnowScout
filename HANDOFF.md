# SnowScout handoff

- Verified checkpoint: Git checkpoint `f71dbf0` (Phase 2B restart point).
- Completed foundation: React/FastAPI app, MapLibre terrain modes and hillshade, Open-Meteo point/grid forecasts, Terrain Slope, RainViewer radar, and official avalanche forecast overlay.
- AI-01: deterministic curated New Hampshire mountain registry, search/filter endpoint, and inclusive mountain-local date-range comparisons using Open-Meteo forecasts.
- AI-02: `POST /api/investigate` uses OpenAI Responses API tool calling. Configure server-side `OPENAI_API_KEY`; optional `OPENAI_MODEL` defaults to `gpt-4.1-mini`. The browser owns conversation context in React memory; refresh resets it. Ranking and weather values remain deterministic and grounded in service results.
- AI-03: sidebar investigation conversation, structured weather results, selectable MapLibre markers, and result camera framing are implemented.
- Snowfall Accumulation: Open-Meteo hourly snowfall samples render as a buffered viewport raster for forecast hours 0–72. The target spacing is 5 km, with a 96-point cap, concurrency 6, adaptive coarsening reported in the UI, and cached hourly data for slider changes. The fixed legend/ramp spans 0–24+ inches; zero and missing coverage are transparent.
- Radar and snowfall are mutually exclusive. Each keeps its timeline selection when switched; radar animation and stale requests stop when disabled.
- Last reported verification: backend pytest 69 passed (12 warnings); frontend tests 38 passed; frontend lint, production build, and `git diff --check` passed. Build may report a large JavaScript chunk warning.
- Remaining limitations: registry currently covers New Hampshire; weather values are Open-Meteo model estimates at registry/sample coordinates, and the snowfall surface is interpolated model output rather than an observation or high-resolution prediction. OpenAI investigation requires a configured server key.
