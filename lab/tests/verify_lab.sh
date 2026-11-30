#!/usr/bin/env bash
set -euo pipefail

phase=${1:-baseline}
if (( $# > 1 )) || [[ $phase != baseline && $phase != failover ]]; then
    echo "Usage: $0 [baseline|failover]" >&2
    exit 2
fi

fail() {
    echo "FAIL: $*" >&2
    exit 1
}

node_exec() {
    local node=$1
    shift
    docker exec "clab-netdoctor-${node}" "$@"
}

neighbor() {
    local node=$1 peer=$2 interface=$3 expected=$4
    local output actual=not-full
    output=$(node_exec "$node" vtysh -c 'show ip ospf neighbor') ||
        fail "$node: could not read OSPF neighbors"
    if awk -v peer="$peer" -v iface="$interface" '
        $1 == peer && $3 ~ /^Full(\/|$)/ {
            for (i = 5; i <= NF; i++) {
                if ($i == iface || index($i, iface ":") == 1) found = 1
            }
        }
        END { exit !found }
    ' <<< "$output"; then
        actual=full
    fi
    [[ $actual == "$expected" ]] ||
        fail "$node: expected $peer on $interface to be $expected. Observed: $output"
    echo "PASS: $node peer $peer on $interface ($expected)"
}

next_hop() {
    local node=$1 destination=$2 gateway=$3 output
    output=$(node_exec "$node" ip -4 route get "$destination") ||
        fail "$node: could not look up $destination"
    awk -v gateway="$gateway" '
        { for (i = 1; i < NF; i++) if ($i == "via" && $(i+1) == gateway) found = 1 }
        END { exit !found }
    ' <<< "$output" || fail "$node: expected $destination via $gateway. Observed: $output"
    echo "PASS: $node routes to $destination via $gateway"
}

ping_endpoint() {
    local node=$1 destination=$2 output
    if ! output=$(node_exec "$node" env LC_ALL=C ping -n -c 5 -w 10 "$destination"); then
        fail "$node: ICMP to $destination failed. Observed: $output"
    fi
    printf '%s\n' "$output"
    awk '/packets transmitted/ && $1 == 5 && $4 == 5 { found = 1 }
         END { exit !found }' <<< "$output" ||
        fail "$node: expected five replies from $destination"
}

command -v docker >/dev/null || fail 'Docker CLI is required'
echo "Checking NetDoctor $phase"

neighbor r1 2.2.2.2 eth1 full
neighbor r2 1.1.1.1 eth1 full
neighbor r2 3.3.3.3 eth2 full
neighbor r3 2.2.2.2 eth1 full

if [[ $phase == baseline ]]; then
    neighbor r1 3.3.3.3 eth2 full
    neighbor r3 1.1.1.1 eth2 full
    next_hop r1 10.10.3.10 10.0.13.2
    next_hop r3 10.10.1.10 10.0.13.1
else
    neighbor r1 3.3.3.3 eth2 not-full
    neighbor r3 1.1.1.1 eth2 not-full
    next_hop r1 10.10.3.10 10.0.12.2
    next_hop r3 10.10.1.10 10.0.23.1
    next_hop r2 10.10.3.10 10.0.23.2
    next_hop r2 10.10.1.10 10.0.12.1
fi

next_hop client 10.10.3.10 10.10.1.1
next_hop server 10.10.1.10 10.10.3.1
ping_endpoint client 10.10.3.10
ping_endpoint server 10.10.1.10
echo "PASS: NetDoctor $phase"
