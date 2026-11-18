from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Query

from .mountain_registry import search_mountains

router = APIRouter(prefix="/api/mountains", tags=["mountains"])


@router.get("")
def list_mountains(
    name: str | None = None,
    state: Annotated[str | None, Query(min_length=2, max_length=2)] = None,
    limit: Annotated[int, Query(ge=1, le=15)] = 15,
) -> list[dict[str, object]]:
    return [{
        "id": mountain.id, "name": mountain.name, "latitude": mountain.latitude,
        "longitude": mountain.longitude, "state": mountain.state, "provenance": mountain.provenance,
    } for mountain in search_mountains(name=name, state=state, limit=limit)]
