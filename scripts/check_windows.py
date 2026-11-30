"""Check feature-window files against the dashboard's input contract (schema 0.2).

    python scripts/check_windows.py data/fixtures/live_window_sample.jsonl
    python scripts/check_windows.py path/to/recordings/            # every *.jsonl in the folder
    python scripts/check_windows.py live_windows.jsonl --live      # also check freshness

Use it on a collector's output before pointing NETDOCTOR_LIVE_PATH or
NETDOCTOR_RECORDINGS_DIR at it. It applies the same rules as the API: one JSON window per
complete line, exact UTC timestamps, finite in-range values, only the allowed fields, one
run_id, strictly increasing timestamps. Exit code 0 means no errors (warnings are allowed),
1 means at least one error, 2 means a usage problem.
"""
import argparse
import json
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from pydantic import ValidationError  # noqa: E402

from api import live  # noqa: E402
from api.contract import FeatureWindow, parse_utc  # noqa: E402
from api.model import MIN_E2E_PROBES, REQUIRED_FEATURES  # noqa: E402
from data.schema import STRIDE_SECONDS  # noqa: E402


def _first_error(exc: Exception) -> str:
    """All problems on one line (up to four), joined for a single report entry."""
    if isinstance(exc, ValidationError):
        parts = []
        for e in exc.errors()[:4]:
            where = ".".join(str(p) for p in e["loc"])
            msg = e["msg"].removeprefix("Value error, ")
            parts.append(f"{where}: {msg}" if where else msg)
        extra = len(exc.errors()) - 4
        return "; ".join(parts) + (f"; and {extra} more" if extra > 0 else "")
    return str(exc).splitlines()[0]


def check_file(path: Path, live_mode: bool = False) -> dict:
    """Return {"errors": [...], "warnings": [...], "info": [...]} for one file."""
    errors, warnings, info = [], [], []
    try:
        text = path.read_bytes().decode("utf-8")
    except (OSError, UnicodeDecodeError) as exc:
        return {"errors": [f"cannot read file: {exc}"], "warnings": [], "info": []}

    pieces = text.split("\n")
    complete, tail = pieces[:-1], pieces[-1]
    if tail.strip():
        warnings.append("last line has no newline: it is a partial write and the API ignores it")

    windows = []
    for n, line in enumerate(complete, 1):
        if not line.strip():
            continue
        try:
            windows.append((n, FeatureWindow.model_validate(json.loads(line))))
        except (ValueError, ValidationError) as exc:
            errors.append(f"line {n}: {_first_error(exc)}")

    if not windows:
        if not errors:
            warnings.append("no completed windows")
        return {"errors": errors, "warnings": warnings, "info": info}

    # Run-level rules apply to the windows that parsed.
    runs = []
    for n, w in windows:
        if w.run_id is None:
            errors.append(f"line {n}: run_id is required")
        elif not runs or runs[-1][0] != w.run_id:
            runs.append((w.run_id, [(n, w)]))
        else:
            runs[-1][1].append((n, w))
    run_ids = [r[0] for r in runs]
    if len(set(run_ids)) > 1 and not live_mode:
        errors.append(f"a recording must hold exactly one run_id, found {sorted(set(run_ids))}")
    if len(runs) != len(set(run_ids)):
        errors.append("a run_id reappears after another run: runs must be contiguous")

    for run_id, items in runs:
        for (_, a), (n, b) in zip(items, items[1:]):
            gap = (parse_utc(b.window_start_utc) - parse_utc(a.window_start_utc)).total_seconds()
            if gap <= 0:
                errors.append(f"line {n}: window_start_utc must strictly increase ({a.window_start_utc} then {b.window_start_utc})")
            elif gap != STRIDE_SECONDS:
                warnings.append(f"line {n}: {gap:.0f} s after the previous window, schema stride is {STRIDE_SECONDS} s")

    all_windows = [w for _, w in windows]
    low = sum(1 for w in all_windows if w.e2e_probes is not None and w.e2e_probes < MIN_E2E_PROBES)
    nop = sum(1 for w in all_windows if w.e2e_probes is None)
    missing_req = sum(1 for w in all_windows if any(w.features.get(f) is None for f in REQUIRED_FEATURES))
    if low or nop:
        warnings.append(f"{low + nop} window(s) have e2e_probes below {MIN_E2E_PROBES} or missing: the model will abstain")
    if missing_req:
        warnings.append(f"{missing_req} window(s) lack a required feature: the model will abstain")
    nulls = Counter(k for w in all_windows for k, v in w.features.items() if v is None)
    absent = Counter()
    for w in all_windows:
        for k in set(live_features()) - set(w.features):
            absent[k] += 1
    if absent:
        warnings.append("features absent from some windows (treated as missing): " + ", ".join(sorted(absent)))

    info.append(f"{len(all_windows)} window(s), run_id {', '.join(sorted(set(run_ids))) or '-'}")
    info.append(f"first window {all_windows[0].window_start_utc}, last window {all_windows[-1].window_start_utc}")
    if nulls:
        info.append("null values: " + ", ".join(f"{k} x{v}" for k, v in sorted(nulls.items())))

    if live_mode and not errors:
        status = live.latest(path)
        info.append(f"live status now: {status['status']}" +
                    (f", observation age {status['age_s']} s" if status.get("age_s") is not None else ""))
        if status["status"] in ("stale", "unavailable"):
            warnings.append("live status is " + status["status"] + (": " + "; ".join(status["reasons"]) if status["reasons"] else ""))
    return {"errors": errors, "warnings": warnings, "info": info}


def live_features():
    from data.schema import FEATURE_COLUMNS
    return FEATURE_COLUMNS


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("paths", nargs="+", help="JSONL files, or folders containing *.jsonl")
    ap.add_argument("--live", action="store_true",
                    help="treat as a live file (several runs allowed) and report freshness against the current time")
    args = ap.parse_args(argv)

    files = []
    for p in map(Path, args.paths):
        if p.is_dir():
            files += sorted(p.glob("*.jsonl"))
        elif p.is_file():
            files.append(p)
        else:
            print(f"not found: {p}", file=sys.stderr)
            return 2
    if not files:
        print("no .jsonl files found", file=sys.stderr)
        return 2

    failed = 0
    for f in files:
        result = check_file(f, live_mode=args.live)
        verdict = "FAIL" if result["errors"] else "ok"
        print(f"[{verdict}] {f}")
        for kind, label in (("errors", "error"), ("warnings", "warning"), ("info", "info")):
            for line in result[kind]:
                print(f"    {label}: {line}")
        failed += bool(result["errors"])
    print(f"\n{len(files) - failed} of {len(files)} file(s) passed")
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
