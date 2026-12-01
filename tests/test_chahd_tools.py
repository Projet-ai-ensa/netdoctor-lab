"""Bundle check, CSV to recordings, and the synthetic-to-real reality check."""
import csv
import hashlib
import json
import subprocess
import sys
from pathlib import Path

import pytest

np = pytest.importorskip("numpy")
pd = pytest.importorskip("pandas")
joblib = pytest.importorskip("joblib")
pytest.importorskip("sklearn")

import api.app as app_mod  # noqa: E402
import api.model as api_model_module  # noqa: E402
from api import demo, live  # noqa: E402
from api.contract import FeatureWindow  # noqa: E402
from data.schema import FEATURE_COLUMNS, LINKS, SCHEMA_VERSION  # noqa: E402
from scripts import check_bundle, csv_to_recordings  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
REAL = ROOT / "data" / "real" / "windows_0.2.csv"


def ml_modules():
    sys.path.insert(0, str(ROOT / "ml"))
    try:
        import load_data
        import models
    finally:
        sys.path.remove(str(ROOT / "ml"))
    return load_data, models


def noisy(features, rng):
    out = {}
    for name, value in features.items():
        if value is None or name.endswith("neighbor_up"):
            out[name] = value
        elif name.endswith("loss_pct"):
            out[name] = float(np.clip(value + rng.normal(0, 0.5), 0, 100))
        else:
            out[name] = float(max(0.0, value * (1 + rng.normal(0, 0.05))))
    return out


def make_bundle(path, **overrides):
    load_data, models = ml_modules()
    rng = np.random.default_rng(3)
    rows = []
    for state, link in [("healthy", "none")] + [(k, l) for k in ("packet_loss", "link_down") for l in LINKS]:
        for _ in range(20):
            base = demo._healthy() if state == "healthy" else demo._fault(state, link)
            rows.append({**noisy(base, rng), "state": state, "link_id": link})
    bundle = {"models": models.fit(pd.DataFrame(rows), "random_forest"), "features": load_data.FEATURES,
              "schema_version": SCHEMA_VERSION, "model_version": "nd-test-bundle", "sklearn_version": __import__("sklearn").__version__}
    bundle.update(overrides)
    joblib.dump(bundle, path)
    return hashlib.sha256(path.read_bytes()).hexdigest()


