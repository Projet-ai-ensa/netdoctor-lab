"""Export a training CSV by joining real telemetry recordings with accepted manifests.

Labels attach by session and time, not by run id (the collector and the experiment runner each
generate their own run ids). The collector's runs folder tells which session each recording
belongs to. Healthy windows need an explicit, evidenced interval. See telemetry/README.md.

    python scripts/export_dataset.py \\
      --recordings /var/tmp/netdoctor/recordings \\
      --manifests  /var/tmp/netdoctor/experiments \\
      --captures   /var/tmp/netdoctor/runs \\
      --healthy-intervals /var/tmp/netdoctor/healthy_intervals.json \\
      --output release/dataset/windows_0.2.csv

A dataset manifest with checksums is written next to the CSV (windows_0.2.manifest.json).
"""
import argparse
import sys
from pathlib import Path

from telemetry.dataset import export_dataset_detailed


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--recordings", type=Path, required=True, help="directory of one JSONL file per collector run")
    parser.add_argument("--manifests", type=Path, required=True,
                        help="folder searched for the experiment runner's manifest.json files (other manifests are skipped)")
    parser.add_argument("--captures", type=Path, help="the collector's --output folder (runs/<session>/<run_id>/), used to find each recording's session")
    parser.add_argument("--session-id", help="use this session for every recording instead of looking it up")
    parser.add_argument("--healthy-intervals", type=Path,
                        help="JSON list of declared healthy intervals: run_id, session_id, start_utc, end_utc, evidence")
    parser.add_argument("--output", type=Path, default=Path("release/dataset/windows_0.2.csv"))
    parser.add_argument("--strict", action="store_true", help="exit 1 if the dataset does not cover every class in enough sessions")
    args = parser.parse_args(argv)
    try:
        result = export_dataset_detailed(args.recordings, args.manifests, args.output, captures_dir=args.captures,
                                         session_id=args.session_id, healthy_intervals=args.healthy_intervals)
    except (ValueError, OSError) as error:
        print(f"export failed: {error}", file=sys.stderr)
        return 2
    out = result["output"]
    print(f"Wrote {out['rows']} windows ({out['steady_rows']} steady, labeled) to {out['file']}")
    print(f"Dataset manifest: {result['manifest_file']}")
    for label, count in result["counts"]["by_label"].items():
        print(f"  {label}: {count}")
    for warning in result["warnings"]:
        print(f"WARNING: {warning}")
    return 1 if (args.strict and result["warnings"]) else 0


if __name__ == "__main__":
    raise SystemExit(main())
