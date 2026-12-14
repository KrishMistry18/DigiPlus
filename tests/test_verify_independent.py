"""Tests for independent CSV reference verification and non-zero failure exit code."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

from scripts import verify_independent


def test_verify_independent_returns_nonzero_on_mismatch(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """Any mismatch between reference and production metrics must exit with code 1."""
    ref_sample = {
        "raw_rows": 10,
        "clean_rows": 9,
        "duplicate_rows": 1,
        "total_bytes": 1000,
        "total_gb_rounded": 0.0,
        "reset_count": 0,
        "cell_incidents": 0,
        "site_incidents": 0,
        "planned_incidents": 0,
        "unplanned_incidents": 0,
        "valid_prb": 9,
        "null_prb": 0,
        "mean_prb_rounded": 25.0,
        "sleeping_cells_csv": "",
        "vendor_scale": {"ALPHA": 1.0},
    }
    prod_mismatch = dict(ref_sample)
    prod_mismatch["unplanned_incidents"] = 2  # Force mismatch on A3

    monkeypatch.setattr(
        verify_independent,
        "compute_independent_reference",
        lambda **_: ref_sample,
    )
    monkeypatch.setattr(
        verify_independent,
        "fetch_production_analytics",
        lambda _: prod_mismatch,
    )
    monkeypatch.setattr(
        sys,
        "argv",
        ["verify_independent.py", "--db-path", str(tmp_path / "dummy.db")],
    )

    rc = verify_independent.main()
    captured = capsys.readouterr()

    assert rc == 1
    assert "[FAIL] A3 (Unplanned incidents)" in captured.out
    assert "Overall Verification: FAIL" in captured.out


def test_verify_independent_returns_zero_when_all_match(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """Matching metrics across all checks must exit with code 0."""
    sample = {
        "raw_rows": 10,
        "clean_rows": 9,
        "duplicate_rows": 1,
        "total_bytes": 1000,
        "total_gb_rounded": 0.0,
        "reset_count": 0,
        "cell_incidents": 0,
        "site_incidents": 0,
        "planned_incidents": 0,
        "unplanned_incidents": 0,
        "valid_prb": 9,
        "null_prb": 0,
        "mean_prb_rounded": 25.0,
        "sleeping_cells_csv": "",
        "vendor_scale": {"ALPHA": 1.0},
    }

    monkeypatch.setattr(verify_independent, "compute_independent_reference", lambda **_: sample)
    monkeypatch.setattr(verify_independent, "fetch_production_analytics", lambda _: sample)
    monkeypatch.setattr(
        sys,
        "argv",
        ["verify_independent.py", "--db-path", str(tmp_path / "dummy.db")],
    )

    rc = verify_independent.main()
    captured = capsys.readouterr()

    assert rc == 0
    assert "Overall Verification: PASS" in captured.out

