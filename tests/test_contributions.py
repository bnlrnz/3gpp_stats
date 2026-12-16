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
    assert C.location_country("Vancouver") == "Canada"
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


def _neg_host_fixture():
    """3 Berlin + 2 Dallas F2F meetings, 1 online. China: 10% of non-US
    delegates in Berlin, only 5% in Dallas (10 of 200 non-US people)."""
    meetings, matched, people = [], {}, {}
    spec = ([("Berlin", {"China": 100, "Germany": 900})] * 3
            + [("Dallas", {"United States": 800, "China": 10, "Germany": 190})] * 2)
    for k, (city, counts) in enumerate(spec, start=1):
        label = f"SA3#{k}-{city}"
        meetings.append(C.MeetingMeta(label=label, date=f"2024-0{k}-01", number=k,
                                      adhoc=False, file="x.xlsx"))
        matched[label] = {"location": city, "online": 0, "type": "OR"}
        people[label] = counts
    label = "SA3#6-Online"
    meetings.append(C.MeetingMeta(label=label, date="2024-06-01", number=6,
                                  adhoc=False, file="x.xlsx"))
    matched[label] = {"location": "Online", "online": 1, "type": "OR"}
    people[label] = {"Germany": 1000}
    data = C.ContributionData(parts=[], meetings=meetings)
    att = {"by_meeting_people_country": people, "matched": matched}
    return data, att, matched


def _neg_rows(payload):
    return {(r["host_country"], r["delegate_country"]): r for r in payload["rows"]}


def test_negative_host_effect_sa3():
    data, att, matched = _neg_host_fixture()
    payload = C.negative_host_effect(data, att, matched)
    assert payload["coverage"]["meetings_used"] == 5
    assert payload["coverage"]["online"] == 1
    rows = _neg_rows(payload)
    us_china = rows[("United States", "China")]
    # Baseline (Berlin): China 300/3000 non-US = 10%; at Dallas 20/400 = 5%.
    assert us_china["eligible"] and us_china["actual_people"] == 20
    assert us_china["expected_people"] == 40.0
    assert us_china["presence_ratio"] == 0.5 and us_china["deficit_pp"] == -5.0
    assert us_china["n_hosted_meetings"] == 2 and us_china["n_baseline_meetings"] == 3
    # Host's own country is never an eligible cell.
    assert not rows[("United States", "United States")]["eligible"]
    assert "host_country" in rows[("United States", "United States")]["mask_reason"]
    # Germany has no eligible cell (its only baseline meetings are the 2
    # Dallas ones, and China is tiny there): dropped from the host rows.
    assert ("Germany", "China") not in rows
    assert "Germany" in payload["excluded_hosts"] and "Germany" not in payload["hosts"]


def test_negative_host_effect_all_groups(tmp_path):
    from gpp_stats.db import connect

    con = connect(tmp_path / "neg.sqlite")
    org_ids = {}
    for i, country in enumerate(("China", "Germany", "United States"), start=1):
        con.execute("INSERT INTO org VALUES (?, ?, 'member')", (i, f"{country}Co"))
        con.execute("INSERT INTO org_ownership (org_id, version, owner_country,"
                    " method, confidence, decided_at) VALUES (?, 1, ?, 'test', 1, '2024-01-01')",
                    (i, country))
        org_ids[country] = i
    person = 0

    def add_meeting(mid, city, online, counts, unconfirmed_china=0):
        con.execute("INSERT INTO meeting VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                    (mid, mid, "SA3", "SA3", "OR", f"SA3#{mid}", f"SA3#{mid}",
                     f"2024-0{mid}-01", None, city, online, None, 0, 0, None, 1.0))
        for country, n in counts.items():
            for _ in range(n):
                nonlocal_person[0] += 1
                con.execute("INSERT INTO attendance (person_id, meeting_id, hiring_org_id,"
                            " presence_type, presence_confirmed, resolution_version)"
                            " VALUES (?, ?, ?, 2, 1, 1)",
                            (nonlocal_person[0], mid, org_ids[country]))
        for _ in range(unconfirmed_china):
            nonlocal_person[0] += 1
            con.execute("INSERT INTO attendance (person_id, meeting_id, hiring_org_id,"
                        " presence_type, presence_confirmed, resolution_version)"
                        " VALUES (?, ?, ?, 2, 0, 1)",
                        (nonlocal_person[0], mid, org_ids["China"]))

    nonlocal_person = [0]
    for mid in (1, 2, 3):
        add_meeting(mid, "Berlin", 0, {"China": 100, "Germany": 900})
    for mid in (4, 5):
        # 500 registered-but-unconfirmed Chinese delegates must not count.
        add_meeting(mid, "Dallas", 0, {"United States": 800, "China": 10, "Germany": 190},
                    unconfirmed_china=500)
    add_meeting(6, "Berlin", 1, {"Germany": 50})        # online -> excluded
    add_meeting(7, "Atlantis", 0, {"Germany": 50})      # unknown location -> excluded
    con.commit()

    payload = C.negative_host_effect_all_groups(con)
    assert payload["coverage"]["meetings_used"] == 5
    assert payload["coverage"]["online"] == 1
    assert payload["coverage"]["unknown_location"] == 1
    us_china = _neg_rows(payload)[("United States", "China")]
    assert us_china["eligible"] and us_china["actual_people"] == 20
    assert us_china["presence_ratio"] == 0.5
    con.close()


