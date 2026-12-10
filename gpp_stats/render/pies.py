"""Pie charts. Rendering only: all counts come from analytics.aggregates."""

from __future__ import annotations

import sqlite3
from pathlib import Path

import matplotlib
import matplotlib.pyplot as plt

from .. import config
from ..analytics.aggregates import CountryShares, country_shares
from .sidecar import write_sidecar


def _prep(shares: CountryShares, n: int):
    top = shares.top(n)
    labels = [f"{config.display_name(k)}: {v:g}" for k, v in top.rows]
    values = [v for _, v in top.rows]
    keys = [config.display_name(k) for k, _ in top.rows]
    return labels, values, keys


def _pct_labels(keys: list[str], values: list[float]) -> list[str]:
    total = sum(values) or 1.0
    return [f"{k} - {v:g} ({100 * v / total:.2f} %)" for k, v in zip(keys, values)]


def _colors_for(keys: list[str]) -> list[str]:
    palette = config.colors()
    fallback = plt.cm.tab20.colors
    out = []
    i = 0
    for key in keys:
        if key in palette:
            out.append(palette[key])
        else:
            out.append(fallback[i % len(fallback)])
            i += 1
    return out


def plot_country_pie(shares: CountryShares, title: str, note: str | None = None,
                     n: int = 13, ax=None):
    ax = ax or plt.gca()
    _labels, values, keys = _prep(shares, n)
    patches, _ = ax.pie(values, colors=_colors_for(keys), radius=1.2, startangle=0)
    ax.legend(patches, _pct_labels(keys, values), bbox_to_anchor=(-.3, .55))
    if note:
        title = f"{title}\n{note}"
    ax.set_title(title, pad=40)
    return ax


def plot_roles(con: sqlite3.Connection, version: int = 1, basis: str = "owner",
               presence: str = "confirmed_f2f", weighted: bool = False,
               period: tuple[str, str] | None = None,
               title_suffix: str = "", out: str | Path | None = None,
               show: bool = False):
    chair = country_shares(con, version=version, basis=basis, presence=presence,
                           weighted=weighted, role_classes=["chair", "subgroup_chair"],
                           period=period)
    vice = country_shares(con, version=version, basis=basis, presence=presence,
                          weighted=weighted, role_classes=["vice_chair"], period=period)

    fig, ax = plt.subplots(1, 2, figsize=(18, 7))
    fig.subplots_adjust(wspace=0.9)
    cl, cv, ck = _prep(chair, 9)
    vl, vv, vk = _prep(vice, 9)
    patches_l, _ = ax[0].pie(cv, colors=_colors_for(ck), radius=1.0)
    ax[0].legend(patches_l, _pct_labels(ck, cv), fontsize=8, loc="center left",
                 bbox_to_anchor=(1.05, 0.5))
    ax[0].set_title(f"Chair positions by country{title_suffix}")
    patches_r, _ = ax[1].pie(vv, colors=_colors_for(vk), radius=1.0)
    ax[1].legend(patches_r, _pct_labels(vk, vv), fontsize=8, loc="center left",
                 bbox_to_anchor=(1.05, 0.5))
    ax[1].set_title(f"Vice-chair positions by country{title_suffix}")
    if out:
        _save(fig, out)
        rows = []
        for series_name, keys, values in (("chair", ck, cv),
                                          ("vice_chair", vk, vv)):
            total = sum(values) or 1.0
            rows += [{"series": series_name, "country": k, "value": v,
                      "share_pct": 100 * v / total}
                     for k, v in zip(keys, values)]
        write_sidecar(out, "roles_pie",
                      {"version": version, "basis": basis,
                       "presence": presence, "weighted": weighted,
                       "period": list(period) if period else None, "top": 9,
                       "dpi": 150, "figsize": "18x7"},
                      ["series", "country", "value", "share_pct"], rows)
    if show:
        plt.show()
    return fig


def report(con: sqlite3.Connection, version: int = 1, basis: str = "owner",
           presence: str = "confirmed_f2f", weighted: bool = False,
           period: tuple[str, str] | None = None, out: str | Path | None = None,
           show: bool = False) -> CountryShares:
    shares = country_shares(con, version=version, basis=basis, presence=presence,
                            weighted=weighted, period=period)
    span = f"{period[0]} to {period[1]}" if period else "all dates"
    title = ("Delegates to 3GPP meetings, grouped by country of 'Hiring Company'\n"
             f"{span}")
    fig, ax = plt.subplots()
    plot_country_pie(shares, title, note=shares.coverage_note(), ax=ax)
    if out:
        _save(fig, out)
        top = shares.top(13)
        total = sum(v for _, v in top.rows) or 1.0
        rows = [{"country": config.display_name(k), "value": v,
                 "share_pct": 100 * v / total} for k, v in top.rows]
        write_sidecar(out, "country_pie",
                      {"version": version, "basis": basis,
                       "presence": presence, "weighted": weighted,
                       "period": list(period) if period else None, "top": 13,
                       "dpi": 150},
                      ["country", "value", "share_pct"], rows)
    if show:
        plt.show()
    return shares


def _save(fig, out: str | Path) -> None:
    out = Path(out)
    out.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(out, dpi=150, bbox_inches="tight")
    plt.close(fig)


def use_headless() -> None:
    matplotlib.use("Agg")
