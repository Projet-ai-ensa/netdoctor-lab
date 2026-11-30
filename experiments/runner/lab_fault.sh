#!/bin/sh
# Runs inside the selected lab router. The exit trap lives with the fault.
set -eu
fault=$1 iface=$2 seconds=$3 loss=$4

emit() {
    printf '%s %s\n' "$1" "$(date -u +%Y-%m-%dT%H:%M:%SZ)"
}

admin_up() {
    link=$(ip -o link show dev "$iface") || return 2
    flags=${link#*<}
    flags=${flags%%>*}
    case ",$flags," in *,UP,*) return 0 ;; *) return 1 ;; esac
}

show_qdisc() {
    tc qdisc show dev "$iface"
}

is_default_qdisc() {
    queues=$(show_qdisc) || return 1
    case "$queues" in 'qdisc noqueue 0: root '* | 'qdisc noqueue 0: root') ;; *) return 1 ;; esac
    [ "$(printf '%s\n' "$queues" | wc -l)" -eq 1 ]
}

own_qdisc() {
    queues=$(show_qdisc) || return 2
    printf '%s\n' "$queues" | grep -Eq '^qdisc netem d012: root( |$)'
}

# Only act on an up veth with a clean starting state.
if ! veth=$(ip -o link show dev "$iface" type veth) ||
    [ -z "$veth" ] || ! admin_up ||
    { [ "$fault" = packet_loss ] && ! is_default_qdisc; }; then
    emit preconditions_rejected
    exit 1
fi

attempted=0
restore() {
    result=$?
    trap - EXIT
    trap '' HUP INT TERM
    if [ "$attempted" -eq 0 ]; then
        exit "$result"
    fi
    emit restore_started
    if [ "$fault" = link_down ]; then
        ip link set dev "$iface" up && admin_up || exit 3
    else
        if own_qdisc; then
            tc qdisc del dev "$iface" root handle d012: || exit 3
        fi
        is_default_qdisc || exit 3
    fi
    emit restored
    exit "$result"
}
trap restore EXIT
trap 'exit 2' HUP INT TERM

emit injection_attempted
attempted=1
if [ "$fault" = link_down ]; then
    ip link set dev "$iface" down
    if admin_up; then
        exit 2
    else
        [ "$?" -eq 1 ]
    fi
else
    tc qdisc add dev "$iface" root handle d012: netem loss "${loss}%"
    queues=$(show_qdisc)
    printf '%s\n' "$queues" | awk -v loss="$loss" '
        $1 == "qdisc" && $2 == "netem" && $3 == "d012:" && $4 == "root" {
            for (i = 5; i < NF; i++) {
                if ($i == "loss" && $(i+1) + 0 == loss) matched = 1
            }
        }
        END { exit !matched }
    '
fi
emit fault_verified
sleep "$seconds"
emit hold_completed
