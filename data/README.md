# Dataset · Saad

Schema version **0.2** (`data/schema.py` is the source of truth). Window length **30 s**, stride **10 s**.
Feature windows are computed from timestamped probes; **labels are never part of the inference input** and are joined offline from Hiba's verified manifest.

## Data dictionary: `windows_*.csv`

Column order is exactly `ALL_COLUMNS`: metadata, features, quality, labels.

### Metadata (never a predictor)

| Column | Type | Meaning |
| --- | --- | --- |
| `schema_version` | string | `0.2`. Consumers must reject any other value. |
| `run_id` | string | The labeling run: one experiment run, or a declared healthy interval. Unlabeled `transition` rows keep the collector's run id. |
| `session_id` | string | One independent lab deployment. Shared by several runs. Splits are made by session. |
| `window_start_utc` | ISO 8601 UTC, `Z` | Start of the window `[start, start+30 s)`. |
| `phase` | `steady` \| `transition` | `steady` only if the window lies wholly inside the safe interval; training uses `steady` only. |

### Features (model inputs, 12)

| Column | Unit / range | Definition | Missing |
| --- | --- | --- | --- |
| `e2e_loss_pct` | percent, 0 to 100 | `100 × (sent − received) / sent` for client → server. | empty |
| `e2e_rtt_ms` | milliseconds, ≥ 0 | Mean RTT of successful replies. | empty if no replies |
| `throughput_mbps` | Mbit/s (SI) | Median of completed in-window receiver TCP rates. | empty if no valid test |
| `r1_r2_loss_pct`, `r1_r3_loss_pct`, `r2_r3_loss_pct` | percent, 0 to 100 | Loss on that link's probe stream. | empty if fewer than 20 known outcomes |
| `r1_r2_rtt_ms`, `r1_r3_rtt_ms`, `r2_r3_rtt_ms` | milliseconds, ≥ 0 | Mean RTT of successful replies on that link. | empty if no replies (a dead link has empty RTT, never `0`) |
| `r1_r2_neighbor_up`, `r1_r3_neighbor_up`, `r2_r3_neighbor_up` | `1` / `0` | `1` if both OSPF neighbors are FULL, `0` if at least one is not, from the latest in-window pair within 10 s of the end. | empty if unknown (a collector failure is not neighbor-down evidence) |

### Quality (not a predictor)

| Column | Unit | Meaning |
| --- | --- | --- |
| `e2e_probes` | integer count | Confirmed sends with a known outcome in the window. Below 20 the window is `insufficient_data`. Used only to decide whether to trust the other values. |

### Labels (offline join only, never sent to the API)

| Column | Values |
| --- | --- |
| `state` | `healthy`, `packet_loss`, `link_down` |
| `link_id` | `r1_r2`, `r1_r3`, `r2_r3`, or `none` (always `none` when `state` is `healthy`) |

## Missing-data rules

- An empty cell means "unknown", never zero. Do not substitute event truth for a missing measurement.
- 0 confirmed sends gives empty loss and RTT. Confirmed sends with 0 replies give loss `100` and empty RTT.
- A command or process failure is **not** packet loss.
- NaN and Infinity are rejected.

## Event log: `events_*.csv` (from Hiba's verified manifest)

| Column | Meaning |
| --- | --- |
| `run_id`, `session_id`, `topology_revision`, `seed`, `workload` | Identity and reproducibility. |
| `fault_type` | `healthy`, `packet_loss`, `link_down`. |
| `target_link_id` | `r1_r2`, `r1_r3`, `r2_r3`, or `none` for healthy. |
| `severity_pct` | Applied loss percentage (2, 5 or 10). Reporting only, never a label. Empty for link_down and healthy. |
| `fault_start_utc` | Injection command started. |
| `effect_verified_utc` | Fault effect observed. |
| `restore_started_utc` | Restore command started. |
| `fault_restore_utc` | Recovery verified. |
| `observed_duration_seconds` | `restore_started_utc − effect_verified_utc`. Must be **at least 90**. |
| `injection_ok`, `recovery_verified` | `true` / `false`. |
| `mode` | `mock`, `simulated`, `dry-run` or real. Only real runs enter training. |
| `status` | `accepted`, or a rejection reason. Only `accepted` runs are used. |

## Labeling rule

A window is `steady` and labeled with the fault only if `[window_start, window_start+30 s)` lies wholly inside
`[effect_verified_utc + 10 s, restore_started_utc − 10 s]`. Windows outside that interval are `transition`, kept in raw and replay records, and excluded from training. Healthy controls use a declared steady interval with evidence (see `telemetry/README.md`), kept 10 s clear of every fault interval of the session. Failed or unverified runs are excluded.

## Files

- `data/fixtures/windows_sample.csv`, `data/fixtures/events_sample.csv`: small **synthetic** samples (`mode = mock`). Never mix them with real captures.
- Generated datasets and large captures live outside Git, with a manifest and sha256 checksum.

## Checklist

- [x] Publish the schema.
- [x] Data dictionary (this file).
- [x] Dataset manifest with checksums (`scripts/export_dataset.py` writes it next to the CSV).
- [x] Join verified experiment events to telemetry windows by session and UTC interval. Identify transition windows. (Run ids differ between the collector and the experiment runner, so the join uses the shared `session_id`.)
- [x] Small shareable example.
