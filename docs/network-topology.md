# Proposed addressing and link inventory

Owner **Imrane**. Confirm the interface names against the topology YAML before the first deployment.

| Link ID | Subnet | Endpoint addresses |
| --- | --- | --- |
| `client-r1` | `10.10.1.0/24` | Client `10.10.1.10`, R1 `10.10.1.1` |
| `r1-r2` | `10.0.12.0/30` | R1 `10.0.12.1`, R2 `10.0.12.2` |
| `r2-r3` | `10.0.23.0/30` | R2 `10.0.23.1`, R3 `10.0.23.2` |
| `r1-r3` | `10.0.13.0/30` | R1 `10.0.13.1`, R3 `10.0.13.2` |
| `r3-server` | `10.10.3.0/24` | R3 `10.10.3.1`, server `10.10.3.10` |

Use the attached router as each endpoint’s gateway for lab traffic. Advertise endpoint LANs as passive OSPF networks. Keep management traffic separate from measured paths.
