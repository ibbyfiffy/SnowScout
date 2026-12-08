from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from .email_briefing_service import (
    EmailBriefingError,
    ResolvedBriefingMountain,
    SelectedMountainPayload,
    get_email_briefing_service,
)

router = APIRouter(prefix='/api/email-briefing', tags=['email-briefing'])


class SelectedMountainRequest(BaseModel):
    mountain_id: str | None = None
    name: str = Field(min_length=1, max_length=200)
    state: str = Field(min_length=2, max_length=2)
    latitude: float
    longitude: float
    provenance: str = Field(min_length=1, max_length=200)
    elevation_m: float | None = None
    destination_type: str = 'mountain_summit'
    coordinate_type: str = 'summit'


class PrepareEmailBriefingRequest(BaseModel):
    message: str = Field(min_length=1, max_length=2000)
    selected_mountain: SelectedMountainRequest | None = None


class SendEmailBriefingRequest(BaseModel):
    session_id: str = Field(min_length=1, max_length=120)
    recipient_email: str = Field(min_length=3, max_length=320)
    mountain: ResolvedBriefingMountain
    snapshot_png_base64: str | None = None
    snapshot_note: str | None = Field(default=None, max_length=300)


@router.post('/prepare')
def prepare_email_briefing(
    payload: PrepareEmailBriefingRequest,
    service=Depends(get_email_briefing_service),
) -> dict[str, object]:
    try:
        selected = SelectedMountainPayload(**payload.selected_mountain.model_dump()) if payload.selected_mountain else None
        mountain = service.resolve_destination(message=payload.message, selected_mountain=selected)
    except EmailBriefingError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc
    return {'mountain': mountain}


@router.post('/send')
def send_email_briefing(
    payload: SendEmailBriefingRequest,
    service=Depends(get_email_briefing_service),
) -> dict[str, object]:
    try:
        return service.send_briefing(
            session_id=payload.session_id,
            recipient_email=payload.recipient_email,
            mountain=payload.mountain,
            snapshot_png_base64=payload.snapshot_png_base64,
            snapshot_note=payload.snapshot_note,
        )
    except EmailBriefingError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc
