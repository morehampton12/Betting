"""
GAA Odds Dashboard — FastAPI backend.
Serves the dashboard UI and REST API.
"""
import logging
from fastapi import FastAPI, Request
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from fastapi.middleware.cors import CORSMiddleware
from pathlib import Path

from app.routers import odds, injuries, social, previews
from app.config import settings

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)
logger = logging.getLogger(__name__)

BASE_DIR = Path(__file__).resolve().parent.parent

app = FastAPI(
    title="GAA Odds Dashboard",
    description="Real-time GAA football odds, injury updates, social media, and match previews",
    version="1.0.0",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

app.mount("/static", StaticFiles(directory=str(BASE_DIR / "static")), name="static")
templates = Jinja2Templates(directory=str(BASE_DIR / "templates"))

# Register routers
app.include_router(odds.router)
app.include_router(injuries.router)
app.include_router(social.router)
app.include_router(previews.router)


@app.get("/", include_in_schema=False)
async def dashboard(request: Request):
    return templates.TemplateResponse(
        "dashboard.html",
        {
            "request": request,
            "demo_mode": settings.demo_mode,
            "refresh_interval": settings.refresh_interval_seconds,
        },
    )


@app.get("/health", tags=["health"])
async def health():
    return {"status": "ok", "demo_mode": settings.demo_mode}


@app.on_event("startup")
async def startup_event():
    mode = "DEMO" if settings.demo_mode else "LIVE"
    logger.info("GAA Odds Dashboard starting in %s mode on port %s", mode, settings.port)
