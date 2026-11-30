# Lab testing

| Check | Evidence status |
| --- | --- |
| OSPF neighbors reached `Full` | Previously reported by the lab owner. Repeat on a fresh deployment to capture evidence for this revision. |
| Bidirectional client/server ICMP and expected next hops | Pending live verification. |
| R1–R3 link-down, alternate forwarding via R2, and restoration | Pending live verification. |
| Application traffic | Pending live verification. The server starts with `sleep infinity`. Start the service needed by the workload before testing it. |

## Baseline

Deploy as described in the [lab README](../README.md). From the repository root, run:

```sh
bash lab/tests/verify_lab.sh baseline
```

Expect each router to see the other two router IDs in `Full` state. R1 should route toward the server via `10.0.13.2`, and R3 toward the client via `10.0.13.1`. Each endpoint should use its local gateway. Five ICMP probes in each direction must succeed for the verifier to pass. On failure it exits nonzero and prints the observed command output where available.

## Failover and recovery

Run this on a dedicated lab instance after the baseline passes. The subshell restores both interfaces on exit, including after a failed check. If the check runs too early, repeat the procedure and wait longer before pressing Enter.

```bash
(
  set -e
  restore() {
    local failed=0
    docker exec clab-netdoctor-r1 ip link set dev eth2 up || failed=1
    docker exec clab-netdoctor-r3 ip link set dev eth2 up || failed=1
    return "$failed"
  }
  trap restore EXIT
  trap 'exit 130' INT
  trap 'exit 143' TERM

  docker exec clab-netdoctor-r1 ip link set dev eth2 down
  docker exec clab-netdoctor-r3 ip link set dev eth2 down
  read -r -p 'Press Enter after OSPF reconverges: '
  bash lab/tests/verify_lab.sh failover
)
```

The failover check expects both adjacencies to R2 to remain `Full`, the direct R1–R3 adjacency to lose `Full` state, and traffic to pass in both directions via R2. After restoration and reconvergence, rerun `bash lab/tests/verify_lab.sh baseline` and confirm the direct next hops and all three adjacencies return. If a restore command failed, rerun the corresponding `ip link set dev eth2 up` command before the final baseline. If Docker access requires elevated privileges, run this procedure from a shell with that access.

Record the Git revision, UTC timestamps, phase, script output and exit code. For convergence time or transient loss, collect a timestamped continuous ping across the down and up events. The verifier checks post-convergence state.
