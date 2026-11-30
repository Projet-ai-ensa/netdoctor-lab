"""Start the NetDoctor API and dashboard with sensible defaults.

    python scripts/demo.py                         # synthetic demo; trained model if a bundle exists
    python scripts/demo.py --model path/to/netdoctor_model.joblib
    python scripts/demo.py --live-path path/to/live_windows.jsonl --recordings path/to/dir

The server always listens on 127.0.0.1 (loopback only) and has no lab controls.
Paths are passed to the API through environment variables read once at startup.
"""
import argparse
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--port", type=int, default=8000)
    ap.add_argument("--model", help="trained bundle (.joblib); startup fails if it cannot be loaded")
    ap.add_argument("--live-path", help="JSONL file appended by the live collector")
    ap.add_argument("--recordings", help="directory of recorded real captures (*.jsonl)")
    args = ap.parse_args()

    for flag, var in ((args.model, "NETDOCTOR_MODEL_PATH"), (args.live_path, "NETDOCTOR_LIVE_PATH"),
                      (args.recordings, "NETDOCTOR_RECORDINGS_DIR")):
        if flag:
            os.environ[var] = str(Path(flag).resolve())

    try:
        import uvicorn
    except ImportError:
        print("uvicorn is not installed. Run: python -m pip install -r requirements.txt", file=sys.stderr)
        return 1

    os.chdir(ROOT)  # the default model path is relative to the repository root
    sys.path.insert(0, str(ROOT))
    print(f"NetDoctor dashboard: http://127.0.0.1:{args.port}/   (Ctrl+C to stop)")
    uvicorn.run("api.app:app", host="127.0.0.1", port=args.port)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
