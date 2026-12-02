# NetDoctor Lab

**Diagnosing controlled network faults from OSPF state and active measurements**

[![Checks](https://github.com/Projet-ai-ensa/netdoctor-lab/actions/workflows/checks.yml/badge.svg)](https://github.com/Projet-ai-ensa/netdoctor-lab/actions/workflows/checks.yml)
[![Trained model](https://github.com/Projet-ai-ensa/netdoctor-lab/actions/workflows/trained-model.yml/badge.svg)](https://github.com/Projet-ai-ensa/netdoctor-lab/actions/workflows/trained-model.yml)

[Run the recorded demo](docs/demo.md) · [Test the project](tests/README.md) · [Read the evaluation](ml/README.md#results-on-real-data-held-out-test-session-3) · [Run on the lab VM](docs/first-live-run.md) · [Explore the product roadmap](docs/product-roadmap.md)

## Project thesis

Can a diagnostic system distinguish degradation from a link outage and identify the affected link while OSPF reroutes traffic? End-to-end connectivity can recover over an alternate path while the direct link remains down. NetDoctor combines end-to-end measurements with per-link loss and OSPF neighbor state to classify each window as **healthy**, **packet loss**, or **link down** and suggest a likely link for fault windows. It abstains when required measurements are missing or fewer than 20 end-to-end probes are available.

The experiment also asks whether a learned model adds value over a simple rule baseline. Both logistic regression and the rules correctly classified and localized the faults in the held-out session. The measured result is that both approaches separated the faults in this setup. The study leaves performance across other topologies, loss severities, and longer healthy periods open.

## Try the demo

**Recorded real** is the presentation route. Build the model from the three checked-in session CSVs, replay label-free windows from the development sessions, and generate a standalone HTML fallback. This works from a clean clone without Containerlab. [Reproduce the recorded demo](docs/demo.md).

For a quick interface walkthrough, open the **Synthetic demo** tab in a fresh checkout. The dashboard labels its generated healthy → fault → recovery sequence and displays the active model.

```bash
git clone https://github.com/Projet-ai-ensa/netdoctor-lab.git
cd netdoctor-lab
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python scripts/demo.py
```

Open [the local dashboard](http://127.0.0.1:8000/) and select **Synthetic demo**. For **Live measured**, use the separate [Linux lab VM runbook](docs/first-live-run.md).

## System design

```mermaid
flowchart LR
  Client --- R1
  R1 --- R3
  R1 --- R2
  R2 --- R3
  R3 --- Server
  classDef router fill:#12304a,stroke:#54cbbb,color:#fff,stroke-width:2px;
  class R1,R2,R3 router;
```

The three FRRouting routers share OSPF Area 0. R1–R3 is the direct path, and R1–R2–R3 can carry traffic after routing converges. The [lab integration notes](lab/docs/INTEGRATION.md) and [captured verification logs](lab/evidence/) document the observed baseline, failover, and recovery.

| Stage | What it produces |
| --- | --- |
| [Experiment runner](experiments/README.md) | Controlled lab runs with timestamps, cleanup, and recovery records |
| [Telemetry](telemetry/README.md) | 30-second windows with a 10-second stride using probes, throughput, and neighbor state |
| [Dataset](data/README.md) | Labeled steady windows joined offline by session and UTC time |
| [Evaluation](ml/README.md) | Session-separated model selection, held-out metrics, and a fitted bundle |
| [Inference API](api/README.md) and [dashboard](dashboard/README.md) | Diagnosis, likely link, model provenance, data quality, and replay |

See [module interfaces](docs/interfaces.md) for the handoffs. The dashboard serves diagnoses over a loopback-only API. Routing and restoration are checked independently of the model output.

### Diagnosis and validation flow

```mermaid
flowchart LR
    classDef lab fill:#DDDDD8,stroke:#A8A8A0,color:#434339
    classDef data fill:#9CE6FF,stroke:#4FB1D3,color:#1C4657
    classDef brain fill:#FFE86D,stroke:#CBB333,color:#574900
    classDef out fill:#B3E65F,stroke:#84AC43,color:#2F440B
    classDef guard fill:#FFB575,stroke:#CA7933,color:#542700

    subgraph lab_env ["Containerlab: 3 FRRouting routers, OSPF Area 0"]
        r1["R1"]:::lab
        r2["R2"]:::lab
        r3["R3"]:::lab
        r1 ---|"direct link"| r3
        r1 --- r2
        r2 --- r3
    end

    runner["Experiment runner: timestamps, cleanup, recovery records"]:::lab
    tele["Telemetry: 30s windows, 10s stride. Probes, throughput, OSPF neighbor state, per-link loss"]:::data
    ds["Dataset: labeled steady windows joined by session and UTC time"]:::data
    gate{"Abstain? Missing measurements or fewer than 20 probes"}:::guard
    rules["Rule baseline"]:::brain
    ml["Logistic regression, selected by leave-one-session-out"]:::brain
    api["Inference API, loopback only"]:::out
    dash["Dashboard: state, likely link, model provenance, data quality, replay"]:::out
    verify["Independent check of routing and restoration"]:::guard

    runner --> lab_env
    lab_env --> tele
    tele --> ds
    ds --> ml
    tele --> gate
    gate -->|"enough data"| rules
    gate -->|"enough data"| ml
    gate -->|"insufficient"| api
    rules --> api
    ml --> api
    api --> dash
    lab_env -.-> verify
    verify -.-> dash
```

## Held-out results

The three committed sessions contain 166 steady windows. Four windows from session 3 had insufficient probe coverage. Sessions 1 and 2 supplied 115 development windows, and session 3 supplied 47 scored windows across six runs. The published evaluation selected logistic regression using leave-one-session-out validation on the development sessions before scoring session 3.

| Method | State macro-F1 | False alarm rate | Fault link accuracy | Joint fault accuracy |
| --- | ---: | ---: | ---: | ---: |
| Rules | 1.000 | 0.000 | 1.000 | 1.000 |
| Logistic regression | 1.000 | 0.000 | 1.000 | 1.000 |
| Random Forest | 1.000 | 0.000 | 1.000 | 1.000 |

Joint fault accuracy requires both the correct state and the correct link on fault windows. The held-out session contains 15 healthy, 14 packet-loss, and 18 link-down windows. It has no R1–R3 packet-loss run, and only three scored R2–R3 outage windows. The study used one configured loss severity (10%), about three minutes of healthy operation per session, and one topology. Per-link RTT is empty in all three datasets. A dashboard run on a live feed through fault and recovery still needs independent evidence. [Full evaluation and model record](ml/README.md#results-on-real-data-held-out-test-session-3).

## Beyond the lab

The proposed read-only pilot would help campus IT and managed network operators isolate faults faster and attach evidence to their existing tickets. The [product roadmap](docs/product-roadmap.md) covers multi-site architecture, validation gaps, and how to test the value of a paid pilot.

## Verification

Run `python -m pytest -q` from the repository root. The [testing guide](tests/README.md) covers base and trained-bundle CI, a recorded-demo smoke test, and the separate lab VM checks.

**Team** · Imrane (lab), Hiba (experiments), Saad (telemetry and data), Chahd (ML), Yahya (API, dashboard, and integration).
