from __future__ import annotations

from gpp_stats.analytics import series


def test_country_series_has_periods_and_groups(ingested_db):
    rows = series.country_series(ingested_db, grain="quarter")
    assert rows
    assert {"period", "group_code", "country", "n"} == set(rows[0])
    periods = {r["period"] for r in rows}
    assert any(p.endswith("-Q1") for p in periods)
    assert any(r["group_code"].startswith("RAN") for r in rows)


def test_hhi_is_bounded(ingested_db):
    rows = series.country_series(ingested_db, grain="quarter")
    hhi = series.hhi_by_group(rows)
    assert hhi
    assert all(0.0 <= r["hhi"] <= 1.0 for r in hhi)


def test_f2f_ratio_and_newcomers(ingested_db):
    ratios = series.f2f_ratio(ingested_db)
    assert ratios and all(r["ratio"] is None or 0 <= r["ratio"] <= 1 for r in ratios)
    new = series.newcomers(ingested_db)
    assert new and all(r["new_people"] >= 1 for r in new)


def test_org_churn_shape(ingested_db):
    rows = series.org_churn(ingested_db)
    assert rows
    assert {"person_id", "orgs", "movements"} <= set(rows[0])
    assert all(r["movements"] >= 1 for r in rows)
