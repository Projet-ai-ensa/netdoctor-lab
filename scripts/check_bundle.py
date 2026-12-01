"""Check a trained model bundle before it serves the dashboard.

    python scripts/check_bundle.py --bundle ml/results/real/netdoctor_model.joblib \\
      --dataset release/dataset/windows_0.2.csv --sessions netdoctor-session-01 netdoctor-session-02 \\
      --expect-sha256 <checksum from the release notes>

1. The file's SHA-256 is computed **before** it is loaded. A joblib file can run code when loaded, so a
   bundle whose checksum differs from --expect-sha256 is refused without being opened. Without
   --expect-sha256 the check still runs, and says the bundle is unverified.
2. The bundle's structure: schema version 0.2, the 12 feature names, two classifiers with known classes,
   a model version, the scikit-learn version it was saved with, and no sign of synthetic training data.
3. It is loaded through the same code the API uses at startup (api.model.load_model).
4. Parity: for every window of the named sessions, the API's answer is compared with Chahd's standalone
   predictor (ml/predict.diagnose) and with the model's own scores.

Only the features, the probe count and the timestamp of each window are read. The labels (state,
link_id) are never read, so naming a session here can neither leak labels nor open a locked test set:
name the development sessions anyway. Exit code 0 means the bundle is sound and agrees with the API,
1 means it does not, 2 means it was refused or the inputs are unusable.
"""
import argparse
import csv
import hashlib
import os
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from data.schema import FEATURE_COLUMNS, LINKS, SCHEMA_VERSION, STATES  # noqa: E402

SYNTHETIC_WORDS = ("fake", "synthetic", "mock", "fixture")
SCORE_TOLERANCE = 1e-9


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def structure_problems(bundle, allow_synthetic: bool) -> tuple[list[str], list[str]]:
    """(errors, warnings) about the bundle's contents."""
    errors, warnings = [], []
    if not isinstance(bundle, dict):
        return ["the bundle is not a dictionary"], warnings
    for key in ("models", "features", "schema_version", "model_version"):
        if key not in bundle:
            errors.append(f"missing key {key!r}")
    if errors:
        return errors, warnings
    if str(bundle["schema_version"]) != SCHEMA_VERSION:
        errors.append(f"schema_version is {bundle['schema_version']!r}, expected {SCHEMA_VERSION!r}")
    features = list(bundle["features"])
    if set(features) != set(FEATURE_COLUMNS) or len(features) != len(FEATURE_COLUMNS):
        errors.append("features differ from data/schema.py FEATURE_COLUMNS: "
                      f"missing {sorted(set(FEATURE_COLUMNS) - set(features))}, extra {sorted(set(features) - set(FEATURE_COLUMNS))}")
    elif features != FEATURE_COLUMNS:
        warnings.append("the feature order differs from data/schema.py (values are passed by name, so this is harmless)")
    models = bundle["models"]
    if not isinstance(models, (tuple, list)) or len(models) != 2:
        errors.append("models must hold exactly two classifiers: state and link")
    else:
        for name, model, allowed in (("state model", models[0], STATES), ("link model", models[1], LINKS)):
            classes = [str(c) for c in getattr(model, "classes_", [])]
            if not hasattr(model, "predict_proba") or not classes:
                errors.append(f"{name} has no predict_proba or classes_")
            elif not set(classes) <= set(allowed):
                errors.append(f"{name} predicts unknown classes {sorted(set(classes) - set(allowed))}")
    version = str(bundle.get("model_version") or "")
    if not version.strip():
        errors.append("model_version is empty")
    if any(word in version.lower() for word in SYNTHETIC_WORDS) and not allow_synthetic:
        errors.append(f"model_version {version!r} says the bundle was trained on synthetic data; "
                      "it must not stand in for a real model (--allow-synthetic to check it anyway)")
    saved = bundle.get("sklearn_version")
    try:
        import sklearn
        if not saved:
            warnings.append("the bundle records no scikit-learn version")
        elif saved != sklearn.__version__:
            warnings.append(f"saved with scikit-learn {saved}, installed {sklearn.__version__}: pickles can break across versions")
    except ImportError:
        warnings.append("scikit-learn is not installed")
    return errors, warnings


def read_windows(dataset: Path, sessions: list[str]) -> list[dict]:
    """Feature windows of the named sessions. The label columns are never accessed."""
    needed = {"session_id", "window_start_utc", "e2e_probes", *FEATURE_COLUMNS}
    windows = []
    with dataset.open(newline="", encoding="utf-8") as handle:
        reader = csv.DictReader(handle)
        missing = needed - set(reader.fieldnames or [])
        if missing:
            raise ValueError(f"dataset lacks columns {sorted(missing)}")
        for row in reader:
            if row["session_id"] not in sessions:
                continue
            windows.append({
                "window_start_utc": row["window_start_utc"],
                "e2e_probes": float(row["e2e_probes"]) if row["e2e_probes"] != "" else None,
                "features": {c: (float(row[c]) if row[c] != "" else None) for c in FEATURE_COLUMNS},
            })
    return windows


def expected_score(bundle, features: dict) -> float:
    import pandas as pd
    state_model, link_model = bundle["models"]
    table = pd.DataFrame([features])[list(bundle["features"])].astype(float)
    p = state_model.predict_proba(table)[0]
    score = float(p.max())
    if str(state_model.classes_[p.argmax()]) != "healthy":
        score *= float(link_model.predict_proba(table)[0].max())
    return score


