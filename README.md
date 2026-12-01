# NetDoctor Lab
**Virtual routing · Network telemetry · Fault diagnosis**

NetDoctor Lab tests whether measurements from a virtual OSPF network can distinguish healthy operation, packet loss, and a link outage, then localize the affected link when the evidence supports it.

**Status** · Starter scaffold. The team will implement and validate each module.

## Lab topology

```mermaid
flowchart LR
  C[Linux client] --- R1[R1 · FRRouting]
  R1 --- R2[R2 · FRRouting]
  R2 --- R3[R3 · FRRouting]
  R1 --- R3
  R3 --- S[Linux server]
  classDef router fill:#10263b,stroke:#42c6b8,color:#fff,stroke-width:2px;
  class R1,R2,R3 router;
```

All router links use OSPF Area 0. The direct R1–R3 link is preferred with equal link costs, and R2 provides an alternate path. The lab is designed for Linux or WSL2 with a compatible container runtime. No physical networking hardware is required. See the [proposed IPv4 plan](docs/network-topology.md).

## Team and starter files

| Owner | Deliverable | Suggested branch |
| --- | --- | --- |
| **Imrane** | [Containerlab topology, FRRouting, deployment and connectivity tests](lab/README.md) | `feature/network-lab` |
| **Hiba** | [Controlled lab faults and experiment automation](experiments/README.md) | `feature/experiments` |
| **Saad** | [Telemetry and feature windows](telemetry/README.md), [dataset and data dictionary](data/README.md) | `feature/telemetry` |
| **Chahd** | [ML training, evaluation and fault localization](ml/README.md) | `feature/ml` |
| **Yahya** | [Inference API](api/README.md), [dashboard](dashboard/README.md) and [integration tests](tests/README.md) | `feature/integration` |

**Data flow** · Virtual lab → telemetry → feature windows → inference API → dashboard. Hiba’s event logs supply labels for offline training. Chahd ships the fitted model and preprocessing to Yahya. See [module handoffs](docs/interfaces.md).

## First milestones

- [ ] **Routing baseline** — Verify OSPF neighbors and routes, end-to-end connectivity and alternate-path forwarding via R2.
- [ ] **Labeled pilot** — Repeat healthy controls, packet loss and single-link outages. Verify rollback, event alignment and label quality.
- [ ] **Evaluation and demo** — Compare simple baselines with ML on independent runs. Show live diagnosis and recovery, then reproduce the workflow from a clean clone.

## Working on the project

Branch from `main` and merge via reviewed pull requests. Include checks and shared fixture updates when changing a module interface. Pin container images and dependencies. Record the commit SHA, run seed and dataset checksum. Keep secrets and large captures outside Git. Use the [PR template](.github/pull_request_template.md) to record verification.

Group train/test splits by experiment run and keep related sessions together. Fit transforms on training folds only and keep event labels out of live features. Report macro-F1, false alarms, exact-link and joint accuracy, run counts and known limitations. Results apply to the tested topology and scenarios.

## Run it end to end

Each step says what works today. Steps marked **pending** wait on a teammate's deliverable. Use a Linux host or WSL2. The API and dashboard also run on Windows. For the first session on the real lab (lab, fault, collector, API and dashboard together, with the evidence to collect), follow [docs/first-live-run.md](docs/first-live-run.md).

| Step | Command or document | Status |
| --- | --- | --- |
| **Install** | `python -m pip install -r requirements.txt` (add `-r ml/requirements.txt` for the trained model) | Works |
| **Deploy the lab** | `sudo containerlab deploy -t lab/topology.clab.yml`, see [lab/README.md](lab/README.md) | Works on a Linux host with Docker and Containerlab |
| **Verify the lab** | `bash lab/tests/verify_lab.sh baseline`, failover steps in [lab/docs/TESTING.md](lab/docs/TESTING.md) | Evidence for this revision still to be captured |
| **Run experiments** | [experiments/README.md](experiments/README.md) | Hiba's automation is merged |
| **Collect telemetry** | A collector must append schema 0.2 windows to the live file, see [api/README.md](api/README.md). Check its output with `python scripts/check_windows.py live.jsonl --live` | **Pending** (Saad). Example format: `data/fixtures/live_window_sample.jsonl` |
| **Train** | `python ml/make_fake_data.py`, `python ml/save_model.py`, see [ml/README.md](ml/README.md) | Synthetic data only. No real results yet |
| **Demo** | `python scripts/demo.py`, then open http://127.0.0.1:8000/ | Synthetic mode works. Live mode needs the collector |
| **Test** | `python -m pytest -q` | Works. CI runs it on every pull request, with and without a trained bundle |
| **Teardown** | `sudo containerlab destroy -t lab/topology.clab.yml`, then stop the demo with Ctrl+C | Works |

### Demo from a clean clone

```sh
git clone https://github.com/Projet-ai-ensa/netdoctor-lab.git
cd netdoctor-lab
python -m venv .venv && source .venv/bin/activate     # Windows: .venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
python -m pytest tests -q
python scripts/demo.py
```

The dashboard has three labeled modes: **Live measured**, **Recorded real** and **Synthetic demo**. A model badge at the top shows whether the trained bundle or the rule baseline is scoring. To use a trained bundle, pass `--model path/to/netdoctor_model.joblib` and check its SHA-256 on `/v1/health` against the release. To show live or recorded data, pass `--live-path` or `--recordings` (see [api/README.md](api/README.md)). The service listens on `127.0.0.1` only and has no lab controls.

Until a real capture and a real trained model exist, the demo is synthetic and says so on screen. Do not present it as a measured result.

### Tools for the live data and evidence steps

| Tool | Use |
| --- | --- |
| `python scripts/check_windows.py FILE_OR_FOLDER [--live]` | Validates feature-window JSONL against the API's input rules. Run it on a collector's output before setting `NETDOCTOR_LIVE_PATH` or `NETDOCTOR_RECORDINGS_DIR`. Exit code 0 means no errors. |
| `python scripts/evidence_pack.py capture.jsonl --out evidence/NAME` | Replays a capture through the API and saves the exact requests and responses, model provenance, commit, checksums and a summary of what the pack does not prove. |
| `tests/test_parity.py` | Compares the API with Chahd's standalone predictor for every model kind. Needs scikit-learn, so it runs in the `trained-model` workflow. |
