import json
from datetime import datetime, timezone
from pathlib import Path

from jsonschema import Draft202012Validator, FormatChecker


SCHEMA_PATH = (
    Path(__file__).resolve().parents[1]
    / "schemas"
    / "run_manifest.schema.json"
)


def utc_now():
    return (
        datetime.now(timezone.utc)
        .isoformat(timespec="milliseconds")
        .replace("+00:00", "Z")
    )


def build_manifest(result, metadata):
    """Build a simulation manifest from a runner result and metadata."""

    if not isinstance(result, dict):
        raise TypeError("result must be a dictionary")

    if not isinstance(metadata, dict):
        raise TypeError("metadata must be a dictionary")

    fault_type = metadata.get("fault_type")

    if fault_type == "none":
        fault_type = "healthy"

    if fault_type not in {"healthy", "packet_loss", "link_down"}:
        raise ValueError("Unsupported fault_type")

    target_link_id = metadata.get("target_link_id")

    if fault_type == "healthy":
        target_link_id = "none"

    started_at = metadata.get("started_at") or utc_now()

    manifest = {
        "run_id": metadata["run_id"],
        "session_id": metadata["session_id"],
        "topology_revision": metadata["topology_revision"],
        "scenario_id": metadata["scenario_id"],
        "mode": metadata.get("mode", "simulated"),
        "seed": metadata.get("seed"),
        "workload": metadata.get("workload"),
        "started_at": started_at,
        "fault_type": fault_type,
        "target_link_id": target_link_id,
        "severity_pct": (
            None if fault_type in {"healthy", "link_down"}
            else metadata.get("severity_pct")
        ),
        "planned_duration_seconds": metadata.get(
            "planned_duration_seconds"
        ),
        "fault_start_utc": result.get("fault_start_utc"),
        "fault_restore_utc": result.get("fault_restore_utc"),
        "restored_at": result.get("restored_at"),
        "observed_duration_seconds": result.get(
            "observed_duration_seconds"
        ),
        "injection_ok": result.get("injection_ok", False),
        "recovery_verified": result.get("recovery_verified", False),
        "status": result["status"],
        "cleanup": result.get("cleanup"),
        "event_log": result.get("event_log", []),
    }

    return manifest


def validate_manifest(manifest, schema_path=SCHEMA_PATH):
    """Validate a manifest against the JSON schema."""

    with open(schema_path, "r", encoding="utf-8") as file:
        schema = json.load(file)

    validator = Draft202012Validator(
        schema,
        format_checker=FormatChecker(),
    )

    errors = sorted(
        validator.iter_errors(manifest),
        key=lambda error: list(error.path),
    )

    if errors:
        messages = [
            f"{list(error.path)}: {error.message}"
            for error in errors
        ]
        raise ValueError("Invalid manifest: " + "; ".join(messages))

    return True


def save_manifest(manifest, output_path):
    """Validate and save a manifest as JSON."""

    validate_manifest(manifest)

    path = Path(output_path)
    path.parent.mkdir(parents=True, exist_ok=True)

    with path.open("w", encoding="utf-8") as file:
        json.dump(
            manifest,
            file,
            indent=2,
            ensure_ascii=False,
        )
        file.write("\n")

    return path