def test_negative_host_effect_all_groups_by_year(tmp_path):
    from gpp_stats.db import connect

    con = connect(tmp_path / "neg_by_year.sqlite")
    org_ids = {}
    for i, country in enumerate(("China", "Germany", "United States"), start=1):
        con.execute("INSERT INTO org VALUES (?, ?, 'member')", (i, f"{country}Co"))
        con.execute("INSERT INTO org_ownership (org_id, version, owner_country,"
                    " method, confidence, decided_at) VALUES (?, 1, ?, 'test', 1, '2024-01-01')",
                    (i, country))
        org_ids[country] = i
    person = [0]

    def add_meeting(mid, date, city, online, counts):
        con.execute("INSERT INTO meeting VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                    (mid, mid, "SA3", "SA3", "OR", f"SA3#{mid}", f"SA3#{mid}",
                     date, None, city, online, None, 0, 0, None, 1.0))
        for country, n in counts.items():
            for _ in range(n):
                person[0] += 1
                con.execute("INSERT INTO attendance (person_id, meeting_id, hiring_org_id,"
                            " presence_type, presence_confirmed, resolution_version)"
                            " VALUES (?, ?, ?, 2, 1, 1)",
                            (person[0], mid, org_ids[country]))

    berlin = {"China": 100, "Germany": 900}
    dallas = {"United States": 800, "China": 10, "Germany": 190}
    for mid in (1, 2, 3):
        add_meeting(mid, f"2024-0{mid}-01", "Berlin", 0, berlin)
    for mid in (4, 5):
        add_meeting(mid, f"2024-0{mid}-01", "Dallas", 0, dallas)
    add_meeting(6, "2024-06-01", "Atlantis", 0, {"Germany": 50})   # unknown, 2024
    for mid in (7, 8, 9):
        add_meeting(mid, f"2025-0{mid - 6}-01", "Berlin", 0, berlin)
    for mid in (10, 11):
        add_meeting(mid, f"2025-0{mid - 6}-01", "Dallas", 0, dallas)
    add_meeting(12, "2025-06-01", "Berlin", 1, {"Germany": 50})    # online, 2025
    con.commit()

    # Pooled overall (default) is unchanged in scope: both years together.
    overall = C.negative_host_effect_all_groups(con)
    assert overall["year"] is None
    assert overall["coverage"] == {"meetings_total": 12, "meetings_used": 10,
                                    "online": 1, "unknown_location": 1, "no_f2f": 0}
    us_china = _neg_rows(overall)[("United States", "China")]
    assert us_china["eligible"] and us_china["actual_people"] == 40
    assert us_china["presence_ratio"] == 0.5

    # Per-year payloads pool within their year alone, coverage included.
    by_year = C.negative_host_effect_all_groups_by_year(con)
    assert sorted(by_year) == [2024, 2025]
    for year, excluded in ((2024, {"online": 0, "unknown_location": 1}),
                           (2025, {"online": 1, "unknown_location": 0})):
        payload = by_year[year]
        assert payload["year"] == year
        assert payload["coverage"]["meetings_total"] == 6
        assert payload["coverage"]["meetings_used"] == 5
        for key, value in excluded.items():
            assert payload["coverage"][key] == value, (year, key)
        row = _neg_rows(payload)[("United States", "China")]
        assert row["eligible"] and row["actual_people"] == 20
        assert row["expected_people"] == 40.0 and row["presence_ratio"] == 0.5

    # Single-year selection and the combined one-pass helper agree.
    only_2025 = C.negative_host_effect_all_groups(con, year=2025)
    assert only_2025["year"] == 2025 and only_2025["coverage"]["meetings_used"] == 5
    combined, combined_by_year = C.negative_host_effect_all_groups_with_by_year(con)
    assert combined["coverage"]["meetings_used"] == 10
    assert sorted(combined_by_year) == [2024, 2025]
    con.close()


