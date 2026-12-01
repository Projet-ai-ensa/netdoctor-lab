"""Build ONE self-contained HTML file that replays recorded windows with precomputed model answers.

    python scripts/offline_replay.py --recordings recordings_demo --model <bundle> --out replay.html

The fallback for when the API (or the machine running it) is unavailable. The file is the dashboard itself,
with the recorded windows and the answers the API gave for each of them embedded. Open it in any browser:
it needs no server, no model, no network and no lab. A banner at the top says it is an offline replay.

* The answers are computed here, once, by the API's own code (`/v1/predict`), with the model named in the
  banner. The page can show only those answers: a window it has no answer for gets an error, never an
  invented state.
* Only the "Recorded real" mode exists offline. Live and synthetic are hidden.
* Timestamps are shown as captured. The page says it is a replay, not a measurement of now.

Reads the recordings, writes only the new --out file (an existing file is refused).
"""
import argparse
import hashlib
import html
import json
import os
import re
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

DASHBOARD = ROOT / "dashboard" / "index.html"
DATA_START, DATA_END = "/*OFFLINE-DATA-START*/", "/*OFFLINE-DATA-END*/"

SHIM = r"""
(function(){
 const D = window.__OFFLINE__;
 const reply = (obj, status) => new Response(JSON.stringify(obj), {status: status || 200, headers: {'content-type': 'application/json'}});
 window.fetch = async function(url, opts){
  const path = new URL(url, location.href).pathname, method = ((opts && opts.method) || 'GET').toUpperCase();
  if (path === '/v1/health') return reply(D.health);
  if (path === '/v1/recordings') return reply({recordings: Object.keys(D.recordings)});
  if (path.indexOf('/v1/recordings/') === 0) {
   const name = decodeURIComponent(path.slice('/v1/recordings/'.length));
   return D.recordings[name] ? reply({mode: 'recorded', name: name, windows: D.recordings[name]}) : reply({detail: 'unknown recording'}, 404);
  }
  if (path === '/v1/predict' && method === 'POST') {
   const body = JSON.parse(opts.body), answer = D.replies[(body.run_id || '') + '|' + body.window_start_utc];
   return answer ? reply(answer) : reply({detail: 'offline replay: no precomputed answer for this window'}, 422);
  }
  if (path === '/v1/live/latest') return reply({mode: 'live', status: 'unavailable', window: null, last_window_utc: null, age_s: null, reasons: ['offline replay: there is no live source']});
  return reply({detail: 'not available in the offline replay'}, 404);
 };
})();
"""


def safe_json(value) -> str:
    """JSON that cannot close the surrounding <script> or open an HTML comment."""
    return json.dumps(value, separators=(",", ":")).replace("<", "\\u003c").replace(">", "\\u003e").replace("&", "\\u0026")


def git_commit() -> str:
    try:
        out = subprocess.run(["git", "rev-parse", "HEAD"], cwd=ROOT, capture_output=True, text=True, timeout=10)
        return out.stdout.strip() or "unknown"
    except (OSError, subprocess.SubprocessError):
        return "unknown"


def build_data(recordings_dir: Path) -> dict:
    """Validated recordings, plus the API's answer for every window (computed in-process, once)."""
    from fastapi.testclient import TestClient

    from api import live
    from api.app import app

    names = sorted(p.name for p in recordings_dir.glob("*.jsonl"))
    if not names:
        raise ValueError(f"no .jsonl recordings in {recordings_dir}")
    client = TestClient(app)
    health = client.get("/v1/health").json()
    recordings, replies = {}, {}
    for name in names:
        windows = live.parse_lines((recordings_dir / name).read_text(encoding="utf-8"))
        live._check_single_run_increasing(windows)
        recordings[name] = [w.model_dump() for w in windows]
        for w in recordings[name]:
            body = {k: w[k] for k in ("schema_version", "window_start_utc", "run_id", "e2e_probes", "features")}
            answer = client.post("/v1/predict", json=body)
            if answer.status_code != 200:
                raise ValueError(f"{name} {w['window_start_utc']}: the API rejected the window ({answer.status_code})")
            replies[f"{w['run_id'] or ''}|{w['window_start_utc']}"] = answer.json()
    return {"health": health, "recordings": recordings, "replies": replies}


def render(data: dict) -> str:
    page = DASHBOARD.read_text(encoding="utf-8")
    h = data["health"]
    built = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    windows = sum(len(v) for v in data["recordings"].values())
    sha = (h.get("provenance") or {}).get("bundle_sha256")
    model = f"{h['model_kind']} {h['model_version']}" + (f", bundle sha256 {sha[:12]}" if sha else " (NOT a trained model)")
    banner = (
        '<div id="offline-banner" style="border:3px solid #ffc65c;background:#3b3217;color:#ffc65c;padding:10px 14px;'
        'margin-bottom:12px;font-weight:700;font-family:Consolas,monospace">OFFLINE REPLAY. '
        f"{html.escape(str(windows))} recorded windows with the answers precomputed by {html.escape(model)} on {built} "
        f"(commit {html.escape(git_commit()[:10])}). This page does not contact the API, the model or the lab, and shows nothing live.</div>"
    )
    head_script = (f"<script>window.__OFFLINE__={DATA_START}{safe_json(data)}{DATA_END};{SHIM}</script>\n"
                   "<style>#tab-live,#tab-synthetic{display:none}</style>\n")
    tail_script = "<script>document.getElementById('tab-recorded').click();</script>\n"
    for needle in ("<script>", "<body>", "</body>"):
        if page.count(needle) < 1:
            raise ValueError(f"dashboard/index.html has no {needle}: the offline page cannot be built")
    page = page.replace("<title>NetDoctor Lab · Dashboard</title>", "<title>NetDoctor Lab · OFFLINE REPLAY</title>", 1)
    page = page.replace("<body>", "<body>\n" + banner, 1)
    page = page.replace("<script>", head_script + "<script>", 1)  # the shim runs before the dashboard's own script
    page = page.replace("</body>", tail_script + "</body>", 1)
    return page


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--recordings", type=Path, required=True, help="folder of *.jsonl recordings (e.g. from scripts/csv_to_recordings.py)")
    ap.add_argument("--out", type=Path, required=True, help="the HTML file to write (must not exist)")
    ap.add_argument("--model", help="trained bundle (.joblib); startup fails if it cannot be loaded. Without it the API's default model is used")
    args = ap.parse_args(argv)
    if args.out.exists():
        print(f"refused: {args.out} already exists", file=sys.stderr)
        return 2
    if not args.recordings.is_dir():
        print(f"not a folder: {args.recordings}", file=sys.stderr)
        return 2
    if args.model:
        os.environ["NETDOCTOR_MODEL_PATH"] = str(Path(args.model).resolve())
    try:
        data = build_data(args.recordings)
        page = render(data)
    except Exception as error:  # an invalid recording, a bad model, a missing dashboard
        print(f"cannot build the offline replay: {type(error).__name__}: {error}", file=sys.stderr)
        return 2
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(page, encoding="utf-8")
    h = data["health"]
    print(f"Wrote {args.out} ({len(page) / 1024:.0f} KB, sha256 {hashlib.sha256(page.encode('utf-8')).hexdigest()})")
    print(f"  {len(data['recordings'])} recording(s), {sum(len(v) for v in data['recordings'].values())} window(s), "
          f"answers by {h['model_kind']} {h['model_version']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
