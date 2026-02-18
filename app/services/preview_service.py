"""
Match preview generator.
Combines H2H record, form guide, team news, and statistical analysis.
Uses mock data as baseline; can be extended with real stats APIs.
"""
import logging
from datetime import datetime, timedelta
from typing import Optional, List
from cachetools import TTLCache

from app.models import MatchPreview, MatchOdds
from app.config import settings

logger = logging.getLogger(__name__)
_cache = TTLCache(maxsize=64, ttl=600)

FORM_RESULTS = {
    "Dublin": ["W", "W", "W", "D", "W"],
    "Kerry": ["W", "W", "D", "W", "W"],
    "Mayo": ["W", "L", "W", "W", "D"],
    "Galway": ["W", "W", "W", "L", "W"],
    "Tyrone": ["W", "D", "W", "W", "L"],
    "Armagh": ["W", "W", "W", "W", "D"],
    "Donegal": ["W", "L", "W", "D", "W"],
    "Monaghan": ["D", "W", "L", "W", "W"],
    "Cork": ["W", "W", "D", "W", "W"],
    "Tipperary": ["L", "W", "L", "D", "W"],
    "Roscommon": ["W", "D", "W", "L", "W"],
    "Sligo": ["L", "W", "L", "L", "W"],
    "Derry": ["W", "W", "W", "D", "W"],
    "Cavan": ["D", "L", "W", "L", "W"],
    "Down": ["L", "W", "D", "W", "L"],
    "Meath": ["W", "L", "W", "W", "D"],
}

DEFAULT_FORM = ["W", "D", "L", "W", "W"]

AVG_SCORES = {
    "Dublin": 1.82,
    "Kerry": 1.78,
    "Galway": 1.65,
    "Mayo": 1.61,
    "Armagh": 1.70,
    "Tyrone": 1.58,
    "Donegal": 1.55,
    "Cork": 1.72,
    "Derry": 1.68,
}
DEFAULT_SCORE = 1.45
DEFAULT_CONCEDED = 1.20


def get_form(team: str) -> List[str]:
    return FORM_RESULTS.get(team, DEFAULT_FORM)


def get_avg_score(team: str) -> float:
    return AVG_SCORES.get(team, DEFAULT_SCORE)


def generate_analysis(home: str, away: str) -> tuple[str, List[str], str, int]:
    """Return (analysis_text, key_battles, prediction, confidence)."""
    home_form = get_form(home)
    away_form = get_form(away)
    home_wins_recent = home_form.count("W")
    away_wins_recent = away_form.count("W")

    home_avg = get_avg_score(home)
    away_avg = get_avg_score(away)

    if home_avg > away_avg and home_wins_recent >= away_wins_recent:
        prediction = f"{home} to win"
        confidence = min(75, 55 + (home_wins_recent - away_wins_recent) * 5)
        analysis = (
            f"{home} head into this as firm favourites on the back of their recent form "
            f"({home_wins_recent}/5 wins) and superior scoring average of {home_avg:.2f} goals per game. "
            f"{away} will need a big defensive performance to upset the odds — "
            f"they have been scoring {away_avg:.2f} goals per game and will need to be efficient. "
            f"Watch for {home}'s attacking efficiency in the first 20 minutes."
        )
    elif away_avg > home_avg and away_wins_recent > home_wins_recent:
        prediction = f"{away} to win"
        confidence = min(72, 52 + (away_wins_recent - home_wins_recent) * 5)
        analysis = (
            f"{away} come in as surprise away favourites based on recent form "
            f"({away_wins_recent}/5 wins). Despite the home advantage for {home}, "
            f"{away}'s attacking firepower at {away_avg:.2f} goals per game edges the comparison. "
            f"{home} will need to use the crowd and play expansively to cause an upset."
        )
    else:
        prediction = "Draw (extra-time likely)"
        confidence = 40
        analysis = (
            f"This is a very evenly matched contest. Both {home} ({home_wins_recent}/5 wins) and "
            f"{away} ({away_wins_recent}/5 wins) have been in similar form. "
            f"The scoring averages are almost identical ({home_avg:.2f} vs {away_avg:.2f}), "
            f"suggesting this could go to extra time. Set-piece accuracy and bench depth "
            f"could prove decisive in the closing stages."
        )

    key_battles = [
        f"{home} half-forward line vs {away} half-back line",
        f"Midfield battle — winner likely decides the match",
        f"{away} full-forward vs {home} full-back unit",
        "Kickout strategy and winning own restarts",
    ]

    return analysis, key_battles, prediction, confidence


async def get_match_preview(match: MatchOdds) -> MatchPreview:
    cache_key = f"preview_{match.match_id}"
    if cache_key in _cache:
        return _cache[cache_key]

    home = match.home_team
    away = match.away_team

    analysis, key_battles, prediction, confidence = generate_analysis(home, away)

    # H2H (mock — extend with real stats API)
    h2h_home = 8
    h2h_draw = 3
    h2h_away = 5

    preview = MatchPreview(
        match_id=match.match_id,
        home_team=home,
        away_team=away,
        competition=match.competition,
        commence_time=match.commence_time,
        venue="Croke Park",
        h2h_home_wins=h2h_home,
        h2h_draws=h2h_draw,
        h2h_away_wins=h2h_away,
        h2h_recent=[
            {"date": "2023-07-30", "home": home, "away": away, "home_score": "2-14", "away_score": "1-11", "winner": home},
            {"date": "2022-08-14", "home": away, "away": home, "home_score": "0-18", "away_score": "1-12", "winner": "Draw"},
            {"date": "2021-09-11", "home": home, "away": away, "home_score": "1-20", "away_score": "0-15", "winner": home},
            {"date": "2019-09-01", "home": home, "away": away, "home_score": "1-14", "away_score": "0-14", "winner": home},
            {"date": "2019-08-11", "home": away, "away": home, "home_score": "1-16", "away_score": "1-16", "winner": "Draw"},
        ],
        home_form=get_form(home),
        away_form=get_form(away),
        home_avg_score=get_avg_score(home),
        away_avg_score=get_avg_score(away),
        home_avg_conceded=DEFAULT_CONCEDED,
        away_avg_conceded=DEFAULT_CONCEDED + 0.1,
        home_injuries=[],
        away_injuries=[],
        analysis=analysis,
        key_battles=key_battles,
        prediction=prediction,
        confidence=confidence,
    )

    _cache[cache_key] = preview
    return preview


async def get_previews_for_all(matches: List[MatchOdds]) -> List[MatchPreview]:
    import asyncio
    return await asyncio.gather(*[get_match_preview(m) for m in matches])
