from __future__ import annotations

import csv

from gpp_stats import config
from gpp_stats.render import animate, network, pies, timeline
from gpp_stats.render.sidecar import CHART_DESCRIPTIONS, sidecar_path


def _read_sidecar(image_path):
    path = sidecar_path(image_path)
    assert path.exists()
    lines = path.read_text(encoding="utf-8").splitlines()
    # Flat '# key: value' header (aligned with gppstats.descriptions),
    # terminated by '# ---'; no timestamp, so sidecars are deterministic.
    assert "# ---" in lines
    assert not any(line.startswith("# generated_at:") for line in lines)
    header = {}
    body_start = lines.index("# ---") + 1
    for line in lines[:body_start - 1]:
        key, _, value = line[1:].strip().partition(":")
        header[key.strip()] = value.strip()
    settings = header
    rows = list(csv.DictReader(lines[body_start:]))
    return header, settings, rows


def test_every_chart_class_has_a_description():
    assert set(CHART_DESCRIPTIONS) == {
        "country_pie", "roles_pie", "country_timeline", "animated_pie",
        "group_bridges_heatmap", "org_lift_heatmap",
    }
    assert all(CHART_DESCRIPTIONS.values())


def test_timeline_sidecar(ingested_db, tmp_path):
    out = tmp_path / "timeline.png"
    timeline.make_timeline(ingested_db, out=out, grain="year", top=2, smooth=1)
    header, settings, rows = _read_sidecar(out)
    assert header["chart_class"] == "country_timeline"
    assert header["kind"] == "static_chart"
    assert header["image_file"] == "timeline.png"
    assert header["description"] == CHART_DESCRIPTIONS["country_timeline"]
    assert settings["grain"] == "year" and settings["top"] == "2"
    assert settings["smooth"] == "1" and settings["presence"] == "confirmed"
    assert rows and all(rows[0][k] for k in
                        ("period", "country", "share_pct", "total_attendees"))


def test_pies_sidecars(ingested_db, tmp_path):
    shares = pies.report(ingested_db, out=tmp_path / "pies.png")
    header, settings, rows = _read_sidecar(tmp_path / "pies.png")
    assert header["chart_class"] == "country_pie"
    assert settings["presence"] == "confirmed_f2f"
    assert sum(float(r["share_pct"]) for r in rows) == 100.0 or not rows
    assert [r["country"] for r in rows] == [config.display_name(k)
                                              for k, _ in shares.top(13).rows]

    pies.plot_roles(ingested_db, out=tmp_path / "roles.png")
    header, _, rows = _read_sidecar(tmp_path / "roles.png")
    assert header["chart_class"] == "roles_pie"
    assert {r["series"] for r in rows} == {"chair", "vice_chair"}


def test_animated_pie_sidecar(ingested_db, tmp_path):
    out = tmp_path / "countries.gif"
    animate.make_gif(ingested_db, out=out, grain="year", fps=2)
    header, settings, rows = _read_sidecar(out)
    assert header["chart_class"] == "animated_pie"
    assert header["kind"] == "animation_timeline"
    assert settings["grain"] == "year" and settings["fps"] == "2"
    assert rows and rows[0]["period"]


def test_network_sidecars(tmp_path):
    out = tmp_path / "group_bridges.png"
    network.group_heatmap(
        [{"group_a": "RAN1", "group_b": "RAN2", "people": 5,
          "people_a": 9, "people_b": 7}], out)
    header, _, rows = _read_sidecar(out)
    assert header["chart_class"] == "group_bridges_heatmap"
    assert rows[0]["people"] == "5"

    out = tmp_path / "org_lift.png"


def test_network_groups_alphabetical(tmp_path):
    bridges = [
        {"group_a": "SA2", "group_b": "SA3", "people": 50, "people_a": 60, "people_b": 55},
        {"group_a": "RAN1", "group_b": "SA2", "people": 40, "people_a": 45, "people_b": 60},
        {"group_a": "RAN1", "group_b": "RAN2", "people": 10, "people_a": 45, "people_b": 20},
        {"group_a": "CT4", "group_b": "SA3", "people": 5, "people_a": 8, "people_b": 55},
    ]
    out = tmp_path / "group_bridges.png"
    network.group_heatmap(bridges, out)
    header, _, rows = _read_sidecar(out)
    # Both axes use this same order: alphabetical, regardless of the
    # by-size ranking used to select the top max_groups.
    assert header["groups"] == "CT4; RAN1; RAN2; SA2; SA3"
    assert len(rows) == 4


def test_network_lift_sidecar(tmp_path):
    out = tmp_path / "org_lift.png"
    network.lift_heatmap([1, 2], ["OrgA", "OrgB"], {(1, 2): 1.7, (2, 1): 1.7},
                         out)
    header, _, rows = _read_sidecar(out)
    assert header["chart_class"] == "org_lift_heatmap"
    assert rows == [{"org_a": "OrgA", "org_b": "OrgB", "lift": "1.7"}]
