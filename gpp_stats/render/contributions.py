"""Contribution charts (A/B/C/D/E/F/G/H/L, plus I/J/K) with same-stem .txt sidecars.

All counts come from ``analytics.contributions``; this module only draws.
Sidecar format matches ``gppstats.descriptions`` (commented CSV, no
timestamp) but is written locally so the chart classes stay self-contained.
"""

from __future__ import annotations

import csv
import io
from collections import Counter, defaultdict
from collections.abc import Iterable
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
from matplotlib.colors import LinearSegmentedColormap, TwoSlopeNorm
from PIL import Image

from .. import config
from ..analytics import contributions as C

DESCRIPTIONS = {
    "country_contributions": (
        "Bar chart of clean SA3 contributions by owner country (all sources, co-authored docs split 1/n, "
        "institutions excluded). Read: bar length = written input weight per country, i.e. who fills the "
        "SA3 agenda. Longer = more agenda influence through documents (not attendance). Caveat: unresolved "
        "companies and SDO/chair sources are excluded; see the sidecar for each country's share."
    ),
    "country_contributions_timeline": (
        "Animated cumulative bar chart of clean SA3 contributions by owner country, one frame per meeting. "
        "Read: bars only grow; the final frame is the all-time total. Watch for overtakes (rank changes), "
        "late surges and countries that plateau after early dominance. Category order/colours are fixed "
        "from the final totals so movement is comparable across frames."
    ),
    "country_leverage": (
        "Scatter of contribution share (y) vs confirmed face-to-face delegate share (x) by country, "
        "matched SA3 meetings only. Read: the dashed diagonal = voice proportional to presence. Above "
        "the diagonal a country punches above its physical weight (many docs per delegate); below it, "
        "presence-heavy but document-light. Distance from the diagonal, not just position, is the signal; "
        "small countries swing most, so treat tiny shares cautiously."
    ),
    "country_leverage_zoom": (
        "Zoomed variant of country_leverage, restricted to the countries clustered near the "
        "origin (both shares at or below the zoom limit in the sidecar settings) so their "
        "separation and labels are legible instead of overlapping. Read exactly as "
        "country_leverage — dashed diagonal = proportional voice, above it punches above "
        "weight — but only the small-share countries are shown; large countries outside the "
        "zoom window stay in country_leverage.png and are listed by the main chart's sidecar."
    ),
    "country_outcomes": (
        "100% stacked bars of outcome mix (positive/pending/negative) for clean technical contributions "
        "by country. Read: the green share = fraction of technically-submitted docs ending approved/agreed/"
        "merged/endorsed — a success-rate proxy, not volume (bar order is by volume). Long red = many "
        "withdrawn/not-pursued docs; long orange = undecided/unfinished business. Compare countries of "
        "similar volume; outcome also reflects topic contention, not only document quality."
    ),
    "company_outcomes": (
        "100% stacked bars of outcome mix (positive/pending/negative) for clean technical contributions "
        "by company. Read like country_outcomes: green share = success rate among technical docs, red = "
        "rejection/withdrawal, orange = pending. A company high in the list with a long green bar is both "
        "prolific and successful; a long orange bar points to contested or unfinished work items rather "
        "than outright failure."
    ),
    "contribution_concentration": (
        "Per-meeting concentration lines: HHI (top panel, 0-1) and top-5 share (bottom) of clean "
        "contributions by country and by company, plus grey attendance-country HHI. Read: HHI near 1 = "
        "one player dominates the meeting's input, near 0 = spread across many. Rising lines mean SA3 "
        "input is consolidating into fewer hands; a gap between contribution HHI and attendance HHI "
        "shows documents are more (or less) concentrated than the people in the room."
    ),
    "host_effect": (
        "Two panels per meeting. Top: host country's share of clean contributions, with a diamond marking "
        "that country's own share in the nearest meetings it did NOT host (its non-host baseline). Bottom: "
        "excess = local share minus that baseline, in percentage points (blue above zero, red below). "
        "Read the bottom panel for a home-team boost: a big country (e.g. China in Wuhan/Dalian) has a "
        "tall top bar even with no boost if its baseline diamond is just as high, while a small country "
        "can show a large excess from a modest-looking top bar. Meetings with unknown/online location are "
        "excluded, and rows with too few non-host meetings for a baseline are marked in the sidecar."
    ),
    "negative_host_effect": (
        "Heatmap of the negative host effect on confirmed face-to-face attendance: rows are host "
        "countries, columns are delegate countries. Each cell is the ratio of a delegate country's "
        "actual confirmed-F2F share at meetings hosted in that country to its own baseline share in "
        "the nearest meetings not hosted there (host-country delegates excluded from both "
        "denominators). 1.0 = baseline presence; cells well below 1 (deep in the red) mean that "
        "country's delegates are largely absent in person when the meeting is hosted there — "
        "consistent with visa/entry barriers for that country pair, though distance, cost and "
        "travel policy also contribute. Colours: red = fewer attendances than usual (ratio towards "
        "0), neutral near 1.0 = as usual, green = more than usual. Grey cells are insufficient "
        "data, cut off at fewer than 2 hosted meetings, fewer than 3 baseline meetings, or fewer "
        "than 30 baseline-expected people (see sidecar mask reasons); the diagonal is the host country "
        "itself (the positive host effect, see host_effect). Only major delegate countries are "
        "shown — at least the 10 largest by confirmed-F2F attendance always (e.g. China, US, UK, "
        "Germany, India, Korea, Sweden, Finland, Spain, Italy), beyond those only countries "
        "reaching 2% of all delegates — and hosts with no eligible cell are dropped — "
        "small countries would otherwise produce dramatic-looking ratios from a handful of people. "
        "Matched SA3 meetings only, confirmed F2F attendance only — online presence is not counted. "
        "The US Gov and UK Gov columns on the right are agency-based overlays (subsets of US/UK "
        "delegates, same non-host denominator and ratio scale); they use a lower expected-people "
        "cutoff (>=5 vs >=30) because those groups are small."
    ),
    "negative_host_effect_all": (
        "All-3GPP-groups variant of negative_host_effect: rows are host countries, columns are "
        "delegate countries, cells are confirmed-F2F presence ratios (actual share at meetings "
        "hosted in that country vs the country's baseline share in the nearest meetings not "
        "hosted there, host excluded from denominators) pooled over every 3GPP group in the portal "
        "DB, not just SA3. 1.0 = baseline; red cells well below 1 mean a country's delegates "
        "rarely appear in person in that host country, consistent with visa/entry barriers for "
        "that pair. Colours: red = fewer attendances than usual (ratio towards 0), neutral near "
        "1.0 = as usual, green = more than usual. Grey = insufficient data (cutoff: fewer than 2 "
        "hosted or 3 baseline meetings, or fewer than 30 baseline-expected people; at least the "
        "10 largest delegate countries always shown, other countries below 2% of all delegates "
        "excluded). Only "
        "meetings whose location maps to a known country are included (see sidecar coverage); "
        "confirmed F2F attendance only. The US Gov and UK Gov columns on the right are "
        "agency-based overlays (subsets of US/UK delegates, same non-host denominator and ratio "
        "scale) with a lower expected-people cutoff (>=5 vs >=30)."
    ),
    "negative_host_effect_all_by_year": (
        "Per-calendar-year variant of negative_host_effect_all: one heatmap per meeting start "
        "year, same confirmed-F2F presence-ratio definition and thresholds, but pooled only over "
        "meetings starting in that year (actual and baseline meetings alike; the year and period "
        "are in the title and sidecar settings, and coverage counts only that year's meetings). "
        "Read like negative_host_effect_all, but note the major delegate countries are selected "
        "within the year, so columns can differ between years, and sparse years/hosts fall grey "
        "more often. All years share one fixed colour scale (vmax 2.0, recorded in the sidecar) so "
        "colours are comparable across years. The pooled negative_host_effect_all chart over the "
        "complete period is generated unchanged alongside these files. US Gov / UK Gov overlay "
        "columns use the same lower expected-people cutoff (>=5 vs >=30) but are usually even "
        "sparser within a single year."
    ),
    "company_efficiency": (
        "Scatter per company: clean contributions (y, weighted 1/n) vs distinct confirmed face-to-face "
        "delegates summed per matched meeting (x); bubble size = meetings attended. Read: upper-left = "
        "high written output per delegate (small expert teams that punch above their presence); "
        "lower-right = large delegations with little per-capita output (presence without drafting). "
        "Large bubbles are regulars; small bubbles far up are one-meeting bursts. Matched SA3 meetings "
        "only — companies absent from the portal DB are missing, not zero."
    ),
    "country_spec_heatmap": (
        "Heatmap of clean contributions by country (rows) and specification (columns), row-normalised to "
        "% of the row's total. Read: bright cells = a country's specialisations (where an outsized share "
        "of its own output goes); read across a row for its profile, down a column to see which countries "
        "concentrate most on that spec. It shows relative focus, not volume — pair with "
        "country_contributions for absolute weight."
    ),
    "company_spec_heatmap": (
        "Heatmap of clean contributions by company (rows) and specification (columns), row-normalised to "
        "% of the row's total. Read: bright cells = company specialisations; a row dominated by one spec "
        "is a specialist, an even row a generalist. Down a column compares focus on a spec, not who "
        "writes most on it — use the sidecar totals for volume."
    ),
    "country_wi_heatmap": (
        "Heatmap of clean contributions by country (rows) and work item (columns), row-normalised to % "
        "of the row's total. Read: bright cells = countries driving (or heavily engaged in) particular "
        "WIs; useful for spotting ownership of short-lived items. Because WIs die quickly, treat isolated "
        "bright cells as single-meeting campaigns unless the sidecar meetings confirm persistence."
    ),
    "company_wi_heatmap": (
        "Heatmap of clean contributions by company (rows) and work item (columns), row-normalised to % "
        "of the row's total. Read: bright cells = the WIs a company invests in; rows with one bright cell "
        "are single-issue players, broad rows are portfolio contributors. As with the spec heatmap this "
        "is focus (% of own output), not absolute volume."
    ),
    "country_cooperation": (
        "Co-authorship lift heatmap between countries (clean docs): cell >1 = the pair co-authors more "
        "often than expected from their individual volumes, <1 = less, diagonal ignored. Read: dark "
        "off-diagonal cells are real alliances/blocs; pale cells are pairs that rarely write together "
        "despite their size. Lift can spike for rare pairs — cross-check the doc counts in the sidecar "
        "before calling something a bloc."
    ),
    "company_cooperation": (
        "Co-authorship lift heatmap between companies (clean docs): cell >1 = co-author more than chance "
        "given both volumes, <1 = less, diagonal ignored. Read: dark cells mark habitual co-authorship "
        "partnerships; compare with the SA3-only coop chart, which shows raw counts for one selected "
        "source. Rare pairs can show extreme lift on tiny counts — verify in the sidecar. Agency keys "
        "are folded into synthetic UK Gov / US Gov nodes (always shown, like BSI); Radix Security "
        "counts as Montsecure."
    ),
    "presence_effect": (
        "Per matched meeting: bars = clean contribution volume (red bars = online meetings), line = "
        "country concentration (HHI). Read: compare red vs ordinary bars — if online meetings keep "
        "volume but the HHI line rises, remote participation narrows the contributor base to the big "
        "players; if volume drops with stable HHI, remote mainly costs output, not diversity. Only "
        "portal-matched meetings are shown."
    ),
    "rework_rate": (
        "Horizontal bars: revised (unclean) docs per clean doc by company (companies with at least 10 "
        "clean weighted docs). Read: 0.30 means ~30 revisions per 100 clean docs — an iteration/process-"
        "cost signal, not a quality verdict. High values suggest contested topics, late editorial churn "
        "or a fast-moving work item; low values suggest documents pass with few revisions. Compare "
        "companies of similar volume (sidecar) — small denominators are filtered out."
    ),
    "company_lifecycle": (
        "Grouped bars per meeting: green = companies contributing for the first time, red = companies "
        "seen for the last time, blue line = active companies that meeting (only companies with at "
        "least 5 clean weighted docs count). Read: green consistently above red = an expanding "
        "contributor base; red spikes = exit waves. Caveat: the final meeting mechanically shows many "
        "'departing' companies (their last appearance is the last meeting) — discount the last bar pair."
    ),
    "company_cross_group": (
        "Bars for top SA3 contributors: distinct other 3GPP groups attended (confirmed F2F), annotated "
        "with distinct people outside SA3 vs in SA3 and SA3 doc weight. Read: long bars = broad 3GPP "
        "footprint (generalists present everywhere); short bars with high SA3 weight = SA3 specialists. "
        "Compare the annotation: many people outside SA3 but few SA3 docs means the company's 3GPP "
        "centre of gravity lies elsewhere. Attendance-side only — says nothing about their other-group docs."
    ),
}


