"""Replay a captured feature-window file through the API and save the evidence.

    python scripts/evidence_pack.py path/to/capture.jsonl --out evidence/run_001
    python scripts/evidence_pack.py capture.jsonl --out evidence/run_001 --model path/to/bundle.joblib

Writes, into a new folder (an existing non-empty folder is refused):
    input.jsonl        exact copy of the capture that was replayed
    requests.jsonl     the exact request body sent for each window
    responses.jsonl    the API reply for each window (HTTP status, state, link, score, gaps)
    health.json        /v1/health: model kind, version, provenance and bundle SHA-256
    summary.md         counts, time range as captured, model, commit, and what this does not prove
    SHA256SUMS         checksums of every file above

The API runs in-process with the same environment variables as the server
(NETDOCTOR_MODEL_PATH, default bundle, rule-baseline fallback). Windows are not labeled: this
pack shows what the model said, not whether it was right. Recovery proof must come from the
lab logs (Hiba and Imrane), independent of the model.
"""
import argparse
import hashlib
import json
import os
import platform
import subprocess
import sys
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def git_state() -> str:
    def run(*args):
        return subprocess.run(["git", *args], cwd=ROOT, capture_output=True, text=True, timeout=10)
    try:
        sha = run("rev-parse", "HEAD").stdout.strip()
        dirty = bool(run("status", "--porcelain").stdout.strip())
        return f"{sha}{' (working tree has uncommitted changes)' if dirty else ''}" if sha else "unknown"
    except (OSError, subprocess.SubprocessError):
        return "unknown"


def build_pack(source: Path, out: Path, note: str = "") -> dict:
    from fastapi.testclient import TestClient

    from api import live
    from api.app import app

    if out.exists() and any(out.iterdir()):
        raise FileExistsError(f"{out} already exists and is not empty")
    windows = live.parse_lines(source.read_bytes().decode("utf-8"))
    if not windows:
        raise ValueError("the capture has no completed windows")
    live._check_single_run_increasing(windows)
    out.mkdir(parents=True, exist_ok=True)

    client = TestClient(app)
    health = client.get("/v1/health").json()
    (out / "health.json").write_text(json.dumps(health, indent=2) + "\n", encoding="utf-8")
    (out / "input.jsonl").write_bytes(source.read_bytes())

    states, abstained, errors = Counter(), 0, 0
    with (out / "requests.jsonl").open("w", encoding="utf-8") as rq, \
            (out / "responses.jsonl").open("w", encoding="utf-8") as rs:
        for w in windows:
            body = w.model_dump()
            reply = client.post("/v1/predict", json=body)
            rq.write(json.dumps(body, sort_keys=True) + "\n")
            rs.write(json.dumps({"http_status": reply.status_code, **reply.json()}, sort_keys=True) + "\n")
            if reply.status_code != 200:
                errors += 1
            elif reply.json()["status"] == "insufficient_data":
                abstained += 1
            else:
                states[reply.json()["state"]] += 1

    first, last = windows[0].window_start_utc, windows[-1].window_start_utc
    lines = [
        "# Evidence pack",
        "",
        f"- Generated (UTC): {datetime.now(timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')}",
        f"- Repository commit: {git_state()}",
        f"- Python: {platform.python_version()} on {platform.system()}",
        f"- Capture: `{source.name}`, SHA-256 `{sha256(source)}`",
        f"- Run: `{windows[0].run_id}`, {len(windows)} window(s), first start {first}, last start {last} (UTC, as captured)",
        f"- Model: {health['model_kind']} `{health['model_version']}`, source {health['provenance'].get('source')}",
    ]
    if health["provenance"].get("bundle_sha256"):
        lines.append(f"- Bundle SHA-256: `{health['provenance']['bundle_sha256']}`")
    else:
        lines.append(f"- Fallback reason: {health['provenance'].get('reason')}. This is NOT the trained model.")
    lines += [
        "",
        "## What the model said",
        "",
        *(f"- {name}: {count} window(s)" for name, count in sorted(states.items())),
        f"- insufficient data (abstained): {abstained}",
        f"- request errors: {errors}",
        "",
        "## What this does not show",
        "",
        "- Whether the model was right: the windows carry no labels.",
        "- That the network recovered: use the lab logs and the event log, independent of the model.",
        "- A confirmed fault location: the link is the model's likely location and the score is not a probability of being correct.",
    ]
    if note:
        lines += ["", "## Operator note", "", note]
    (out / "summary.md").write_text("\n".join(lines) + "\n", encoding="utf-8")

    sums = [f"{sha256(p)}  {p.name}" for p in sorted(out.iterdir()) if p.name != "SHA256SUMS"]
    (out / "SHA256SUMS").write_text("\n".join(sums) + "\n", encoding="utf-8")
    return {"windows": len(windows), "states": dict(states), "abstained": abstained, "errors": errors,
            "model_kind": health["model_kind"], "out": str(out)}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("capture", type=Path, help="captured feature windows (.jsonl, one run)")
    ap.add_argument("--out", type=Path, required=True, help="new folder for the pack")
    ap.add_argument("--model", help="trained bundle (.joblib); fails if it cannot be loaded")
    ap.add_argument("--note", default="", help="short operator note stored in summary.md")
    args = ap.parse_args(argv)
    if args.model:
        os.environ["NETDOCTOR_MODEL_PATH"] = str(Path(args.model).resolve())
    try:
        result = build_pack(args.capture, args.out, args.note)
    except FileExistsError as exc:
        print(f"refused: {exc}", file=sys.stderr)
        return 2
    except Exception as exc:  # unreadable or invalid capture (live.LiveError), model-loading failures
        print(f"cannot build the pack: {exc}. If the capture is the problem, run "
              "scripts/check_windows.py on it first.", file=sys.stderr)
        return 1
    print(f"Evidence pack written to {result['out']}: {result['windows']} window(s), "
          f"model {result['model_kind']}, states {result['states']}, abstained {result['abstained']}, errors {result['errors']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
