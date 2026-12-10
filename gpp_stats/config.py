"""Paths and configuration loading."""

from __future__ import annotations

import os
from functools import lru_cache
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_CONFIG = ROOT / "config" / "labels.yaml"

# Data (portal cache, country DB) may live outside the code tree — e.g.
# when the code is a read-only Nix store path. GPPSTATS_DATA_DIR is the
# base directory; GPPSTATS_RAW_DIR / GPPSTATS_DB override individually.
DATA_DIR = Path(os.environ.get("GPPSTATS_DATA_DIR") or ROOT)

# cache/ is the historical name of the immutable raw snapshot directory.
DEFAULT_RAW_DIR = Path(
    os.environ.get("GPPSTATS_RAW_DIR")
    or (DATA_DIR / "raw" if (DATA_DIR / "raw").exists() else DATA_DIR / "cache")
)
DEFAULT_DB = Path(os.environ.get("GPPSTATS_DB") or DATA_DIR / "db" / "3gpp.sqlite")


@lru_cache(maxsize=1)
def labels(path: str | os.PathLike[str] | None = None) -> dict:
    path = Path(path) if path else DEFAULT_CONFIG
    with open(path, "r", encoding="utf-8") as f:
        return yaml.safe_load(f)


def display_name(country: str | None) -> str:
    if not country:
        return "unresolved"
    return labels().get("display_names", {}).get(country, country)


def meeting_weights() -> dict:
    return labels().get("meeting_weights", {})


def colors() -> dict:
    return labels().get("colors", {})
