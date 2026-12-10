"""Chart-class descriptions and ``.txt`` sidecars for generated images.

Format aligned with ``gppstats.descriptions`` in this repo: every image
written by the render layer (``.png`` / ``.gif``) is accompanied by a
plain-text sidecar whose file name is the image file name with only the
final extension replaced by ``.txt``
(``country_attendance_timeline.png`` -> ``country_attendance_timeline.txt``,
``country_shares_timeline.gif`` -> ``country_shares_timeline.txt``).
The sidecar is a CSV table (the
data shown in the image) preceded by a machine-readable comment header:
one ``# key: value`` line per setting (chart class, kind, description,
image file, then the generation settings in the caller's order), terminated
by a ``# ---`` separator.  Header values are single-line (lists are joined
with ``"; "``) and there is deliberately no timestamp, so regenerating with
the same settings yields identical sidecars.
"""

from __future__ import annotations

import csv
import math
from pathlib import Path
from typing import Iterable, Mapping, Sequence

# Generic (setting-independent) description of each chart/animation class
# this tool can generate, keyed by the class name used in sidecar headers.
CHART_DESCRIPTIONS: dict[str, str] = {
    "country_pie": (
        "Delegate share by country as a pie — shows the largest contributing "
        "countries and the others/unresolved remainder for the selected period"
    ),
    "roles_pie": (
        "Chair and vice-chair positions by country as paired pies — shows how "
        "leadership roles are distributed across countries"
    ),
    "country_timeline": (
        "Attendance over time for the top countries (smoothed) — shows "
        "growth, face-to-face peaks and long-term trends per country"
    ),
    "animated_pie": (
        "Animated pie of delegate share by country over successive periods — "
        "shows how country shares evolve over time with fixed country order "
        "and colours"
    ),
    "group_bridges_heatmap": (
        "Heatmap of distinct people attending pairs of working groups — "
        "shows which groups share the same delegates and where cross-group "
        "overlap is strongest"
    ),
    "org_lift_heatmap": (
        "Heatmap of organisation co-presence lift — shows which "
        "organisations attend the same meetings more or less often than "
        "expected by chance"
    ),
}


def sidecar_path(image_path: str | Path) -> Path:
    """Sidecar for an image: same stem and directory, ``.txt`` extension."""
    return Path(image_path).with_suffix(".txt")


def _csv_value(value):
    if isinstance(value, float) and math.isnan(value):
        return ""
    return value


def _header_value(value: object) -> str:
    if isinstance(value, (list, tuple)):
        value = "; ".join(str(item) for item in value)
    return " ".join(str(value).splitlines()).strip()


def write_sidecar(image_path: str | Path, chart_class: str,
                  settings: Mapping | None, fieldnames: Sequence[str],
                  rows: Iterable[Mapping],
                  kind: str = "static_chart") -> Path:
    """Write the ``.txt`` sidecar next to ``image_path`` and return its path.

    ``rows`` must be the data actually plotted in the image.  The header is
    ``# key: value`` comments in a fixed order (chart class, kind,
    description, image file) followed by ``settings`` in the caller's order,
    then a ``# ---`` separator, then the CSV table.
    """
    if chart_class not in CHART_DESCRIPTIONS:
        raise ValueError(f"unknown chart class: {chart_class!r} "
                         f"(known: {', '.join(sorted(CHART_DESCRIPTIONS))})")
    image_path = Path(image_path)
    path = sidecar_path(image_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    rows = [{k: _csv_value(r.get(k)) for k in fieldnames} for r in rows]

    meta: list[tuple[str, object]] = [
        ("chart_class", chart_class),
        ("kind", kind),
        ("description", CHART_DESCRIPTIONS[chart_class]),
        ("image_file", image_path.name),
    ]
    meta.extend((settings or {}).items())
    lines = [f"# {key}: {_header_value(value)}" for key, value in meta]
    lines.append("# ---")

    with open(path, "w", newline="", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")
        writer = csv.DictWriter(f, fieldnames=list(fieldnames),
                                lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)
    return path
