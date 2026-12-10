from __future__ import annotations

from pathlib import Path

import matplotlib

matplotlib.use("Agg")

import matplotlib.pyplot as plt
import pandas as pd

from .config import DELEGATES
from .descriptions import DESCRIPTIONS, sidecar_path, write_text_table
from .meetings import Meeting
from .metrics import MeetingMetrics, _merge_case_variants, sum_dicts

__all__ = ["ANIMATION_CHART_KEYS", "CHART_KEYS", "DESCRIPTIONS", "STATIC_CHART_KEYS", "render_chart", "save_bar", "sidecar_path"]

STATIC_CHART_KEYS = [
    "meetings",
    "meetings-positive",
    "spec",
    "wi",
    "scas",
    "delegate",
    "coop",
]

ANIMATION_CHART_KEYS = [
    "meetings",
    "meetings-positive",
    "spec",
    "wi",
    "scas",
    "delegate",
    "coop",
]

# Backward-compatible alias: the animation keys are a superset of the static ones.
CHART_KEYS = ANIMATION_CHART_KEYS


def _prefix(unclean: bool) -> str:
    return "unclean_" if unclean else ""


def _column_prefix(unclean: bool) -> str:
    return "unclean" if unclean else ""


def _source_column(source: str) -> str:
    return source if source in ("BSI", "Huawei") else "Selected"


def _title(unclean: bool, text: str) -> str:
    return ("[unclean] " if unclean else "") + text


def _save(fig, path: Path, dpi: int) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(path, dpi=dpi, bbox_inches="tight")
    plt.close(fig)


def _draw_bars(ax, labels, values, color=None, fontsize=8) -> None:
    positions = range(len(labels))
    ax.bar(positions, values, color=color)
    top = max(values, default=0)
    pad = top / 100 if top else 1
    for position, value in zip(positions, values):
        ax.text(position, value + pad, str(value), ha="center", fontsize=fontsize)
    ax.set_xticks(list(positions))
    ax.set_xticklabels(labels, rotation=90, fontsize=fontsize)


def save_bar(
    values: dict[str, int],
    title: str,
    xlabel: str,
    ylabel: str,
    png: Path,
    txt: Path | None,
    header: tuple[str, str],
    dpi: int,
    *,
    sort: bool = True,
    order: list[str] | None = None,
    figsize: tuple[float, float] = (10, 6),
    chart_class: str | None = None,
    kind: str = "static_chart",
    settings: dict | None = None,
) -> None:
    if sort:
        items = sorted(values.items(), key=lambda item: item[1], reverse=True)
    elif order is not None:
        items = [(key, values.get(key, 0)) for key in order]
    else:
        items = list(values.items())

    labels = [str(key) for key, _ in items]
    counts = [value for _, value in items]

    fig, ax = plt.subplots(figsize=figsize)
    _draw_bars(ax, labels, counts)
    ax.set_xlabel(xlabel)
    ax.set_ylabel(ylabel)
    ax.set_title(title)
    ax.text(0.98, 0.98, f"Total: {sum(counts)}", transform=ax.transAxes, ha="right", va="top")
    _save(fig, png, dpi)

    if txt is not None:
        merged = {
            "title": title,
            "dpi": dpi,
            "figsize": f"{figsize[0]:g}x{figsize[1]:g}",
            "sorted_descending": sort and order is None,
            **(settings or {}),
        }
        write_text_table(
            txt,
            pd.DataFrame({header[0]: labels, header[1]: counts}),
            chart_class=chart_class or "bar",
            kind=kind,
            settings=merged,
            image_path=png,
        )


def render_meetings(meetings: list[Meeting], metrics: list[MeetingMetrics], unclean: bool, out: Path, dpi: int, source: str, figsize, write_data: bool, settings: dict | None = None) -> None:
    labels = [meeting.label for meeting in meetings]
    totals = [metric.bsi_count for metric in metrics]
    prefix = _prefix(unclean)
    positions = range(len(labels))
    effective = figsize or (10, 7)

    fig, ax = plt.subplots(figsize=effective)
    ax.bar(positions, totals, width=0.6, label="Background")
    for position, total in zip(positions, totals):
        ax.text(position, total + 0.2, str(total), ha="center", fontsize=12)
    ax.set_xticks(list(positions))
    ax.set_xticklabels(labels)
    ax.set_title(_title(unclean, f"{source} Contributions per Meeting"))
    for label in ax.get_xticklabels():
        label.set_rotation(90)
    ax.text(len(labels) - 1, max(totals, default=0), f"Total: {sum(totals)}", ha="right", va="top")
    png = out / f"{prefix}contributions_per_meeting.png"
    _save(fig, png, dpi)
    if write_data:
        write_text_table(
            sidecar_path(png),
            pd.DataFrame({"Meeting": labels, f"{_column_prefix(unclean)}{_source_column(source)}-Contributions": totals}),
            chart_class="meetings",
            kind="static_chart",
            settings={**(settings or {}), "chart_type": "bar", "dpi": dpi, "figsize": f"{effective[0]:g}x{effective[1]:g}"},
            image_path=png,
        )


