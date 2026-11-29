# Dashboard · Yahya

Single page served by the API at `/` (`dashboard/index.html`). Pick a fault type and link, then **Run scenario**: it replays healthy, fault and recovery windows, sends only the features to `/v1/predict`, and shows state, likely link, window timestamp, model version, measurements and explicit data gaps. The truth column is demo-only and never sent to the API.

- [x] Show the diagnosis, likely link, timestamp, relevant measurements and data gaps.
- [x] Connect the dashboard to the versioned inference API.
- [ ] Switch from synthetic demo windows to live telemetry (needs Saad's live feature builder).
