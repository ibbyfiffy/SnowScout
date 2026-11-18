from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from .avalanche_router import router as avalanche_router
from .terrain_router import router as terrain_router
from .weather_router import router as weather_router
from .mountain_router import router as mountain_router
from .investigation_router import router as investigation_router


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

    return app


app = create_app()
