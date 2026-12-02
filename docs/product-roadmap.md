# NetDoctor beyond the lab

NetDoctor's proposed product helps network operators isolate a degraded link when an end-to-end check still passes because routing has shifted traffic to another path. A diagnosis would show the likely link, the signals behind that ranking, and whether enough recent evidence exists to act. Begin with read-only diagnostics that feed the operator's existing monitoring and ticketing workflow.

## Proposed multi-site architecture

```mermaid
flowchart LR
    A["Site collectors<br/>Active probes and device telemetry"] --> B["Secure ingest<br/>mTLS, queue and backpressure"]
    B --> C["Stream processing<br/>Normalize and join topology"]
    C --> D["Diagnosis<br/>Rules, link ranking and abstention"]
    D --> E["Operator workflow<br/>Alerts, tickets and replay"]
    C --> F["Versioned windows<br/>and topology snapshots"]
    F --> G["Continuous evaluation<br/>Held-out sites and replay"]
    E --> G
    G --> H["Shadow-scored models<br/>Operator-reviewed promotion"]
    H --> D
```

| Layer | Design at scale |
| --- | --- |
| Site collection | Start with active probes and OSPF neighbor and interface signals at one routed site. Add gNMI, SNMP, or syslog adapters as vendor coverage expands. |
| Secure ingest | Authenticate collectors with mutual TLS and partition the queue by tenant and site. Apply backpressure and expose collection lag. |
| Processing and storage | Normalize device, interface, and link IDs against a versioned topology graph. Use event time and deduplication for late or repeated data. Apply access controls, retention limits, and audit logs to windows and replay records. |
| Diagnosis | Use explainable rules as the pilot baseline. Correlate signals across adjacent links, rank candidates, and abstain when inputs are stale or incomplete. Compare proposed models in shadow mode before promotion. |
| Operator workflow | Attach the ranked links, evidence, observation time, and data gaps to an alert or ticket. Let operators confirm or correct the cause and replay the incident. Track remediation as a later design decision after read-only pilot validation. |

## What the lab supports

| Current evidence | Validation needed for the product |
| --- | --- |
| Logistic regression and the rules each scored 1.000 macro-F1 on 47 eligible windows from one held-out session. | Repeat on independent sessions, a second topology, and unseen sites and vendors. Compare improvements against a rule baseline. |
| The lab used one configured loss severity (10%). Session 3 lacks R1–R3 packet loss and has three scored R2–R3 outage windows. | Cover the missing combinations, additional severities, and overlapping faults. |
| Per-link RTT is empty across the three sessions, and healthy periods are about three minutes per session. | Diagnose the RTT collection gap and run longer healthy controls to estimate false alerts. |
| The recorded dashboard and offline replay were verified. | Verify the live dashboard through fault and recovery and measure freshness, diagnostic lag, and abstentions. |

See the [held-out evaluation](../ml/README.md#results-on-real-data-held-out-test-session-3) and [live verification runbook](first-live-run.md).

## Product and market hypotheses

| Question | Pilot hypothesis |
| --- | --- |
| Who would use it first? | Campus IT and managed network providers with small operations teams and recurring routed-site incidents. Start at one site and use the team's existing ticket workflow. |
| What would they buy? | Evidence that helps operators identify the affected link faster. The operator sees the freshest available measurements, gaps, and a replayable record for escalation and review. |
| How would it fit? | A diagnosis layer that complements current monitoring and alerting. Test a paid pilot and a per-site subscription. Evaluate private deployment when telemetry must stay on site. |
| How would we measure value? | Compare with existing triage on the same incidents. Track time from intake to correct link isolation, correct-link rate on confirmed cases, false alerts per site-week, and the share of windows or incidents where the system abstains. |

Agree on pilot success criteria with operators before collecting results. Expand to more sites after the pilot shows improved triage against the team's baseline and operators confirm the evidence is useful. Consider model promotion separately, based on performance on unseen sites and operator review.

[Source Miro board](https://miro.com/app/board/uXjVEHIcneo=/)
