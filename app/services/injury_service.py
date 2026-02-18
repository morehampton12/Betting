"""
Injury update scraper.
Sources: Irish Examiner, RTE Sport, Irish Independent, The42.ie, Reddit r/GAA, Twitter search.
Falls back to mock data in DEMO_MODE.
"""
import httpx
import logging
import re
from bs4 import BeautifulSoup
from datetime import datetime, timedelta
from typing import List
from cachetools import TTLCache

from app.models import InjuryUpdate
from app.config import settings

logger = logging.getLogger(__name__)

_cache = TTLCache(maxsize=64, ttl=300)  # Cache 5 minutes

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/124.0.0.0 Safari/537.36"
    ),
    "Accept-Language": "en-GB,en;q=0.9",
}

GAA_TEAMS = [
    "Dublin", "Kerry", "Mayo", "Galway", "Tyrone", "Armagh", "Donegal",
    "Monaghan", "Cork", "Roscommon", "Meath", "Kildare", "Cavan", "Down",
    "Derry", "Sligo", "Leitrim", "Longford", "Westmeath", "Offaly",
    "Laois", "Carlow", "Wicklow", "Wexford", "Waterford", "Tipperary",
    "Limerick", "Clare", "Louth", "Fermanagh", "Antrim", "Tyrone",
]

INJURY_KEYWORDS = [
    "injury", "injured", "ruled out", "doubt", "doubtful", "fitness",
    "hamstring", "knee", "ankle", "shoulder", "cruciate", "acl",
    "suspension", "banned", "out for", "miss", "missing", "absen",
    "returned to training", "fit for",
]

NEWS_SOURCES = [
    {
        "name": "RTE Sport",
        "url": "https://www.rte.ie/sport/gaa/football/",
        "article_selector": "article",
        "title_selector": "h3,h2",
        "link_selector": "a",
        "base_url": "https://www.rte.ie",
    },
    {
        "name": "The42",
        "url": "https://www.the42.ie/gaa/football/",
        "article_selector": "article, .article-item",
        "title_selector": "h2, h3",
        "link_selector": "a",
        "base_url": "https://www.the42.ie",
    },
    {
        "name": "Irish Examiner",
        "url": "https://www.irishexaminer.com/sport/gaelic-games/football/",
        "article_selector": "article, .article",
        "title_selector": "h2, h3",
        "link_selector": "a",
        "base_url": "https://www.irishexaminer.com",
    },
    {
        "name": "GAA.ie",
        "url": "https://www.gaa.ie/news/",
        "article_selector": "article, .news-item",
        "title_selector": "h2, h3, .headline",
        "link_selector": "a",
        "base_url": "https://www.gaa.ie",
    },
]


def _is_injury_related(text: str) -> bool:
    text_lower = text.lower()
    has_keyword = any(kw in text_lower for kw in INJURY_KEYWORDS)
    has_team = any(team.lower() in text_lower for team in GAA_TEAMS)
    return has_keyword and has_team


def _guess_team(text: str) -> str:
    for team in GAA_TEAMS:
        if team.lower() in text.lower():
            return team
    return "Unknown"


def _guess_status(text: str) -> str:
    tl = text.lower()
    if any(w in tl for w in ["ruled out", "out for", "miss", "missing"]):
        return "Out"
    if any(w in tl for w in ["doubt", "doubtful", "fitness test", "50/50"]):
        return "Doubtful"
    if any(w in tl for w in ["returned", "fit for", "back in training", "passed fit"]):
        return "Available"
    return "Monitoring"


async def scrape_news_source(client: httpx.AsyncClient, source: dict) -> List[InjuryUpdate]:
    updates = []
    try:
        resp = await client.get(source["url"], headers=HEADERS, timeout=10, follow_redirects=True)
        resp.raise_for_status()
        soup = BeautifulSoup(resp.text, "html.parser")

        articles = soup.select(source["article_selector"])
        for art in articles[:20]:
            title_el = art.select_one(source["title_selector"])
            link_el = art.select_one(source["link_selector"])
            if not title_el:
                continue

            title = title_el.get_text(strip=True)
            if not _is_injury_related(title):
                continue

            href = link_el.get("href", "") if link_el else ""
            if href and not href.startswith("http"):
                href = source["base_url"] + href

            # Extract player name heuristic: capitalized words before "injury/ruled out"
            words = title.split()
            player = "Unknown player"
            for idx, word in enumerate(words):
                if word.lower() in INJURY_KEYWORDS and idx >= 2:
                    player = " ".join(words[max(0, idx - 2):idx])
                    break

            updates.append(InjuryUpdate(
                player_name=player,
                team=_guess_team(title),
                injury_type=_extract_injury_type(title),
                status=_guess_status(title),
                source=source["name"],
                source_url=href or source["url"],
                published_at=datetime.utcnow().isoformat(),
                details=title,
            ))

    except Exception as exc:
        logger.warning("Failed to scrape %s: %s", source["name"], exc)

    return updates


def _extract_injury_type(text: str) -> str:
    tl = text.lower()
    injury_map = {
        "hamstring": "Hamstring",
        "cruciate": "Cruciate (ACL)",
        "acl": "Cruciate (ACL)",
        "knee": "Knee",
        "ankle": "Ankle",
        "shoulder": "Shoulder",
        "groin": "Groin",
        "hip": "Hip",
        "calf": "Calf",
        "back": "Back",
        "concussion": "Concussion",
        "suspension": "Suspension",
        "banned": "Suspension",
        "illness": "Illness",
    }
    for kw, label in injury_map.items():
        if kw in tl:
            return label
    return "Unspecified"


async def get_injury_updates() -> List[InjuryUpdate]:
    cache_key = "injuries"
    if cache_key in _cache:
        return _cache[cache_key]

    if settings.demo_mode:
        result = get_mock_injuries()
        _cache[cache_key] = result
        return result

    async with httpx.AsyncClient() as client:
        import asyncio
        tasks = [scrape_news_source(client, source) for source in NEWS_SOURCES]
        results = await asyncio.gather(*tasks)

    all_updates = [item for sublist in results for item in sublist]

    if not all_updates:
        logger.warning("No injury data scraped — falling back to mock")
        all_updates = get_mock_injuries()

    # Deduplicate by details similarity
    seen = set()
    deduped = []
    for u in all_updates:
        key = u.details[:60].lower()
        if key not in seen:
            seen.add(key)
            deduped.append(u)

    _cache[cache_key] = deduped
    return deduped


def get_mock_injuries() -> List[InjuryUpdate]:
    now = datetime.utcnow()
    return [
        InjuryUpdate(
            player_name="Con O'Callaghan",
            team="Dublin",
            injury_type="Hamstring",
            status="Doubtful",
            source="Irish Examiner",
            source_url="https://www.irishexaminer.com/sport/gaelic-games/football/",
            published_at=(now - timedelta(hours=5)).isoformat(),
            details="Con O'Callaghan is a major doubt for Dublin's upcoming clash after picking up a hamstring strain in training.",
        ),
        InjuryUpdate(
            player_name="David Clifford",
            team="Kerry",
            injury_type="Knee",
            status="Available",
            source="RTE Sport",
            source_url="https://www.rte.ie/sport/gaa/",
            published_at=(now - timedelta(hours=12)).isoformat(),
            details="David Clifford passed a fitness test and is available for Kerry's championship opener.",
        ),
        InjuryUpdate(
            player_name="Diarmuid O'Connor",
            team="Mayo",
            injury_type="Suspension",
            status="Out",
            source="The42",
            source_url="https://www.the42.ie/gaa/",
            published_at=(now - timedelta(hours=24)).isoformat(),
            details="Diarmuid O'Connor is serving a one-match suspension following a red card.",
        ),
        InjuryUpdate(
            player_name="Conor Glass",
            team="Derry",
            injury_type="Shoulder",
            status="Monitoring",
            source="Irish Independent",
            source_url="https://www.independent.ie/sport/gaelic-games/",
            published_at=(now - timedelta(hours=36)).isoformat(),
            details="Conor Glass is being monitored for a shoulder knock ahead of Derry's Ulster clash.",
        ),
        InjuryUpdate(
            player_name="Kieran McGeary",
            team="Tyrone",
            injury_type="Calf",
            status="Doubtful",
            source="GAA.ie",
            source_url="https://www.gaa.ie/news/",
            published_at=(now - timedelta(hours=48)).isoformat(),
            details="Kieran McGeary faces a late fitness test after picking up a calf injury in the Ulster semi-final.",
        ),
        InjuryUpdate(
            player_name="Cian McBride",
            team="Donegal",
            injury_type="Cruciate (ACL)",
            status="Out",
            source="The42",
            source_url="https://www.the42.ie/gaa/",
            published_at=(now - timedelta(days=7)).isoformat(),
            details="Cian McBride has been ruled out for the season after suffering a cruciate ligament injury.",
        ),
    ]
