from __future__ import annotations

from pathlib import Path

import pytest

from gpp_stats import config
from gpp_stats.db import connect
from gpp_stats.ingest import normalize


@pytest.fixture(scope="session")
def ingested_db(tmp_path_factory):
    path = tmp_path_factory.mktemp("db") / "shared.sqlite"
    normalize.run(Path(config.DEFAULT_RAW_DIR), path)
    con = connect(path)
    yield con
    con.close()
