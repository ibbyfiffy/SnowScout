from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse

from .config import load_local_env

load_local_env()

from .avalanche_router import router as avalanche_router
from .terrain_router import router as terrain_router
from .weather_router import router as weather_router
from .mountain_router import router as mountain_router
from .investigation_router import router as investigation_router
from .osm_router import router as osm_router
from .email_briefing_router import router as email_briefing_router

FRONTEND_DIST_DIR = Path(__file__).resolve().parents[2] / 'frontend' / 'dist'
FRONTEND_INDEX_FILE = FRONTEND_DIST_DIR / 'index.html'


def create_app() -> FastAPI:
    app = FastAPI(
        title='SnowScout AI Backend',
        version='0.1.0',
        description='Phase 1 backend foundation for SnowScout AI.',
    )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=[
            'http://localhost:5173',
            'http://127.0.0.1:5173',
        ],
        allow_credentials=True,
        allow_methods=['*'],
        allow_headers=['*'],
    )

    @app.get('/health', tags=['system'])
    def health() -> dict[str, str]:
        return {
            'status': 'ok',
            'service': 'snowscout-backend',
        }

    app.include_router(weather_router)
    app.include_router(mountain_router)
    app.include_router(investigation_router)
    app.include_router(terrain_router)
    app.include_router(avalanche_router)
    app.include_router(osm_router)
    app.include_router(email_briefing_router)

    @app.get('/{full_path:path}', include_in_schema=False)
    def frontend_app(full_path: str) -> FileResponse:
        if not FRONTEND_INDEX_FILE.is_file():
            raise HTTPException(status_code=404, detail='Not Found')
        normalized_path = full_path.strip('/')
        if normalized_path == 'api' or normalized_path.startswith('api/'):
            raise HTTPException(status_code=404, detail='Not Found')
        if normalized_path:
            candidate = (FRONTEND_DIST_DIR / normalized_path).resolve()
            if candidate.is_file() and candidate.is_relative_to(FRONTEND_DIST_DIR.resolve()):
                return FileResponse(candidate)
            if '.' in Path(normalized_path).name:
                raise HTTPException(status_code=404, detail='Not Found')
        return FileResponse(FRONTEND_INDEX_FILE)

    return app


app = create_app()
