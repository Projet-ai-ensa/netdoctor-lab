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
| **Verify the lab** | `bash lab/tests/verify_lab.sh baseline`, failover steps in [lab/docs/TESTING.md](lab/docs/TESTING.md) | Baseline, failover and recovery evidence from the lab VM is in `lab/evidence/` |
| **Run experiments** | [experiments/README.md](experiments/README.md) | Hiba's automation is merged |
| **Collect telemetry** | `python scripts/collect_session.py` runs the collector, a healthy period and six faults. Check collector output with `python scripts/check_windows.py live.jsonl --live` | Merged. Three real sessions are in `data/real/`. Per-link RTT is empty in all three (cause unconfirmed) |
| **Train** | `python scripts/finalize_dataset.py --data <folder> --output <csv>`, then `python ml/train_real.py --dataset <csv> --test-session <session>` (add `--final` once), see [ml/README.md](ml/README.md) | Done on the three real sessions. Logistic regression scores 1.000 on the held-out session (47 windows) and the rules score the same: **no ML advantage is claimed** |
| **Demo** | `python scripts/demo.py --model <bundle> --recordings <folder>`, then open http://127.0.0.1:8000/. Check the bundle first with `python scripts/check_bundle.py` | Recorded real mode works with the real model. Live mode needs the collector running on the lab VM. If the API is down, use the offline replay (`scripts/offline_replay.py`) |
| **Test** | `python -m pytest -q` | Works. CI runs it on every pull request, with and without a trained bundle |
| **Teardown** | `sudo containerlab destroy -t lab/topology.clab.yml`, then stop the demo with Ctrl+C | Works |

### Results and limits

- **Model:** logistic regression, chosen on development sessions 1 and 2 before the test set was opened, bundle `nd-logistic_regression-1e24924a`. On the held-out session 3 (47 windows from 6 runs) it makes no error, and neither do Random Forest and the rule baseline. **The rules match the model, so no advantage of machine learning is claimed.** Models trained on synthetic data failed on the real sessions (macro-F1 0.14 to 0.51 on sessions 1 and 2, against 0.98 and 1.00 for the rules).
- **Limits:** three sessions and one test session; session 3 has no `packet_loss` run on `r1_r3` and only 3 `link_down` windows on `r2_r3` (4 were dropped for too few probes); one loss severity (10 %); about 3 minutes of healthy time per session, not 25; per-link RTT is empty in every session. Results apply only to this topology and these two fault types.
- **Not yet shown:** the dashboard running on the live feed of the lab during a fault and recovery. Recorded real mode and the offline replay use the real model on the real captures.
- Details and the model record (version, checksums): [ml/README.md](ml/README.md).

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
| `python scripts/check_bundle.py --bundle <bundle> --dataset <csv> --sessions <sessions> --expect-sha256 <hash>` | Verifies a trained bundle's checksum before opening it, its structure, and that the API and Chahd's predictor agree. Never reads labels. |
| `python scripts/csv_to_recordings.py <csv> --out <folder>` | Turns a dataset into unlabeled recordings for the dashboard's Recorded real mode. |
| `python scripts/offline_replay.py --recordings <folder> --model <bundle> --out replay.html` | **Fallback**: one self-contained HTML file with the recorded windows and the model's precomputed answers. Needs no server, model or network, and says on the page that it is an offline replay. |
| `tests/test_parity.py` | Compares the API with Chahd's standalone predictor for every model kind. Needs scikit-learn, so it runs in the `trained-model` workflow. |
