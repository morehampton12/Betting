from fastapi import APIRouter, HTTPException
from typing import List, Optional
from app.models import MatchOdds
from app.services.odds_service import get_all_odds, get_match_odds

router = APIRouter(prefix="/api/odds", tags=["odds"])


@router.get("/", response_model=List[MatchOdds])
async def list_odds():
    """Return all upcoming GAA matches with odds from Paddy Power and Boylesports."""
    return await get_all_odds()


@router.get("/{match_id}", response_model=MatchOdds)
async def match_odds(match_id: str):
    """Return odds for a specific match."""
    odds = await get_match_odds(match_id)
    if not odds:
        raise HTTPException(status_code=404, detail="Match not found")
    return odds