def test_negative_host_effect_chart_sidecars(tmp_path):
    import csv as _csv

    from gpp_stats.render.contributions import (
        negative_host_effect_all_by_year_charts, negative_host_effect_all_chart,
        negative_host_effect_all_year_chart, negative_host_effect_chart)

    data, att, matched = _neg_host_fixture()
    out = negative_host_effect_chart(data, att, tmp_path)
    assert out == tmp_path / "negative_host_effect.png" and out.exists()
    lines = out.with_suffix(".txt").read_text().splitlines()
    assert "# chart_class: negative_host_effect" in lines
    assert "# presence: confirmed_f2f" in lines
    rows = {(r["host_country"], r["delegate_country"]): r
            for r in _csv.DictReader(lines[lines.index("# ---") + 1:])}
    assert rows[("United States", "China")]["presence_ratio"] == "0.5"
    assert rows[("United States", "China")]["eligible"] == "True"
    assert rows[("United States", "United States")]["presence_ratio"] == ""

    payload = C.negative_host_effect(data, att, matched)
    out_all = negative_host_effect_all_chart(payload, tmp_path)
    assert out_all == tmp_path / "negative_host_effect_all.png" and out_all.exists()
    lines = out_all.with_suffix(".txt").read_text().splitlines()
    assert "# chart_class: negative_host_effect_all" in lines
    assert "# year: " not in "".join(lines)

    # Additive per-year chart: new file/class, overall file untouched.
    out_year = negative_host_effect_all_year_chart(payload, 2024, tmp_path)
    assert out_year == tmp_path / "negative_host_effect_all_2024.png" and out_year.exists()
    lines = out_year.with_suffix(".txt").read_text().splitlines()
    assert "# chart_class: negative_host_effect_all_by_year" in lines
    assert "# year: 2024" in lines
    assert "# period: 2024-01-01..2024-12-31 (by meeting start date)" in lines
    assert out_all.exists()
    paths = negative_host_effect_all_by_year_charts({2025: payload, 2024: payload}, tmp_path)
    assert [p.name for p in paths] == ["negative_host_effect_all_2024.png",
                                       "negative_host_effect_all_2025.png"]


def test_negative_host_effect_major_countries_only():
    from collections import Counter

    # Malta is 0.2% of delegates (<2%, and beyond the top 10): excluded from
    # the columns entirely. The single Toronto meeting is the only
    # Canadian-hosted one and yields no eligible cell (China expected < 30,
    # and <2 hosted meetings): Canada is dropped from the host rows but
    # reported as excluded.
    fillers = ["France", "Japan", "Netherlands", "Australia",
               "Brazil", "Poland", "Norway", "Denmark"]
    meetings = []
    for k in range(3):
        people = Counter({"China": 100, "Germany": 900, "Malta": 2})
        people.update({c: 50 for c in fillers})
        meetings.append({"label": f"B{k}", "date": f"2024-0{k + 1}-01",
                         "host_country": "Germany", "people": people})
    for k in range(2):
        people = Counter({"United States": 800, "China": 10, "Germany": 190, "Malta": 2})
        people.update({c: 20 for c in fillers})
        meetings.append({"label": f"D{k}", "date": f"2024-0{k + 4}-01",
                         "host_country": "United States", "people": people})
    meetings.append({"label": "T0", "date": "2024-06-01", "host_country": "Canada",
                     "people": Counter({"Canada": 990, "China": 10})})
    payload = C._negative_host_effect_rows(meetings)
    assert "Malta" not in payload["delegate_countries"]
    assert "China" in payload["delegate_countries"]
    assert len(payload["delegate_countries"]) >= 10
    assert "Canada" not in payload["hosts"]
    assert "Canada" in payload["excluded_hosts"]
    assert all(r["host_country"] != "Canada" for r in payload["rows"])
    assert {r["delegate_country"] for r in payload["rows"]} == set(payload["delegate_countries"])


def test_negative_host_effect_keeps_ten_largest_delegate_countries():
    from collections import Counter

    # Ranks 9-10 are below the 2% share cut (~1.2% / ~0.6%) but must still be
    # shown (ten-largest guarantee); ranks 11-12 below 2% are excluded.
    big = {f"Big{i}": 100 for i in range(1, 9)}
    meetings = [{"label": f"M{k}", "date": f"2024-0{k + 1}-01", "host_country": "Germany",
                 "people": Counter({**big, "Rank9": 10, "Rank10": 5,
                                    "Rank11": 5, "Rank12": 5, "Germany": 5})}
                for k in range(3)]
    payload = C._negative_host_effect_rows(meetings)
    delegates = payload["delegate_countries"]
    assert "Rank9" in delegates and "Rank10" in delegates
    assert "Rank11" not in delegates and "Rank12" not in delegates
    assert len(delegates) == 10


