"""
Odds scraper for Paddy Power and Boylesports.

Paddy Power uses an internal JSON API loaded by their SPA.
Boylesports uses a similar structure.

Falls back to rich mock data when scraping fails or DEMO_MODE=true.
"""
import httpx
import logging
from datetime import datetime, timedelta
from typing import List, Optional
from cachetools import TTLCache
import asyncio

from app.models import Match, MatchOdds, BookmakerOdds, HandicapOdds, TotalOdds, OddsMovement
from app.config import settings

logger = logging.getLogger(__name__)

# Cache odds for 60 seconds to avoid hammering bookmakers
_odds_cache = TTLCache(maxsize=128, ttl=60)

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/124.0.0.0 Safari/537.36"
    ),
    "Accept": "application/json, text/plain, */*",
    "Accept-Language": "en-GB,en;q=0.9",
    "Referer": "https://www.paddypower.com/",
}

# ─────────────────────────────────────────────────────────────────────────────
# Paddy Power
# ─────────────────────────────────────────────────────────────────────────────

PADDY_POWER_EVENT_LIST = (
    "https://www.paddypower.com/api/event-list"
    "?sport=FOOTBALL&competition=GAELIC_FOOTBALL&_includeMarkets=true"
)
PADDY_POWER_SPORTS_API = (
    "https://www.paddypower.com/api/content/v2/sports/football"
    "/competitions?language=en-GB&country=IE&platform=WEB"
)


async def fetch_paddy_power_matches(client: httpx.AsyncClient) -> list:
    """Fetch GAA football events from Paddy Power internal API."""
    try:
        resp = await client.get(
            PADDY_POWER_EVENT_LIST,
            headers={**HEADERS, "Referer": "https://www.paddypower.com/football/gaelic-football"},
            timeout=10,
        )
        resp.raise_for_status()
        data = resp.json()
        return parse_paddy_power(data)
    except Exception as exc:
        logger.warning("Paddy Power fetch failed: %s", exc)
        return []


def parse_paddy_power(data: dict) -> list:
    """Parse Paddy Power API response into our internal format."""
    results = []
    events = data.get("attachments", {}).get("events", {})
    markets = data.get("attachments", {}).get("markets", {})
    runners = data.get("attachments", {}).get("runners", {})

    for event_id, event in events.items():
        try:
            home = event.get("homeTeam", {}).get("name", "")
            away = event.get("awayTeam", {}).get("name", "")
            if not home or not away:
                continue

            match = {
                "match_id": f"pp_{event_id}",
                "home_team": home,
                "away_team": away,
                "competition": event.get("competitionName", "GAA Football"),
                "venue": event.get("venue", "TBC"),
                "commence_time": event.get("startTime", ""),
                "status": "upcoming",
                "bookmaker": "Paddy Power",
                "odds": {},
            }

            for market_id in event.get("markets", []):
                mkt = markets.get(str(market_id), {})
                mkt_type = mkt.get("marketType", "")
                mkt_runners = [runners.get(str(r)) for r in mkt.get("runners", []) if str(r) in runners]

                if mkt_type == "MATCH_ODDS":
                    odds = {}
                    for r in mkt_runners:
                        name = r.get("runnerName", "")
                        price = r.get("winRunnerOdds", {}).get("decimalOdds", {}).get("decimalOdds")
                        if price:
                            odds[name.lower()] = float(price)
                    match["odds"]["moneyline"] = odds

                elif mkt_type in ("ASIAN_HANDICAP", "HANDICAP"):
                    match["odds"]["handicap"] = [
                        {"line": r.get("handicap", 0), "odds": r.get("winRunnerOdds", {}).get("decimalOdds", {}).get("decimalOdds")}
                        for r in mkt_runners if r
                    ]

                elif mkt_type in ("OVER_UNDER", "TOTAL_GOALS"):
                    match["odds"]["totals"] = [
                        {"line": r.get("handicap", 0), "name": r.get("runnerName", ""), "odds": r.get("winRunnerOdds", {}).get("decimalOdds", {}).get("decimalOdds")}
                        for r in mkt_runners if r
                    ]

            results.append(match)
        except Exception as exc:
            logger.debug("Error parsing PP event %s: %s", event_id, exc)

    return results


# ─────────────────────────────────────────────────────────────────────────────
# Boylesports
# ─────────────────────────────────────────────────────────────────────────────

BOYLESPORTS_API = (
    "https://www.boylesports.com/api/sports/gaelic-football/matches"
    "?marketType=MATCH_ODDS&include=markets"
)


async def fetch_boylesports_matches(client: httpx.AsyncClient) -> list:
    """Fetch GAA football events from Boylesports internal API."""
    try:
        resp = await client.get(
            BOYLESPORTS_API,
            headers={**HEADERS, "Referer": "https://www.boylesports.com/sports/gaelic-football"},
            timeout=10,
        )
        resp.raise_for_status()
        data = resp.json()
        return parse_boylesports(data)
    except Exception as exc:
        logger.warning("Boylesports fetch failed: %s", exc)
        return []


def parse_boylesports(data: dict) -> list:
    """Parse Boylesports API response."""
    results = []
    events = data.get("data", data.get("events", []))
    if isinstance(events, dict):
        events = list(events.values())

    for event in events:
        try:
            home = event.get("homeTeam", event.get("home", ""))
            away = event.get("awayTeam", event.get("away", ""))
            if not home or not away:
                continue

            results.append({
                "match_id": f"bs_{event.get('id', '')}",
                "home_team": home,
                "away_team": away,
                "competition": event.get("competitionName", event.get("competition", "GAA Football")),
                "venue": event.get("venue", "TBC"),
                "commence_time": event.get("startTime", event.get("date", "")),
                "status": "upcoming",
                "bookmaker": "Boylesports",
                "odds": event.get("markets", {}),
            })
        except Exception as exc:
            logger.debug("Error parsing BS event: %s", exc)

    return results


# ─────────────────────────────────────────────────────────────────────────────
# Merge + deduplicate across bookmakers
# ─────────────────────────────────────────────────────────────────────────────

def merge_matches(pp_events: list, bs_events: list) -> List[MatchOdds]:
    """
    Merge events from both bookmakers by team names.
    Returns a unified list of MatchOdds with both bookmakers' prices.
    """
    merged: dict[str, MatchOdds] = {}

    def key(home: str, away: str) -> str:
        return f"{home.lower().strip()}|{away.lower().strip()}"

    for event in pp_events:
        k = key(event["home_team"], event["away_team"])
        ml = event["odds"].get("moneyline", {})
        handicaps = event["odds"].get("handicap", [])
        totals_raw = event["odds"].get("totals", [])

        home_odds = ml.get(event["home_team"].lower(), ml.get("home", 0.0))
        draw_odds = ml.get("draw", None)
        away_odds = ml.get(event["away_team"].lower(), ml.get("away", 0.0))

        bm_odds = BookmakerOdds(
            bookmaker="Paddy Power",
            home=home_odds or 0.0,
            draw=draw_odds,
            away=away_odds or 0.0,
            last_updated=datetime.utcnow().isoformat(),
        )

        # Build handicap rows
        h_odds = []
        if len(handicaps) >= 2:
            h_odds.append(HandicapOdds(
                bookmaker="Paddy Power",
                home_handicap=handicaps[0].get("line", 0),
                home_odds=handicaps[0].get("odds") or 1.9,
                away_handicap=handicaps[1].get("line", 0),
                away_odds=handicaps[1].get("odds") or 1.9,
                last_updated=datetime.utcnow().isoformat(),
            ))

        # Build totals rows
        t_odds = []
        over = next((r for r in totals_raw if "over" in r.get("name", "").lower()), None)
        under = next((r for r in totals_raw if "under" in r.get("name", "").lower()), None)
        if over and under:
            t_odds.append(TotalOdds(
                bookmaker="Paddy Power",
                line=over.get("line", 30.5),
                over=over.get("odds") or 1.9,
                under=under.get("odds") or 1.9,
                last_updated=datetime.utcnow().isoformat(),
            ))

        merged[k] = MatchOdds(
            match_id=event["match_id"],
            home_team=event["home_team"],
            away_team=event["away_team"],
            competition=event["competition"],
            commence_time=event["commence_time"],
            moneyline=[bm_odds],
            handicap=h_odds,
            totals=t_odds,
        )

    for event in bs_events:
        k = key(event["home_team"], event["away_team"])
        ml_raw = event["odds"]
        home_odds = ml_raw.get("home", 0.0)
        draw_odds = ml_raw.get("draw")
        away_odds = ml_raw.get("away", 0.0)

        bm_odds = BookmakerOdds(
            bookmaker="Boylesports",
            home=home_odds or 0.0,
            draw=draw_odds,
            away=away_odds or 0.0,
            last_updated=datetime.utcnow().isoformat(),
        )

        if k in merged:
            merged[k].moneyline.append(bm_odds)
        else:
            merged[k] = MatchOdds(
                match_id=event["match_id"],
                home_team=event["home_team"],
                away_team=event["away_team"],
                competition=event["competition"],
                commence_time=event["commence_time"],
                moneyline=[bm_odds],
                handicap=[],
                totals=[],
            )

    # Compute best odds
    for mo in merged.values():
        if mo.moneyline:
            valid = [b for b in mo.moneyline if b.home > 1]
            mo.best_home = max((b.home for b in valid), default=None)
            mo.best_draw = max((b.draw for b in valid if b.draw), default=None)
            mo.best_away = max((b.away for b in valid if b.away > 1), default=None)

    return list(merged.values())


