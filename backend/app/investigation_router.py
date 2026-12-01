from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException

from .investigation_models import InvestigationDetailRequest, InvestigationRequest, InvestigationResponse, InvestigationLocation
from .investigation_service import (
    InvestigationError,
    OpenAIInvestigationAgent,
    get_investigation_agent,
)

router = APIRouter(prefix="/api", tags=["investigation"])


@router.post("/investigate/weather", response_model=InvestigationLocation)
def investigate_weather_details(
    body: InvestigationDetailRequest,
    agent: OpenAIInvestigationAgent = Depends(get_investigation_agent),
) -> InvestigationLocation:
    try:
        return agent.load_weather_details(mountain_id=body.mountain_id, context=body.context)
    except InvestigationError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc


@router.post("/investigate", response_model=InvestigationResponse)
def investigate(
    body: InvestigationRequest,
    agent: OpenAIInvestigationAgent = Depends(get_investigation_agent),
) -> InvestigationResponse:
    try:
        return agent.investigate(message=body.message, context=body.context)
    except InvestigationError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc
