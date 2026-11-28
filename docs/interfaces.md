# Proposed module interfaces

| Handoff | Contract to finalize |
| --- | --- |
| Imrane → Hiba and Saad | Versioned inventory of node, interface and link IDs plus lab readiness checks. |
| Hiba → Saad | Run and session IDs, topology revision, seed, workload, fault type, target, severity and observed UTC start/restore times. |
| Saad → Chahd and Yahya | Versioned feature windows with timestamp, field units, window length, stride and missing-data rules. Labels are joined offline. |
| Chahd → Yahya | Fitted preprocessing and model, model metadata and compatible feature schema. |
| API → Dashboard | Predicted state, optional candidate link ID, feature window timestamp, model version and insufficient-data status. |

- [ ] Agree on schema versions and field names.
- [ ] Publish synthetic fixtures as contracts are agreed.
- [ ] Review schema changes with each affected owner.
