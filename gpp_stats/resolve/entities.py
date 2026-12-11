"""Organisation name normalisation and subsidiary stripping."""

from __future__ import annotations

import re

_QUALIFIERS = [
    r"\s+(germany|india|uk|france|us|united states|china|japan|korea|sweden|finland).*$",
    r"\s+(r&d|research|institute|lab|limited|ltd|inc|corporation|corp|co\.?|company|gmbh|ag|se|plc|oy).*$",
    r"\s+(communications|telecommunications|telecom|mobile|electronics|technologies|technology).*$",
]


def normalize_name(name: str) -> str:
    cleaned = re.sub(r"[^0-9a-z&]+", " ", (name or "").lower())
    return re.sub(r"\s+", " ", cleaned).strip()


def base_name(name: str) -> str:
    """Strip geographic and legal qualifiers: 'Nokia Germany' -> 'nokia'."""
    result = normalize_name(name)
    for pattern in _QUALIFIERS:
        result = re.sub(pattern, "", result, flags=re.IGNORECASE)
    return result.strip()
