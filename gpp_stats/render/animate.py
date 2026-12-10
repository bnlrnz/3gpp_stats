"""Animated pie over time periods.

Uses the Agg canvas directly (no pyplot) so GIF rendering works headless.
"""

from __future__ import annotations

import io
from pathlib import Path

from matplotlib.backends.backend_agg import FigureCanvasAgg
from matplotlib.figure import Figure
from PIL import Image

from .. import config
from ..analytics import series
from .sidecar import write_sidecar


def _frame_data(rows: list[dict]):
    periods: list[str] = sorted({r["period"] for r in rows})
    by_period: dict[str, dict[str, float]] = {}
    for period in periods:
        counts: dict[str, float] = {}
        for r in rows:
            if r["period"] == period:
                counts[r["country"]] = counts.get(r["country"], 0.0) + r["n"]
        by_period[period] = counts
    return periods, by_period


def _fixed_countries(by_period: dict[str, dict[str, float]], top: int) -> list[str]:
    totals: dict[str, float] = {}
    for counts in by_period.values():
        for country, n in counts.items():
            totals[country] = totals.get(country, 0.0) + n
    named = sorted((c for c in totals if c != "(unresolved)"),
                   key=lambda c: totals[c], reverse=True)
    head = named[:top]
    keys = head + (["others"] if len(named) > top else [])
    if any(cnt.get("(unresolved)") for cnt in by_period.values()):
        keys.append("(unresolved)")
    return keys


_FALLBACK = ["#1f77b4", "#ff7f0e", "#2ca02c", "#d62728", "#9467bd",
             "#8c564b", "#e377c2", "#7f7f7f", "#bcbd22", "#17becf"]


def _color(key: str, index: int) -> str:
    palette = config.colors()
    if key == "(unresolved)":
        return palette.get("unresolved", "#000000")
    if key == "others":
        return palette.get("others", "#B0B0B0")
    return palette.get(key, _FALLBACK[index % len(_FALLBACK)])


def _values(counts: dict[str, float], keys: list[str]) -> list[float]:
    out = []
    for key in keys:
        if key == "others":
            head = keys[:-1] if keys[-1] == "(unresolved)" else keys
            out.append(sum(counts.get(c, 0.0) for c in counts
                           if c not in head and c != "(unresolved)"))
        else:
            out.append(counts.get(key, 0.0))
    return out


def make_gif(con, out: str | Path = "out/country_shares_timeline.gif", grain: str = "quarter",
             top: int = 13, fps: float = 1.5, presence: str = "confirmed_f2f",
             basis: str = "owner", version: int = 1, weighted: bool = False,
             period: tuple[str, str] | None = None) -> Path:
    rows = series.country_series(con, version=version, basis=basis,
                                 presence=presence, grain=grain,
                                 weighted=weighted, period=period)
    if not rows:
        raise ValueError("no data for the requested selection")
    periods, by_period = _frame_data(rows)
    keys = _fixed_countries(by_period, top)
    colors = [_color(k, i) for i, k in enumerate(keys)]
    duration = max(100, int(1000 / fps))

    frames: list[Image.Image] = []
    for p in periods:
        counts = by_period[p]
        values = _values(counts, keys)
        total = sum(values) or 1.0
        unresolved = counts.get("(unresolved)", 0.0)
        note = f"{100 * (total - unresolved) / total:.0f}% resolved"

        fig = Figure(figsize=(12, 7))
        FigureCanvasAgg(fig)
        ax = fig.add_subplot(111)
        patches, _ = ax.pie([v if v > 0 else 1e-12 for v in values],
                            colors=colors, radius=1.2, startangle=0)
        legend = [f"{config.display_name(k)} - {v:g} ({100 * v / total:.1f} %)"
                  for k, v in zip(keys, values)]
        ax.legend(patches, legend, bbox_to_anchor=(-0.35, 0.5))
        ax.set_title(f"Delegates by country of 'Hiring Company' - {p}\n"
                     f"confirmed physical attendance, {note}", pad=40)

        buf = io.BytesIO()
        fig.savefig(buf, format="png", dpi=100, bbox_inches="tight",
                    pad_inches=0.35)
        buf.seek(0)
        frames.append(Image.open(buf).convert("RGB"))

    width = max(f.width for f in frames)
    height = max(f.height for f in frames)
    normalized = []
    for frame in frames:
        canvas = Image.new("RGB", (width, height), "white")
        canvas.paste(frame, ((width - frame.width) // 2,
                             (height - frame.height) // 2))
        normalized.append(canvas)

    out = Path(out)
    out.parent.mkdir(parents=True, exist_ok=True)
    normalized[0].save(out, save_all=True, append_images=normalized[1:],
                       duration=duration, loop=0, optimize=True)

    rows = []
    for p in periods:
        values = _values(by_period[p], keys)
        total = sum(values) or 1.0
        rows += [{"period": p, "country": config.display_name(k),
                  "value": v, "share_pct": 100 * v / total}
                 for k, v in zip(keys, values)]
    write_sidecar(out, "animated_pie",
                  {"grain": grain, "top": top, "fps": fps,
                   "presence": presence, "basis": basis, "version": version,
                   "weighted": weighted,
                   "period": list(period) if period else None,
                   "dpi": 100, "figsize": "12x7"},
                  ["period", "country", "value", "share_pct"], rows,
                  kind="animation_timeline")
    return out
