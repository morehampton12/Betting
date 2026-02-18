"""
Social media aggregator.
Sources: Reddit (r/GAA, r/GaelicGames) via PRAW, Twitter/X via Tweepy v2.
Falls back to mock data in DEMO_MODE or when API keys are absent.
"""
import logging
from datetime import datetime, timedelta
from typing import List, Optional
from cachetools import TTLCache

from app.models import SocialPost
from app.config import settings

logger = logging.getLogger(__name__)

_cache = TTLCache(maxsize=64, ttl=120)  # 2 minutes

GAA_SUBREDDITS = ["GAA", "GaelicGames", "irishsports"]
TWITTER_QUERIES = [
    "#GAA",
    "#GaelicFootball",
    "#AllIreland",
    "GAA football",
    "Croke Park",
]
TWITTER_GAA_ACCOUNTS = [
    "officialgaa",
    "RTEsport",
    "TheSundayGame",
    "the42_ie",
]

INJURY_KEYWORDS = ["injury", "injured", "doubt", "ruled out", "suspension", "out for", "miss"]
ODDS_KEYWORDS = ["odds", "bet", "betting", "paddy power", "boylesports", "favourite"]


def _sentiment(text: str) -> str:
    tl = text.lower()
    pos = ["win", "great", "brilliant", "top", "best", "love", "amazing", "well done", "congrats", "impressive"]
    neg = ["lose", "lost", "terrible", "poor", "awful", "disappointed", "disgrace", "bad", "shocking"]
    pos_score = sum(1 for w in pos if w in tl)
    neg_score = sum(1 for w in neg if w in tl)
    if pos_score > neg_score:
        return "positive"
    elif neg_score > pos_score:
        return "negative"
    return "neutral"


def _extract_tags(text: str) -> List[str]:
    """Extract GAA team names mentioned in text."""
    teams = [
        "Dublin", "Kerry", "Mayo", "Galway", "Tyrone", "Armagh", "Donegal",
        "Monaghan", "Cork", "Roscommon", "Meath", "Kildare", "Cavan", "Down",
        "Derry", "Sligo", "Leitrim", "Longford", "Westmeath",
    ]
    return [t for t in teams if t.lower() in text.lower()]


# ─────────────────────────────────────────────────────────────────────────────
# Reddit
# ─────────────────────────────────────────────────────────────────────────────

