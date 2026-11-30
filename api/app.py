"""NetDoctor inference API (v1).

Run:  uvicorn api.app:app --host 127.0.0.1 --port 8000      then open http://127.0.0.1:8000/

Read-only with respect to the lab: nothing here starts, stops or changes lab components.
Intended to listen on loopback only.
"""
from __future__ import annotations

from pathlib import Path

from fastapi import FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse
from pydantic import BaseModel

from data.schema import LINKS, SCHEMA_VERSION, STATES

from . import demo, live
from .contract import FeatureWindow
from .model import MIN_E2E_PROBES, data_gaps, insufficient_reasons, load_model

API_VERSION = "v1"
DASHBOARD = Path(__file__).resolve().parent.parent / "dashboard" / "index.html"

app = FastAPI(title="NetDoctor inference API", version=API_VERSION)
model = load_model()
# Locations are read once at startup; callers can never supply a path.
LIVE_PATH = live.configured_live_path()
RECORDINGS_DIR = live.configured_recordings_dir()


@app.exception_handler(RequestValidationError)
async def _validation_error(request: Request, exc: RequestValidationError):
    """422 with field and message only. The default handler echoes the rejected input,
    which cannot be serialized for NaN/Infinity and would turn a bad request into a 500."""
    detail = [{"loc": list(e.get("loc", [])), "msg": str(e.get("msg", "invalid")), "type": e.get("type", "")}
              for e in exc.errors()]
    return JSONResponse(status_code=422, content={"detail": detail})


class Prediction(BaseModel):
    api_version: str
    schema_version: str
    model_version: str
    model_kind: str  # "trained_bundle" | "rule_baseline"
    window_start_utc: str
    status: str  # "ok" | "insufficient_data"
    state: str | None
    link_id: str | None
    confidence: float | None  # a model score, not a probability of being correct
    data_gaps: list[str]
    reasons: list[str]


@app.get("/v1/health")
def health():
    return {"status": "ok", "api_version": API_VERSION, "model_version": model.version,
            "model_kind": model.provenance["kind"], "provenance": model.provenance,
            "schema_version": SCHEMA_VERSION, "states": STATES, "links": LINKS,
            "min_e2e_probes": MIN_E2E_PROBES,
            "live_source_configured": LIVE_PATH is not None,
            "recordings_available": len(live.list_recordings(RECORDINGS_DIR))}


@app.post("/v1/predict", response_model=Prediction)
def predict(w: FeatureWindow):
    gaps = data_gaps(w.features)
    reasons = insufficient_reasons(w.features, w.e2e_probes)
    base = dict(api_version=API_VERSION, schema_version=SCHEMA_VERSION, model_version=model.version,
                model_kind=model.provenance["kind"], window_start_utc=w.window_start_utc,
                data_gaps=gaps, reasons=reasons)
    if reasons:
        return Prediction(status="insufficient_data", state=None, link_id=None, confidence=None, **base)
    state, link, conf = model.predict(w.features)
    return Prediction(status="ok", state=state, link_id=link, confidence=conf, **base)


@app.get("/v1/live/latest")
def live_latest():
    """Newest captured window from the live collector, with waiting/ok/stale/unavailable status."""
    return live.latest(LIVE_PATH)


@app.get("/v1/recordings")
def recordings():
    return {"recordings": live.list_recordings(RECORDINGS_DIR)}


@app.get("/v1/recordings/{name}")
def recording(name: str):
    """Windows of a recorded real run, selected by name from the fixed listing."""
    try:
        return {"mode": "recorded", "name": name, "windows": live.load_recording(RECORDINGS_DIR, name)}
    except KeyError:
        raise HTTPException(status_code=404, detail="unknown recording")
    except (live.LiveError, OSError, UnicodeDecodeError) as e:
        raise HTTPException(status_code=422, detail=f"recording invalid: {e}")


@app.get("/v1/demo/scenario")
def demo_scenario(kind: str = "link_down", link: str = "r1_r3"):
    """Deterministic SYNTHETIC healthy -> fault -> recovery windows (not measured data)."""
    try:
        return demo.scenario(kind, link)
    except ValueError as e:
        raise HTTPException(status_code=422, detail=str(e))


@app.get("/")
def index():
    return FileResponse(DASHBOARD)
