"""Chart-class descriptions and text sidecars for generated images.

Naming scheme
-------------
Every generated image is accompanied by a plain-text sidecar whose file
name is the image file name with only the final extension replaced by
``.txt`` (see :func:`sidecar_path`)::

    contributions_per_spec.png        <-> contributions_per_spec.txt
    unclean_contributions_per_spec.png <-> unclean_contributions_per_spec.txt
    spec_timeline.gif                 <-> spec_timeline.txt
    contributions_per_WI_<meeting>.png <-> contributions_per_WI_<meeting>.txt

So the image and its data file always share one stem (including the
``unclean_`` variant prefix where present) and belong together from the
file name alone.

Sidecar format
--------------
The sidecar is a CSV table (the data shown in the image) preceded by a
machine-readable comment header: one ``# key: value`` line per setting,
terminated by a ``# ---`` separator line.  CSV parsers that support
comments (e.g. ``pandas.read_csv(path, comment="#")``) can read the
table directly; header values are single-line (lists are joined with
``"; "``).

``DESCRIPTIONS`` maps every chart/animation class this tool can create
to a generic description of the resulting image.  Classes are the chart
keys in ``gppstats.charts.STATIC_CHART_KEYS`` (static charts), the
``ANIMATION_CHART_KEYS`` keys suffixed ``_timeline`` (animated GIFs,
matching the ``<key>_timeline.gif`` output names), the two
single-meeting charts (``single-wi``, ``single-agenda``), and
``timeline`` as the umbrella class for all animations.
"""

from __future__ import annotations

from pathlib import Path
from typing import Mapping

import pandas as pd

DESCRIPTIONS: dict[str, str] = {
    # --- static charts (one PNG per class, see STATIC_CHART_KEYS) ---
    "meetings": (
        "Bar chart of the total number of contributions from the selected source "
        "per SA3 meeting, in meeting order — shows contribution volume per meeting "
        "and how it develops over time."
    ),
    "meetings-positive": (
        "Bar chart of contributions from the selected source per SA3 meeting with "
        "the positively decided contributions (approved, agreed, merged, endorsed) "
        "overlaid as a narrower foreground bar — shows total volume and outcome "
        "quality per meeting."
    ),
    "spec": (
        "Bar chart of contributions from the selected source grouped by 3GPP "
        "specification (the Spec column, also matched in the title) — shows which "
        "specifications the contributions address and how strongly."
    ),
    "wi": (
        "Bar chart of contributions from the selected source grouped by related "
        "work item — shows which work items the contributions target."
    ),
    "scas": (
        "Bar chart of contributions to SCAS-related work items grouped by "
        "contributing company/organisation (all sources) — shows who contributes "
        "to SCAS work and in what volume."
    ),
    "delegate": (
        "Bar chart of contributions per named BSI delegate (matched on the "
        "Contact column, in a fixed delegate order) — shows how contributions "
        "are distributed across the delegates."
    ),
    "coop": (
        "Bar chart of co-authored contributions from the selected source grouped "
        "by cooperation partner (co-authors other than the selected source, "
        "grouped per config) — shows who the selected source cooperates with."
    ),
    # --- single-meeting charts (one file, see `stats.py single`) ---
    "single-wi": (
        "Bar chart of contributions from the selected source in a single meeting, "
        "grouped by related work item — shows the work-item focus of that one "
        "meeting."
    ),
    "single-agenda": (
        "Bar chart of all documents in a single meeting grouped by agenda item "
        "description — shows that meeting's topic distribution."
    ),
    # --- animations (one GIF per chart key, "<key>_timeline.gif") ---
    "timeline": (
        "Animated timeline (GIF), one frame per meeting in meeting order — shows "
        "how the values evolve (or accumulate) meeting by meeting; categories, "
        "colours and scale are held stable across frames unless the settings "
        "say otherwise."
    ),
    "meetings_timeline": (
        "Animated timeline of the per-meeting bar chart: the bars for meetings "
        "up to the current frame appear one meeting at a time (cumulative mode) "
        "or only the current meeting is shown (single mode) — shows total "
        "contribution volume building up over the meetings."
    ),
    "meetings-positive_timeline": (
        "Animated timeline of the per-meeting positive-outcome chart: totals with "
        "the positively decided share overlaid are revealed meeting by meeting "
        "(cumulative) or shown per meeting (single) — shows volume and outcome "
        "quality developing over time."
    ),
    "spec_timeline": (
        "Animated timeline of contributions per specification: bars grow meeting "
        "by meeting (cumulative through the current meeting, or that meeting "
        "only in single mode), with a stable category order and colours — shows "
        "which specifications gain contributions over time."
    ),
    "wi_timeline": (
        "Animated timeline of contributions per related work item, accumulating "
        "(or per meeting in single mode) with stable order and colours — shows "
        "work items gaining contributions over time."
    ),
    "scas_timeline": (
        "Animated timeline of SCAS contributions per contributor, accumulating "
        "(or per meeting in single mode) — shows each contributor's SCAS activity "
        "building up over time."
    ),
    "delegate_timeline": (
        "Animated timeline of contributions per delegate, accumulating (or per "
        "meeting in single mode) — shows each delegate's contribution count "
        "building up over time."
    ),
    "coop_timeline": (
        "Animated timeline of co-authored contributions per cooperation partner, "
        "accumulating (or per meeting in single mode) — shows cooperation "
        "relationships and their volume developing over time."
    ),
}

