"""Tests for gpp_stats.resolve.source_bridge."""

import pytest

from gpp_stats.resolve.source_bridge import (
    classify_part,
    company_key,
    resolve_sources,
    split_sources,
)


# --- split_sources -------------------------------------------------------

@pytest.mark.parametrize("raw,expected", [
    ("Huawei, HiSilicon", ["Huawei", "HiSilicon"]),
    ("Nokia, Nokia Shanghai Bell", ["Nokia", "Nokia Shanghai Bell"]),
    ("BSI (DE), Deutsche Telekom", ["BSI (DE)", "Deutsche Telekom"]),
    ("Huawei; HiSilicon", ["Huawei", "HiSilicon"]),
    ("Huawei;HiSilicon; ZTE", ["Huawei", "HiSilicon", "ZTE"]),
    # Legal-suffix commas are not separators.
    ("vivo Mobile Communication Co., Ltd.",
     ["vivo Mobile Communication Co., Ltd."]),
    ("Qualcomm Incorporated", ["Qualcomm Incorporated"]),
    ("Some Corp., Inc.", ["Some Corp., Inc."]),
    ("Acme GmbH", ["Acme GmbH"]),
    ("Foo Ltd., Bar Inc.", ["Foo Ltd.", "Bar Inc."]),
    ("Huawei", ["Huawei"]),
    ("", []),
    ("   ", []),
    (None, []),
])
def test_split_sources(raw, expected):
    assert split_sources(raw) == expected


# --- classify_part / resolve_sources ------------------------------------

def test_huawei_hisilicon_two_china_companies():
    infos = resolve_sources("Huawei, HiSilicon")
    assert [i.raw for i in infos] == ["Huawei", "HiSilicon"]
    assert all(i.kind == "company" for i in infos)
    assert all(i.country == "China" for i in infos)
    assert [i.weight for i in infos] == [0.5, 0.5]
    assert infos[1].canonical == "HiSilicon"


def test_single_part_weight_is_one():
    (info,) = resolve_sources("Huawei")
    assert info.weight == 1.0
    assert info.country == "China"
    assert info.method == "seed"


@pytest.mark.parametrize("raw", [
    "BSI",
    "BSI(DE)",
    "BSI (DE)",
    "BSI (Germany)",
    "Federal Office for Information Security (BSI)",
])
def test_bsi_variants_are_german_companies(raw):
    info = classify_part(raw)
    assert info.kind == "company"
    assert info.country == "Germany"


def test_bsi_de_and_deutsche_telekom_both_germany():
    infos = resolve_sources("BSI (DE), Deutsche Telekom")
    assert [i.country for i in infos] == ["Germany", "Germany"]
    assert all(i.kind == "company" for i in infos)


def test_deutsche_telekom_germany():
    info = classify_part("Deutsche Telekom")
    assert info.kind == "company"
    assert info.country == "Germany"


def test_telekom_deutschland_germany():
    info = classify_part("Telekom Deutschland GmbH")
    assert info.kind == "company"
    assert info.country == "Germany"


def test_iit_bombay_india():
    info = classify_part("IIT Bombay")
    assert info.kind == "company"
    assert info.country == "India"


@pytest.mark.parametrize("raw,country", [
    ("MITRE", "United States"),
    ("MITRE Corporation", "United States"),
    ("NCSC", "United Kingdom"),
])
def test_new_seed_entries(raw, country):
    info = classify_part(raw)
    assert info.kind == "company"
    assert info.country == country


@pytest.mark.parametrize("raw", [
    "SA WG3 Chair",
    "WG Chair",
    "SA3",
    "RAN2",
    "CT1",
    "TSG SA",
    "Vice-Chair",
    "Secretary",
])
def test_functional_roles_are_institutions(raw):
    info = classify_part(raw)
    assert info.kind == "institution"
    assert info.country is None
    assert info.method == "institution"


@pytest.mark.parametrize("raw", [
    "MCC",
    "Mobile Competence Centre",
    "ETSI",
    "GSMA",
    "ITU-T",
    "3GPP",
])
def test_known_sdons_are_institutions(raw):
    info = classify_part(raw)
    assert info.kind == "institution"
    assert info.country is None


def test_mcc_and_sa_wg3_chair_institutional_country_none():
    for raw in ("MCC", "SA WG3 Chair"):
        info = classify_part(raw)
        assert info.kind == "institution"
        assert info.country is None


def test_legal_comma_company_classifies():
    info = classify_part("vivo Mobile Communication Co., Ltd.")
    assert info.kind == "company"
    assert info.country == "China"


