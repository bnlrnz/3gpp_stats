"""Portal credentials and data paths via environment (headless/sops use)."""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

from gpp_stats import cli
from gpp_stats.fetch.client import portal_password

ROOT = Path(__file__).resolve().parents[1]


def test_password_env_wins(monkeypatch):
    monkeypatch.setenv("GPPSTATS_PASSWORD", "from-env")
    assert portal_password("someone") == "from-env"


def test_user_defaults_to_env(monkeypatch):
    monkeypatch.setenv("GPPSTATS_USER", "env-user")
    args = cli.parser().parse_args(["fetch", "meetings"])
    assert args.user == "env-user"
    args = cli.parser().parse_args(["fetch", "meetings", "--user", "flag-user"])
    assert args.user == "flag-user"


def test_data_dir_env_override(tmp_path):
    env = {**os.environ, "GPPSTATS_DATA_DIR": str(tmp_path)}
    env.pop("GPPSTATS_RAW_DIR", None)
    env.pop("GPPSTATS_DB", None)
    code = (
        "from gpp_stats import config;"
        "print(config.DEFAULT_RAW_DIR); print(config.DEFAULT_DB)"
    )
    out = subprocess.run(
        [sys.executable, "-c", code], cwd=ROOT, env=env,
        capture_output=True, text=True, check=True,
    ).stdout.splitlines()
    assert out[0] == str(tmp_path / "cache")
    assert out[1] == str(tmp_path / "db" / "3gpp.sqlite")
