# NetDoctor network lab

The [Containerlab topology](topology.clab.yml) connects three FRRouting routers in an OSPF Area 0 triangle. A Linux client hangs off R1 and a Linux server hangs off R3. The routers advertise the endpoint LANs as passive networks. The endpoint startup commands install routes to the opposite LAN via their attached routers.

| Link ID | Interfaces and addresses |
| --- | --- |
| `r1_r2` | R1 `eth1 10.0.12.1/30` ↔ R2 `eth1 10.0.12.2/30` |
| `r1_r3` | R1 `eth2 10.0.13.1/30` ↔ R3 `eth2 10.0.13.2/30` |
| `r2_r3` | R2 `eth2 10.0.23.1/30` ↔ R3 `eth1 10.0.23.2/30` |
| `client_r1` | Client `eth1 10.10.1.10/24` ↔ R1 `eth3 10.10.1.1/24` |
| `r3_server` | R3 `eth3 10.10.3.1/24` ↔ server `eth1 10.10.3.10/24` |

The [versioned link inventory](links.json) defines the IDs and marks `r1_r3` as the fault target. Router startup configs are under [configs/](configs/). FRR uses the `containerlab-10.7.1` image tag. Endpoint containers use the moving `netshoot:latest` tag, so record their image ID or digest when comparing runs.

## Deploy and verify

Use a Linux host with Docker and a Containerlab release supporting the [native FRRouting kind](https://containerlab.dev/manual/kinds/frr/). The commands assume Bash and the default `clab-netdoctor-` container names. Use `sudo` for the verification command if your account needs it to access Docker.

From the repository root:

```sh
sudo containerlab deploy -t lab/topology.clab.yml
sudo containerlab inspect -t lab/topology.clab.yml
bash lab/tests/verify_lab.sh
```

Allow OSPF to converge before running the check. See the [test runbook](docs/TESTING.md) for expected results and failover steps, and the [integration notes](docs/INTEGRATION.md) for the handoff to experiments and telemetry.

When finished:

```sh
sudo containerlab destroy -t lab/topology.clab.yml
```