def compare(bundle, api_model, windows: list[dict]) -> dict:
    from api.model import insufficient_reasons
    sys.path.insert(0, str(ROOT / "ml"))
    try:
        import predict as standalone  # Chahd's ml/predict.py
    finally:
        sys.path.remove(str(ROOT / "ml"))
    out = {"windows": len(windows), "compared": 0, "api_abstained": Counter(), "mismatches": [], "states": Counter()}
    for w in windows:
        reasons = insufficient_reasons(w["features"], w["e2e_probes"])
        flat = {"schema_version": SCHEMA_VERSION, "e2e_probes": w["e2e_probes"], **w["features"]}
        want = standalone.diagnose(flat, bundle)
        if reasons:
            # The API is deliberately stricter than the standalone predictor on a missing required measurement.
            out["api_abstained"].update("too_few_probes" if r.startswith("too_few") else r for r in reasons)
            continue
        state, link, score = api_model.predict(w["features"])
        out["compared"] += 1
        out["states"][state] += 1
        problems = []
        if want["status"] != "ok":
            problems.append(f"the standalone predictor abstains ({want['status']}) but the API answered")
        else:
            if state != want["state"]:
                problems.append(f"state {state} vs {want['state']}")
            if (link or "none") != want["link_id"]:
                problems.append(f"link {link or 'none'} vs {want['link_id']}")
        if abs(score - expected_score(bundle, w["features"])) > SCORE_TOLERANCE:
            problems.append("score differs from the model's own probabilities")
        if problems:
            out["mismatches"].append({"window_start_utc": w["window_start_utc"], "problems": problems})
    return out


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--bundle", type=Path, required=True)
    ap.add_argument("--dataset", type=Path, required=True, help="a dataset CSV (only features, probe counts and timestamps are read)")
    ap.add_argument("--sessions", nargs="+", required=True, help="the sessions whose windows are compared: development sessions")
    ap.add_argument("--expect-sha256", help="refuse the bundle unless its SHA-256 matches (from the release notes)")
    ap.add_argument("--allow-synthetic", action="store_true", help="check a bundle whose version says synthetic data")
    args = ap.parse_args(argv)

    if not args.bundle.is_file() or not args.dataset.is_file():
        print("bundle or dataset not found", file=sys.stderr)
        return 2
    digest = sha256_file(args.bundle)
    print(f"Bundle {args.bundle.name}: sha256 {digest}")
    if args.expect_sha256:
        if digest != args.expect_sha256.lower().strip():
            print(f"REFUSED: the checksum does not match the expected {args.expect_sha256}. The bundle was not opened.", file=sys.stderr)
            return 2
        print("  checksum matches the expected value")
    else:
        print("  WARNING: no --expect-sha256, so the bundle is unverified. A joblib file can run code when loaded: only open one you trust.")

    try:
        import joblib
        bundle = joblib.load(args.bundle)
    except Exception as error:  # a corrupt or incompatible file
        print(f"REFUSED: the bundle could not be loaded: {type(error).__name__}: {error}", file=sys.stderr)
        return 2
    errors, warnings = structure_problems(bundle, args.allow_synthetic)
    for w in warnings:
        print(f"  WARNING: {w}")
    if errors:
        for e in errors:
            print(f"  ERROR: {e}")
        return 1
    print(f"  model_version {bundle['model_version']}, schema {bundle['schema_version']}, structure ok")

    os.environ["NETDOCTOR_MODEL_PATH"] = str(args.bundle.resolve())
    try:
        from api.model import load_model
        api_model = load_model()
    except Exception as error:
        print(f"  ERROR: the API could not load the bundle: {type(error).__name__}: {error}")
        return 1
    prov = api_model.provenance
    if prov.get("kind") != "trained_bundle" or prov.get("bundle_sha256") != digest:
        print(f"  ERROR: the API loaded something else: {prov}")
        return 1
    print(f"  the API loads it as {prov['kind']} ({prov['source']}), checksum agrees")

    try:
        windows = read_windows(args.dataset, args.sessions)
    except (ValueError, OSError) as error:
        print(f"dataset unusable: {error}", file=sys.stderr)
        return 2
    if not windows:
        print(f"no windows found for sessions {args.sessions}", file=sys.stderr)
        return 2
    result = compare(bundle, api_model, windows)
    print(f"Parity on {result['windows']} window(s) of {', '.join(args.sessions)}: "
          f"{result['compared']} compared, {sum(result['api_abstained'].values())} where the API abstains")
    for reason, n in sorted(result["api_abstained"].items()):
        print(f"  API abstains x{n}: {reason} (the standalone predictor would answer; the API is stricter by design)")
    for state, n in sorted(result["states"].items()):
        print(f"  answered {state}: {n}")
    for m in result["mismatches"][:10]:
        print(f"  MISMATCH {m['window_start_utc']}: {'; '.join(m['problems'])}")
    if result["mismatches"]:
        print(f"{len(result['mismatches'])} mismatch(es): the API and the standalone predictor disagree.")
        return 1
    if not result["compared"]:
        print("nothing was compared: every window was abstained on", file=sys.stderr)
        return 1
    print("OK: the API and the standalone predictor agree on every compared window.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
