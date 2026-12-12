"""Heatmaps for group bridges and organisation lift (no pyplot)."""

from __future__ import annotations

from pathlib import Path

import numpy as np
from matplotlib.backends.backend_agg import FigureCanvasAgg
from matplotlib.figure import Figure

from .sidecar import write_sidecar


def _save(fig, out: str | Path) -> Path:
    out = Path(out)
    out.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(out, dpi=150, bbox_inches="tight")
    return out


def group_heatmap(bridges: list[dict], out, max_groups: int = 18) -> Path:
    totals = {}
    for row in bridges:
        totals[row["group_a"]] = totals.get(row["group_a"], 0) + row["people"]
        totals[row["group_b"]] = totals.get(row["group_b"], 0) + row["people"]
    # Selection stays by total shared people (top ``max_groups``), but the
    # axes are alphabetical on both edges so a group is always in the same
    # row/column position when comparing charts.
    selected = [g for g, _ in sorted(totals.items(), key=lambda kv: kv[1],
                                     reverse=True)[:max_groups]]
    groups = sorted(selected)
    index = {g: i for i, g in enumerate(groups)}
    matrix = np.zeros((len(groups), len(groups)))
    for row in bridges:
        if row["group_a"] in index and row["group_b"] in index:
            i, j = index[row["group_a"]], index[row["group_b"]]
            matrix[i, j] = matrix[j, i] = row["people"]

    fig = Figure(figsize=(10, 8))
    FigureCanvasAgg(fig)
    ax = fig.add_subplot(111)
    im = ax.imshow(matrix, cmap="YlOrRd")
    ax.set_xticks(range(len(groups)))
    ax.set_yticks(range(len(groups)))
    ax.set_xticklabels(groups, rotation=60, ha="right")
    ax.set_yticklabels(groups)
    ax.set_title("People attending both working groups")
    fig.colorbar(im, ax=ax, shrink=0.8, label="distinct people")
    fig.tight_layout()
    saved = _save(fig, out)
    rows = [r for r in bridges if r["group_a"] in index and r["group_b"] in index]
    write_sidecar(saved, "group_bridges_heatmap",
                  {"max_groups": max_groups, "groups": "; ".join(groups),
                   "dpi": 150, "figsize": "10x8"},
                  ["group_a", "group_b", "people", "people_a", "people_b"],
                  rows)
    return saved


def lift_heatmap(ids, labels, matrix, out) -> Path:
    n = len(ids)
    data = np.ones((n, n))
    for i, a in enumerate(ids):
        for j, b in enumerate(ids):
            if i != j:
                data[i, j] = matrix.get((a, b), 0.0)
    fig = Figure(figsize=(11, 9))
    FigureCanvasAgg(fig)
    ax = fig.add_subplot(111)
    im = ax.imshow(data, cmap="RdBu_r", vmin=0, vmax=max(2.0, float(data.max())))
    ax.set_xticks(range(n))
    ax.set_yticks(range(n))
    short = [label[:26] for label in labels]
    ax.set_xticklabels(short, rotation=60, ha="right", fontsize=7)
    ax.set_yticklabels(short, fontsize=7)
    if n <= 16:
        for i in range(n):
            for j in range(n):
                if i != j and data[i, j] > 0:
                    ax.text(j, i, f"{data[i, j]:.1f}", ha="center", va="center",
                            fontsize=6)
    ax.set_title("Organisation co-presence lift (>1 = more than chance)")
    fig.colorbar(im, ax=ax, shrink=0.8, label="lift")
    fig.tight_layout()
    saved = _save(fig, out)
    rows = [{"org_a": labels[i], "org_b": labels[j],
             "lift": matrix.get((ids[i], ids[j]), 0.0)}
            for i in range(n) for j in range(i + 1, n)]
    write_sidecar(saved, "org_lift_heatmap",
                  {"n_orgs": n, "dpi": 150, "figsize": "11x9"},
                  ["org_a", "org_b", "lift"], rows)
    return saved
