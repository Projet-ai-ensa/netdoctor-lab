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
