from pydantic_settings import BaseSettings
from typing import Optional


class Settings(BaseSettings):
    odds_api_key: Optional[str] = None
    reddit_client_id: Optional[str] = None
    reddit_client_secret: Optional[str] = None
    reddit_user_agent: str = "GAA-Odds-Dashboard/1.0"
    twitter_bearer_token: Optional[str] = None
    refresh_interval_seconds: int = 60
    demo_mode: bool = True
    port: int = 8000

    class Config:
        env_file = ".env"


settings = Settings()
