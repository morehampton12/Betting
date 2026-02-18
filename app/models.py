from pydantic import BaseModel
from typing import Optional, List
from datetime import datetime


class BookmakerOdds(BaseModel):
    bookmaker: str
    home: float
    draw: Optional[float] = None
    away: float
    last_updated: str


class HandicapOdds(BaseModel):
    bookmaker: str
    home_handicap: float
    home_odds: float
    away_handicap: float
    away_odds: float
    last_updated: str


class TotalOdds(BaseModel):
    bookmaker: str
    line: float
    over: float
    under: float
    last_updated: str


class OddsMovement(BaseModel):
    timestamp: str
    home: float
    draw: Optional[float]
    away: float


class MatchOdds(BaseModel):
    match_id: str
    home_team: str
    away_team: str
    competition: str
    commence_time: str
    moneyline: List[BookmakerOdds]
    handicap: List[HandicapOdds]
    totals: List[TotalOdds]
    best_home: Optional[float] = None
    best_draw: Optional[float] = None
    best_away: Optional[float] = None
    odds_movement: List[OddsMovement] = []


class Match(BaseModel):
    match_id: str
    home_team: str
    away_team: str
    competition: str
    competition_short: str
    venue: str
    commence_time: str
    status: str  # "upcoming", "live", "finished"
    home_score: Optional[int] = None
    away_score: Optional[int] = None


class InjuryUpdate(BaseModel):
    player_name: str
    team: str
    injury_type: str
    status: str  # "Doubtful", "Out", "Returned"
    source: str
    source_url: str
    published_at: str
    details: str


class SocialPost(BaseModel):
    post_id: str
    platform: str  # "reddit" | "twitter"
    author: str
    content: str
    url: str
    upvotes: int
    comments: int
    published_at: str
    subreddit: Optional[str] = None
    match_tags: List[str] = []
    sentiment: Optional[str] = None  # "positive", "negative", "neutral"


class MatchPreview(BaseModel):
    match_id: str
    home_team: str
    away_team: str
    competition: str
    commence_time: str
    venue: str
    # Head to head
    h2h_home_wins: int
    h2h_draws: int
    h2h_away_wins: int
    h2h_recent: List[dict]
    # Form
    home_form: List[str]
    away_form: List[str]
    # Stats
    home_avg_score: float
    away_avg_score: float
    home_avg_conceded: float
    away_avg_conceded: float
    # Team news
    home_injuries: List[str]
    away_injuries: List[str]
    # Analysis
    analysis: str
    key_battles: List[str]
    prediction: str
    confidence: int