def test_negative_host_effect_gov_columns():
    from collections import Counter

    # Same host/baseline structure as _neg_host_fixture, plus agency people.
    meetings = []
    for k in range(1, 4):
        meetings.append({
            "label": f"B{k}", "date": f"2024-0{k}-01", "host_country": "Germany",
            "people": Counter({"China": 100, "Germany": 900}),
            "gov_people": Counter({"US Gov": 10, "UK Gov": 15}),
        })
    for k in range(4, 6):
        meetings.append({
            "label": f"D{k}", "date": f"2024-0{k}-01", "host_country": "United States",
            "people": Counter({"United States": 800, "China": 10, "Germany": 190}),
            "gov_people": Counter({"US Gov": 1, "UK Gov": 3}),
        })

    payload = C._negative_host_effect_rows(meetings)
    delegates = payload["delegate_countries"]
    assert delegates[-2:] == ["US Gov", "UK Gov"]
    assert payload["gov_delegates"] == ["US Gov", "UK Gov"]
    rows = _neg_rows(payload)

    # UK Gov at US-hosted meetings: baseline 45/3000 = 1.5%, expected
    # 1.5% * 400 = 6.0 (<30 country cutoff, >=5 gov cutoff) -> eligible.
    uk = rows[("United States", "UK Gov")]
    assert uk["delegate_kind"] == "gov"
    assert uk["eligible"] and uk["expected_people"] == 6.0
    assert uk["actual_people"] == 6 and uk["presence_ratio"] == 1.0
    assert rows[("United States", "China")]["expected_people"] == 40.0

    # Gov's own home-host cell is the diagonal -> masked like the country.
    us_gov = rows[("United States", "US Gov")]
    assert not us_gov["eligible"]
    assert "host_country" in us_gov["mask_reason"]

    # Raising only the gov cutoff past the expected count masks gov cells
    # without touching country cells.
    tighter = _neg_rows(C._negative_host_effect_rows(meetings, min_expected_gov=7.0))
    assert not tighter[("United States", "UK Gov")]["eligible"]
    assert "small_expected" in tighter[("United States", "UK Gov")]["mask_reason"]
    assert tighter[("United States", "China")]["presence_ratio"] == 0.5

    # Gov overlays never change the country denominator or country ratios.
    plain = [{k: v for k, v in m.items() if k != "gov_people"} for m in meetings]
    plain_rows = _neg_rows(C._negative_host_effect_rows(plain))
    assert plain_rows[("United States", "China")] == rows[("United States", "China")]


def test_negative_host_effect_all_groups_gov_columns(tmp_path):
    from gpp_stats.db import connect

    con = connect(tmp_path / "neg_gov.sqlite")
    org_ids = {}
    for i, (name, country) in enumerate((
            ("ChinaCo", "China"), ("GermanyCo", "Germany"), ("USCo", "United States"),
            ("NCSC", "United Kingdom"), ("NIST", "United States")), start=1):
        con.execute("INSERT INTO org VALUES (?, ?, 'member')", (i, name))
        con.execute("INSERT INTO org_ownership (org_id, version, owner_country,"
                    " method, confidence, decided_at) VALUES (?, 1, ?, 'test', 1, '2024-01-01')",
                    (i, country))
        org_ids[name] = i
    person = [0]

    def add_meeting(mid, city, people_by_org):
        con.execute("INSERT INTO meeting VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                    (mid, mid, "SA3", "SA3", "OR", f"SA3#{mid}", f"SA3#{mid}",
                    f"2024-0{mid}-01", None, city, 0, None, 0, 0, None, 1.0))
        for org_name, n in people_by_org.items():
            for _ in range(n):
                person[0] += 1
                con.execute("INSERT INTO attendance (person_id, meeting_id, hiring_org_id,"
                            " presence_type, presence_confirmed, resolution_version)"
                            " VALUES (?, ?, ?, 2, 1, 1)",
                            (person[0], mid, org_ids[org_name]))

    for mid in (1, 2, 3):
        add_meeting(mid, "Berlin", {"ChinaCo": 100, "GermanyCo": 900,
                                    "NCSC": 15, "NIST": 5})
    for mid in (4, 5):
        add_meeting(mid, "Dallas", {"USCo": 800, "ChinaCo": 10, "GermanyCo": 190,
                                    "NCSC": 3, "NIST": 1})
    con.commit()

    # SA3 attendance_tables pathway exposes the same gov entity counts.
    att = C.attendance_tables(con, {"SA3#1-Berlin": {"meeting_id": 1}})
    assert att["by_meeting_gov_people"]["SA3#1-Berlin"]["UK Gov"] == 15
    assert att["by_meeting_gov_people"]["SA3#1-Berlin"]["US Gov"] == 5

    payload = C.negative_host_effect_all_groups(con)
    assert payload["gov_delegates"] == ["US Gov", "UK Gov"]
    rows = _neg_rows(payload)
    uk = rows[("United States", "UK Gov")]
    assert uk["eligible"] and uk["expected_people"] == 6.0 and uk["presence_ratio"] == 1.0
    us_gov = rows[("United States", "US Gov")]
    assert not us_gov["eligible"] and "host_country" in us_gov["mask_reason"]
    con.close()