def render_meetings_positive(meetings: list[Meeting], metrics: list[MeetingMetrics], unclean: bool, out: Path, dpi: int, source: str, figsize, write_data: bool, settings: dict | None = None) -> None:
    labels = [meeting.label for meeting in meetings]
    totals = [metric.bsi_count for metric in metrics]
    positives = [metric.bsi_positive for metric in metrics]
    prefix = _prefix(unclean)
    positions = range(len(labels))
    effective = figsize or (10, 7)

    fig, ax = plt.subplots(figsize=effective)
    ax.bar(positions, totals, width=0.6, label="Background")
    ax.bar(positions, positives, width=0.3, color="yellow", label="Foreground")
    for position, total, positive in zip(positions, totals, positives):
        ax.text(position, total + 0.2, f"{positive}/{total}", ha="center", fontsize=12)
    ax.set_xticks(list(positions))
    ax.set_xticklabels(labels)
    ax.set_title(_title(unclean, f"{source} Contributions per Meeting (positive outcome)"))
    for label in ax.get_xticklabels():
        label.set_rotation(90)
    ax.text(len(labels) - 1, max(totals, default=0), f"Total: {sum(totals)}", ha="right", va="top")
    png = out / f"{prefix}contributions_per_meeting_positive.png"
    _save(fig, png, dpi)
    if write_data:
        write_text_table(
            sidecar_path(png),
            pd.DataFrame(
                {"Meeting": labels, f"{_column_prefix(unclean)}{_source_column(source)}-Contributions": totals, "positive_outcome": positives}
            ),
            chart_class="meetings-positive",
            kind="static_chart",
            settings={**(settings or {}), "chart_type": "bar_overlay_positive", "dpi": dpi, "figsize": f"{effective[0]:g}x{effective[1]:g}"},
            image_path=png,
        )


def render_chart(
    key: str,
    meetings: list[Meeting],
    metrics: list[MeetingMetrics],
    unclean: bool,
    out: Path,
    dpi: int,
    source: str,
    figsize=None,
    write_data: bool = True,
    top: int = 15,
    source_regex: str | None = None,
) -> None:
    prefix = _prefix(unclean)
    first = meetings[0].label if meetings else ""
    labels = [meeting.label for meeting in meetings]
    settings: dict[str, object] = {
        "variant": "unclean" if unclean else "clean",
        "source": source,
        "meetings_count": len(meetings),
        "meetings_first": labels[0] if labels else "",
        "meetings_last": labels[-1] if labels else "",
        "meetings": labels,
    }
    if source_regex is not None:
        settings["source_filter"] = source_regex

    if key == "meetings":
        render_meetings(meetings, metrics, unclean, out, dpi, source, figsize, write_data, settings)
    elif key == "meetings-positive":
        render_meetings_positive(meetings, metrics, unclean, out, dpi, source, figsize, write_data, settings)
    elif key == "delegate":
        values = sum_dicts(metric.delegate for metric in metrics)
        save_bar(
            values,
            _title(unclean, f"Contributions per delegate since {first}"),
            "Contributions per delegate",
            "Contributions",
            out / f"{prefix}contributions_per_delegate.png",
            out / f"{prefix}contributions_per_delegate.txt" if write_data else None,
            ("Contributions per delegate", f"{_column_prefix(unclean)}BSI-Contributions"),
            dpi,
            sort=False,
            order=DELEGATES,
            figsize=figsize or (10, 6),
            chart_class="delegate",
            settings=settings,
        )
    elif key == "coop":
        values = _merge_case_variants(sum_dicts(metric.coop for metric in metrics))
        values = {name: count for name, count in values.items() if count}
        save_bar(
            values,
            _title(unclean, f"Contributions with cooperations since {first}"),
            "Contributions with cooperations",
            "Contributions",
            out / f"{prefix}contributions_coop.png",
            out / f"{prefix}contributions_coop.txt" if write_data else None,
            ("Contributions with cooperations", f"{_column_prefix(unclean)}{_source_column(source)}-Contributions"),
            dpi,
            figsize=figsize or (10, 6),
            chart_class="coop",
            settings=settings,
        )
    else:
        getters = {
            "spec": (lambda metric: metric.spec, "3GPP Specifications", "Contributions", "Spec", f"Contributions of {source} to the specifications", "contributions_per_spec"),
            "wi": (lambda metric: metric.wi, "WI of Contribution", "Contributions", "Work Item", f"Work Items of contributions of {source} to the specifications", "contributions_per_WI"),
            "scas": (lambda metric: metric.scas, "Contributors", "Contributions", "Contributor", f"Contributions per Contributor to SCAS related Work Items (Since {first})", "contributions_scas_per_contributor"),
        }
        getter, xlabel, ylabel, column, title, filename = getters[key]
        values = sum_dicts(getter(metric) for metric in metrics)
        if key == "scas":
            header = ("Contributor", f"{_column_prefix(unclean)}Contributions")
        else:
            header = (column, f"{_column_prefix(unclean)}{_source_column(source)}-Contributions")
        save_bar(
            values,
            _title(unclean, title),
            xlabel,
            ylabel,
            out / f"{prefix}{filename}.png",
            out / f"{prefix}{filename}.txt" if write_data else None,
            header,
            dpi,
            figsize=figsize or (10, 6),
            chart_class=key,
            settings=settings,
        )
