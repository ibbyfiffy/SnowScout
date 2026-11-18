from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException

from .investigation_models import InvestigationRequest, InvestigationResponse
from .investigation_service import (
    InvestigationError,
    OpenAIInvestigationAgent,
    get_investigation_agent,
)

router = APIRouter(prefix="/api", tags=["investigation"])


@router.post("/investigate", response_model=InvestigationResponse)
def investigate(
    body: InvestigationRequest,
    agent: OpenAIInvestigationAgent = Depends(get_investigation_agent),
) -> InvestigationResponse:
    try:
        return agent.investigate(message=body.message, context=body.context)
    except InvestigationError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc
