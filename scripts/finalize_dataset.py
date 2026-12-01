"""After a collection session: build the training CSV, write its manifest, optionally publish both.

    python scripts/finalize_dataset.py --data /var/tmp/netdoctor --output /var/tmp/netdoctor/windows_0.2.csv
    python scripts/finalize_dataset.py --data /var/tmp/netdoctor --output windows_0.2.csv --publish /shared/netdoctor

It only chains what already exists: scripts/build_real_dataset.py (unchanged), then
scripts/dataset_manifest.py. --publish copies the CSV and its manifest into a new folder
<publish>/<csv name>_<UTC time>/ with a SHA256SUMS file, so another machine or person can pick them
up from shared storage. It never overwrites an existing folder and never changes the inputs.
"""
import argparse
import shutil
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts import dataset_manifest  # noqa: E402


def publish(csv_path: Path, manifest_path: Path, destination: Path) -> Path:
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    folder = destination / f"{csv_path.stem}_{stamp}"
    folder.mkdir(parents=True, exist_ok=False)
    for source in (csv_path, manifest_path):
        shutil.copy2(source, folder / source.name)
    sums = [f"{dataset_manifest.sha256_file(folder / name)}  {name}" for name in sorted(p.name for p in folder.iterdir())]
    (folder / "SHA256SUMS").write_text("\n".join(sums) + "\n", encoding="utf-8")
    return folder


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--data", type=Path, required=True)
    ap.add_argument("--output", type=Path, required=True, help="the training CSV to write")
    ap.add_argument("--min-healthy-seconds", type=int, default=dataset_manifest.DEFAULT_MIN_HEALTHY_SECONDS)
    ap.add_argument("--strict", action="store_true", help="exit 1 if the manifest has warnings")
    ap.add_argument("--publish", type=Path, help="shared folder to copy the CSV and its manifest into")
    args = ap.parse_args(argv)

    built = subprocess.run([sys.executable, str(ROOT / "scripts" / "build_real_dataset.py"),
                            "--data", str(args.data), "--output", str(args.output)])
    if built.returncode != 0:
        print("The dataset builder failed; no manifest was written.", file=sys.stderr)
        return built.returncode
    code = dataset_manifest.main(["--data", str(args.data), "--csv", str(args.output),
                                  "--min-healthy-seconds", str(args.min_healthy_seconds)]
                                 + (["--strict"] if args.strict else []))
    if args.publish:
        if code != 0:  # --strict with warnings, or a failure: nothing goes to shared storage
            return code
        folder = publish(args.output, args.output.with_name(args.output.stem + ".manifest.json"), args.publish)
        print(f"Published to {folder}")
    return code


if __name__ == "__main__":
    raise SystemExit(main())
