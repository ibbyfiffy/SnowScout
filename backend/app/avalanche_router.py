from fastapi import APIRouter, Depends, HTTPException

from .avalanche_models import AvalancheForecastCollection
from .avalanche_service import AvalancheOrgService, AvalancheServiceError, get_avalanche_service

router = APIRouter(prefix='/api/avalanche', tags=['avalanche'])


@router.get('/forecasts', response_model=AvalancheForecastCollection)
def get_avalanche_forecasts(
    avalanche_service: AvalancheOrgService = Depends(get_avalanche_service),
) -> AvalancheForecastCollection:
    try:
        return avalanche_service.get_forecasts()
    except AvalancheServiceError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc

