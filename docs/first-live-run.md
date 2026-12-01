# First live run: lab, fault, collector, API and dashboard together

One session on the Linux VM that hosts the Containerlab lab. It proves the chain end to end and produces the evidence the V2 guide asks for.

**What is already validated, and what is not.** Imrane ran the lab on the VM (`lab/evidence/`, Containerlab 0.83.0): the baseline, the failover (R1-R3 `not-full`, routes via R2, traffic passing; the first attempt failed because it ran before OSPF noticed the outage) and the recovery passed, and iperf3 measured about 5.2 Gbit/s. The collector and the experiment runner then produced three real sessions (`data/real/`), and the model `nd-logistic_regression-1e24924a` was trained on two of them and tested once on the third (see `ml/README.md`). The OSPF neighbor values are right wherever they are present (3 windows of session 3 have an unknown OSPF state, from a bad stretch of the collector). **Not yet shown:** this dashboard running on the live feed of the lab during a fault and recovery, and per-link RTT, which is empty in every session with the cause unconfirmed. Treat every step as a check, not a formality, and write down what differs from this page.

| Who | Does |
| --- | --- |
| Imrane | Deploys and verifies the lab. Signs off the live display and the fallback. |
| Hiba | Runs the real faults and owns the experiment manifests (the labels). |
| Saad | Runs the collector. Confirms timestamps and freshness. |
| Chahd | Provides the release bundle and its checksum. Confirms parity. |
| Yahya | Runs the API and dashboard. Collects the evidence pack. |

The API and dashboard are loopback only (`127.0.0.1`). Open the dashboard inside the VM, or tunnel from your machine with `ssh -L 8000:127.0.0.1:8000 USER@VM`. Never bind it to a network address.

## 0. Before you start

- [ ] Everyone is on the same commit of `main`. Record it: `git rev-parse HEAD`.
- [ ] `python3 -m venv .venv && .venv/bin/python -m pip install -r requirements.txt -r ml/requirements.txt`
- [ ] The model: Chahd's release bundle, and its SHA-256 from her release notes. If there is no release yet, the API falls back to the rule baseline or the synthetic-data bundle, and the live trained-model gate stays **incomplete**. Say so in the evidence.
- [ ] Folders: `mkdir -p /var/tmp/netdoctor/recordings /var/tmp/netdoctor/runs`
- [ ] Clocks agree: run `date -u` on the VM and compare it with a trusted source. A clock that is off by more than 5 s makes the API reject live windows.

## 1. Lab (Imrane)

```bash
sudo containerlab deploy -t lab/topology.clab.yml
sudo bash lab/tests/verify_lab.sh baseline
```

**Pass:** the baseline verifier exits 0 (OSPF neighbors Full, client and server reach each other). Do not continue until it does.

Also settle the failover first. The recorded failover run in `lab/evidence/failover.txt` failed because it was too early. Repeat the failover procedure in [lab/docs/TESTING.md](../lab/docs/TESTING.md) and wait **longer than the OSPF dead interval (about 40 s)** before pressing Enter. Commit the passing output next to the failed one. Without it, the claim "traffic switches via R2" has no evidence.

## 2. API and dashboard (Yahya), terminal A

```bash
.venv/bin/python scripts/demo.py \
  --live-path /var/tmp/netdoctor/live_windows.jsonl \
  --recordings /var/tmp/netdoctor/recordings \
  --model /path/to/netdoctor_model.joblib      # omit if there is no release bundle
curl -fsS http://127.0.0.1:8000/v1/health
```

**Pass:** `/v1/health` shows `model_kind: trained_bundle`, the release `model_version`, and a `bundle_sha256` that matches Chahd's checksum. `live_source_configured` is `true`. Open the **Live measured** tab: it says *Waiting for data*. That is correct before the collector starts.

If the badge says `rule_baseline`, the trained model is not loaded. Stop and fix it, or record that the run uses the baseline.

The release model is `nd-logistic_regression-1e24924a`, SHA-256 `758af2bcb7bfc75572b62c60c3d1af76b6b48b1f2c868f0215560f1507f14426`. Before the first start, check it: `python scripts/check_bundle.py --bundle /path/to/netdoctor_model.joblib --dataset <csv> --sessions netdoctor-session-01 netdoctor-session-02 --expect-sha256 <the checksum above>`. It refuses a bundle with another checksum without opening it.

## 3. Collector (Saad), terminal B

