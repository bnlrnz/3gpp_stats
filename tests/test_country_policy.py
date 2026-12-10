from __future__ import annotations

import pytest

from gpp_stats.resolve.ownership import resolve_v1


@pytest.mark.parametrize("name,bucket", [
    ("MediaTek", "Taiwan"),
    ("Acer", "Taiwan"),
    ("Chunghwa Telecom", "Taiwan"),
    ("Taiwan Mobile", "Taiwan"),
    ("CKH", "China"),
    ("Hong Kong Applied Science and Technology Research Institute", "China"),
    ("Huawei Technologies Co., Ltd.", "China"),
    ("Samsung Electronics", "Korea (Republic of)"),
    ("SK Telecom", "Korea (Republic of)"),
    ("Ericsson LM", "Sweden"),
    ("Nokia Germany", "Finland"),
])
def test_owner_bucket(name, bucket):
    res = resolve_v1(name, None)
    assert res.owner_country == bucket, (name, res)


def test_taiwan_is_not_china():
    assert resolve_v1("MediaTek", "TAIWAN").owner_country == "Taiwan"
    assert resolve_v1("Huawei Technologies France", "FRANCE").owner_country == "China"


def test_hong_kong_is_china():
    assert resolve_v1("Hong Kong Telecom", "HONG KONG").owner_country == "China"


def test_registration_kept_separate():
    res = resolve_v1("Huawei Technologies France", "FRANCE")
    assert res.owner_country == "China"
    assert res.registration_country == "France"


def test_unresolved_is_not_guessed():
    res = resolve_v1("Some Brand New Startup", "MARS")
    assert res.owner_country is None
    assert res.method == "unresolved"
    assert res.registration_country == "MARS"
