from fastapi import APIRouter, HTTPException
from typing import List
from app.models import MatchPreview
from app.services.odds_service import get_all_odds, get_match_odds
from app.services.preview_service import get_match_preview, get_previews_for_all

router = APIRouter(prefix="/api/previews", tags=["previews"])


@router.get("/", response_model=List[MatchPreview])
async def all_previews():
    """Return previews for all upcoming matches."""
    matches = await get_all_odds()
    return await get_previews_for_all(matches)


@router.get("/{match_id}", response_model=MatchPreview)
async def match_preview(match_id: str):
    """Return a detailed preview for a specific match."""
    match = await get_match_odds(match_id)
    if not match:
        raise HTTPException(status_code=404, detail="Match not found")
    return await get_match_preview(match)