```bash
.venv/bin/python -m telemetry.collector --session-id session_01 \
  --live-path /var/tmp/netdoctor/live_windows.jsonl \
  --recordings /var/tmp/netdoctor/recordings \
  --output /var/tmp/netdoctor/runs
```

Prefix with `sudo` only if your account cannot use Docker. Note the printed `run_id`. The first window appears after at least 30 s of observations, then one every 10 s.

**Pass, after about two minutes:**
- [ ] The dashboard shows **Healthy**, the banner says *Receiving*, and nothing flickers to STALE.
- [ ] `.venv/bin/python scripts/check_windows.py /var/tmp/netdoctor/live_windows.jsonl --live` prints `[ok]`. `e2e_probes` should be near 30. No window abstains.
- [ ] Windows are 10 s apart, and no line has a label field.
- [ ] Real values look nothing like the fixtures. In Imrane's evidence the ping RTT is about 0.1 ms and throughput is in the thousands of Mbps (5.2 Gbit/s), not 1 ms and 5 Mbps. The API accepts up to 100000 Mbps. A value outside the ranges is rejected by name: report it, do not edit it.

**If it fails:** see the table at the end. A neighbor state of `null` in every window usually means the `vtysh` JSON shape differs from what the collector expects. Saad's README flags this as unverified.

## 4. Link outage (Hiba)

Only after the baseline and a stable healthy dashboard. Use at least 90 s so the dataset gets steady windows.

```bash
revision=$(git rev-parse HEAD)
sudo .venv/bin/python -m experiments.runner.local_lab --confirm-local-lab \
  --fault link_down --link r1_r3 --seconds 90 \
  --session-id session_01 --topology-revision "$revision"
```

While the fault is active, Imrane runs `sudo bash lab/tests/verify_lab.sh failover` in a third terminal. That is the **independent proof** that traffic switches via R2.

**Expect on the dashboard:** a transition window first (a 30 s window needs time to fill), then **Link outage** with likely link **R1-R3** and the caption about the detour via R2. The reading lags the real fault by up to about 40 s (30 s window plus the collector's 8 s delay). That is normal.

**OSPF can lag too.** The router configs set no OSPF timers, so the defaults apply (hello 10 s, dead 40 s). In the recorded failover run, the adjacency was still `Full` with 36 s left on its 40 s dead timer after the link had been taken down. If that happens here, the windows show 100% loss on R1-R3 while `neighbor_up` is still 1, and the dashboard may say **Packet loss** (likely link R1-R3, "OSPF up") for the first part of the outage before it says **Link outage**. That is the real behavior the project is about, so record it. Do not tune it away.

## 5. Recovery

The runner restores the interface and verifies recovery. Then:

```bash
sudo bash lab/tests/verify_lab.sh baseline
```

- [ ] The run's `runs/<run_id>/manifest.json` shows `status: accepted`, `injection_ok: true`, `cleanup.success: true`, `recovery_verified: true`.
- [ ] The dashboard returns to **Healthy** after the window slides past the fault (up to about 40 s). The stage menu shows *Recovery observed*.

**The model turning healthy is not proof of recovery.** The manifest and the baseline are.

## 6. Packet loss (Hiba)

Only after step 5 completed. A second fault never starts before the previous run and the baseline finished.

```bash
sudo .venv/bin/python -m experiments.runner.local_lab --confirm-local-lab \
  --fault packet_loss --link r1_r3 --loss 20 --seconds 90 \
  --session-id session_01 --topology-revision "$revision"
```

**Expect:** **Packet loss** with likely link R1-R3 and OSPF still up. Netem loss is random, so the reading may be uneven. Record what you see, including misses.

## 7. Stop and collect the evidence (Yahya)

1. Ctrl+C the collector. Confirm it printed its capture manifest.
2. Check the recording: `.venv/bin/python scripts/check_windows.py /var/tmp/netdoctor/recordings`
3. Build the pack:
   ```bash
   .venv/bin/python scripts/evidence_pack.py /var/tmp/netdoctor/recordings/RUN_ID.jsonl \
     --out evidence/session_01_$(date -u +%Y%m%d) --model /path/to/netdoctor_model.joblib \
     --note "First live run, link_down and packet_loss on r1_r3"
   ```
4. Screenshots (UTC and model version visible): the health badge, healthy, fault, recovered, **STALE** (stop the collector for more than 20 s), an **insufficient data** window if you have one, and the **Recorded real** tab replaying the run.
5. Keep the pack, the manifests, `verify_lab.sh` output and screenshots in the controlled team folder. Never commit raw captures or secrets.

### Turning the run into labeled training data (Saad, Hiba)

Only after the evidence is saved, and only from runs that were accepted. The collector and the experiment runner generate different run ids, so the labels join by **session and time**: the `--session-id` must be identical in the collector and in every experiment run (the commands above all use `session_01`).

1. Write `healthy_intervals.json` for the periods when the lab was verified healthy (for example after the baseline PASS and before the first fault, and after a verified recovery). Each entry needs its `evidence`. The format is in [telemetry/README.md](../telemetry/README.md).
2. Export:
   ```bash
   .venv/bin/python scripts/export_dataset.py      --recordings /var/tmp/netdoctor/recordings --manifests /var/tmp/netdoctor/runs      --captures /var/tmp/netdoctor/runs --healthy-intervals /var/tmp/netdoctor/healthy_intervals.json      --output release/dataset/windows_0.2.csv
   ```
3. Read the warnings it prints. Chahd needs at least 3 sessions (5 preferred), each with healthy, packet loss and outage on all 3 links. One session on one link is a smoke test, not a dataset.

## 8. Fallback

Two levels, from least to most severe:

1. **The API restarts or is slow:** the dashboard shows *Service error* and keeps the last window. Restart it. The **Recorded real** tab replays saved captures with the model.
2. **The API or the machine is unavailable: offline replay.** Build it **before** the demo, with the real model, and keep the file on a USB stick and on the presenting machine:
   ```bash
   .venv/bin/python scripts/offline_replay.py --recordings <recordings folder> --model /path/to/netdoctor_model.joblib --out replay.html
   ```
   Open `replay.html` in any browser. It needs no server, model, network or lab. It is the dashboard with the recorded windows and the answers the model gave, computed once when the file was built. A banner says it is an offline replay and names the model; only the *Recorded real* mode exists, and a window it has no answer for gets an error, never an invented state. Make the recordings from a dataset with `scripts/csv_to_recordings.py`, or use the collector's own recordings folder.

Either way, say which one you are showing. An evidence pack (`scripts/evidence_pack.py`) holds the exact requests and responses, for the record.

## 9. Teardown

Ctrl+C the API and the collector, then `sudo containerlab destroy -t lab/topology.clab.yml`.

## Sign-off

- [ ] Saad: timestamps and freshness are right.
- [ ] Chahd: the bundle and its checksum match, and the answers match her standalone model.
- [ ] Imrane: the live display and the fallback are acceptable.
- [ ] Everyone: what differed from this page is written down.

## When something looks wrong

| You see | Likely cause | Check |
| --- | --- | --- |
| *Waiting for data* | The collector has not written a window yet, or the API was started with another `NETDOCTOR_LIVE_PATH` | Wait 40 s. `ls -l` the live file. The API reads its paths once at start, so restart it after changing them. |
| *Live source unavailable* | A completed line is invalid, run IDs mixed, timestamps not increasing, or a window ends in the future | `scripts/check_windows.py FILE --live` names the line. Compare `date -u` on the VM. |
| STALE in red | No new window for more than 20 s after the last one ended | Is the collector running? In normal operation the age stays between 8 s and about 18 s, so the margin is thin. A single slow cycle can trip it. Report it. |
| *Model abstained* | Fewer than 20 end-to-end probes, or a required measurement is `null`. A downed link's loss is allowed to be `null` (its neighbor is 0), anything else is a gap | The reasons are on screen. Null neighbor state points at the `vtysh` JSON shape. |
| `rule_baseline` badge | No bundle was found | `/v1/health` shows the reason. Pass `--model`. |
| Healthy during a real fault | The window has not filled yet, or the model misses it | Wait one window. Keep the case: it is a finding, not something to hide. |
| *Packet loss* at the start of a link outage | OSPF has not declared the neighbor dead yet (dead interval about 40 s) | Compare `neighbor_up` in the windows with `show ip ospf neighbor` on R1. Expected, see step 4. |
| A feature is rejected as out of range | A real value exceeds the API's bounds | The error names the field and value. Raise it with Saad and me. Never clip it in the collector. |
| Windows look right but labels are missing | By design | Labels come only from Hiba's accepted manifests, joined offline by `scripts/export_dataset.py`. |

## What this run does and does not prove

It shows the chain works on one topology with the faults above. A good run is **not** a measured accuracy: for that, Chahd needs several independent sessions with verified labels, a frozen split and a held-out evaluation. Say "worked in this run", never "is accurate".
