"""CP4 application: python -m uvicorn app.main:app   (no API key, no account).  Decision 0013."""
from typing import Literal

from fastapi import Depends, FastAPI, Query, Request
from fastapi.responses import HTMLResponse, JSONResponse
from fastapi.templating import Jinja2Templates
from pydantic import BaseModel, ConfigDict

from app import advisory as adv
from app import collect as col
from app import dashboard as dash
from app import explore as ex
from app import forecast as fc
from app import services as svc
from app.config import ATTRIBUTION, DISCLAIMER, ROOT, Settings
from monitoring.coverage import open_ro


class CollectRequest(BaseModel):
    """collect-now polls the eight configured cities (decision 0013 section 3); it takes no parameters.
    Any field in the body, for example a city list, is rejected with 422."""
    model_config = ConfigDict(extra="forbid")


def create_app(settings=None):
    app = FastAPI(title="UzAir pilot", version="cp4")
    app.state.settings = settings or Settings()
    app.state.collect_lock = col.new_lock()
    app.state.models = None            # (models, error) cache: the frozen artefacts are verified once per process

    def cfg(request: Request) -> Settings:
        return request.app.state.settings

    def wrap(payload, source=None):
        return {**payload, "attribution": ATTRIBUTION, "disclaimer": DISCLAIMER,
                **({"meta": svc.meta(source)} if source else {})}

    templates = Jinja2Templates(directory=str(ROOT / "app" / "templates"))     # autoescape is on for .html

    @app.get("/", response_class=HTMLResponse)
    def dashboard(request: Request, s: Settings = Depends(cfg)):
        snap = open_ro(s.snapshot)
        live = svc.open_live(s.live_db)
        try:
            explore = ex.collect(snap, live, s.results_dir)
        finally:
            snap.close()
            if live is not None:
                live.close()
        ctx = dash.build_context(health(s), advisory(s), coverage(s), results(s), descriptive(s), explore)
        return templates.TemplateResponse(request, "dashboard.html", ctx)

    @app.get("/api/health")
    def health(s: Settings = Depends(cfg)):
        now = s.now_fn()
        snap = open_ro(s.snapshot)
        live = svc.open_live(s.live_db)
        try:
            assessed = svc.assessed_health(snap)
            cities = [r[0] for r in snap.execute("SELECT name FROM cities ORDER BY city_id")]
            city_status = svc.live_city_status(live, cities, now)
            live_outcomes = svc.run_outcomes(live, 1) if live is not None else None
            last = svc.live_last_outcomes(live, cities)
            for c in city_status:
                city_status[c]["last_outcome"] = last[c]
        finally:
            snap.close()
            if live is not None:
                live.close()
        stale = sorted(c for c, v in city_status.items() if v["stale"])
        return wrap({"status": "ok", "assessed": {**assessed, **svc.meta("assessed")},
                     "live": {**svc.meta("live"), "database_present": live is not None,
                              "request_outcomes": live_outcomes, "cities": city_status, "stale_cities": stale,
                              "stale_alert": bool(stale)}})

    @app.get("/api/observations/latest")
    def latest(source: Literal["live", "assessed"] = "live", limit: int = Query(8, ge=1, le=200),
               s: Settings = Depends(cfg)):
        now = s.now_fn()
        conn = svc.open_live(s.live_db) if source == "live" else open_ro(s.snapshot)
        if conn is None:
            return wrap({"observations": [], "note": "no live database yet; use collect-now"}, source)
        try:
            return wrap({"observations": svc.latest_observations(conn, source, limit, now)}, source)
        finally:
            conn.close()

    def frozen_models(s: Settings):
        if app.state.models is None:
            try:
                app.state.models = (fc.load_models(s.freeze_dir), None)
            except fc.ModelUnavailable as exc:
                app.state.models = (None, f"Model unavailable: {exc}")
        return app.state.models

    @app.post("/api/collect-now")
    def collect_now(body: CollectRequest | None = None, s: Settings = Depends(cfg)):
        code, payload = col.run_collection(s, app.state.collect_lock)
        return JSONResponse(wrap(payload, "live"), status_code=code)

    @app.get("/api/advisory")
    def advisory(s: Settings = Depends(cfg)):
        now = s.now_fn()
        models, err = frozen_models(s)
        snap = open_ro(s.snapshot)
        try:
            cities = [r[0] for r in snap.execute("SELECT name FROM cities ORDER BY city_id")]
        finally:
            snap.close()
        live = svc.open_live(s.live_db)
        try:
            raw = fc.fetch_raw(live, is_pilot=1) if live is not None else []
        finally:
            if live is not None:
                live.close()
        return wrap({**adv.build(raw, models, err, now, cities), "evidence": svc.results(s.results_dir)["display"]},
                    "live")

    @app.get("/api/coverage")
    def coverage(s: Settings = Depends(cfg)):
        conn = open_ro(s.snapshot)
        try:
            return wrap(svc.assessed_coverage(conn), "assessed")
        finally:
            conn.close()

    @app.get("/api/descriptive")
    def descriptive(s: Settings = Depends(cfg)):
        conn = open_ro(s.snapshot)
        try:
            return wrap({"basis": "assessed primary rows: scheduled, not pilot, native three-hourly valid times",
                         "variables": svc.descriptive_stats(conn)}, "assessed")
        finally:
            conn.close()

    @app.get("/api/results")
    def results(s: Settings = Depends(cfg)):
        return wrap(svc.results(s.results_dir), "assessed")

    return app


app = create_app()
