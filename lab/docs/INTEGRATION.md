# Lab integration

Run the [baseline verifier](TESTING.md) before collecting training or demo data. Record the Git revision and endpoint image IDs with the run. With the default lab name, the Docker containers are `clab-netdoctor-r1`, `clab-netdoctor-r2`, `clab-netdoctor-r3`, `clab-netdoctor-client` and `clab-netdoctor-server`.

## Experiments and telemetry

- Use [links.json](../links.json) (inventory schema `1.0`) for stable IDs and interface pairs. Use `r1_r3` for the direct-link failure and target the two `eth2` interfaces shown in the [runbook](TESTING.md). Record the observed UTC fault start and restore times in the event log. Follow the [event fixture](../../data/fixtures/events_sample.csv) for run and session IDs, topology revision, seed, workload, fault type, target, severity and verified outcomes.
- For end-to-end RTT and loss, probe `10.10.3.10` from the client container and record probe counts. For per-link RTT and loss, use the far-side address on the link subnet in the [address table](../README.md). For neighbor state, match the expected router ID on the link interface and check for OSPF `Full`. Use the lab data interfaces and addresses for these measurements.
- Keep fault labels and event times in the event data for offline joins. For inference, follow [schema 0.2](../../data/schema.py) and the [request fixture](../../data/fixtures/api_request.json). Use the fixture's `r1_r2_*`, `r1_r3_*` and `r2_r3_*` feature names and report missing measurements as `null`. Record window duration and stride alongside the collected data. Schema 0.2 defines 30-second windows and a 10-second stride.

## API and dashboard handoff

Submit feature windows to `POST /v1/predict` using the [API setup guide](../../api/README.md). Include `schema_version`, the UTC window start, `e2e_probes` and the feature object. Include `run_id` to correlate a prediction with a captured run. Fewer than 20 end-to-end probes yields `insufficient_data`. Check `GET /v1/health` for the active model before interpreting results, and use the [response fixture](../../data/fixtures/api_response.json) when wiring the dashboard. The fixtures and demo endpoint contain synthetic data. A live handoff still needs a captured lab run.
