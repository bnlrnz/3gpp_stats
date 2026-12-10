from __future__ import annotations

from pathlib import Path

import pytest

from gpp_stats import config
from gpp_stats.db import connect
from gpp_stats.ingest import normalize


@pytest.fixture(scope="session")
def ingested_db(tmp_path_factory):
    # Needs the login-gated portal cache; skip (don't error) on a fresh
    # checkout where it has not been fetched yet.
    if not (Path(config.DEFAULT_RAW_DIR) / "meetings.json").exists():
        pytest.skip(f"portal cache not fetched under {config.DEFAULT_RAW_DIR}")
    path = tmp_path_factory.mktemp("db") / "shared.sqlite"
    normalize.run(Path(config.DEFAULT_RAW_DIR), path)
    con = connect(path)
    yield con
    con.close()
