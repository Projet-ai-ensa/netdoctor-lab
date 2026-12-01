"""Turn a dataset CSV into recordings the dashboard can replay ("Recorded real" mode).

    python scripts/csv_to_recordings.py release/dataset/windows_0.2.csv --out recordings_demo
    python scripts/demo.py --recordings recordings_demo --model <bundle>

One JSONL file per experiment run, in the request shape the API reads. **The labels are dropped**: the
files hold only the schema version, the window start, the probe count and the 12 measurements. The file
names and run ids are neutral (<session>_run_NN), so the dashboard does not reveal the answer before the
model gives its own. Use --show-labels to print which file is which on the terminal only, to rehearse a
demo.

The CSV holds labeled steady windows only: no transition windows, no gaps between runs. This is a replay
of the windows that were kept for training, not of the whole capture. For the full capture, point
--recordings at the collector's own recordings folder.

Reads only the dataset; writes only into a new (or empty) --out folder.
"""
import argparse
import csv
import json
import sys
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from api.contract import FeatureWindow  # noqa: E402
from data.schema import FEATURE_COLUMNS, SCHEMA_VERSION  # noqa: E402


def read_runs(dataset: Path, sessions: list[str] | None, with_labels: bool) -> list[dict]:
    needed = {"schema_version", "run_id", "session_id", "window_start_utc", "e2e_probes", *FEATURE_COLUMNS}
    runs: dict[str, dict] = defaultdict(lambda: {"windows": [], "label": None})
    with dataset.open(newline="", encoding="utf-8") as handle:
        reader = csv.DictReader(handle)
        missing = needed - set(reader.fieldnames or [])
        if missing:
            raise ValueError(f"dataset lacks columns {sorted(missing)}")
        for row in reader:
            if sessions and row["session_id"] not in sessions:
                continue
            if row["schema_version"] != SCHEMA_VERSION:
                raise ValueError(f"row of run {row['run_id']} has schema_version {row['schema_version']!r}")
            run = runs[row["run_id"]]
            run["session"] = row["session_id"]
            run["windows"].append({
                "start": row["window_start_utc"],
                "probes": float(row["e2e_probes"]) if row["e2e_probes"] != "" else None,
                "features": {c: (float(row[c]) if row[c] != "" else None) for c in FEATURE_COLUMNS},
            })
            if with_labels:  # the only place a label column is read, and only for printing
                run["label"] = f"{row.get('state', '?')}/{row.get('link_id', '?')}"
    ordered = sorted(runs.values(), key=lambda r: min(w["start"] for w in r["windows"]))
    for run in ordered:
        run["windows"].sort(key=lambda w: w["start"])
    return ordered


def write_recordings(runs: list[dict], out: Path) -> list[tuple[str, int, str | None]]:
    if out.exists() and any(out.iterdir()):
        raise FileExistsError(f"{out} already exists and is not empty")
    out.mkdir(parents=True, exist_ok=True)
    counters: dict[str, int] = defaultdict(int)
    written = []
    for run in runs:
        counters[run["session"]] += 1
        name = f"{run['session']}_run_{counters[run['session']]:02d}"
        with (out / f"{name}.jsonl").open("w", encoding="utf-8") as handle:
            for w in run["windows"]:
                window = {"schema_version": SCHEMA_VERSION, "window_start_utc": w["start"], "run_id": name,
                          "e2e_probes": w["probes"], "features": w["features"]}
                FeatureWindow.model_validate(window)  # the exact contract the API enforces
                handle.write(json.dumps(window, separators=(",", ":")) + "\n")
        written.append((f"{name}.jsonl", len(run["windows"]), run["label"]))
    return written


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("dataset", type=Path)
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--sessions", nargs="+", help="only these sessions")
    ap.add_argument("--show-labels", action="store_true", help="print each file's label on the terminal (never written to a file)")
    args = ap.parse_args(argv)
    if not args.dataset.is_file():
        print(f"dataset not found: {args.dataset}", file=sys.stderr)
        return 2
    try:
        runs = read_runs(args.dataset, args.sessions, args.show_labels)
        if not runs:
            print("no windows to write", file=sys.stderr)
            return 2
        written = write_recordings(runs, args.out)
    except FileExistsError as error:
        print(f"refused: {error}", file=sys.stderr)
        return 2
    except ValueError as error:  # unusable dataset or a window the API would reject
        print(f"cannot write the recordings: {error}", file=sys.stderr)
        return 2
    print(f"Wrote {len(written)} recording(s), {sum(n for _, n, _ in written)} window(s), to {args.out}")
    for name, count, label in written:
        print(f"  {name}: {count} windows" + (f"  [{label}]" if args.show_labels else ""))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
