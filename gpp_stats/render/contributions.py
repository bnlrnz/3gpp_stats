"""Contribution charts (A/B/C/D/E/F/G/H/L, plus I/J/K) with same-stem .txt sidecars.

All counts come from ``analytics.contributions``; this module only draws.
Sidecar format matches ``gppstats.descriptions`` (commented CSV, no
timestamp) but is written locally so the chart classes stay self-contained.
"""

from __future__ import annotations

import csv
import io
from collections import Counter, defaultdict
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
from PIL import Image

from .. import config
from ..analytics import contributions as C

DESCRIPTIONS = {
    "country_contributions": "Bar chart of clean SA3 contributions by owner country (all sources, co-authored docs split 1/n, institutions excluded)",
    "country_contributions_timeline": "Animated cumulative bar chart of clean SA3 contributions by owner country, one frame per meeting",
    "country_leverage": "Contribution share vs confirmed face-to-face delegate share by country (diagonal = proportional voice)",
    "country_outcomes": "Outcome mix (positive/pending/negative) of clean technical contributions by country",
    "company_outcomes": "Outcome mix (positive/pending/negative) of clean technical contributions by company",
    "contribution_concentration": "Per-meeting Herfindahl concentration and top shares of contributions (country and company), with attendance concentration",
    "host_effect": "Share of contributions from the host country per meeting versus the non-host baseline",
    "company_efficiency": "Clean contributions vs distinct face-to-face delegates by company (bubble = meetings attended)",
    "country_spec_heatmap": "Row-normalised contribution mix by country and specification",
    "company_spec_heatmap": "Row-normalised contribution mix by company and specification",
    "country_wi_heatmap": "Row-normalised contribution mix by country and work item",
    "company_wi_heatmap": "Row-normalised contribution mix by company and work item",
    "country_cooperation": "Co-authorship lift heatmap between countries (clean documents)",
    "company_cooperation": "Co-authorship lift heatmap between companies (clean documents)",
    "presence_effect": "Per-meeting contribution volume and country concentration versus online participation share",
    "rework_rate": "Revised (unclean) documents per clean document by company: process-cost signal of iteration intensity",
    "company_lifecycle": "Per-meeting new and departing SA3-contributing companies (companies with at least 5 clean weighted docs) and active contributors",
    "company_cross_group": "For top SA3 contributors: distinct other 3GPP working groups attended and distinct confirmed F2F people outside SA3",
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


def country_leverage(data, att, out_dir, min_share=0.5):
    contrib = {r["name"]: r["value"] for r in C.totals(data.parts, "country")}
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
    fig, ax = plt.subplots(figsize=(11, 7))
    lim = max([r["contribution_share_pct"] for r in rows] + [r["delegate_share_pct"] for r in rows] + [1]) * 1.1
    ax.plot([0, lim], [0, lim], "--", color="grey", label="proportional (leverage 1)")
    for r in rows:
        ax.scatter(r["delegate_share_pct"], r["contribution_share_pct"], s=90)
        ax.annotate(r["country"], (r["delegate_share_pct"], r["contribution_share_pct"]),
                    fontsize=9, xytext=(4, 4), textcoords="offset points")
    ax.set_xlim(0, lim); ax.set_ylim(0, lim)
    ax.set_xlabel("Share of confirmed F2F delegates in matched SA3 meetings (%)")
    ax.set_ylabel("Share of clean contributions in matched SA3 meetings (%)")
    ax.set_title("Voice vs presence by country (matched SA3 meetings)\n"
                 f"{len(att['matched'])} meetings matched; above diagonal = punches above weight")
    ax.grid(alpha=0.25); ax.legend()
    out = Path(out_dir) / "country_leverage.png"
    fig.savefig(out, dpi=150, bbox_inches="tight"); plt.close(fig)
    write_sidecar(out, "country_leverage",
                  {"meetings_matched": "; ".join(sorted(matched_labels)),
                   "min_share_pct": min_share, "dpi": 150, "figsize": "11x7"},
                  ["country", "contribution_share_pct", "delegate_share_pct", "leverage", "contributions", "delegates"], rows)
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
    fig, ax = plt.subplots(figsize=(13, 6))
    x = range(len(known))
    ax.bar(list(x), [r["local_doc_share_pct"] for r in known], color="#4C78A8")
    ax.axhline(local_mean, color="red", linestyle="--", label=f"mean local share {local_mean:.1f}%")
    ax.set_xticks(list(x)); ax.set_xticklabels([r["meeting"] for r in known], rotation=90, fontsize=8)
    ax.set_ylabel("Host-country share of clean contributions (%)")
    ax.set_title("Host-country effect: local share of contributions per SA3 meeting\n"
                 "(meetings with unknown/online location excluded)")
    ax.legend(); ax.grid(axis="y", alpha=0.25)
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
                  {"mean_local_share_pct": round(local_mean, 2), "dpi": 150, "figsize": "13x6"},
                  ["meeting", "date", "location", "host_country", "online", "docs", "local_docs", "local_doc_share_pct"], srows)
    return out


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


def _lift_heatmap(data, by, out_name, chart_class, out_dir, top=15):
    pairs = C.cooperation_pairs(data, by)
    # node ranking by total co-authored docs
    node_docs: Counter = Counter()
    for r in pairs:
        node_docs[r["a"]] += r["docs"]; node_docs[r["b"]] += r["docs"]
    nodes = [k for k, _ in node_docs.most_common(top)]
    names = nodes
    if by == "company":
        nm = C.company_display_names(data.parts)
        names = [nm.get(k, k) for k in nodes]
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
            host_effect_chart(data, att, out_dir),
            company_efficiency_chart(data, att, out_dir),
            presence_effect_chart(data, att, out_dir),
        ]
    return paths