def windows_csv(path, sessions=("s_dev",), labels=False):
    """A dataset CSV built from the demo scenarios. Without labels unless asked, like a feature-only export."""
    fields = ["schema_version", "run_id", "session_id", "window_start_utc", "phase", "e2e_probes", *FEATURE_COLUMNS]
    if labels:
        fields += ["state", "link_id"]
    with path.open("w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=fields)
        w.writeheader()
        for session in sessions:
            for kind, link in (("link_down", "r1_r3"), ("packet_loss", "r2_r3")):
                for i, win in enumerate(demo.scenario(kind, link)["windows"]):
                    row = {"schema_version": SCHEMA_VERSION, "run_id": f"{kind}_{link}_{session}", "session_id": session,
                           "window_start_utc": win["window_start_utc"], "phase": "steady", "e2e_probes": 30,
                           **{k: ("" if v is None else v) for k, v in win["features"].items()}}
                    if labels:
                        row.update(state=win["truth"]["state"], link_id=win["truth"]["link_id"] or "none")
                    w.writerow(row)


@pytest.fixture(scope="module")
def bundle(tmp_path_factory):
    path = tmp_path_factory.mktemp("bundle") / "bundle.joblib"
    return path, make_bundle(path)


def run(bundle_path, csv_path, *extra, sessions=("s_dev",)):
    return check_bundle.main(["--bundle", str(bundle_path), "--dataset", str(csv_path), "--sessions", *sessions, *extra])


# ------------------------------------------------------------------ check_bundle

def test_sound_bundle_agrees_with_the_api(bundle, tmp_path, capsys):
    path, digest = bundle
    windows_csv(tmp_path / "d.csv")
    assert run(path, tmp_path / "d.csv", "--expect-sha256", digest) == 0
    out = capsys.readouterr().out
    assert "checksum matches" in out and "the API loads it as trained_bundle" in out and "agree on every compared window" in out


def test_an_unverified_bundle_is_checked_but_flagged(bundle, tmp_path, capsys):
    windows_csv(tmp_path / "d.csv")
    assert run(bundle[0], tmp_path / "d.csv") == 0
    assert "unverified" in capsys.readouterr().out


def test_wrong_checksum_refuses_without_opening_the_file(bundle, tmp_path, monkeypatch, capsys):
    windows_csv(tmp_path / "d.csv")

    def boom(*a, **k):
        raise AssertionError("the bundle must not be opened when its checksum is wrong")
    monkeypatch.setattr(joblib, "load", boom)
    assert run(bundle[0], tmp_path / "d.csv", "--expect-sha256", "0" * 64) == 2
    assert "REFUSED" in capsys.readouterr().err


def test_corrupt_bundle_is_refused_cleanly(tmp_path, capsys):
    bad = tmp_path / "bad.joblib"
    bad.write_bytes(b"not a bundle")
    windows_csv(tmp_path / "d.csv")
    assert run(bad, tmp_path / "d.csv", "--expect-sha256", hashlib.sha256(bad.read_bytes()).hexdigest()) == 2
    assert "could not be loaded" in capsys.readouterr().err


@pytest.mark.parametrize("override,expected", [
    ({"schema_version": "0.1"}, "schema_version"),
    ({"model_version": "0.1-fake-data"}, "synthetic data"),
    ({"model_version": ""}, "model_version is empty"),
    ({"features": FEATURE_COLUMNS[:-1]}, "features differ"),
    ({"models": ("only one",)}, "exactly two classifiers"),
])
def test_structural_problems_fail(tmp_path, override, expected, capsys):
    path = tmp_path / "b.joblib"
    make_bundle(path, **override)
    windows_csv(tmp_path / "d.csv")
    assert run(path, tmp_path / "d.csv") == 1
    assert expected in capsys.readouterr().out


def test_synthetic_bundle_can_be_checked_on_request(tmp_path):
    path = tmp_path / "b.joblib"
    make_bundle(path, model_version="0.1-fake-data")
    windows_csv(tmp_path / "d.csv")
    assert run(path, tmp_path / "d.csv", "--allow-synthetic") == 0


def test_labels_are_never_read(bundle, tmp_path):
    """Junk in the label columns changes nothing: the check works from features alone."""
    windows_csv(tmp_path / "plain.csv")
    windows_csv(tmp_path / "labeled.csv", labels=True)
    rows = list(csv.DictReader((tmp_path / "labeled.csv").open(newline="")))
    for r in rows:
        r["state"], r["link_id"] = "garbage", "garbage"
    with (tmp_path / "junk.csv").open("w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)
    assert run(bundle[0], tmp_path / "plain.csv") == 0
    assert run(bundle[0], tmp_path / "junk.csv") == 0


def test_unusable_inputs_exit_2(bundle, tmp_path, capsys):
    windows_csv(tmp_path / "d.csv")
    assert run(bundle[0], tmp_path / "d.csv", sessions=("nobody",)) == 2
    (tmp_path / "short.csv").write_text("session_id,window_start_utc\ns_dev,2026-12-02T09:00:00Z\n")
    assert run(bundle[0], tmp_path / "short.csv") == 2
    assert run(tmp_path / "missing.joblib", tmp_path / "d.csv") == 2
    assert "lacks columns" in capsys.readouterr().err


def test_a_disagreement_between_the_api_and_the_standalone_predictor_is_caught(bundle, tmp_path, monkeypatch, capsys):
    real = api_model_module.load_model

    def wrong_loader():
        model = real()

        class Wrong:
            provenance = model.provenance
            version = model.version

            def predict(self, features):
                state, link, score = model.predict(features)
                return ("healthy" if state != "healthy" else "link_down"), link, score
        return Wrong()
    monkeypatch.setattr(api_model_module, "load_model", wrong_loader)
    windows_csv(tmp_path / "d.csv")
    assert run(bundle[0], tmp_path / "d.csv") == 1
    assert "MISMATCH" in capsys.readouterr().out


# ------------------------------------------------------------------ csv_to_recordings

def test_recordings_are_unlabeled_neutral_and_valid(tmp_path):
    windows_csv(tmp_path / "d.csv", sessions=("s_a", "s_b"), labels=True)
    out = tmp_path / "rec"
    assert csv_to_recordings.main([str(tmp_path / "d.csv"), "--out", str(out)]) == 0
    files = sorted(out.glob("*.jsonl"))
    assert [f.name for f in files] == ["s_a_run_01.jsonl", "s_a_run_02.jsonl", "s_b_run_01.jsonl", "s_b_run_02.jsonl"]
    for f in files:
        text = f.read_text()
        for word in ("healthy", "link_down", "packet_loss", '"state"', '"link_id"', "r1_r3_s_", "truth", "phase"):
            assert word not in f.name and word not in text.replace("r1_r3_", "").replace("r2_r3_", "")
        windows = [json.loads(line) for line in text.splitlines()]
        assert len({w["run_id"] for w in windows}) == 1 and windows[0]["run_id"] == f.stem
        starts = [w["window_start_utc"] for w in windows]
        assert starts == sorted(starts) and len(set(starts)) == len(starts)
        for w in windows:
            FeatureWindow.model_validate(w)
            assert set(w) == {"schema_version", "window_start_utc", "run_id", "e2e_probes", "features"}


def test_recordings_replay_through_the_api(tmp_path, monkeypatch):
    windows_csv(tmp_path / "d.csv", labels=True)
    csv_to_recordings.main([str(tmp_path / "d.csv"), "--out", str(tmp_path / "rec")])
    monkeypatch.setattr(app_mod, "RECORDINGS_DIR", tmp_path / "rec")
    from fastapi.testclient import TestClient
    client = TestClient(app_mod.app)
    names = client.get("/v1/recordings").json()["recordings"]
    assert names == ["s_dev_run_01.jsonl", "s_dev_run_02.jsonl"]
    got = client.get(f"/v1/recordings/{names[0]}").json()
    assert got["mode"] == "recorded" and len(got["windows"]) == 10
    assert len(live.load_recording(tmp_path / "rec", names[1])) == 10


def test_show_labels_prints_on_the_terminal_only(tmp_path, capsys):
    windows_csv(tmp_path / "d.csv", labels=True)
    out = tmp_path / "rec"
    assert csv_to_recordings.main([str(tmp_path / "d.csv"), "--out", str(out), "--show-labels"]) == 0
    shown = capsys.readouterr().out
    assert "link_down/r1_r3" in shown or "healthy/none" in shown
    assert "healthy" not in " ".join(p.read_text() for p in out.glob("*.jsonl"))


def test_recordings_refuse_overwrite_and_bad_inputs(tmp_path, capsys):
    windows_csv(tmp_path / "d.csv", labels=True)
    out = tmp_path / "rec"
    assert csv_to_recordings.main([str(tmp_path / "d.csv"), "--out", str(out)]) == 0
    assert csv_to_recordings.main([str(tmp_path / "d.csv"), "--out", str(out)]) == 2
    assert csv_to_recordings.main([str(tmp_path / "d.csv"), "--out", str(tmp_path / "x"), "--sessions", "nobody"]) == 2
    assert csv_to_recordings.main([str(tmp_path / "missing.csv"), "--out", str(tmp_path / "y")]) == 2
    (tmp_path / "bad.csv").write_text("run_id\nx\n")
    assert csv_to_recordings.main([str(tmp_path / "bad.csv"), "--out", str(tmp_path / "z")]) == 2
    assert "refused" in capsys.readouterr().err


# ------------------------------------------------------------------ eval_synthetic_on_real

@pytest.fixture(scope="module")
def synthetic_file():
    done = subprocess.run([sys.executable, "ml/make_fake_data.py"], cwd=ROOT, capture_output=True, text=True)
    assert done.returncode == 0, done.stderr


def eval_script(*args):
    return subprocess.run([sys.executable, "ml/eval_synthetic_on_real.py", *args], cwd=ROOT, capture_output=True, text=True)


@pytest.mark.skipif(not REAL.exists(), reason="real session data not in this checkout")
def test_synthetic_models_fail_on_the_real_session_as_reported(synthetic_file):
    """Chahd's reported numbers: rules 0.982, boosting 0.489, random forest 0.177, logistic regression 0.144."""
    done = eval_script("--dataset", str(REAL), "--sessions", "netdoctor-session-01")
    assert done.returncode == 0, done.stderr
    table = {line.split()[0]: float(line.split()[-4]) for line in done.stdout.splitlines()
             if line.split() and line.split()[0] in ("majority", "rules", "logistic_regression", "random_forest", "boosting")}
    assert table == {"majority": 0.144, "rules": 0.982, "logistic_regression": 0.144, "random_forest": 0.177, "boosting": 0.489}


@pytest.mark.skipif(not REAL.exists(), reason="real session data not in this checkout")
def test_the_reality_check_refuses_a_locked_test_session(synthetic_file):
    done = eval_script("--dataset", str(REAL), "--sessions", "netdoctor-session-01", "--test-session", "netdoctor-session-01")
    assert done.returncode != 0 and "test session" in (done.stderr + done.stdout)