def test_resolve_sources_empty():
    assert resolve_sources("") == []
    assert resolve_sources(None) == []


def test_classify_empty_part():
    info = classify_part("")
    assert info.country is None
    assert info.method == "unresolved"


# --- company_key ----------------------------------------------------------

def test_company_key_huawei_hisilicon_separate_entities():
    parts = split_sources("Huawei, HiSilicon")
    assert [company_key(p) for p in parts] == ["huawei", "hisilicon"]


def test_company_key_huawei_variants():
    assert company_key("HUAWEI TECHNOLOGIES Co. Ltd.") == company_key("Huawei")
    assert company_key("Huawei") == "huawei"
    assert company_key("HiSilicon") == "hisilicon"


def test_company_key_ericsson_variants():
    assert company_key("Ericsson LM") == "ericsson"
    assert company_key("Ericsson") == "ericsson"
    assert company_key("Oy LM Ericsson AB") == "ericsson"
    assert company_key("LM Ericsson") == "ericsson"


def test_company_key_nokia_variants():
    assert company_key("Nokia Germany") == company_key("Nokia") == "nokia"


def test_company_key_bsi_variants():
    assert company_key("BSI (DE)") == "bsi"
    assert company_key("BSI") == "bsi"
    assert company_key("BSI(DE)") == "bsi"
    assert company_key("BSI (Germany)") == "bsi"
    assert (
        company_key("Federal Office for Information Security (BSI)")
        == company_key("BSI (DE)")
        == company_key("BSI")
    )


def test_company_key_unknown_falls_back_to_base_name():
    assert company_key("Acme Widgets Technologies") == "acme widgets"
    assert company_key("") == ""


def test_company_key_matches_source_and_portal_styles():
    # TDoc Source style vs portal attendance style for the same company.
    assert company_key("HUAWEI TECHNOLOGIES Co. Ltd.") == company_key("Huawei")
    assert company_key("Oy LM Ericsson AB") == company_key("Ericsson LM")
    assert company_key("Nokia Germany") == company_key("Nokia")


def test_split_sources_geographic_fragment_merges():
    assert split_sources("InterDigital, Europe, Ltd., LG Electronics") == [
        "InterDigital, Europe, Ltd.", "LG Electronics"]


def test_split_sources_bracket_annotations():
    assert split_sources("Ericsson [was: Ericsson, Nokia], BSI (DE)") == [
        "Ericsson", "BSI (DE)"]
    assert split_sources("[OPPO, CATT], vivo") == ["OPPO", "CATT", "vivo"]


def test_split_sources_rapporteur_unwrapped():
    assert split_sources("Rapporteur (Orange), Nokia") == ["Orange", "Nokia"]
    assert split_sources("Motorola Mobility [Rapporteur], Ericsson") == [
        "Motorola Mobility", "Ericsson"]


def test_tdoc_number_source_is_institution():
    assert classify_part("C4-224418").kind == "institution"
    assert classify_part("S2-2306210").kind == "institution"
    assert classify_part("not treated").kind == "institution"
    assert classify_part("SA3-LI").kind == "institution"
    assert classify_part("IETF").kind == "institution"


def test_company_key_classification_pass_aliases():
    assert company_key("China Telecommunications") == company_key("China Telecom") == "china telecom"
    assert company_key("China Telecomunication Corp.") == "china telecom"
    assert company_key("DOCOMO Communications Lab.") == "ntt docomo"
    assert company_key("DoCoMo") == "ntt docomo"
    assert company_key("PML") == "purple mountain laboratories"
    assert company_key("Home Offi") == "home office"
    assert company_key("TIM") == company_key("Telecom Italia Mobile") == "telecom italia"


def test_classification_pass_countries():
    assert resolve_sources("Vaan Megam")[0].country == "India"
    assert resolve_sources("Montsecure GmbH")[0].country == "Germany"
    assert resolve_sources("NDRE")[0].country == "Norway"
    assert resolve_sources("ST Engineering iDirect")[0].country == "United States"
    assert resolve_sources("ISSDU")[0].country == "Taiwan"
    assert resolve_sources("Novamint")[0].country == "United Kingdom"
    assert resolve_sources("PML")[0].country == "China"
    assert resolve_sources("BMWE")[0].country == "Germany"
    assert resolve_sources("Federated Telecoms Hub")[0].country == "United Kingdom"
    assert resolve_sources("CMCC")[0].country == "China"


def test_radix_is_montsecure():
    assert company_key("Radix Security") == company_key("Montsecure")
    assert company_key("Radix") == "montsecure"
    assert resolve_sources("Radix Security")[0].country == "Germany"
