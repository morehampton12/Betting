from fastapi import APIRouter, Query
from typing import List, Optional
from app.models import SocialPost
from app.services.social_service import get_social_feed

router = APIRouter(prefix="/api/social", tags=["social"])


@router.get("/", response_model=List[SocialPost])
async def social_feed(
    query: Optional[str] = Query(None, description="Search term, e.g. team name"),
    platform: Optional[str] = Query(None, description="reddit or twitter"),
    limit: int = Query(50, le=100),
):
    """Return posts from Reddit and Twitter about GAA."""
    return await get_social_feed(query=query, platform=platform, limit=limit)
