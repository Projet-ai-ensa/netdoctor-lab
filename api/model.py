"""Model adapter for the inference API.

Chahd's fitted pipeline is not published yet. Until it is, `RuleModel` provides a
transparent telemetry-rule baseline behind the same `predict` interface, so the API,
dashboard and tests can be developed against the shared fixtures.

When Chahd ships the real model, implement `Model` for it (or load it in `load_model`)
and keep the response contract unchanged.
"""
from __future__ import annotations

import os
from typing import Protocol

from data.schema import FEATURE_COLUMNS, LINKS

MIN_E2E_PROBES = 10
# Features that must be present for a trustworthy diagnosis. Throughput and RTT may be
# legitimately empty during an outage, so they are not required.
REQUIRED_FEATURES = ["e2e_probes", "e2e_loss_pct"] + [
    f"{link}_{m}" for link in LINKS for m in ("loss_pct", "neighbor_up")
]
LOSS_THRESHOLD_PCT = 2.0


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
        lossy = sorted(((f[f"{l}_loss_pct"], l) for l in LINKS), reverse=True)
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


def insufficient_reasons(features: dict) -> list[str]:
    reasons = [f"missing:{c}" for c in REQUIRED_FEATURES if features.get(c) is None]
    probes = features.get("e2e_probes")
    if probes is not None and probes < MIN_E2E_PROBES:
        reasons.append(f"too_few_probes:{int(probes)}<{MIN_E2E_PROBES}")
    return reasons


def load_model() -> Model:
    path = os.environ.get("NETDOCTOR_MODEL_PATH")
    if path:
        raise NotImplementedError(
            "Hook up Chahd's exported pipeline here once its format and schema version are agreed."
        )
    return RuleModel()
