"""Export a training CSV by joining real telemetry recordings with accepted manifests."""
import argparse
from pathlib import Path

from telemetry.dataset import export_dataset


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--recordings", type=Path, required=True, help="directory of one JSONL file per real run")
    parser.add_argument("--manifests", type=Path, required=True, help="root directory containing run manifest.json files")
    parser.add_argument("--output", type=Path, default=Path("release/dataset/windows_0.2.csv"))
    args = parser.parse_args()
    count = export_dataset(args.recordings, args.manifests, args.output)
    print(f"Wrote {count} telemetry windows to {args.output}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
