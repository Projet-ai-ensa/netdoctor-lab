import csv
from pathlib import Path

from data.schema import ALL_COLUMNS, LINK_LABELS, SCHEMA_VERSION, STATES

FIXTURE = Path("data/fixtures/windows_sample.csv")


def rows():
    with FIXTURE.open(newline="") as f:
        return list(csv.DictReader(f))


def test_header_matches_schema():
    with FIXTURE.open(newline="") as f:
        assert next(csv.reader(f)) == ALL_COLUMNS


def test_schema_version_and_labels_are_valid():
    for r in rows():
        assert r["schema_version"] == SCHEMA_VERSION
        assert r["state"] in STATES
        assert r["link_id"] in LINK_LABELS


def test_healthy_rows_have_no_link():
    for r in rows():
        assert (r["state"] == "healthy") == (r["link_id"] == "none")


def test_dead_link_has_empty_rtt_not_zero():
    dead = [r for r in rows() if r["r1_r3_loss_pct"] == "100.0"]
    assert dead
    assert all(r["r1_r3_rtt_ms"] == "" for r in dead)