# Alias: the map above covers both static and animated classes.
CHART_DESCRIPTIONS = DESCRIPTIONS


def description_for(chart_class: str) -> str:
    """Return the generic description for a chart/animation class."""
    return DESCRIPTIONS[chart_class]


def sidecar_path(image_path: Path | str) -> Path:
    """Return the text sidecar belonging to an image.

    The sidecar shares the image's stem and directory; only the final
    extension is replaced by ``.txt`` (``foo.png`` -> ``foo.txt``,
    ``foo.gif`` -> ``foo.txt``).
    """
    return Path(image_path).with_suffix(".txt")


def _header_value(value: object) -> str:
    if isinstance(value, (list, tuple)):
        value = "; ".join(str(item) for item in value)
    return " ".join(str(value).splitlines()).strip()


def write_text_table(
    txt_path: Path | str,
    frame: pd.DataFrame,
    *,
    chart_class: str,
    kind: str | None = None,
    settings: Mapping[str, object] | None = None,
    image_path: Path | str | None = None,
) -> Path:
    """Write the data of one image as a commented CSV text file.

    Header lines are ``# key: value`` in a fixed order (chart class,
    kind, description, image file) followed by ``settings`` in the
    caller's order, then a ``# ---`` separator, then the CSV table.
    ``settings`` may carry a ``description`` override for callers whose
    class is not in :data:`DESCRIPTIONS`.
    """
    settings = dict(settings or {})
    description = settings.pop("description", None) or DESCRIPTIONS.get(chart_class, "")

    meta: list[tuple[str, object]] = [("chart_class", chart_class)]
    if kind is not None:
        meta.append(("kind", kind))
    meta.append(("description", description))
    if image_path is not None:
        meta.append(("image_file", Path(image_path).name))
    meta.extend(settings.items())

    lines = [f"# {key}: {_header_value(value)}" for key, value in meta]
    lines.append("# ---")

    txt_path = Path(txt_path)
    txt_path.parent.mkdir(parents=True, exist_ok=True)
    txt_path.write_text("\n".join(lines) + "\n" + frame.to_csv(index=False))
    return txt_path


def frame_data(frames) -> pd.DataFrame:
    """Long-format table of animated frame values (frame, meeting, series, category, value)."""
    rows = []
    for index, frame in enumerate(frames, 1):
        for category, value in frame.values.items():
            rows.append((index, frame.label, frame.primary_name, category, value))
        if frame.secondary:
            for category, value in frame.secondary.items():
                rows.append((index, frame.label, frame.secondary_name, category, value))
    return pd.DataFrame(rows, columns=["frame", "meeting", "series", "category", "value"])
