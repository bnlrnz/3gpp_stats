"""Versioned organisation -> owner-country resolution.

Version 0 reproduces the legacy behaviour (frozen legacy mapping in
``data/legacy_companies_mapped.csv``, falling back to the portal's registration
country). Version 1 is the curated pipeline:

    review override -> curated seed -> subsidiary match -> policy keyword -> unresolved

Unresolved is a first-class outcome, never a guessed country.
"""

from __future__ import annotations

import csv
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

from .. import config
from .entities import normalize_name

_HERE = Path(__file__).resolve().parent
_ROOT = _HERE.parents[1]
_SEED = _HERE / "seed.csv"
_OVERRIDES = _HERE / "overrides.csv"
_LEGACY_CSV = _ROOT / "data" / "legacy_companies_mapped.csv"

# Legal forms and geographic qualifiers that may trail a company name.
_STOPWORDS = {
    "inc", "ltd", "limited", "corp", "corporation", "plc", "gmbh", "ag", "se",
    "oy", "ab", "as", "sa", "nv", "bv", "co", "company", "llc", "kk", "sas",
    "sarl", "spa", "srl", "group", "holding", "holdings", "the",
    "germany", "india", "uk", "france", "us", "china", "japan", "korea",
    "sweden", "finland", "europe", "international", "technologies", "technology",
    "communications", "telecom", "mobile", "electronics", "networks", "network",
}


@dataclass(frozen=True)
class Resolution:
    owner_country: str | None
    method: str
    confidence: float
    registration_country: str | None


def _read_csv(path: Path) -> dict[str, str]:
    if not path.exists():
        return {}
    with open(path, newline="", encoding="utf-8") as f:
        return {normalize_name(row["name"]): row["country"]
                for row in csv.DictReader(f)
                if row.get("name") and row.get("country")}


@lru_cache(maxsize=1)
def seed_normalized() -> dict[str, str]:
    return _read_csv(_SEED)


@lru_cache(maxsize=1)
def overrides_normalized() -> dict[str, str]:
    return _read_csv(_OVERRIDES)


def reload_overrides() -> None:
    overrides_normalized.cache_clear()


@lru_cache(maxsize=1)
def legacy_map() -> dict[str, str]:
    if not _LEGACY_CSV.exists():
        return {}
    with open(_LEGACY_CSV, newline="", encoding="utf-8") as f:
        return {row[0]: row[1] for row in csv.reader(f)
                if len(row) > 1 and row[0] != "Organization Name"}


def canonical_country(raw: str | None) -> str | None:
    """Apply the country policy: Taiwan separate, Hong Kong -> China."""
    if not raw:
        return None
    up = raw.strip().upper()
    if up in ("TAIWAN", "TAIWAN, PROVINCE OF CHINA"):
        return "Taiwan"
    if "HONG KONG" in up or up == "HK":
        return "China"
    names = config.labels().get("display_names", {})
    return names.get(up, raw.strip())


def resolve_v0(canonical_name: str, portal_country: str | None) -> Resolution:
    legacy = legacy_map()
    raw = legacy.get(canonical_name, portal_country)
    return Resolution(
        owner_country=canonical_country(raw),
        method="legacy_csv" if canonical_name in legacy else "portal_country",
        confidence=1.0 if canonical_name in legacy else 0.5,
        registration_country=canonical_country(portal_country),
    )


def _policy_match(normalized: str) -> str | None:
    for bucket, keywords in config.labels().get("country_buckets", {}).items():
        for keyword in keywords:
            if keyword in normalized:
                return bucket
    return None


def _candidates(normalized: str) -> list[str]:
    """Full name, then progressively shorter prefixes without legal/geo words."""
    tokens = [t for t in normalized.split() if t not in _STOPWORDS]
    out = [normalized]
    for i in range(len(tokens), 0, -1):
        out.append(" ".join(tokens[:i]))
    return list(dict.fromkeys(out))


def resolve_v1(canonical_name: str, portal_country: str | None) -> Resolution:
    normalized = normalize_name(canonical_name)
    registration = canonical_country(portal_country)

    # 0. human review wins
    overrides = overrides_normalized()
    if normalized in overrides:
        return Resolution(canonical_country(overrides[normalized]), "review", 1.0,
                          registration)

    known = seed_normalized()

    # 1. curated, exact
    if normalized in known:
        return Resolution(canonical_country(known[normalized]), "seed", 1.0, registration)

    # 2. subsidiary: drop legal/geographic suffixes, then token-prefix match
    for candidate in _candidates(normalized):
        if candidate in known:
            return Resolution(canonical_country(known[candidate]), "subsidiary", 0.9,
                              registration)
    for key, country in known.items():
        if normalized.startswith(key + " "):
            return Resolution(canonical_country(country), "subsidiary", 0.9, registration)

    # 3. explicit policy keywords (Taiwan/Hong Kong listed before China)
    matched = _policy_match(normalized)
    if matched:
        return Resolution(matched, "geographic", 0.6, registration)

    # 4. unresolved: do not guess
    return Resolution(None, "unresolved", 0.0, registration)


RESOLVERS = {0: resolve_v0, 1: resolve_v1}


def seed_key(name: str) -> str | None:
    """Canonical company key for grouping name variants, or None.

    Used to collapse 'NEC Corporation', 'NEC Corporation (ARIB)' and similar
    variants to one entity in mobility analysis.
    """
    normalized = normalize_name(name)
    if not normalized:
        return None
    if normalized in overrides_normalized():
        return normalized
    known = seed_normalized()
    if normalized in known:
        return normalized
    for candidate in _candidates(normalized):
        if candidate in known:
            return candidate
    padded = f" {normalized} "
    for key in sorted(known, key=len, reverse=True):
        if len(key) >= 3 and f" {key} " in padded:
            return key
    return None
