# Dashboard · Yahya

Single page served by the API at `/`. It shows a diagnosis only (state and likely link); it has no controls for the lab and sends only inference inputs to `/v1/predict` (never phase, truth or severity). All incoming values are written with `textContent`.

Three clearly labeled modes:
- **Live measured**: polls `/v1/live/latest` every 2 s (one request in flight), deduplicates by `(run_id, window_start_utc)`, and shows waiting, receiving, stale (more than 20 s after the newest window ended) or unavailable. The last window's timestamp stays visible.
- **Recorded real**: replays a stored real capture chosen from `/v1/recordings`. Timestamps are shown as captured.
- **Synthetic demo**: API-generated made-up windows, labeled as not measurements; shows expected versus observed.

Every view shows the model kind and version (with a warning when the rule baseline is active), the window start and end, observation age (live), explicit data gaps, abstentions with reasons, and the confidence as a model score. A likely link is never shown as confirmed.

- [x] Live, recorded and synthetic modes with explicit labels.
- [ ] Live data from a real lab run (needs the collector and a running lab).
- [ ] Evidence run: screenshots, requests, responses, provenance and a fallback drill with Imrane.