async def fetch_reddit_posts(query: Optional[str] = None, limit: int = 30) -> List[SocialPost]:
    if not all([settings.reddit_client_id, settings.reddit_client_secret]):
        logger.info("Reddit credentials not configured")
        return []

    try:
        import praw

        reddit = praw.Reddit(
            client_id=settings.reddit_client_id,
            client_secret=settings.reddit_client_secret,
            user_agent=settings.reddit_user_agent,
        )

        posts = []
        for sub_name in GAA_SUBREDDITS:
            try:
                subreddit = reddit.subreddit(sub_name)
                if query:
                    submissions = list(subreddit.search(query, sort="new", limit=limit // len(GAA_SUBREDDITS)))
                else:
                    submissions = list(subreddit.hot(limit=limit // len(GAA_SUBREDDITS)))

                for s in submissions:
                    text = (s.title + " " + (s.selftext or ""))[:500]
                    posts.append(SocialPost(
                        post_id=f"reddit_{s.id}",
                        platform="reddit",
                        author=str(s.author) if s.author else "[deleted]",
                        content=text.strip(),
                        url=f"https://reddit.com{s.permalink}",
                        upvotes=s.score,
                        comments=s.num_comments,
                        published_at=datetime.utcfromtimestamp(s.created_utc).isoformat(),
                        subreddit=sub_name,
                        match_tags=_extract_tags(text),
                        sentiment=_sentiment(text),
                    ))
            except Exception as exc:
                logger.warning("Failed to fetch r/%s: %s", sub_name, exc)

        return sorted(posts, key=lambda p: p.upvotes, reverse=True)

    except ImportError:
        logger.warning("praw not installed")
        return []
    except Exception as exc:
        logger.warning("Reddit error: %s", exc)
        return []


# ─────────────────────────────────────────────────────────────────────────────
# Twitter / X
# ─────────────────────────────────────────────────────────────────────────────

async def fetch_twitter_posts(query: Optional[str] = None, limit: int = 20) -> List[SocialPost]:
    if not settings.twitter_bearer_token:
        logger.info("Twitter bearer token not configured")
        return []

    try:
        import tweepy

        client = tweepy.Client(
            bearer_token=settings.twitter_bearer_token,
            wait_on_rate_limit=False,
        )

        search_query = query or " OR ".join(TWITTER_QUERIES[:3]) + " -is:retweet lang:en"
        response = client.search_recent_tweets(
            query=search_query,
            max_results=min(limit, 100),
            tweet_fields=["created_at", "public_metrics", "author_id", "text"],
            expansions=["author_id"],
            user_fields=["username"],
        )

        users = {}
        if response.includes and "users" in response.includes:
            users = {u.id: u.username for u in response.includes["users"]}

        posts = []
        if response.data:
            for tweet in response.data:
                text = tweet.text[:400]
                metrics = tweet.public_metrics or {}
                posts.append(SocialPost(
                    post_id=f"tw_{tweet.id}",
                    platform="twitter",
                    author=users.get(tweet.author_id, "unknown"),
                    content=text,
                    url=f"https://twitter.com/i/web/status/{tweet.id}",
                    upvotes=metrics.get("like_count", 0),
                    comments=metrics.get("reply_count", 0),
                    published_at=tweet.created_at.isoformat() if tweet.created_at else datetime.utcnow().isoformat(),
                    match_tags=_extract_tags(text),
                    sentiment=_sentiment(text),
                ))

        return sorted(posts, key=lambda p: p.upvotes, reverse=True)

    except ImportError:
        logger.warning("tweepy not installed")
        return []
    except Exception as exc:
        logger.warning("Twitter error: %s", exc)
        return []


# ─────────────────────────────────────────────────────────────────────────────
# Public API
# ─────────────────────────────────────────────────────────────────────────────

async def get_social_feed(
    query: Optional[str] = None,
    platform: Optional[str] = None,
    limit: int = 50,
) -> List[SocialPost]:
    cache_key = f"social_{query}_{platform}"
    if cache_key in _cache:
        return _cache[cache_key]

    if settings.demo_mode:
        result = get_mock_social()
        _cache[cache_key] = result
        return result

    import asyncio

    tasks = []
    if platform in (None, "reddit"):
        tasks.append(fetch_reddit_posts(query, limit=limit))
    if platform in (None, "twitter"):
        tasks.append(fetch_twitter_posts(query, limit=limit))

    results = await asyncio.gather(*tasks)
    all_posts = [item for sublist in results for item in sublist]

    if not all_posts:
        logger.warning("No social data — falling back to mock")
        all_posts = get_mock_social()

    # Sort by recency
    all_posts.sort(key=lambda p: p.published_at, reverse=True)
    _cache[cache_key] = all_posts[:limit]
    return all_posts[:limit]


def get_mock_social() -> List[SocialPost]:
    now = datetime.utcnow()
    return [
        SocialPost(
            post_id="reddit_1",
            platform="reddit",
            author="GAAFan2024",
            content="Dublin vs Kerry is going to be absolutely electric. Both squads look fully fit. Reckon the odds of 1.45 on Dublin are way too tight — Kerry have been flying in the league.",
            url="https://reddit.com/r/GAA/comments/example1",
            upvotes=342,
            comments=87,
            published_at=(now - timedelta(hours=2)).isoformat(),
            subreddit="GAA",
            match_tags=["Dublin", "Kerry"],
            sentiment="positive",
        ),
        SocialPost(
            post_id="tw_1",
            platform="twitter",
            author="TheSundayGame",
            content="📰 Team news: Con O'Callaghan is a major doubt for Dublin ahead of Sunday's All-Ireland quarter-final. Full update: #GAA #DublinGAA",
            url="https://twitter.com/TheSundayGame/status/example1",
            upvotes=1240,
            comments=203,
            published_at=(now - timedelta(hours=3)).isoformat(),
            match_tags=["Dublin"],
            sentiment="neutral",
        ),
        SocialPost(
            post_id="reddit_2",
            platform="reddit",
            author="MayoForSam",
            content="The Mayo vs Galway Connacht final preview looks tasty. Galway are well-fancied at 1.7 but Mayo always turn up for Connacht finals. I'm taking the Mayo +5.5 handicap at 1.9.",
            url="https://reddit.com/r/GAA/comments/example2",
            upvotes=218,
            comments=56,
            published_at=(now - timedelta(hours=5)).isoformat(),
            subreddit="GAA",
            match_tags=["Mayo", "Galway"],
            sentiment="positive",
        ),
        SocialPost(
            post_id="tw_2",
            platform="twitter",
            author="RTEsport",
            content="🏐 TEAM NEWS | Kerry name David Clifford fit to start despite knee concerns. Jack O'Connor confirms full-strength panel for Ulster tie. #Kerry #GAA",
            url="https://twitter.com/RTEsport/status/example2",
            upvotes=887,
            comments=134,
            published_at=(now - timedelta(hours=6)).isoformat(),
            match_tags=["Kerry"],
            sentiment="positive",
        ),
        SocialPost(
            post_id="reddit_3",
            platform="reddit",
            author="OddsTracker_IE",
            content="Interesting line movement on Tyrone vs Armagh. Tyrone opened at 2.1 on Boylesports, now drifted to 2.4 following the McGeary injury news. Armagh shortening fast.",
            url="https://reddit.com/r/GAA/comments/example3",
            upvotes=189,
            comments=44,
            published_at=(now - timedelta(hours=8)).isoformat(),
            subreddit="GAA",
            match_tags=["Tyrone", "Armagh"],
            sentiment="neutral",
        ),
        SocialPost(
            post_id="tw_3",
            platform="twitter",
            author="PaddyPower",
            content="🟢 GAA SPECIAL | Back Dublin to win All-Ireland at 2/1 with our exclusive price boost! T&Cs apply. 18+ #GAA #DublinGAA #BetResponsibly",
            url="https://twitter.com/paddypower/status/example3",
            upvotes=234,
            comments=67,
            published_at=(now - timedelta(hours=10)).isoformat(),
            match_tags=["Dublin"],
            sentiment="positive",
        ),
        SocialPost(
            post_id="reddit_4",
            platform="reddit",
            author="GaelicStats",
            content="Cork vs Tipperary Munster SFC — historically Cork win 74% of meetings. Paddy Power have Cork at 1.35 which is fair. The over 28.5 total looks the value here given both teams' scoring rates this season.",
            url="https://reddit.com/r/GaelicGames/comments/example4",
            upvotes=156,
            comments=33,
            published_at=(now - timedelta(hours=14)).isoformat(),
            subreddit="GaelicGames",
            match_tags=["Cork", "Tipperary"],
            sentiment="neutral",
        ),
        SocialPost(
            post_id="tw_4",
            platform="twitter",
            author="the42_ie",
            content="👀 Donegal confirm two injury concerns ahead of Ulster quarter-final vs Monaghan. Michael Murphy in line to return after hamstring issue. #Donegal #Ulster #GAA",
            url="https://twitter.com/the42_ie/status/example4",
            upvotes=445,
            comments=89,
            published_at=(now - timedelta(hours=18)).isoformat(),
            match_tags=["Donegal", "Monaghan"],
            sentiment="neutral",
        ),
        SocialPost(
            post_id="reddit_5",
            platform="reddit",
            author="BettingPunter",
            content="Thread: Value bets for this weekend's GAA. Roscommon +3.5 vs Sligo at 1.95 (Boylesports) looks big value. Roscommon have covered the handicap in 4 of their last 5. DYOR obviously.",
            url="https://reddit.com/r/GAA/comments/example5",
            upvotes=98,
            comments=27,
            published_at=(now - timedelta(hours=22)).isoformat(),
            subreddit="GAA",
            match_tags=["Roscommon", "Sligo"],
            sentiment="positive",
        ),
    ]
