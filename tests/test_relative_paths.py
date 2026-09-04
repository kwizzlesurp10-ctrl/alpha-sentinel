"""Hardcoded /home/keef paths break Windows and Vercel; shipped modules must be relative."""

from __future__ import annotations

from pathlib import Path

import cost_monitor
import deploy
import error_monitor


ENGINEER = Path(__file__).resolve().parents[1] / "engineer"


def test_cost_log_lives_beside_module() -> None:
    assert cost_monitor.COST_LOG.parent == Path(cost_monitor.__file__).resolve().parent
    assert "keef" not in str(cost_monitor.COST_LOG).replace("\\", "/").lower()


def test_error_monitor_paths_are_relative_to_module() -> None:
    parent = Path(error_monitor.__file__).resolve().parent
    assert error_monitor.LOG_FILE.parent == parent
    assert error_monitor.REMEDIATION_LOG.parent == parent
    assert "keef" not in str(error_monitor.LOG_FILE).replace("\\", "/").lower()


def test_engineer_python_has_no_home_keef() -> None:
    offenders: list[str] = []
    for path in ENGINEER.glob("*.py"):
        text = path.read_text(encoding="utf-8")
        if "/home/keef" in text:
            offenders.append(path.name)
    assert offenders == []


def test_monitor_costs_writes_relative_log(monkeypatch) -> None:
    scratch = (
        Path(__file__).resolve().parents[1]
        / "engineer"
        / "_test_cost_log.md"
    )
    if scratch.exists():
        scratch.unlink()
    monkeypatch.setattr(cost_monitor, "COST_LOG", scratch)
    try:
        cost_monitor.monitor_costs()
        assert scratch.exists()
        assert scratch.read_text(encoding="utf-8").startswith("Usage tracked: $")
    finally:
        if scratch.exists():
            scratch.unlink()


def test_deploy_uses_repo_root_not_keef() -> None:
    source = Path(deploy.__file__).read_text(encoding="utf-8")
    assert "/home/keef" not in source
    assert "Path(__file__).resolve().parent.parent" in source
