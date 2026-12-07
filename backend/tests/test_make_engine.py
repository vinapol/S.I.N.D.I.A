"""Cibles Make ENGINE/COMPOSE : dry-run (make -n) + bash -n des scripts."""

from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
SCRIPTS = ROOT / "scripts"


def _make_n(*args: str) -> str:
    proc = subprocess.run(
        ["make", "-n", *args],
        cwd=ROOT,
        check=True,
        capture_output=True,
        text=True,
    )
    return proc.stdout + proc.stderr


def test_make_n_up_compose_podman():
    out = _make_n("up", "COMPOSE=podman compose")
    assert "podman compose up -d" in out
    assert "docker compose up" not in out


def test_make_n_reset_db_engine_podman():
    out = _make_n("reset-db", "ENGINE=podman")
    assert "podman compose stop postgres" in out
    assert "podman volume ls" in out
    assert "podman volume rm" in out
    assert "docker volume" not in out
    assert "docker compose" not in out


@pytest.mark.skipif(not shutil.which("docker"), reason="docker absent du PATH")
def test_make_n_default_prefers_docker():
    out = _make_n("reset-db")
    assert "docker compose stop postgres" in out
    assert "docker volume ls" in out
    assert "podman volume" not in out


@pytest.mark.parametrize(
    "script",
    ("stack-status.sh", "docker-up-check.sh"),
)
def test_bash_n_scripts(script: str):
    path = SCRIPTS / script
    assert path.is_file(), path
    proc = subprocess.run(
        ["bash", "-n", str(path)],
        check=False,
        capture_output=True,
        text=True,
    )
    assert proc.returncode == 0, proc.stderr
