from __future__ import annotations

import re
import warnings
from dataclasses import dataclass, field

import pandas as pd

from gpp_stats.resolve.source_bridge import split_sources

from .config import (
    BSI_SOURCE_REGEX,
    COOP_GROUPING,
    DELEGATES,
    SCAS_CONTRIBUTORS,
    SCAS_WI_REGEX,
)


def _contains(series: pd.Series, pattern: str) -> pd.Series:
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", UserWarning)
        return series.fillna("").astype(str).str.contains(pattern, regex=True)


def _text(series: pd.Series) -> pd.Series:
    return series.fillna("").astype(str)


def _sum_categories_keep_others(data: dict[str, int], categories: dict[str, list[str]]) -> dict[str, int]:
    results: dict[str, int] = {}
    used: set[str] = set()
    for category, keys in categories.items():
        results[category] = sum(data.get(key, 0) for key in keys)
        used.update(keys)
    for key, value in data.items():
        if key not in used:
            results[key] = value
    return results


def _merge_case_variants(data: dict[str, int]) -> dict[str, int]:
    """Merge keys differing only in case (Vivo/vivo, Orange/ORANGE).

    Canonical spelling is deterministic (not count-based, so per-meeting
    merging and later re-merging after summation agree): prefer a
    mixed-case spelling, then alphabetical. Callers merging across
    meetings must re-apply this after summing, since a meeting whose
    only spelling is ``ORANGE`` would otherwise reintroduce it.
    """
    by_lower: dict[str, list[tuple[str, int]]] = {}
    for key, value in data.items():
        by_lower.setdefault(key.lower(), []).append((key, value))

    def canonical(items: list[tuple[str, int]]) -> str:
        return sorted(
            items,
            key=lambda item: (item[0].upper() == item[0] or item[0].lower() == item[0], item[0]),
        )[0][0]

    return {canonical(items): sum(v for _, v in items) for items in by_lower.values()}


def sum_dicts(dicts) -> dict[str, int]:
    result: dict[str, int] = {}
    for values in dicts:
        for key, value in values.items():
            result[key] = result.get(key, 0) + value
    return result


@dataclass
class MeetingMetrics:
    bsi_total: int = 0
    bsi_count: int = 0
    bsi_clean: int = 0
    bsi_positive: int = 0
    spec: dict[str, int] = field(default_factory=dict)
    wi: dict[str, int] = field(default_factory=dict)
    agenda: dict[str, int] = field(default_factory=dict)
    scas: dict[str, int] = field(default_factory=dict)
    delegate: dict[str, int] = field(default_factory=dict)
    coop: dict[str, int] = field(default_factory=dict)


def compute_meeting(df: pd.DataFrame, unclean: bool, source_regex: str) -> MeetingMetrics:
    source = _contains(df["Source"], source_regex)
    revised = _contains(df["TDoc Status"], "revised")
    keep = source if unclean else source & ~revised
    not_revised = pd.Series(True, index=df.index) if unclean else ~revised

    metrics = MeetingMetrics()
    metrics.bsi_total = int(source.sum())
    metrics.bsi_clean = int((source & ~revised).sum())
    metrics.bsi_count = metrics.bsi_total if unclean else metrics.bsi_clean
    metrics.bsi_positive = int((source & _contains(df["TDoc Status"], "approved|agreed|merged|endorsed")).sum())
    for spec in pd.unique(df.loc[source, "Spec"]):
        if pd.isna(spec):
            continue
        spec = str(spec)
        if re.match(r"^\d\d\.\d\d$", spec):
            spec += "0"
        try:
            in_title = _contains(df["Title"], spec)
        except re.error:
            in_title = _contains(df["Title"], re.escape(spec))
        count = int((keep & ((_text(df["Spec"]) == spec) | in_title)).sum())
        metrics.spec[spec] = metrics.spec.get(spec, 0) + count

    wids = list(set(df.loc[source, "Related WIs"]))
    parts = [str(wi).split(", ") for wi in wids]
    for wi in [part for row in parts for part in row]:
        if wi == "nan":
            continue
        count = int((keep & (_text(df["Related WIs"]) == wi)).sum())
        if count:
            metrics.wi[wi] = metrics.wi.get(wi, 0) + count

    for item in pd.unique(df["Agenda item description"]):
        if pd.isna(item):
            continue
        item = str(item)
        count = int((not_revised & (_text(df["Agenda item description"]) == item)).sum())
        if count:
            metrics.agenda[item] = metrics.agenda.get(item, 0) + count

    scas = not_revised & _contains(df["Related WIs"], SCAS_WI_REGEX)
    for contributor, regex in SCAS_CONTRIBUTORS.items():
        metrics.scas[contributor] = int((scas & _contains(df["Source"], regex)).sum())

    for name in DELEGATES:
        metrics.delegate[name] = int(_contains(df["Contact"], name).sum())

    coop_raw: dict[str, int] = {}
    for source_name in _text(df.loc[source, "Source"]):
        source_name = source_name.replace("Nokia, Nokia Shanghai Bell", "Nokia")
        source_name = source_name.replace("Huawei, HiSilicon", "Huawei")
        # split_sources splits only on commas/semicolons outside
        # parentheses and merges legal-suffix fragments ("Inc", "Ltd.",
        # ...) back onto the previous organisation.
        parts = split_sources(source_name)
        if len(parts) < 2:
            continue
        for part in parts:
            # Every BSI spelling ("BSI", "BSI (DE)", "BSI(DE)", "BSI
            # (Germany)", "Federal Office ... (BSI)") is the selected
            # source itself and reduces to "" here -- never a partner.
            partner = re.sub(BSI_SOURCE_REGEX, "", part).strip(" ,")
            if partner:
                coop_raw[partner] = coop_raw.get(partner, 0) + 1
    grouped = _sum_categories_keep_others(_merge_case_variants(coop_raw), COOP_GROUPING)
    metrics.coop = {key: value for key, value in grouped.items() if value}
    return metrics
