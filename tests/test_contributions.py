from __future__ import annotations

from gpp_stats.analytics import contributions as C


def _part(doc_id=1, meeting="SA3#1-X", company="Huawei", country="China",
          weight=1.0, clean=True, outcome="positive", typ="pCR", spec="33.501",
          wis=("SCAS-1",), scas=True, **kw):
    d = {"doc_id": doc_id, "meeting": meeting, "number": 1, "date": "2024-01-01",
         "adhoc": False, "company": company, "company_key": company.lower(),
         "country": country, "weight": weight, "clean": clean,
         "outcome": outcome, "status": "approved", "type": typ,
         "spec": spec, "wis": list(wis), "scas": scas,
         "contact": "A", "contact_id": 1}
    d.update(kw)
    return d


def test_totals_split_one_over_n():
    parts = [_part(weight=0.5), _part(company="Ericsson", country="Sweden", weight=0.5)]
    rows = C.totals(parts, "country")
    assert {r["name"]: r["value"] for r in rows} == {"China": 0.5, "Sweden": 0.5}


def test_totals_excludes_unresolved_and_unclean():
    parts = [_part(country=None), _part(clean=False, weight=5)]
    assert C.totals(parts, "country") == []


def test_outcome_table_technical_only():
    parts = [_part(outcome="positive"), _part(doc_id=2, outcome="negative"),
             _part(doc_id=3, outcome="positive", typ="discussion")]
    rows = C.outcome_table(parts, "country")
    assert rows[0]["positive"] == 50.0 and rows[0]["negative"] == 50.0


def test_concentration_series():
    meta = C.MeetingMeta(label="SA3#1-X", date="2024-01-01", number=1, adhoc=False, file="x.xlsx")
    parts = [_part(weight=3), _part(doc_id=2, company="Nokia", country="Finland", weight=1)]
    rows = C.concentration_series(parts, [meta])
    assert rows[0]["country_hhi"] == 0.625  # (3/4)^2 + (1/4)^2
    assert rows[0]["docs"] == 4.0


def test_cooperation_pairs_uses_doc_id():
    data = C.ContributionData(parts=[
        _part(doc_id=1, weight=0.5),
        _part(doc_id=1, company="Ericsson", country="Sweden", weight=0.5),
        _part(doc_id=2),  # solo China doc
        _part(doc_id=3, company="Ericsson", country="Sweden"),
    ])
    rows = C.cooperation_pairs(data, "country")
    assert len(rows) == 1 and rows[0]["docs"] == 1


def test_portfolio_row_normalised():
    parts = [_part(spec="33.501"), _part(doc_id=2, spec="33.102")]
    rows, cols, _ = C.portfolio_table(parts, "country", "spec")
    assert set(cols) == {"33.501", "33.102"}
    assert rows[0]["33.501"] == 50.0


def test_location_country():
    assert C.location_country("Prague") == "Czechia"
    assert C.location_country("Online") is None
    assert C.location_country(None) is None


def test_host_effect():
    meta = C.MeetingMeta(label="SA3#129-Prague", date="2026-09-23", number=129, adhoc=False, file="x.xlsx")
    data = C.ContributionData(
        parts=[_part(meeting="SA3#129-Prague", company="Ericsson", country="Sweden"),
               _part(doc_id=2, meeting="SA3#129-Prague", company="Acme", country="Czechia")],
        meetings=[meta])
    matched = {"SA3#129-Prague": {"location": "Prague", "online": 0, "type": "OR"}}
    rows = C.host_effect(data, matched)
    assert rows[0]["host_country"] == "Czechia"
    assert rows[0]["local_doc_share_pct"] == 50.0
    # No non-host meetings to baseline against.
    assert rows[0]["baseline_nonhost_share_pct"] is None
    assert rows[0]["excess_pp"] is None and rows[0]["lift_ratio"] is None
    assert rows[0]["n_baseline_meetings"] == 0


def _host_fixture(czech_weights_berlin=(1, 1, 1)):
    """3 Berlin meetings (Czechia 1 vs Sweden 9 unless overridden), then Prague."""
    parts, meetings, matched, doc = [], [], {}, 0
    for k, w in enumerate(czech_weights_berlin, start=1):
        label = f"SA3#{k}-Berlin"
        meetings.append(C.MeetingMeta(label=label, date=f"2024-0{k}-01", number=k, adhoc=False, file="x.xlsx"))
        matched[label] = {"location": "Berlin", "online": 0, "type": "OR"}
        for country, weight in (("Czechia", w), ("Sweden", 10 - w)):
            doc += 1
            parts.append(_part(doc_id=doc, meeting=label, company=f"Co{country}",
                               country=country, weight=float(weight)))
    label = f"SA3#{len(meetings) + 1}-Prague"
    meetings.append(C.MeetingMeta(label=label, date="2024-12-01", number=len(meetings) + 1,
                                  adhoc=False, file="x.xlsx"))
    matched[label] = {"location": "Prague", "online": 0, "type": "OR"}
    for country, weight in (("Czechia", 5), ("Sweden", 5)):
        doc += 1
        parts.append(_part(doc_id=doc, meeting=label, company=f"Co{country}",
                           country=country, weight=float(weight)))
    return C.ContributionData(parts=parts, meetings=meetings), matched


def test_host_effect_nonhost_baseline():
    data, matched = _host_fixture()
    rows = {r["meeting"]: r for r in C.host_effect(data, matched)}
    prague = rows["SA3#4-Prague"]
    # Czechia's pooled share in the 3 Berlin meetings is 3/30 = 10% vs 50%
    # at home: excess +40pp, lift 5x.
    assert prague["local_doc_share_pct"] == 50.0
    assert prague["baseline_nonhost_share_pct"] == 10.0
    assert prague["excess_pp"] == 40.0
    assert prague["lift_ratio"] == 5.0
    assert prague["n_baseline_meetings"] == 3
    # Germany's only non-host meeting is Prague (<3), so no baseline.
    berlin = rows["SA3#1-Berlin"]
    assert berlin["baseline_nonhost_share_pct"] is None
    assert berlin["n_baseline_meetings"] == 1


def test_host_effect_baseline_is_era_matched():
    # Czechia was 90% in the two oldest Berlin meetings, 10% in the 8 nearest
    # to Prague. The baseline must use only the nearest 8 (= 10%).
    data, matched = _host_fixture(czech_weights_berlin=(9, 9) + (1,) * 8)
    rows = {r["meeting"]: r for r in C.host_effect(data, matched)}
    prague = rows["SA3#11-Prague"]
    assert prague["baseline_nonhost_share_pct"] == 10.0
    assert prague["n_baseline_meetings"] == 8


def test_host_effect_chart_sidecar(tmp_path):
    import csv as _csv

    from gpp_stats.render.contributions import host_effect_chart

    data, matched = _host_fixture()
    out = host_effect_chart(data, {"matched": matched}, tmp_path)
    assert out == tmp_path / "host_effect.png" and out.exists()
    lines = out.with_suffix(".txt").read_text().splitlines()
    assert "# chart_class: host_effect" in lines
    rows = {r["meeting"]: r for r in _csv.DictReader(lines[lines.index("# ---") + 1:])}
    prague = rows["SA3#4-Prague"]
    assert prague["baseline_nonhost_share_pct"] == "10.0"
    assert prague["excess_pp"] == "40.0"
    assert prague["lift_ratio"] == "5.0"
    assert rows["SA3#1-Berlin"]["excess_pp"] == ""


def test_display_names_prefer_exact_then_base():
    parts = [
        _part(company="HiSilicon", company_key="hisilicon"),
        _part(doc_id=2, company="Huawei", company_key="huawei"),
        _part(doc_id=3, company="Qualcomm Incorporated", company_key="qualcomm"),
        _part(doc_id=4, company="Qualcomm", company_key="qualcomm"),
        _part(doc_id=5, company="Acme Widgets Technologies", company_key="acme widgets"),
    ]
    names = C.company_display_names(parts)
    assert names["huawei"] == "Huawei"
    assert names["hisilicon"] == "HiSilicon"
    # base_name(Qualcomm Incorporated) == qualcomm too, but the exact
    # normalised spelling wins the preference order.
    assert names["qualcomm"] == "Qualcomm"
    assert names["acme widgets"] == "Acme Widgets Technologies"


def test_rework_table():
    parts = [
        _part(company="Acme", company_key="acme", clean=True),
        _part(doc_id=2, company="Acme", company_key="acme", clean=False),
        _part(doc_id=3, company="Beta", company_key="beta", clean=True),
    ]
    rows = C.rework_table(parts, min_clean=0.5)
    by_key = {r["key"]: r for r in rows}
    assert by_key["acme"]["ratio"] == 1.0
    assert by_key["acme"]["clean"] == 1.0 and by_key["acme"]["revised"] == 1.0
    assert by_key["beta"]["ratio"] == 0.0


def test_lifecycle_series_threshold():
    m1 = C.MeetingMeta(label="M1", date="2026-01-01", number=1, adhoc=False, file="a.xlsx")
    m2 = C.MeetingMeta(label="M2", date="2026-02-01", number=2, adhoc=False, file="b.xlsx")
    parts = ([_part(meeting="M1", company="Acme", company_key="acme")] * 5
             + [_part(doc_id=9, meeting="M2", company="Beta", company_key="beta")] * 5
             + [_part(doc_id=20, meeting="M1", company="Tiny", company_key="tiny")])
    rows = C.lifecycle_series(parts, [m1, m2], min_docs=5.0)
    assert rows[0]["new_companies"] == 1 and rows[0]["departing_companies"] == 1
    assert rows[1]["new_companies"] == 1 and rows[1]["active_companies"] == 1
    assert rows[0]["eligible_companies"] == 2


def test_lift_nodes_forces_bsi():
    from collections import Counter

    from gpp_stats.render.contributions import _lift_nodes

    docs = Counter({f"c{i}": 100 - i for i in range(20)})
    docs["bsi"] = 50
    nodes = _lift_nodes(docs, 15, forced=("bsi",))
    assert len(nodes) == 16 and nodes[-1] == "bsi"
    # Already in top / absent: unchanged (no duplicate).
    wide = _lift_nodes(docs, 25, forced=("bsi",))
    assert len(wide) == 21 and wide.count("bsi") == 1
    assert "bsi" not in _lift_nodes(Counter({"a": 1}), 15, forced=("bsi",))


def test_country_leverage_zoom(tmp_path):
    import csv as _csv

    from gpp_stats.render.contributions import country_leverage

    # Contributions (of 100) and delegates (of 100) per country: two large
    # countries, one mid country above the zoom window on one axis, and a
    # near-origin cluster whose members overlap at full scale.
    contrib = {"China": 60, "United States": 20, "France": 8,
               "SmallA": 4, "SmallB": 3, "SmallC": 2, "Micro": 3}
    delegates = {"China": 58, "United States": 25, "France": 5,
                 "SmallA": 3, "SmallB": 4, "SmallC": 2, "Micro": 3}
    parts, doc = [], 0
    for country, n in contrib.items():
        for _ in range(n):
            doc += 1
            parts.append(_part(doc_id=doc, meeting="SA3#1-X",
                               company=f"Co{country}", country=country))
    data = C.ContributionData(parts=parts)
    att = {"by_meeting_people_country": {"SA3#1-X": delegates},
           "matched": {"SA3#1-X": {"location": "X"}}}
    out = country_leverage(data, att, tmp_path)
    assert out == tmp_path / "country_leverage.png" and out.exists()

    def _rows(png):
        lines = png.with_suffix(".txt").read_text().splitlines()
        head = dict(line[1:].strip().split(": ", 1) for line in lines[:lines.index("# ---")])
        return head, list(_csv.DictReader(lines[lines.index("# ---") + 1:]))

    header, rows = _rows(out)
    assert header["chart_class"] == "country_leverage"
    assert {r["country"] for r in rows} == set(contrib)

    zoom = tmp_path / "country_leverage_zoom.png"
    assert zoom.exists()
    zhead, zrows = _rows(zoom)
    assert zhead["chart_class"] == "country_leverage_zoom"
    assert zhead["zoom_max_share_pct"] == "5.0"
    assert {r["country"] for r in zrows} == {"SmallA", "SmallB", "SmallC", "Micro"}
    assert all(max(float(r["contribution_share_pct"]),
                   float(r["delegate_share_pct"])) <= 5.0 for r in zrows)


def test_cooperation_pairs_group_gov():
    parts = [
        _part(doc_id=1, company="NCSC", company_key="ncsc", country="United Kingdom"),
        _part(doc_id=1, company="BSI (DE)", company_key="bsi", country="Germany"),
        _part(doc_id=2, company="US NSA", company_key="us nsa", country="United States"),
        _part(doc_id=2, company="NIST", company_key="nist", country="United States"),
        _part(doc_id=2, company="BSI (DE)", company_key="bsi", country="Germany"),
    ]
    data = C.ContributionData(parts=parts, meetings=[])
    grouped = C.cooperation_pairs(data, "company", group_gov=True)
    keys = {r["a"] for r in grouped} | {r["b"] for r in grouped}
    assert keys == {"uk gov", "us gov", "bsi"}
    plain = C.cooperation_pairs(data, "company")
    plain_keys = {r["a"] for r in plain} | {r["b"] for r in plain}
    assert "uk gov" not in plain_keys and "ncsc" in plain_keys
