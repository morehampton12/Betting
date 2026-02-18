from fastapi import APIRouter
from typing import List
from app.models import InjuryUpdate
from app.services.injury_service import get_injury_updates

router = APIRouter(prefix="/api/injuries", tags=["injuries"])


@router.get("/", response_model=List[InjuryUpdate])
async def list_injuries():
    """Return latest GAA injury updates scraped from news sources."""
    return await get_injury_updates()