def sidecar_path(image: Path) -> Path:
    return Path(image).with_suffix(".txt")


def write_sidecar(image: Path, chart_class: str, settings: dict,
                  fieldnames: list[str], rows: list[dict], kind="static_chart"):
    path = sidecar_path(image)
    path.parent.mkdir(parents=True, exist_ok=True)
    meta = [("chart_class", chart_class), ("kind", kind),
            ("description", DESCRIPTIONS[chart_class]),
            ("image_file", Path(image).name)]
    meta.extend(settings.items())
    lines = [f"# {k}: {' '.join(str(v).splitlines()).strip()}" for k, v in meta]
    lines.append("# ---")
    with open(path, "w", newline="", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")
        w = csv.DictWriter(f, fieldnames=fieldnames, lineterminator="\n")
        w.writeheader()
        for r in rows:
            w.writerow({k: ("" if isinstance(r.get(k), float) and r.get(k) != r.get(k) else r.get(k, "")) for k in fieldnames})
    return path


def _bar(rows, names, values, title, xlabel, ylabel, out: Path, chart_class,
         settings, fieldnames, sidecar_rows, color="#4C78A8", figsize=(13, 6)):
    fig, ax = plt.subplots(figsize=figsize)
    y = range(len(names))
    ax.barh(list(y), values, color=color)
    ax.set_yticks(list(y)); ax.set_yticklabels(names, fontsize=9)
    ax.invert_yaxis()
    for i, v in enumerate(values):
        ax.text(v, i, f" {v:g}", va="center", fontsize=9)
    ax.set_xlabel(xlabel); ax.set_ylabel(ylabel); ax.set_title(title)
    ax.set_xlim(0, (max(values) * 1.15 if values else 1))
    ax.grid(axis="x", alpha=0.25)
    fig.savefig(out, dpi=150, bbox_inches="tight"); plt.close(fig)
    write_sidecar(out, chart_class, settings, fieldnames, sidecar_rows)
    return out


def country_contributions(data, out_dir, top=15):
    rows = C.totals(data.parts, "country")[:top]
    total = sum(r["value"] for r in C.totals(data.parts, "country")) or 1
    srows = [{"country": r["name"], "contributions": r["value"],
              "share_pct": round(100 * r["value"] / total, 2)} for r in rows]
    out = Path(out_dir) / "country_contributions.png"
    return _bar(rows, [r["name"] for r in rows], [r["value"] for r in rows],
                "Clean SA3 contributions by owner country\n(all sources, co-authored 1/n, institutions excluded)",
                "Contributions", "Country", out, "country_contributions",
                {"top": top, "docs_total": data.docs_total, "docs_clean": data.docs_clean,
                 "unresolved_country_parts": data.parts_unresolved_country,
                 "institution_parts_excluded": data.parts_institution,
                 "dpi": 150, "figsize": "13x6"},
                ["country", "contributions", "share_pct"], srows)


def country_contributions_gif(data, out_dir, top=12, fps=1.5):
    labels = [m.label for m in data.meetings]
    cum: dict[str, Counter] = defaultdict(Counter)
    frames_data = []
    by_meeting: dict[str, Counter] = defaultdict(Counter)
    for p in data.parts:
        if p["clean"] and p["country"]:
            by_meeting[p["meeting"]][p["country"]] += p["weight"]
    totals_all = Counter()
    for lab in labels:
        totals_all.update(by_meeting.get(lab, {}))
    countries = [c for c, _ in totals_all.most_common(top)]
    frames = []
    cum_counts: Counter = Counter()
    for lab in labels:
        cum_counts.update(by_meeting.get(lab, {}))
        frames_data.append(Counter(cum_counts))
        fig, ax = plt.subplots(figsize=(12, 7))
        vals = [cum_counts.get(c, 0.0) for c in countries]
        colors = [config.colors().get(c, "#4C78A8") for c in countries]
        ax.barh(countries, vals, color=colors)
        ax.invert_yaxis()
        for i, v in enumerate(vals):
            ax.text(v, i, f" {v:g}", va="center", fontsize=9)
        ax.set_xlim(0, max(vals) * 1.2 if vals else 1)
        ax.set_xlabel("Cumulative clean contributions (1/n split)")
        ax.set_title(f"SA3 contributions by country\nthrough {lab}")
        ax.grid(axis="x", alpha=0.25)
        buf = io.BytesIO()
        fig.savefig(buf, format="png", dpi=100, bbox_inches="tight")
        plt.close(fig)
        buf.seek(0)
        frames.append(Image.open(buf).convert("RGB"))
    if not frames:
        raise ValueError("no frames")
    w = max(f.width for f in frames); h = max(f.height for f in frames)
    canvas_frames = []
    for fr in frames:
        cv = Image.new("RGB", (w, h), "white")
        cv.paste(fr, ((w - fr.width) // 2, (h - fr.height) // 2))
        canvas_frames.append(cv)
    out = Path(out_dir) / "country_contributions_timeline.gif"
    dur = max(100, int(1000 / fps))
    canvas_frames[0].save(out, save_all=True, append_images=canvas_frames[1:],
                          duration=dur, loop=0, optimize=True)
    rows = []
    for i, (lab, counts) in enumerate(zip(labels, frames_data), 1):
        tot = sum(counts.values()) or 1
        for c in countries:
            rows.append({"frame": i, "meeting": lab, "country": c,
                         "cumulative": round(counts.get(c, 0.0), 2),
                         "share_pct": round(100 * counts.get(c, 0.0) / tot, 2)})
        # others
        rows.append({"frame": i, "meeting": lab, "country": "others",
                     "cumulative": round(sum(v for k, v in counts.items() if k not in countries), 2),
                     "share_pct": 0.0})
    write_sidecar(out, "country_contributions_timeline",
                  {"top": top, "fps": fps, "dpi": 100, "figsize": "12x7",
                   "meetings": "; ".join(labels)}, ["frame", "meeting", "country", "cumulative", "share_pct"],
                  rows, kind="animation_timeline")
    return out


def _leverage_scatter(rows, lim, title):
    """One voice-vs-presence scatter; ``rows`` are sidecar-shaped dicts."""
    fig, ax = plt.subplots(figsize=(11, 7))
    ax.plot([0, lim], [0, lim], "--", color="grey", label="proportional (leverage 1)")
    for r in rows:
        ax.scatter(r["delegate_share_pct"], r["contribution_share_pct"], s=90)
        ax.annotate(r["country"], (r["delegate_share_pct"], r["contribution_share_pct"]),
                    fontsize=9, xytext=(4, 4), textcoords="offset points")
    ax.set_xlim(0, lim); ax.set_ylim(0, lim)
    ax.set_xlabel("Share of confirmed F2F delegates in matched SA3 meetings (%)")
    ax.set_ylabel("Share of clean contributions in matched SA3 meetings (%)")
    ax.set_title(title)
    ax.grid(alpha=0.25); ax.legend()
    return fig


def _leverage_zoom(rows, lim, zoom_max_share):
    """(zoom_rows, zoom_lim): the near-origin cluster, both shares <= limit.

    The limit is ``zoom_max_share`` capped below the full-chart limit; if no
    country fits under it (degenerate/small fixtures), widen just enough to
    include the country closest to the origin rather than drawing empty.
    """
    zoom_lim = min(zoom_max_share, lim)
    zoom_rows = [r for r in rows
                 if max(r["contribution_share_pct"], r["delegate_share_pct"]) <= zoom_lim]
    if not zoom_rows and rows:
        closest = min(max(r["contribution_share_pct"], r["delegate_share_pct"])
                      for r in rows)
        zoom_lim = closest * 1.1
        zoom_rows = [r for r in rows
                     if max(r["contribution_share_pct"], r["delegate_share_pct"]) <= zoom_lim]
    return zoom_rows, zoom_lim


def country_leverage(data, att, out_dir, min_share=0.5, zoom_max_share=5.0):
    # attendance over matched meetings only, distinct delegates (people = delegates)
    people: Counter = Counter()
    for counts in att["by_meeting_people_country"].values():
        for c, n in counts.items():
            if c != "(unresolved)":
                people[c] += n
    matched_labels = set(att["matched"])
    contrib = {r["name"]: r["value"] for r in C.totals(
        data.parts, "country", meeting_labels=matched_labels)}
    ct = sum(contrib.values()) or 1; pt = sum(people.values()) or 1
    rows = []
    for c in sorted(set(contrib) | set(people)):
        cs = 100 * contrib.get(c, 0) / ct; ps = 100 * people.get(c, 0) / pt
        if max(cs, ps) < min_share:
            continue
        rows.append({"country": c, "contribution_share_pct": round(cs, 2),
                     "delegate_share_pct": round(ps, 2),
                     "leverage": round(cs / ps, 2) if ps else None,
                     "contributions": round(contrib.get(c, 0), 1),
                     "delegates": people.get(c, 0)})
    rows.sort(key=lambda r: -r["contribution_share_pct"])
    fields = ["country", "contribution_share_pct", "delegate_share_pct",
              "leverage", "contributions", "delegates"]
    settings = {"meetings_matched": "; ".join(sorted(matched_labels)),
                "min_share_pct": min_share, "dpi": 150, "figsize": "11x7"}
    lim = max([r["contribution_share_pct"] for r in rows] + [r["delegate_share_pct"] for r in rows] + [1]) * 1.1
    fig = _leverage_scatter(rows, lim,
                            "Voice vs presence by country (matched SA3 meetings)\n"
                            f"{len(att['matched'])} meetings matched; above diagonal = punches above weight")
    out = Path(out_dir) / "country_leverage.png"
    out.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(out, dpi=150, bbox_inches="tight"); plt.close(fig)
    write_sidecar(out, "country_leverage", settings, fields, rows)
    # Zoomed variant for the cluster piled up near the origin on the full
    # chart (several small countries there overlap completely at full scale).
    zoom_rows, zoom_lim = _leverage_zoom(rows, lim, zoom_max_share)
    fig = _leverage_scatter(zoom_rows, zoom_lim,
                            "Voice vs presence by country — zoom near origin (matched SA3 meetings)\n"
                            f"both shares <= {zoom_lim:g}%; {len(zoom_rows)} of {len(rows)} countries; "
                            "above diagonal = punches above weight")
    zoom_out = Path(out_dir) / "country_leverage_zoom.png"
    fig.savefig(zoom_out, dpi=150, bbox_inches="tight"); plt.close(fig)
    write_sidecar(zoom_out, "country_leverage_zoom",
                  {**settings, "zoom_max_share_pct": round(zoom_lim, 2),
                   "countries_shown": len(zoom_rows),
                   "countries_total": len(rows)},
                  fields, zoom_rows)
    return out


def _outcome_chart(data, by, out_name, chart_class, out_dir, top=15):
    rows = C.outcome_table(data.parts, by, top=top)
    fig, ax = plt.subplots(figsize=(13, 6))
    y = range(len(rows))
    left = [0] * len(rows)
    for bucket, color in (("positive", "#2ca02c"), ("pending", "#ff7f0e"), ("negative", "#d62728")):
        vals = [r[bucket] for r in rows]
        ax.barh(list(y), vals, left=left, label=bucket, color=color)
        left = [a + b for a, b in zip(left, vals)]
    ax.set_yticks(list(y)); ax.set_yticklabels([r["name"] for r in rows], fontsize=9)
    ax.invert_yaxis()
    ax.set_xlim(0, 100); ax.set_xlabel("Share of clean technical contributions (%)")
    kind = "country" if by == "country" else "company"
    ax.set_title(f"Outcome mix of clean technical contributions by {kind}\n"
                 "(positive = approved/agreed/merged/endorsed)")
    ax.legend(); ax.grid(axis="x", alpha=0.25)
    out = Path(out_dir) / out_name
    fig.savefig(out, dpi=150, bbox_inches="tight"); plt.close(fig)
    write_sidecar(out, chart_class,
                  {"top": top, "types": "pcr/cr/draftCR/draft TR/draft TS/TS or TR cover",
                   "dpi": 150, "figsize": "13x6"},
                  ["key", "name", "total", "positive", "pending", "negative"], rows)
    return out


def concentration_chart(data, att, out_dir):
    rows = C.concentration_series(data.parts, data.meetings,
                                  att["by_meeting_country"] if att else None)
    fig, axes = plt.subplots(2, 1, figsize=(13, 8), sharex=True)
    x = range(len(rows)); labels = [r["meeting"] for r in rows]
    for key, label, color in (("country_hhi", "contributions by country", "#1f77b4"),
                              ("company_hhi", "contributions by company", "#ff7f0e"),
                              ("attendance_country_hhi", "attendance by country", "grey")):
        axes[0].plot(x, [r[key] for r in rows], marker="o", label=label, color=color)
    axes[0].set_ylabel("HHI (0..1)"); axes[0].set_title("Concentration of SA3 contributions per meeting")
    axes[0].legend(); axes[0].grid(alpha=0.25)
    for key, label, color in (("country_top5", "top-5 countries", "#1f77b4"),
                              ("company_top5", "top-5 companies", "#ff7f0e")):
        axes[1].plot(x, [r[key] for r in rows], marker="o", label=label, color=color)
    axes[1].set_ylabel("Top-5 share"); axes[1].set_xlabel("Meeting"); axes[1].legend(); axes[1].grid(alpha=0.25)
    axes[1].set_xticks(list(x)); axes[1].set_xticklabels(labels, rotation=90, fontsize=7)
    out = Path(out_dir) / "contribution_concentration.png"
    fig.savefig(out, dpi=150, bbox_inches="tight"); plt.close(fig)
    write_sidecar(out, "contribution_concentration",
                  {"dpi": 150, "figsize": "13x8"},
                  ["meeting", "date", "country_hhi", "country_top1", "country_top5",
                   "company_hhi", "company_top1", "company_top5",
                   "attendance_country_hhi", "docs"], rows)
    return out


def host_effect_chart(data, att, out_dir):
    rows = [r for r in C.host_effect(data, att["matched"]) if r["host_country"]]
    known = [r for r in rows if r["local_doc_share_pct"] is not None]
    local_mean = sum(r["local_doc_share_pct"] for r in known) / len(known) if known else 0
    fig, (ax, ax2) = plt.subplots(2, 1, figsize=(13, 8), sharex=True,
                                  gridspec_kw={"height_ratios": [1.15, 1], "hspace": 0.08})
    x = list(range(len(known)))
    ax.bar(x, [r["local_doc_share_pct"] for r in known], color="#4C78A8")
    base_pts = [(i, r["baseline_nonhost_share_pct"]) for i, r in enumerate(known)
                if r.get("baseline_nonhost_share_pct") is not None]
    if base_pts:
        ax.scatter([p[0] for p in base_pts], [p[1] for p in base_pts], marker="D", s=28,
                   color="black", zorder=5, label="host country's non-host baseline (nearest ≤8 meetings)")
    ax.set_ylabel("Host-country share of clean contributions (%)")
    ax.set_title("Host-country effect: local share of contributions per SA3 meeting\n"
                 "(top: raw share vs country's own non-host baseline; bottom: excess in pp. "
                 "Unknown/online-location meetings excluded)")
    ax.legend(fontsize=8); ax.grid(axis="y", alpha=0.25)

    excess = [r.get("excess_pp") for r in known]
    ax2.bar(x, [v if v is not None else 0 for v in excess],
            color=["#4C78A8" if (v or 0) >= 0 else "#C44E52" for v in excess])
    no_base = [i for i, v in enumerate(excess) if v is None]
    if no_base:
        ax2.scatter(no_base, [0] * len(no_base), marker="x", s=40, color="grey", zorder=5,
                    label="no baseline (<3 non-host meetings)")
    ax2.axhline(0, color="black", linewidth=0.8)
    ax2.set_ylabel("Excess over non-host baseline (pp)")
    ax2.set_xticks(x); ax2.set_xticklabels([r["meeting"] for r in known], rotation=90, fontsize=8)
    ax2.legend(fontsize=8); ax2.grid(axis="y", alpha=0.25)
    out = Path(out_dir) / "host_effect.png"
    fig.savefig(out, dpi=150, bbox_inches="tight"); plt.close(fig)
    # per-country baseline row block for the sidecar
    grows = C.totals(data.parts, "country")
    gtot = sum(r["value"] for r in grows) or 1
    srows = list(rows) + [
        {"meeting": "(global baseline)", "date": "", "location": "",
         "host_country": g["name"], "online": "", "docs": "",
         "local_docs": "", "local_doc_share_pct": round(100 * g["value"] / gtot, 2)}
        for g in grows]
    write_sidecar(out, "host_effect",
                  {"mean_local_share_pct": round(local_mean, 2),
                   "baseline": "nearest up to 8 known-location meetings not hosted in the country (min 3)",
                   "dpi": 150, "figsize": "13x8"},
                  ["meeting", "date", "location", "host_country", "online", "docs", "local_docs",
                   "local_doc_share_pct", "baseline_nonhost_share_pct", "excess_pp", "lift_ratio",
                   "n_baseline_meetings"], srows)
    return out


_NEGATIVE_HOST_FIELDS = ["host_country", "delegate_country", "eligible", "mask_reason",
                         "n_hosted_meetings", "hosted_meetings", "n_baseline_meetings",
                         "actual_people", "expected_people", "baseline_people",
                         "actual_share_pct", "baseline_share_pct", "presence_ratio",
                         "deficit_pp", "delegate_kind"]


def _negative_host_effect_heatmap(payload, out: Path, chart_class, title, settings, vmax=None):
    rows = payload["rows"]
    hosts = payload["hosts"]
    delegates = payload["delegate_countries"]
    if not hosts or not delegates:
        fig, ax = plt.subplots(figsize=(10, 4))
        ax.axis("off")
        ax.text(0.5, 0.5, "insufficient data: no host x major-delegate pair\n"
                          "meets the minimum-meeting / expected-people thresholds",
                ha="center", va="center", fontsize=11)
        ax.set_title(title)
        out.parent.mkdir(parents=True, exist_ok=True)
        fig.savefig(out, dpi=150, bbox_inches="tight")
        plt.close(fig)
        write_sidecar(out, chart_class,
                      {"presence": "confirmed_f2f", "basis": "owner",
                       "min_expected_people": _NEGATIVE_HOST_DEFAULTS["min_expected"],
                       "min_expected_people_gov": _NEGATIVE_HOST_DEFAULTS["min_expected_gov"],
                       "note": "no eligible host x major-delegate pairs",
                       **payload.get("coverage", {}), **settings},
                      _NEGATIVE_HOST_FIELDS, rows)
        return out
    by_pair = {(r["host_country"], r["delegate_country"]): r for r in rows}
    matrix = np.full((len(hosts), len(delegates)), np.nan)
    for i, h in enumerate(hosts):
        for j, c in enumerate(delegates):
            r = by_pair.get((h, c))
            if r and r["eligible"] and r["presence_ratio"] is not None:
                matrix[i, j] = r["presence_ratio"]
    finite = matrix[np.isfinite(matrix)]
    # Default keeps the historic per-chart scale; callers may pin vmax
    # (the by-year family does, so colours stay comparable across years).
    vmax = float(vmax) if vmax is not None else float(
        min(max(finite.max() if finite.size else 1.0, 1.25), 2.0))
    # Red = fewer attendances than usual (ratio -> 0), green = more than
    # usual (ratio -> vmax), neutral at the 1.0 baseline (TwoSlopeNorm maps
    # the centre value to 0.5 of the colormap).
    cmap = LinearSegmentedColormap.from_list(
        "negative_host", ["#b2182b", "#f4a582", "#f7f7f7", "#a6dba0", "#1a9850"]
    ).with_extremes(bad="#E5E5E5")
    fig, ax = plt.subplots(figsize=(max(10, len(delegates) * 0.95 + 2),
                                    max(5.5, len(hosts) * 0.6 + 1.5)))
    im = ax.imshow(matrix, cmap=cmap, norm=TwoSlopeNorm(vmin=0, vcenter=1.0, vmax=vmax),
                   aspect="auto")
    gov_delegates = set(payload.get("gov_delegates", []))
    xlabels = [f"{c} *" if c in gov_delegates else c for c in delegates]
    ax.set_xticks(range(len(delegates)))
    # Anchor the END of each label at its tick so labels sit under their
    # own column instead of drifting into the gap between columns.
    ax.set_xticklabels(xlabels, rotation=45, ha="right", fontsize=9)
    first_gov = next((j for j, c in enumerate(delegates) if c in gov_delegates), None)
    if first_gov:
        ax.axvline(first_gov - 0.5, color="black", linewidth=1.2)
    ax.set_yticks(range(len(hosts)))
    ax.set_yticklabels(hosts, fontsize=9)
    for i, h in enumerate(hosts):
        for j, c in enumerate(delegates):
            r = by_pair.get((h, c))
            if r and r["eligible"] and r["presence_ratio"] is not None:
                dark = r["presence_ratio"] < 0.35 or r["presence_ratio"] > 1.35
                ax.text(j, i, f"{r['presence_ratio']:.2f}", ha="center", va="center",
                        fontsize=8, color="white" if dark else "black")
    d = _NEGATIVE_HOST_DEFAULTS
    ax.set_xlabel(
        "Delegate country (confirmed F2F, owner basis)\n"
        f"Grey = insufficient data (cutoff: \u2265{d['min_hosted']} hosted, "
        f"\u2265{d['min_baseline']} baseline meetings, "
        f"\u2265{d['min_expected']:g} expected people; at least the "
        f"{d['min_countries']} largest delegate countries always shown, others below "
        f"{d['min_delegate_share_pct']:g}% of all delegates excluded)\n"
        f"* Gov columns are agency-based subsets of US/UK delegates with a lower "
        f"expected-people cutoff (\u2265{d['min_expected_gov']:g} vs "
        f"\u2265{d['min_expected']:g}); same ratio scale and host exclusion")
    ax.set_ylabel("Host country")
    ax.set_title(title)
    fig.colorbar(im, ax=ax, label="Actual / expected confirmed-F2F presence\n"
                                  "1.0 = baseline (as usual) \u00b7 red = fewer than usual "
                                  "\u00b7 green = more than usual")
    out.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(out, dpi=150, bbox_inches="tight")
    plt.close(fig)

    def _settings() -> dict:
        s = {"presence": "confirmed_f2f", "basis": "owner",
             "denominator": "non-host-country confirmed-F2F people",
             "baseline": "nearest non-host meetings around each hosted meeting "
                         "(era-matched; see sidecar coverage)",
             "min_hosted_meetings": _NEGATIVE_HOST_DEFAULTS["min_hosted"],
             "min_baseline_meetings": _NEGATIVE_HOST_DEFAULTS["min_baseline"],
             "min_expected_people": _NEGATIVE_HOST_DEFAULTS["min_expected"],
             "min_expected_people_gov": _NEGATIVE_HOST_DEFAULTS["min_expected_gov"],
             "min_delegate_share_pct": _NEGATIVE_HOST_DEFAULTS["min_delegate_share_pct"],
             "min_delegate_countries": _NEGATIVE_HOST_DEFAULTS["min_countries"],
             "excluded_hosts": "; ".join(payload.get("excluded_hosts", [])),
             "dpi": 150}
        s.update(payload.get("coverage", {}))
        s.update(settings)
        return s

    write_sidecar(out, chart_class, _settings(), _NEGATIVE_HOST_FIELDS, rows)
    return out


_NEGATIVE_HOST_DEFAULTS = {"min_hosted": 2, "min_baseline": 3, "min_expected": 30.0,
                           "min_expected_gov": 5.0,
                           "min_delegate_share_pct": 2.0, "min_countries": 10}


def negative_host_effect_chart(data, att, out_dir):
    payload = C.negative_host_effect(data, att, att["matched"])
    out = Path(out_dir) / "negative_host_effect.png"
    n_eligible = sum(1 for r in payload["rows"] if r["eligible"])
    return _negative_host_effect_heatmap(
        payload, out, "negative_host_effect",
        "Negative host effect on confirmed F2F attendance (matched SA3 meetings)\n"
        f"cell = actual / expected presence vs non-host baseline; "
        f"{payload['coverage']['meetings_used']} meetings used, "
        f"{n_eligible} eligible pairs (grey = insufficient data)",
        {"scope": "SA3 matched meetings", "figsize": "auto"})


def negative_host_effect_all_chart(payload, out_dir):
    out = Path(out_dir) / "negative_host_effect_all.png"
    n_eligible = sum(1 for r in payload["rows"] if r["eligible"])
    return _negative_host_effect_heatmap(
        payload, out, "negative_host_effect_all",
        "Negative host effect on confirmed F2F attendance (all 3GPP groups)\n"
        f"cell = actual / expected presence vs non-host baseline; "
        f"{payload['coverage']['meetings_used']} meetings used, "
        f"{n_eligible} eligible pairs (grey = insufficient data)",
        {"scope": "all 3GPP groups", "figsize": "auto"})


# Fixed colour-scale cap for the by-year family: every year uses vmax=2.0
# (the historic per-chart cap), so red/green mean the same thing in each file.
_NEGATIVE_HOST_BY_YEAR_VMAX = 2.0


def negative_host_effect_all_year_chart(payload, year, out_dir):
    """One calendar-year negative-host-effect (all groups) heatmap."""
    out = Path(out_dir) / f"negative_host_effect_all_{year}.png"
    n_eligible = sum(1 for r in payload["rows"] if r["eligible"])
    return _negative_host_effect_heatmap(
        payload, out, "negative_host_effect_all_by_year",
        f"Negative host effect on confirmed F2F attendance (all 3GPP groups, {year})\n"
        f"cell = actual / expected presence vs non-host baseline; "
        f"{payload['coverage']['meetings_used']} meetings used in {year}, "
        f"{n_eligible} eligible pairs (grey = insufficient data)",
        {"scope": "all 3GPP groups", "year": year,
         "period": f"{year}-01-01..{year}-12-31 (by meeting start date)",
         "color_scale_vmax": _NEGATIVE_HOST_BY_YEAR_VMAX, "figsize": "auto"},
        vmax=_NEGATIVE_HOST_BY_YEAR_VMAX)


def negative_host_effect_all_by_year_charts(by_year, out_dir):
    """Write one ``negative_host_effect_all_<year>.png`` per year, ascending."""
    return [negative_host_effect_all_year_chart(payload, year, out_dir)
            for year, payload in sorted(by_year.items())]


def company_efficiency_chart(data, att, out_dir, top=25):
    matched = set(att["matched"])
    contrib = {r["key"]: r["value"] for r in C.totals(data.parts, "company", meeting_labels=matched)}
    people: Counter = Counter(); meetings_seen: dict[str, set] = defaultdict(set)
    for lab, counts in att["by_meeting_company_people"].items():
        for k, n in counts.items():
            people[k] += n; meetings_seen[k].add(lab)
    names = C.company_display_names(data.parts)
    for k, c in att["company_country"].items():
        names.setdefault(k, k)
    keys = sorted(set(contrib) | set(people), key=lambda k: -(contrib.get(k, 0) + people.get(k, 0)))[:top]
    rows = [{"company_key": k, "company": names.get(k, k),
             "country": att["company_country"].get(k, ""),
             "contributions": round(contrib.get(k, 0), 1),
             "delegates": people.get(k, 0),
             "meetings": len(meetings_seen.get(k, set()))} for k in keys]
    fig, ax = plt.subplots(figsize=(12, 7))
    for r in rows:
        ax.scatter(r["delegates"] or 0.05, r["contributions"], s=40 + 30 * r["meetings"])
        ax.annotate(r["company"], (r["delegates"] or 0.05, r["contributions"]),
                    fontsize=8, xytext=(4, 4), textcoords="offset points")
    ax.set_xlabel("Distinct confirmed F2F delegates (matched SA3 meetings, summed per meeting)")
    ax.set_ylabel("Clean contributions (matched SA3 meetings)")
    ax.set_title("Company efficiency: contributions vs physical presence\n(bubble size = meetings attended)")
    ax.grid(alpha=0.25)
    out = Path(out_dir) / "company_efficiency.png"
    fig.savefig(out, dpi=150, bbox_inches="tight"); plt.close(fig)
    write_sidecar(out, "company_efficiency",
                  {"top": top, "meetings_matched": "; ".join(sorted(matched)), "dpi": 150, "figsize": "12x7"},
                  ["company_key", "company", "country", "contributions", "delegates", "meetings"], rows)
    return out


def _heatmap(data, row_by, col, out_name, chart_class, out_dir, top_rows=15, top_cols=15):
    rows, cols, _ = C.portfolio_table(data.parts, row_by, col, top_rows, top_cols)
    fig, ax = plt.subplots(figsize=(14, 7))
    matrix = [[r[c] for c in cols] for r in rows]
    im = ax.imshow(matrix, aspect="auto", cmap="viridis")
    ax.set_xticks(range(len(cols))); ax.set_xticklabels(cols, rotation=90, fontsize=8)
    ax.set_yticks(range(len(rows))); ax.set_yticklabels([r["name"] for r in rows], fontsize=9)
    for i, row in enumerate(matrix):
        for j, v in enumerate(row):
            if v >= 5:
                ax.text(j, i, f"{v:.0f}", ha="center", va="center", fontsize=7,
                        color="white" if v > 45 else "black")
    kind = "country" if row_by == "country" else "company"
    ax.set_title(f"Contribution mix by {kind} and {col.upper()} (row-normalised %)")
    fig.colorbar(im, ax=ax, label="% of row")
    out = Path(out_dir) / out_name
    fig.savefig(out, dpi=150, bbox_inches="tight"); plt.close(fig)
    write_sidecar(out, chart_class,
                  {"top_rows": top_rows, "top_cols": top_cols, "dpi": 150, "figsize": "14x7"},
                  ["key", "name", "total"] + cols, rows)
    return out


def _lift_nodes(node_docs: Counter, top: int, forced: Iterable[str] = ()) -> list:
    """Top-``top`` nodes by co-authored docs, plus any forced nodes present
    (used to always include BSI in the company heatmap)."""
    nodes = [k for k, _ in node_docs.most_common(top)]
    for key in forced:
        if key in node_docs and key not in nodes:
            nodes.append(key)
    return nodes


def _lift_heatmap(data, by, out_name, chart_class, out_dir, top=15):
    pairs = C.cooperation_pairs(data, by, group_gov=(by == "company"))
    # node ranking by total co-authored docs
    node_docs: Counter = Counter()
    for r in pairs:
        node_docs[r["a"]] += r["docs"]; node_docs[r["b"]] += r["docs"]
    nodes = _lift_nodes(
        node_docs, top,
        forced=("bsi", "uk gov", "us gov") if by == "company" else ())
    names = nodes
    if by == "company":
        nm = C.company_display_names(data.parts)
        gov_names = {"uk gov": "UK Gov", "us gov": "US Gov"}
        names = [gov_names.get(k, nm.get(k, k)) for k in nodes]
    idx = {k: i for i, k in enumerate(nodes)}
    matrix = [[0.0] * len(nodes) for _ in nodes]
    for r in pairs:
        if r["a"] in idx and r["b"] in idx:
            matrix[idx[r["a"]]][idx[r["b"]]] = r["lift"]
            matrix[idx[r["b"]]][idx[r["a"]]] = r["lift"]
    fig, ax = plt.subplots(figsize=(11, 9))
    im = ax.imshow(matrix, cmap="YlOrRd", vmin=0, vmax=max([max(r) for r in matrix], default=1))
    ax.set_xticks(range(len(nodes))); ax.set_xticklabels(names, rotation=45, ha="right", fontsize=9)
    ax.set_yticks(range(len(nodes))); ax.set_yticklabels(names, fontsize=9)
    for i in range(len(nodes)):
        for j in range(len(nodes)):
            if i != j and matrix[i][j]:
                ax.text(j, i, f"{matrix[i][j]:.1f}", ha="center", va="center", fontsize=8)
    kind = "country" if by == "country" else "company"
    ax.set_title(f"Co-authorship lift between {kind}s (clean documents)\n"
                 ">1 = co-author more often than expected by chance")
    fig.colorbar(im, ax=ax, label="lift")
    out = Path(out_dir) / out_name
    fig.savefig(out, dpi=150, bbox_inches="tight"); plt.close(fig)
    write_sidecar(out, chart_class, {"top": top, "dpi": 150, "figsize": "11x9"},
                  ["a", "b", "docs", "lift", "meetings_a", "meetings_b"], pairs)
    return out


def presence_effect_chart(data, att, out_dir):
    rows = []
    for meta in data.meetings:
        a = att["matched"].get(meta.label)
        if not a:
            continue
        sel = C._select(data.parts, clean_only=True, meeting_labels={meta.label})
        docs = sum(p["weight"] for p in sel)
        # online share: online vs total confirmed people in this meeting
        online_people = sum(att["by_meeting_people_country"].get(meta.label, {}).values()) if a.get("online") else 0
        total_people = sum(att["by_meeting_country"].get(meta.label, {}).values())
        cc = C.concentration_series(data.parts, [meta], att["by_meeting_country"])
        rows.append({"meeting": meta.label, "date": meta.date,
                     "online_meeting": a.get("online"), "type": a.get("type"),
                     "docs": round(docs, 1),
                     "attendees": total_people,
                     "country_hhi": cc[0]["country_hhi"] if cc else None,
                     "contribution_country_hhi": cc[0]["country_hhi"] if cc else None})
    fig, axes = plt.subplots(1, 2, figsize=(13, 6))
    x = range(len(rows))
    axes[0].bar(list(x), [r["docs"] for r in rows], color="#4C78A8")
    axes[0].set_xticks(list(x)); axes[0].set_xticklabels([r["meeting"] for r in rows], rotation=90, fontsize=7)
    axes[0].set_title("Clean contributions per matched meeting\n(colour = online meetings in red)")
    for i, r in enumerate(rows):
        if r["online_meeting"]:
            axes[0].patches[i].set_facecolor("#d62728")
    axes[0].grid(axis="y", alpha=0.25)
    axes[1].plot(list(x), [r["country_hhi"] for r in rows], marker="o", color="#ff7f0e")
    axes[1].set_xticks(list(x)); axes[1].set_xticklabels([r["meeting"] for r in rows], rotation=90, fontsize=7)
    axes[1].set_title("Country concentration (HHI) of contributions")
    axes[1].grid(alpha=0.25)
    out = Path(out_dir) / "presence_effect.png"
    fig.savefig(out, dpi=150, bbox_inches="tight"); plt.close(fig)
    write_sidecar(out, "presence_effect", {"dpi": 150, "figsize": "13x6"},
                  ["meeting", "date", "online_meeting", "type", "docs", "attendees",
                   "country_hhi", "contribution_country_hhi"], rows)
    return out


def rework_chart(data, out_dir, min_clean=10.0, top=25):
    rows = C.rework_table(data.parts, "company", min_clean=min_clean, top=top)
    rows = list(reversed(rows))
    out = Path(out_dir) / "rework_rate.png"
    return _bar(rows, [r["name"] for r in rows], [r["ratio"] or 0 for r in rows],
                "Rework intensity by company\n(revised docs per clean doc, all sources, 1/n split)",
                "Revised per clean doc", "Company", out, "rework_rate",
                {"min_clean": min_clean, "top": top, "dpi": 150, "figsize": "13x6"},
                ["key", "name", "country", "clean", "revised", "total", "ratio"],
                [{"key": r["key"], "name": r["name"], "country": r["country"],
                  "clean": r["clean"], "revised": r["revised"], "total": r["total"],
                  "ratio": r["ratio"]} for r in rows])


def lifecycle_chart(data, out_dir, min_docs=5.0):
    rows = C.lifecycle_series(data.parts, data.meetings, min_docs=min_docs)
    fig, ax = plt.subplots(figsize=(13, 6))
    x = list(range(len(rows)))
    ax.bar([i - 0.2 for i in x], [r["new_companies"] for r in rows], width=0.4,
           color="#2ca02c", label="new companies")
    ax.bar([i + 0.2 for i in x], [r["departing_companies"] for r in rows], width=0.4,
           color="#d62728", label="departing (last seen)")
    ax2 = ax.twinx()
    ax2.plot(x, [r["active_companies"] for r in rows], color="#4C78A8",
             marker="o", label="active companies")
    ax.set_xticks(x)
    ax.set_xticklabels([r["meeting"] for r in rows], rotation=90, fontsize=7)
    ax.set_ylabel("Companies entering / leaving")
    ax2.set_ylabel("Active companies")
    ax.set_title(f"SA3 contributor lifecycle\n(companies with >= {min_docs:g} clean weighted docs)")
    ax.grid(axis="y", alpha=0.25)
    lines, labels_ax = ax.get_legend_handles_labels()
    lines2, labels2 = ax2.get_legend_handles_labels()
    ax.legend(lines + lines2, labels_ax + labels2, loc="upper left")
    out = Path(out_dir) / "company_lifecycle.png"
    fig.savefig(out, dpi=150, bbox_inches="tight"); plt.close(fig)
    write_sidecar(out, "company_lifecycle",
                  {"min_docs": min_docs, "dpi": 150, "figsize": "13x6"},
                  ["meeting", "date", "active_companies", "within_span",
                   "new_companies", "departing_companies", "eligible_companies"], rows)
    return out


def cross_group_chart(rows, out_dir):
    rows = list(rows)
    out = Path(out_dir) / "company_cross_group.png"
    names = [r["name"] for r in rows]
    fig, ax = plt.subplots(figsize=(13, 6))
    y = range(len(names))
    ax.barh(list(y), [r["other_groups"] for r in rows], color="#4C78A8")
    ax.set_yticks(list(y)); ax.set_yticklabels(names, fontsize=9)
    ax.invert_yaxis()
    for i, r in enumerate(rows):
        ax.text(r["other_groups"], i,
                f" {r['other_groups']} groups, {r['other_people']} people "
                f"(SA3: {r['sa3_people']} people, {r['sa3_weight']:g} docs)",
                va="center", fontsize=9)
    ax.set_xlabel("Distinct other 3GPP groups attended (confirmed F2F)")
    ax.set_ylabel("Company (top SA3 contributors)")
    ax.set_title("Cross-group footprint of top SA3 contributors\n"
                 "attendance outside SA3, same presence basis as other charts")
    ax.set_xlim(0, (max((r["other_groups"] for r in rows), default=1) * 1.6))
    ax.grid(axis="x", alpha=0.25)
    fig.savefig(out, dpi=150, bbox_inches="tight"); plt.close(fig)
    write_sidecar(out, "company_cross_group",
                  {"presence": "confirmed_f2f", "dpi": 150, "figsize": "13x6"},
                  ["key", "name", "country", "sa3_weight", "other_groups",
                   "other_people", "sa3_people"], rows)
    return out


def render_all(data, att, out_dir: str | Path) -> list[Path]:
    out_dir = Path(out_dir); out_dir.mkdir(parents=True, exist_ok=True)
    paths = [
        country_contributions(data, out_dir),
        country_contributions_gif(data, out_dir),
        _outcome_chart(data, "country", "country_outcomes.png", "country_outcomes", out_dir),
        _outcome_chart(data, "company", "company_outcomes.png", "company_outcomes", out_dir),
        concentration_chart(data, att, out_dir),
        _heatmap(data, "country", "spec", "country_spec_heatmap.png", "country_spec_heatmap", out_dir),
        _heatmap(data, "company", "spec", "company_spec_heatmap.png", "company_spec_heatmap", out_dir),
        _heatmap(data, "country", "wi", "country_wi_heatmap.png", "country_wi_heatmap", out_dir),
        _heatmap(data, "company", "wi", "company_wi_heatmap.png", "company_wi_heatmap", out_dir),
        _lift_heatmap(data, "country", "country_cooperation.png", "country_cooperation", out_dir),
        _lift_heatmap(data, "company", "company_cooperation.png", "company_cooperation", out_dir),
        rework_chart(data, out_dir),
        lifecycle_chart(data, out_dir),
    ]
    if att and att.get("cross_group") is not None:
        paths.append(cross_group_chart(att["cross_group"], out_dir))
    if att:
        paths += [
            country_leverage(data, att, out_dir),
            # written as a side effect of country_leverage (zoom variant)
            out_dir / "country_leverage_zoom.png",
            host_effect_chart(data, att, out_dir),
            negative_host_effect_chart(data, att, out_dir),
            company_efficiency_chart(data, att, out_dir),
            presence_effect_chart(data, att, out_dir),
        ]
        neg_all = att.get("negative_host_all")
        if neg_all and neg_all.get("rows"):
            paths.append(negative_host_effect_all_chart(neg_all, out_dir))
        # Additive per-year views; the pooled chart above is unchanged and
        # is written first. Absent by_year payloads keep old behaviour.
        neg_by_year = att.get("negative_host_all_by_year")
        if neg_by_year:
            paths += negative_host_effect_all_by_year_charts(neg_by_year, out_dir)
    return paths
