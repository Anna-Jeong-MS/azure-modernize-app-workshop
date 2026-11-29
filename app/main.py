import ipaddress
import logging
import os
import socket
import time
from contextlib import asynccontextmanager
from datetime import date

import psycopg
from fastapi import FastAPI, HTTPException, Query, Request
from fastapi.responses import HTMLResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from pydantic import BaseModel, Field, model_validator

import db

APP_VERSION = os.getenv("APP_VERSION", "1.0.0")
SIMULATED_LATENCY_MS = max(0, int(os.getenv("SIMULATED_LATENCY_MS", "100")))
BASE_DIR = os.path.dirname(os.path.abspath(__file__))

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
log = logging.getLogger("signage-hub")


@asynccontextmanager
async def lifespan(_: FastAPI):
    log.info("HFN Signage Hub v%s starting (replica=%s)", APP_VERSION, _replica_name())
    db.start()
    yield
    db.stop()


app = FastAPI(title="HFN Signage Hub", version=APP_VERSION, lifespan=lifespan)
app.mount("/static", StaticFiles(directory=os.path.join(BASE_DIR, "static")), name="static")
templates = Jinja2Templates(directory=os.path.join(BASE_DIR, "templates"))


# ---------- runtime info ----------

def _replica_name() -> str:
    return os.getenv("CONTAINER_APP_REPLICA_NAME") or socket.gethostname()


def _client_ip(request: Request) -> str:
    xff = request.headers.get("x-forwarded-for")
    if xff:
        first = xff.split(",")[0].strip()
        # Application Gateway sends "ip:port".
        if first.count(":") == 1:
            first = first.split(":")[0]
        return first
    return request.client.host if request.client else "-"


def _is_private(ip: str) -> bool:
    try:
        return ipaddress.ip_address(ip.split("%")[0]).is_private
    except ValueError:
        return False


def runtime_info(request: Request) -> dict:
    ips = db.resolve_host()
    return {
        "app": "HFN Signage Hub",
        "version": APP_VERSION,
        "served_by": _replica_name(),
        "revision": os.getenv("CONTAINER_APP_REVISION", "local"),
        "client_ip": _client_ip(request),
        "via_app_gateway": "x-original-host" in request.headers,
        "db_host": db.PGHOST or "(not set)",
        "db_resolved_ips": ips,
        "db_private": bool(ips) and all(_is_private(ip) for ip in ips),
        "db_ready": db.state.ready,
    }


def page(request: Request, name: str, active: str, status_code: int = 200, **context):
    return templates.TemplateResponse(
        request, name, {"rt": runtime_info(request), "active": active, **context}, status_code=status_code
    )


@app.exception_handler(db.DatabaseUnavailable)
@app.exception_handler(psycopg.Error)
async def database_error_handler(request: Request, exc: Exception):
    log.warning("DB error on %s: %s", request.url.path, exc)
    if request.url.path.startswith("/api/") or request.url.path == "/readyz":
        return JSONResponse({"detail": "database unavailable"}, status_code=503)
    return page(
        request,
        "error.html",
        active="",
        status_code=503,
        db_error="데이터베이스에 연결할 수 없습니다. /api/info 에서 상태를 확인하세요.",
    )


# ---------- health ----------

@app.get("/healthz")
def healthz():
    return {"status": "ok"}


@app.get("/readyz")
def readyz():
    return {"status": "ready", "db_version": db.ping()}


# ---------- pages ----------

@app.get("/", response_class=HTMLResponse)
def dashboard_page(request: Request):
    return page(request, "index.html", "dashboard", summary=db.get_summary(), top_campaigns=db.top_campaigns())


@app.get("/campaigns", response_class=HTMLResponse)
def campaigns_page(request: Request, search: str = Query("", max_length=100)):
    return page(request, "campaigns.html", "campaigns", search=search, campaigns=db.search_campaigns(search))


@app.get("/screens", response_class=HTMLResponse)
def screens_page(request: Request):
    return page(request, "screens.html", "screens", screens=db.list_screens())


# ---------- API ----------

class CampaignIn(BaseModel):
    advertiser: str = Field(min_length=1, max_length=100)
    title: str = Field(min_length=1, max_length=200)
    category: str = Field(min_length=1, max_length=50)
    start_date: date
    end_date: date
    budget_krw: int = Field(ge=0, le=1_000_000_000_000)

    @model_validator(mode="after")
    def check_period(self):
        if self.end_date < self.start_date:
            raise ValueError("end_date must be on or after start_date")
        return self


@app.get("/api/info")
def api_info(request: Request):
    return {**runtime_info(request), "db_error": db.state.last_error}


@app.get("/api/campaigns")
def api_campaigns(search: str = Query("", max_length=100)):
    return db.search_campaigns(search)


@app.post("/api/campaigns", status_code=201)
def api_create_campaign(campaign: CampaignIn):
    return db.create_campaign(campaign.model_dump())


@app.get("/api/screens")
def api_screens():
    return db.list_screens()


@app.get("/api/playlist")
def api_playlist(screen: str = Query(..., pattern=r"^SCR-\d{4}$")):
    found, items = db.playlist(screen)
    if found is None:
        raise HTTPException(status_code=404, detail="screen not found")
    if SIMULATED_LATENCY_MS:
        time.sleep(SIMULATED_LATENCY_MS / 1000)
    return {"screen": found, "playlist": items, "served_by": _replica_name()}


@app.get("/api/stats/hourly")
def api_stats_hourly():
    return db.hourly_stats()


@app.get("/api/stats/summary")
def api_stats_summary():
    return db.get_summary()
