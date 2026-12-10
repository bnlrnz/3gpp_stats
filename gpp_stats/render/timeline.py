"""Line chart: top countries' participation share over time.

Small quarters (one ad-hoc meeting, or a handful of delegates) produce
100%-style spikes. This chart keeps the raw total on a secondary axis so those
periods are visible, and offers a rolling mean for the country lines.
"""

from __future__ import annotations

from pathlib import Path

from matplotlib.backends.backend_agg import FigureCanvasAgg
from matplotlib.figure import Figure

from .. import config
from ..analytics import series
from .sidecar import write_sidecar

_FALLBACK = ["#1f77b4", "#ff7f0e", "#2ca02c", "#d62728", "#9467bd",
             "#8c564b", "#e377c2", "#7f7f7f", "#bcbd22", "#17becf"]


def _top_countries(rows: list[dict], n: int) -> list[str]:
    totals: dict[str, float] = {}
    for row in rows:
        if row["country"] == "(unresolved)":
            continue
        totals[row["country"]] = totals.get(row["country"], 0.0) + row["n"]
    return [c for c, _ in sorted(totals.items(), key=lambda kv: kv[1], reverse=True)[:n]]


def _rolling(values: list[float], window: int) -> list[float]:
    if window <= 1:
        return values
    out = []
    for i in range(len(values)):
        chunk = [v for v in values[max(0, i - window + 1):i + 1]
                 if not (isinstance(v, float) and v != v)]
        current = values[i]
        if isinstance(current, float) and current != current:
            out.append(current)
        else:
            out.append(sum(chunk) / len(chunk) if chunk else current)
    return out


def _all_periods(first: str, last: str, grain: str) -> list[str]:
    """Fill calendar periods between first and last so gaps are visible."""
    if grain == "year":
        return [str(y) for y in range(int(first), int(last) + 1)]
    if grain == "month":
        y, m = int(first[:4]), int(first[5:7])
        end_y, end_m = int(last[:4]), int(last[5:7])
        out = []
        while (y, m) <= (end_y, end_m):
            out.append(f"{y:04d}-{m:02d}")
            m += 1
            if m > 12:
                y, m = y + 1, 1
        return out
    y, q = int(first[:4]), int(first[6:])
    end_y, end_q = int(last[:4]), int(last[6:])
    out = []
    while (y, q) <= (end_y, end_q):
        out.append(f"{y:04d}-Q{q}")
        q += 1
        if q > 4:
            y, q = y + 1, 1
    return out


def _color(country: str, index: int) -> str:
    return config.colors().get(country, _FALLBACK[index % len(_FALLBACK)])


def make_timeline(con, out: str | Path = "out/country_attendance_timeline.png", grain: str = "quarter",
                  top: int = 6, smooth: int = 4, min_attendees: float = 0,
                  presence: str = "confirmed", basis: str = "owner",
                  version: int = 1, weighted: bool = False,
                  period: tuple[str, str] | None = None) -> Path:
    rows = series.country_series(con, version=version, basis=basis,
                                 presence=presence, grain=grain,
                                 weighted=weighted, period=period)
    if not rows:
        raise ValueError("no data for the requested selection")

    periods = _all_periods(min(r["period"] for r in rows),
                           max(r["period"] for r in rows), grain)
    totals = {p: 0.0 for p in periods}
    counts: dict[str, dict[str, float]] = {}
    for row in rows:
        totals[row["period"]] += row["n"]
        counts.setdefault(row["country"], {}).setdefault(row["period"], 0.0)
        counts[row["country"]][row["period"]] += row["n"]

    active = [totals[p] > 0 and totals[p] >= min_attendees for p in periods]
    if not any(active):
        raise ValueError("no periods above --min-attendees")

    nan = float("nan")
    countries = _top_countries(rows, top)
    fig = Figure(figsize=(12, 6))
    FigureCanvasAgg(fig)
    ax = fig.add_subplot(111)

    presence_label = {
        "confirmed": "confirmed participation (physical + remote)",
        "confirmed_f2f": "confirmed physical attendance",
        "registered": "registrations",
        "online": "online participation",
    }.get(presence, presence)

    x = list(range(len(periods)))
    for i, country in enumerate(countries):
        shares = [(100.0 * counts.get(country, {}).get(p, 0.0) / (totals[p] or 1)
                   if active[j] else nan)
                  for j, p in enumerate(periods)]
        ax.plot(x, _rolling(shares, smooth), marker="o", linewidth=2,
                label=config.display_name(country), color=_color(country, i))

    ax.set_xticks(x)
    step = max(1, len(periods) // 12)
    ax.set_xticklabels([p if i % step == 0 else "" for i, p in enumerate(periods)],
                       rotation=45, ha="right")
    ax.set_ylabel(f"share of {presence_label} (%)")
    ax.set_ylim(bottom=0)
    ax.grid(axis="y", alpha=0.25)

    raw_totals = [totals[p] if active[i] else nan
                  for i, p in enumerate(periods)]
    ax2 = ax.twinx()
    ax2.plot(x, raw_totals, color="#b0b0b0", linestyle="--", linewidth=1,
             marker=".", label="total attendees")
    ax2.set_ylabel("total attendees (raw)")
    ax2.set_ylim(bottom=0)

    window = f"{smooth}-period rolling mean" if smooth > 1 else "raw"
    ax.set_title(f"Top {len(countries)} countries by 3GPP participation - "
                 f"{grain}ly\n{presence_label}, {window}")
    lines = ax.get_legend_handles_labels()
    lines2 = ax2.get_legend_handles_labels()
    ax.legend(lines[0] + lines2[0], lines[1] + lines2[1],
              loc="upper left", bbox_to_anchor=(1.08, 1.0), fontsize=8)
    fig.subplots_adjust(right=0.78, bottom=0.22)

    out = Path(out)
    out.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(out, dpi=150)

    rows = []
    for i, country in enumerate(countries):
        shares = [(100.0 * counts.get(country, {}).get(p, 0.0) / (totals[p] or 1)
                   if active[j] else nan)
                  for j, p in enumerate(periods)]
        smoothed = _rolling(shares, smooth)
        for j, p in enumerate(periods):
            rows.append({"period": p, "country": config.display_name(country),
                         "share_pct": shares[j],
                         "smoothed_share_pct": smoothed[j],
                         "total_attendees": totals[p] if active[j] else nan,
                         "active": active[j]})
    write_sidecar(out, "country_timeline",
                  {"grain": grain, "top": top, "smooth": smooth,
                   "min_attendees": min_attendees, "presence": presence,
                   "basis": basis, "version": version, "weighted": weighted,
                   "period": list(period) if period else None,
                   "dpi": 150, "figsize": "12x6"},
                  ["period", "country", "share_pct", "smoothed_share_pct",
                   "total_attendees", "active"], rows)
    return out
