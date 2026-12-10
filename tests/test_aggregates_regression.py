from __future__ import annotations

import json
from collections import Counter
from pathlib import Path

import pytest

from gpp_stats import config
from gpp_stats.analytics.aggregates import UNRESOLVED, country_shares
from gpp_stats.db import connect
from gpp_stats.ingest import normalize
from gpp_stats.resolve.ownership import canonical_country, legacy_map

RAW = Path(config.DEFAULT_RAW_DIR)


@pytest.fixture(scope="module")
def db(tmp_path_factory):
    if not (RAW / "meetings.json").exists():
        pytest.skip(f"portal cache not fetched under {RAW}")
    path = tmp_path_factory.mktemp("db") / "test.sqlite"
    normalize.run(RAW, path)
    return connect(path)


def legacy_totals() -> Counter:
    """Independent replay of get_stats.py's counting, from the raw files."""
    mapped = legacy_map()
    counts: Counter = Counter()
    for path in RAW.glob("part_*.json"):
        for delegate in json.loads(path.read_text(encoding="utf-8")):
            hiring = delegate["HiringOrganisation"]
            org = hiring["ShortName"]
            portal = (hiring.get("Country") or {}).get("Name")
            country = canonical_country(mapped.get(org, portal)) or UNRESOLVED
            counts[country] += 1
    return counts


def test_v0_matches_legacy(db):
    shares = country_shares(db, version=0, presence="registered", include_cancelled=True)
    expected = legacy_totals()
    got = dict(shares.rows)
    assert shares.total == sum(expected.values())
    assert got == dict(expected)


def test_online_meetings_have_no_physical_attendance(db):
    n = db.execute("""
        SELECT COUNT(*) FROM attendance a JOIN meeting m
        ON m.meeting_id = a.meeting_id
        WHERE m.online = 1 AND a.presence_type = 2 AND a.presence_confirmed = 1
    """).fetchone()[0]
    assert n == 0


def test_confirmed_f2f_is_subset_of_registered(db):
    registered = country_shares(db, version=1, presence="registered")
    confirmed = country_shares(db, version=1, presence="confirmed_f2f")
    online = country_shares(db, version=1, presence="online")
    assert 0 < confirmed.total < registered.total
    assert 0 < online.total < registered.total


def test_unresolved_reported_not_guessed(db):
    shares = country_shares(db, version=1, presence="confirmed_f2f")
    assert shares.unresolved > 0
    assert any(k == "(unresolved)" for k, _ in shares.rows)
    assert 0 < shares.resolved_share < 1
