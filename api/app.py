"""NetDoctor inference API (v1).

Run:  uvicorn api.app:app --port 8000      then open http://localhost:8000/
"""
from __future__ import annotations

from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from pydantic import BaseModel, ConfigDict, field_validator

from data.schema import FEATURE_COLUMNS, LINKS, SCHEMA_VERSION, STATES

from . import demo
from .model import data_gaps, insufficient_reasons, load_model

API_VERSION = "v1"
DASHBOARD = Path(__file__).resolve().parent.parent / "dashboard" / "index.html"

app = FastAPI(title="NetDoctor inference API", version=API_VERSION)
model = load_model()


class FeatureWindow(BaseModel):
    model_config = ConfigDict(extra="forbid")

    schema_version: str
    window_start_utc: str
    run_id: str | None = None
    e2e_probes: float | None = None  # data-quality indicator (schema 0.2); not a predictor
    features: dict[str, float | None]

    @field_validator("schema_version")
    @classmethod
    def _version(cls, v):
        if v != SCHEMA_VERSION:
            raise ValueError(f"unsupported schema_version {v!r}; expected {SCHEMA_VERSION!r}")
        return v

    @field_validator("features")
    @classmethod
    def _known_features(cls, v):
        unknown = sorted(set(v) - set(FEATURE_COLUMNS))
        if unknown:
            raise ValueError(f"unknown features: {unknown}")
        return v


class Prediction(BaseModel):
    api_version: str
    schema_version: str
    model_version: str
    window_start_utc: str
    status: str  # "ok" | "insufficient_data"
    state: str | None
    link_id: str | None
    confidence: float | None
    data_gaps: list[str]
    reasons: list[str]


@app.get("/v1/health")
def health():
    return {"status": "ok", "api_version": API_VERSION, "model_version": model.version,
            "schema_version": SCHEMA_VERSION, "states": STATES, "links": LINKS}


@app.post("/v1/predict", response_model=Prediction)
def predict(w: FeatureWindow):
    gaps = data_gaps(w.features)
    reasons = insufficient_reasons(w.features, w.e2e_probes)
    base = dict(api_version=API_VERSION, schema_version=SCHEMA_VERSION, model_version=model.version,
                window_start_utc=w.window_start_utc, data_gaps=gaps, reasons=reasons)
    if reasons:
        return Prediction(status="insufficient_data", state=None, link_id=None, confidence=None, **base)
    state, link, conf = model.predict(w.features)
    return Prediction(status="ok", state=state, link_id=link, confidence=conf, **base)


@app.get("/v1/demo/scenario")
def demo_scenario(kind: str = "link_down", link: str = "r1_r3"):
    """Deterministic synthetic healthy -> fault -> recovery windows for the dashboard demo."""
    try:
        return demo.scenario(kind, link)
    except ValueError as e:
        raise HTTPException(status_code=422, detail=str(e))


@app.get("/")
def index():
    return FileResponse(DASHBOARD)
