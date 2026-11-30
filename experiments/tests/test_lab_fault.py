import os
from pathlib import Path
import shutil
import subprocess

import pytest

SCRIPT = Path(__file__).resolve().parents[1] / "runner/lab_fault.sh"

# Use shell functions instead of touching interfaces, qdiscs, Docker or the host.
FAKE_TOOLS = r"""
up=1
queue=0
if [ "$TEST_CASE" = occupied ]; then queue=2; fi
ip() {
    if [ "$1" = -o ]; then
        if [ "$up" = 1 ]; then flags=BROADCAST,UP,LOWER_UP; else flags=BROADCAST; fi
        printf '3: eth2@if4: <%s> mtu 1500\n' "$flags"
    elif [ "$5" = down ]; then
        printf 'ip-down\n'
        up=0
    elif [ "$5" = up ]; then
        printf 'ip-up\n'
        up=1
    else
        return 1
    fi
}
tc() {
    case "$2" in
        show)
            case "$queue" in
                0) printf 'qdisc noqueue 0: root refcnt 2\n' ;;
                1) printf 'qdisc netem d012: root refcnt 2 limit 1000 loss 5%%\n' ;;
                2) printf 'qdisc fq_codel 12: root refcnt 2\n' ;;
            esac
            ;;
        add)
            printf 'tc-add\n'
            queue=1
            if [ "$TEST_CASE" = apply_fails ]; then return 1; fi
            ;;
        del)
            printf 'tc-del\n'
            if [ "$TEST_CASE" = restore_fails ]; then return 1; fi
            queue=0
            ;;
    esac
}
sleep() {
    case "$TEST_CASE" in
        interrupted) kill -TERM "$$" ;;
        hold_fails) return 1 ;;
    esac
}
"""


@pytest.mark.parametrize(("fault", "case", "code", "restore_action", "restored"), [
    ("link_down", "happy", 0, "ip-up", True),
    ("link_down", "interrupted", 2, "ip-up", True),
    ("packet_loss", "happy", 0, "tc-del", True),
    ("packet_loss", "hold_fails", 1, "tc-del", True),
    ("packet_loss", "apply_fails", 1, "tc-del", True),
    ("packet_loss", "restore_fails", 3, "tc-del", False),
    ("packet_loss", "occupied", 1, None, False),
])
def test_fault_transaction(fault, case, code, restore_action, restored):
    shell = os.environ.get("NETDOCTOR_TEST_SHELL") or shutil.which("sh")
    if not shell:
        pytest.skip("POSIX shell unavailable")
    script = SCRIPT.read_text(encoding="utf-8")
    response = subprocess.run(
        [shell, "-c", FAKE_TOOLS + "\n" + script, "test", fault, "eth2", "1", "5"],
        env={**os.environ, "TEST_CASE": case},
        capture_output=True, text=True, timeout=10,
    )
    assert response.returncode == code, response.stderr
    events = [line.split()[0] for line in response.stdout.splitlines()]
    assert ("restored" in events) == restored
    if restore_action:
        assert events.index("restore_started") < events.index(restore_action)
    else:
        assert events == ["preconditions_rejected"]
