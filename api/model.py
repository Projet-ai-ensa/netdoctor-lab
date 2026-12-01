"""Model adapter for the inference API.

`load_model` uses Chahd's trained bundle through `ml/adapter.py` when one exists
(`ml/netdoctor_model.joblib` or NETDOCTOR_MODEL_PATH). Otherwise `RuleModel` provides a
transparent telemetry-rule baseline behind the same `predict` interface, so the API,
dashboard and tests keep working against the shared fixtures.
"""
from __future__ import annotations

import hashlib
import os
from typing import Protocol

from data.schema import FEATURE_COLUMNS, LINKS

MIN_E2E_PROBES = 20  # provisional, same as ml/predict.py; to be agreed with Saad
DEFAULT_MODEL_PATH = "ml/netdoctor_model.joblib"  # written by ml/save_model.py (not in Git)
# What must be present for a trustworthy diagnosis is decided by missing_required() below.
# Throughput and RTT may be legitimately empty, so they are never required.
LOSS_THRESHOLD_PCT = 2.0


def missing_required(features: dict) -> list[str]:
    """Required measurements that are absent, in the order they are reported.

    End-to-end loss and every link's OSPF neighbor state are always required. A link's loss
    is required **unless that link's neighbor is down** (neighbor_up == 0): a probe sent
    through a downed interface cannot be sent at all, so the collector records its loss as
    unknown, as it did on every real outage window of session 01. The down neighbor is the
    evidence in that case. A missing loss with the neighbor up, or with the neighbor itself
    unknown, is still a gap.
    """
    gaps = [] if features.get("e2e_loss_pct") is not None else ["e2e_loss_pct"]
    for link in LINKS:
        neighbor = features.get(f"{link}_neighbor_up")
        if features.get(f"{link}_loss_pct") is None and neighbor != 0:
            gaps.append(f"{link}_loss_pct")
        if neighbor is None:
            gaps.append(f"{link}_neighbor_up")
    return gaps


class Model(Protocol):
    version: str

    def predict(self, features: dict) -> tuple[str, str | None, float | None]:
        """Return (state, candidate_link_id or None, confidence or None)."""


class RuleModel:
    """Baseline: a dead neighbor means link_down; otherwise the lossiest link above threshold."""

    version = "rule-baseline-0.1"

    def predict(self, f: dict):
        down = [l for l in LINKS if f[f"{l}_neighbor_up"] == 0]
        if down:
            return "link_down", down[0], 0.9
        lossy = sorted(((f[f"{l}_loss_pct"] or 0.0, l) for l in LINKS), reverse=True)
        top_loss, top_link = lossy[0]
        if top_loss >= LOSS_THRESHOLD_PCT:
            return "packet_loss", top_link, 0.7
        if f["e2e_loss_pct"] >= LOSS_THRESHOLD_PCT:
            # End-to-end loss with no per-link evidence: type known, location not.
            return "packet_loss", None, 0.4
        return "healthy", None, 0.9


def data_gaps(features: dict) -> list[str]:
    """Names of schema features that are missing (None / absent)."""
    return [c for c in FEATURE_COLUMNS if features.get(c) is None]


def insufficient_reasons(features: dict, e2e_probes: float | None) -> list[str]:
    """`e2e_probes` is a data-quality indicator (schema 0.2): it gates the answer but is never a predictor."""
    reasons = [f"missing:{c}" for c in missing_required(features)]
    if e2e_probes is None:
        reasons.append("missing:e2e_probes")
    elif e2e_probes < MIN_E2E_PROBES:
        reasons.append(f"too_few_probes:{int(e2e_probes)}<{MIN_E2E_PROBES}")
    return reasons


def load_model() -> Model:
    """Chahd's trained bundle if available, else the rule baseline.

    NETDOCTOR_MODEL_PATH overrides the default path. If the variable is set and the file
    cannot be loaded, fail loudly; with the default path, fall back to the baseline.
    """
    explicit = os.environ.get("NETDOCTOR_MODEL_PATH")
    path = explicit or DEFAULT_MODEL_PATH
    fallback_reason = None
    if explicit or os.path.exists(path):
        try:
            from ml.adapter import TrainedModel  # needs joblib, pandas, scikit-learn
            model = TrainedModel(path)
            model.provenance = {"kind": "trained_bundle",
                                "source": "explicit_path" if explicit else "default_path",
                                "bundle_file": os.path.basename(path),
                                "bundle_sha256": _sha256(path)}
            return model
        except Exception as e:
            if explicit:
                raise
            fallback_reason = f"default bundle not usable: {type(e).__name__}"
    model = RuleModel()
    model.provenance = {"kind": "rule_baseline", "source": "fallback",
                        "reason": fallback_reason or "no trained bundle found",
                        "note": "not a trained model; the live trained-model gate is incomplete"}
    return model


def _sha256(path: str) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()