# ─────────────────────────────────────────────────────────────────────────────
# Demo / mock data
# ─────────────────────────────────────────────────────────────────────────────

def get_mock_odds() -> List[MatchOdds]:
    now = datetime.utcnow()
    fixtures = [
        ("Dublin", "Kerry", "All-Ireland SFC", "Croke Park"),
        ("Mayo", "Galway", "Connacht SFC", "McHale Park"),
        ("Tyrone", "Armagh", "Ulster SFC", "Healy Park"),
        ("Cork", "Tipperary", "Munster SFC", "Páirc Uí Chaoimh"),
        ("Donegal", "Monaghan", "Ulster SFC", "MacCumhaill Park"),
        ("Roscommon", "Sligo", "Connacht NFL", "Dr. Hyde Park"),
    ]

    results = []
    for i, (home, away, comp, venue) in enumerate(fixtures):
        match_time = (now + timedelta(days=i % 3, hours=i * 2)).strftime("%Y-%m-%dT%H:%M:%SZ")
        pp_home = round(1.4 + (i * 0.15), 2)
        pp_away = round(2.8 - (i * 0.1), 2)
        bs_home = round(pp_home + 0.02, 2)
        bs_away = round(pp_away - 0.02, 2)

        mo = MatchOdds(
            match_id=f"demo_{i}",
            home_team=home,
            away_team=away,
            competition=comp,
            commence_time=match_time,
            moneyline=[
                BookmakerOdds(bookmaker="Paddy Power", home=pp_home, draw=5.0, away=pp_away, last_updated=now.isoformat()),
                BookmakerOdds(bookmaker="Boylesports", home=bs_home, draw=5.5, away=bs_away, last_updated=now.isoformat()),
            ],
            handicap=[
                HandicapOdds(bookmaker="Paddy Power", home_handicap=-4.5, home_odds=1.9, away_handicap=4.5, away_odds=1.9, last_updated=now.isoformat()),
                HandicapOdds(bookmaker="Boylesports", home_handicap=-4.5, home_odds=1.88, away_handicap=4.5, away_odds=1.92, last_updated=now.isoformat()),
            ],
            totals=[
                TotalOdds(bookmaker="Paddy Power", line=30.5, over=1.87, under=1.93, last_updated=now.isoformat()),
                TotalOdds(bookmaker="Boylesports", line=30.5, over=1.90, under=1.90, last_updated=now.isoformat()),
            ],
            best_home=max(pp_home, bs_home),
            best_draw=5.5,
            best_away=max(pp_away, bs_away),
            odds_movement=[
                OddsMovement(timestamp=(now - timedelta(hours=3)).isoformat(), home=pp_home + 0.1, draw=5.0, away=pp_away - 0.05),
                OddsMovement(timestamp=(now - timedelta(hours=2)).isoformat(), home=pp_home + 0.05, draw=5.0, away=pp_away),
                OddsMovement(timestamp=(now - timedelta(hours=1)).isoformat(), home=pp_home, draw=5.0, away=pp_away),
            ],
        )
        results.append(mo)
    return results


# ─────────────────────────────────────────────────────────────────────────────
# Public API
# ─────────────────────────────────────────────────────────────────────────────

async def get_all_odds() -> List[MatchOdds]:
    cache_key = "all_odds"
    if cache_key in _odds_cache:
        return _odds_cache[cache_key]

    if settings.demo_mode:
        result = get_mock_odds()
        _odds_cache[cache_key] = result
        return result

    async with httpx.AsyncClient() as client:
        pp_task = fetch_paddy_power_matches(client)
        bs_task = fetch_boylesports_matches(client)
        pp_events, bs_events = await asyncio.gather(pp_task, bs_task)

    if not pp_events and not bs_events:
        logger.warning("Both bookmakers returned no data — falling back to mock data")
        result = get_mock_odds()
    else:
        result = merge_matches(pp_events, bs_events)

    _odds_cache[cache_key] = result
    return result


async def get_match_odds(match_id: str) -> Optional[MatchOdds]:
    all_odds = await get_all_odds()
    return next((m for m in all_odds if m.match_id == match_id), None)
