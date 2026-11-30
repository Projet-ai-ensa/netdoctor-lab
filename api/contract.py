"""Request contract for feature windows (schema 0.2) with strict validation.

Used by POST /v1/predict and by the live/recorded readers, so every window that reaches
the model has passed the same checks: exact UTC format, finite numbers within physical
ranges, known feature names only, and no label or scenario fields.
"""
from __future__ import annotations

import math
import re
from datetime import datetime, timezone

from pydantic import BaseModel, ConfigDict, field_validator

from data.schema import FEATURE_COLUMNS, SCHEMA_VERSION

UTC_FORMAT = "%Y-%m-%dT%H:%M:%SZ"
UTC_PATTERN = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z$")
RUN_ID_PATTERN = re.compile(r"^[A-Za-z0-9_.-]{1,64}$")
MAX_PROBES = 10_000

# (low, high) inclusive, applied by feature-name suffix.
RANGES = {
    "loss_pct": (0.0, 100.0),
    "rtt_ms": (0.0, 60_000.0),
    "throughput_mbps": (0.0, 100_000.0),
    "neighbor_up": (0.0, 1.0),
}


def parse_utc(value: str) -> datetime:
    """Parse the exact form YYYY-MM-DDTHH:MM:SSZ; raise ValueError otherwise."""
    if not isinstance(value, str) or not UTC_PATTERN.match(value):
        raise ValueError("must be UTC in the exact form YYYY-MM-DDTHH:MM:SSZ")
    return datetime.strptime(value, UTC_FORMAT).replace(tzinfo=timezone.utc)


def _range_for(name: str):
    for suffix, bounds in RANGES.items():
        if name.endswith(suffix):
            return bounds
    return None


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

    @field_validator("window_start_utc")
    @classmethod
    def _utc(cls, v):
        parse_utc(v)
        return v

    @field_validator("run_id")
    @classmethod
    def _run(cls, v):
        if v is not None and not RUN_ID_PATTERN.match(v):
            raise ValueError("run_id must be 1-64 characters of letters, digits, '_', '.' or '-'")
        return v

    @field_validator("e2e_probes")
    @classmethod
    def _probes(cls, v):
        if v is None:
            return v
        if not math.isfinite(v) or not 0 <= v <= MAX_PROBES:
            raise ValueError(f"e2e_probes must be finite and within 0..{MAX_PROBES}")
        return v

    @field_validator("features")
    @classmethod
    def _features(cls, v):
        problems = []
        unknown = sorted(set(v) - set(FEATURE_COLUMNS))
        if unknown:
            problems.append(f"unknown features: {unknown}")
        for name, value in v.items():
            if value is None or name in unknown:
                continue
            if not math.isfinite(value):
                problems.append(f"{name} must be finite")
                continue
            low, high = _range_for(name)
            if not low <= value <= high:
                problems.append(f"{name}={value} outside {low}..{high}")
        if problems:
            raise ValueError("; ".join(problems))
        return v
