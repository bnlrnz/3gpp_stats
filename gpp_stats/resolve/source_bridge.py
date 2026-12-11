"""Bridge raw TDoc *Source* cells to organisations and owner countries.

A Source cell may list several organisations (``"Huawei, HiSilicon"``),
a single organisation whose legal suffix contains a comma
(``"vivo Mobile Communication Co., Ltd."``), or a functional role
(``"SA WG3 Chair"``). This module splits such a cell into individual
organisations and classifies each part as a company (with an owner
country from :func:`gpp_stats.resolve.ownership.resolve_v1`) or an
institution (no country, excluded from country charts).

Attribution weight downstream is ``1/len(parts)`` per TDoc. It is not
baked into classification: :func:`classify_part` returns ``weight=1.0``
(a lone part) and :func:`resolve_sources` sets each part's ``weight``
to ``1/len(parts)``.

:func:`company_key` is the grouping key shared by TDoc Source parts
and portal attendance org names: variants of the same company render
identical (see its docstring). It is deliberately distinct from
``OrgInfo.canonical``, which preserves the part's own display form
(``HiSilicon`` stays ``HiSilicon`` and keys to ``hisilicon`` --
Huawei and HiSilicon are separate entities).

Canonical display name: the stripped original part, preserving its
casing (``HiSilicon`` stays ``HiSilicon``, unlike a title-cased seed
key). The one exception is a seed/base *prefix* match (e.g.
``"Qualcomm Incorporated"`` -> seed key ``qualcomm``): then the
original tokens forming the seed key are kept (``Qualcomm``), which
groups legal-suffix variants together without mangling acronyms.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, replace

from .entities import base_name, normalize_name
from .ownership import (
    _candidates,
    canonical_country,
    resolve_v1,
    seed_key,
    seed_normalized,
)

__all__ = [
    "OrgInfo",
    "split_sources",
    "classify_part",
    "resolve_sources",
    "company_key",
]

# Tokens that make up a legal-form suffix. A comma/semicolon fragment
# consisting solely of these belongs to the previous organisation,
# e.g. the "Ltd." in "vivo Mobile Communication Co., Ltd.".
_LEGAL_SUFFIX_TOKENS = {
    "ltd", "limited", "inc", "incorporated", "corp", "corporation",
    "co", "company", "gmbh", "ag", "kg", "kgaa", "ohg", "plc", "llc",
    "llp", "lp", "pty", "bv", "nv", "sa", "sarl", "sas", "spa", "srl",
    "oy", "ab", "as", "se", "kk", "gk", "sdn", "bhd", "pte",
}

# Functional roles: chair/secretary roles and shorthand group codes
# such as "SA3", "RAN2", "CT1", "TSG SA", "SA WG3 Chair".
_FUNCTIONAL_RE = re.compile(
    r"(chair|secretary|vice[\s-]?chair)", re.IGNORECASE
)
_GROUP_CODE_RE = re.compile(r"^(SA|TSG|WG|RAN|CT)\d*(\s|$)", re.IGNORECASE)

# Known institutions / SDOs, by normalised name or normalised prefix
# (normalize_name turns "ITU-T" into "itu t"). These are institutions
# even where the seed lists them with country "International".
_INSTITUTION_NAMES = {
    "ietf", "gcf", "sa3 li", "not treated",
    "mcc",
    "mobile competence centre",
    "mobile competence center",
    "etsi",
    "european telecommunications standards institute",
    "gsma",
    "gsm association",
    "itu",
    "itu t",
    "international telecommunication union",
    "3gpp",
    "sa wg",
    "tsg sa",
}
_INSTITUTION_PREFIXES = (
    "mcc",
    "mobile competence centre",
    "mobile competence center",
    "etsi",
    "gsma",
    "gsm association",
    "itu t",
    "itu",
    "3gpp",
    "sa wg",
)


# Grouping aliases applied in company_key: subsidiary/parent and
# variant names that the seed lists (or would list) under distinct
# keys but that denote one company. Note Huawei and HiSilicon are
# deliberately NOT aliased: related, but handled as separate entities.
# The BSI variants are one German federal office.
_GROUP_ALIASES = {
    "radix security": "montsecure",
    "radix": "montsecure",
    "docomo": "ntt docomo",
    "xidian": "xidian university",
    "pml": "purple mountain laboratories",
    "home offi": "home office",
    "tim": "telecom italia",
    "telecom italia mobile": "telecom italia",
    "charter": "charter communications",
    "china telecommunications": "china telecom",
    "china telecommunications corp": "china telecom",
    "china telecomunication corp": "china telecom",
    "bsi de": "bsi",
    "bsi germany": "bsi",
    "federal office for information security bsi": "bsi",
    "federal office for information security": "bsi",
}


@dataclass
class OrgInfo:
    raw: str
    canonical: str
    kind: str  # "company" | "institution"
    country: str | None  # owner-country display name, or None
    method: str  # resolve_v1 method, or "institution"
    confidence: float
    weight: float = 1.0  # 1/len(parts) when set by resolve_sources


def _is_legal_fragment(fragment: str) -> bool:
    tokens = normalize_name(fragment).split()
    return bool(tokens) and all(t in _LEGAL_SUFFIX_TOKENS for t in tokens)


# A lone geographic fragment after a company name belongs to that
# company ("InterDigital, Europe, Ltd."), not to a phantom "Europe".
_GEOGRAPHIC_FRAGMENTS = {"europe", "international", "global", "worldwide"}

# Source cells sometimes contain a bare TDoc number instead of a
# company ("C4-224418", "S2-2306210"): junk, never an organisation.
_TDOC_JUNK_RE = re.compile(r"^[A-Za-z]+[0-9]+-[0-9]+$")


def split_sources(raw: str | None) -> list[str]:
    """Split a TDoc Source cell into individual organisations.

    Splits on commas and semicolons outside parentheses, but merges a
    fragment that is a legal suffix (``Ltd.``, ``Inc.``, ``Co.``,
    ``GmbH`` ...) back onto the previous fragment. Empty/None -> [].
    """
    if not raw:
        return []
    text = str(raw).strip()
    if not text:
        return []
    # Bracket annotations ("Ericsson [was: ...]", "[Rapporteur]",
    # "[OPPO, CATT]") are not organisations: drop "[was: ...]" spans
    # and remaining brackets, and unwrap "Rapporteur (Orange)".
    text = re.sub(r"\[was:[^\]]*\]", "", text, flags=re.I)
    text = re.sub(r"rapporteurs?\s*\(([^)]*)\)", r"\1", text, flags=re.I)
    text = re.sub(r"\[\s*rapporteurs?\s*\]", "", text, flags=re.I)
    text = text.replace("[", "").replace("]", "")

    fragments: list[str] = []
    depth = 0
    current: list[str] = []
    for ch in text:
        if ch == "(":
            depth += 1
        elif ch == ")" and depth > 0:
            depth -= 1
        if ch in ",;" and depth == 0:
            fragments.append("".join(current))
            current = []
        else:
            current.append(ch)
    fragments.append("".join(current))

    parts: list[str] = []
    for fragment in fragments:
        fragment = fragment.strip()
        if not fragment:
            continue
        if parts and (_is_legal_fragment(fragment)
                      or normalize_name(fragment) in _GEOGRAPHIC_FRAGMENTS):
            parts[-1] = f"{parts[-1]}, {fragment}"
        else:
            parts.append(fragment)
    return parts


def _canonical(part: str, key: str | None) -> str:
    """Display name for grouping; see module docstring for the choice."""
    stripped = part.strip()
    if key is None:
        return stripped
    normalized = normalize_name(stripped)
    if normalized == key:
        return stripped
    # Seed/base prefix match: keep the original tokens that form the
    # seed key, e.g. "Qualcomm Incorporated" -> "Qualcomm".
    if normalized.startswith(key + " "):
        n_tokens = len(key.split())
        candidate = " ".join(stripped.split()[:n_tokens]).strip(" ,")
        if normalize_name(candidate) == key:
            return candidate
    return stripped


def _is_institution(part: str) -> bool:
    if _TDOC_JUNK_RE.match(part.strip()):
        return True
    normalized = normalize_name(part)
    if normalized.startswith("rapporteur"):
        return True
    if normalized == "ietf" or normalized.startswith("ietf "):
        return True
    # Compressed TDoc numbers without a dash ("S3I230421", "RP242389").
    if re.fullmatch(r"[a-z]{2,4}[0-9]{5,}", normalized):
        return True
    if _FUNCTIONAL_RE.search(part) or _GROUP_CODE_RE.match(part.strip()):
        return True
    normalized = normalize_name(part)
    if normalized in _INSTITUTION_NAMES:
        return True
    return any(
        normalized == prefix or normalized.startswith(prefix + " ")
        for prefix in _INSTITUTION_PREFIXES
    )


def classify_part(part: str) -> OrgInfo:
    """Classify one split Source part as a company or an institution."""
    raw = (part or "").strip()
    if not raw:
        return OrgInfo(raw="", canonical="", kind="company", country=None,
                       method="unresolved", confidence=0.0)

    if _is_institution(raw):
        return OrgInfo(raw=raw, canonical=raw, kind="institution",
                       country=None, method="institution", confidence=1.0)

    resolution = resolve_v1(raw, None)
    return OrgInfo(
        raw=raw,
        canonical=_canonical(raw, seed_key(raw)),
        kind="company",
        country=canonical_country(resolution.owner_country),
        method=resolution.method,
        confidence=resolution.confidence,
    )


def company_key(part: str) -> str:
    """Grouping key rendering variants of one company identical.

    Works across both vocabularies: single TDoc Source parts (split
    with :func:`split_sources` first) and portal attendance org names.
    Steps, on the normalised name:

    1. explicit grouping aliases (the ``bsi (de)`` / ``bsi (germany)``
       / Federal Office for Information Security variants -> ``bsi``;
       ``docomo`` -> ``ntt docomo``; ``china telecommunications`` ->
       ``china telecom``);
    2. the first :func:`gpp_stats.resolve.ownership._candidates`
       prefix present in ``seed_normalized()`` (legal/geographic
       suffixes dropped), mapped through the same aliases;
    3. ``seed_key(part)`` substring/override fallback, which catches
       infixes such as ``Oy LM Ericsson AB`` -> ``ericsson``;
    4. ``base_name(part)`` (legal/geographic qualifiers stripped);
    5. the normalised name itself.

    Examples: ``HUAWEI TECHNOLOGIES Co. Ltd.``, ``Ericsson LM``,
    ``Oy LM Ericsson AB``, ``Nokia Germany`` and all BSI variants
    key to ``huawei`` / ``ericsson`` / ``nokia`` / ``bsi``
    respectively. Empty input -> ``""``.
    """
    normalized = normalize_name(part or "")
    if not normalized:
        return ""
    if normalized in _GROUP_ALIASES:
        return _GROUP_ALIASES[normalized]

    known = seed_normalized()
    for candidate in _candidates(normalized):
        if candidate in known:
            return _GROUP_ALIASES.get(candidate, candidate)

    key = seed_key(part)
    if key is not None:
        return _GROUP_ALIASES.get(key, key)

    base = base_name(part)
    return _GROUP_ALIASES.get(base, base) or normalized


def resolve_sources(raw: str | None) -> list[OrgInfo]:
    """Split a Source cell and classify each part.

    Each part's ``weight`` is ``1/len(parts)``; downstream charts
    attribute that share to the part's country (companies only).
    """
    parts = split_sources(raw)
    if not parts:
        return []
    weight = 1.0 / len(parts)
    return [replace(classify_part(part), weight=weight) for part in parts]
