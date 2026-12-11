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
        "Bar chart of contributions from the selected source per SA3 meeting, in meeting order. "
        "Read: bar height = that meeting's output; sustained high bars = durable capacity, single "
        "spikes = meeting-specific pushes (hosting, deadlines, agenda peaks). Compare neighbouring "
        "meetings before calling a trend — one tall bar is an event, a rising run is a trend."
    ),
    "meetings-positive": (
        "Bar chart of contributions per SA3 meeting with positively decided ones (approved, agreed, "
        "merged, endorsed) as yellow foreground bar; labels read positive/total. Read: total height "
        "= volume, yellow share = success rate that meeting. Tall + mostly yellow = productive and "
        "effective; tall + little yellow = volume that stalls in process. Outcomes are as recorded in "
        "the TDoc list at export time, so recent meetings may still be pending."
    ),
    "spec": (
        "Bar chart of contributions by 3GPP specification (Spec column, also matched in the title). "
        "Read: tallest bars = the specs this source invests in; a profile dominated by one spec is a "
        "specialist, a flat spread a generalist. Caveat: title matching can count one document under "
        "several specs, so bars need not sum to the document total."
    ),
    "wi": (
        "Bar chart of contributions grouped by related work item. Read: tall bars = current work-item "
        "commitments. Work items are short-lived, so read this as a snapshot of where effort sits now, "
        "not as a ranking over time — for one meeting's focus use single-wi."
    ),
    "scas": (
        "Bar chart of contributions to SCAS-related work items by contributor (all sources). Read: "
        "bar length = who carries SCAS work and how much; locate the selected source's bar to see "
        "its SCAS weight relative to the field. Only documents whose Related WIs match SCAS count."
    ),
    "delegate": (
        "Bar chart of contributions per named BSI delegate (Contact column match, fixed order). "
        "Read: distribution of drafting/coordination load across the named people — tall bars are "
        "the usual contacts/authors. Documents whose Contact is nobody on the list are not shown, "
        "so bars need not sum to the BSI total."
    ),
    "coop": (
        "Bar chart of co-authored contributions by cooperation partner (co-authors in the Source cell "
        "other than the selected source, aliases grouped per config; Huawei and HiSilicon separate). "
        "Read: bar length = number of shared documents — the tallest bars are habitual allies, a long "
        "tail of 1-2s is incidental co-authorship. This counts shared docs, not influence within them."
    ),
    # --- single-meeting charts (one file, see `stats.py single`) ---
    "single-wi": (
        "Bar chart of the selected source's contributions in one meeting, grouped by work item "
        "(clean only). Read: this meeting's work-item focus — tall bars are what this source pushed "
        "that week. Compare across meetings (each file is separate) rather than over time in one chart."
    ),
    "single-agenda": (
        "Bar chart of all documents (every source) in one meeting, grouped by agenda item (clean "
        "only). Read: the meeting's topic distribution — tall bars are the agenda items that consumed "
        "the meeting. Only meaningful per meeting; agenda labels are not comparable as a time series."
    ),
    # --- animations (one GIF per chart key, "<key>_timeline.gif") ---
    "timeline": (
        "Animated timeline (GIF), one frame per meeting. Read: in cumulative mode bars only grow "
        "and the last frame is the all-time total — watch growth rates and overtakes, not just final "
        "heights; in single mode each frame is that meeting alone. Categories, colours and the "
        "y-scale are fixed from the final frame (unless settings say otherwise), and categories "
        "beyond --top fold into 'Other' (coop: partners below 6 final docs). The sidecar lists "
        "the exact settings and per-frame values."
    ),
    "meetings_timeline": (
        "Animated per-meeting volume chart: bars appear meeting by meeting (cumulative-reveal) or "
        "one meeting at a time (single mode). Read: in reveal mode, watch the rhythm of new bars — "
        "regular heights = steady output, late tall bars = recent surge. The final frame equals the "
        "static meetings chart."
    ),
    "meetings-positive_timeline": (
        "Animated per-meeting chart with the positive-outcome share overlaid (yellow), revealed "
        "meeting by meeting (cumulative) or per meeting (single). Read: meetings whose yellow share "
        "holds up as volume grows are effective; a shrinking yellow fraction over time signals "
        "stalling proposals even if counts rise."
    ),
    "spec_timeline": (
        "Animated contributions per specification, accumulating (or per meeting in single mode), "
        "stable order/colours. Read: bars that keep growing are durable investments; bars that "
        "plateau early were abandoned topics. Overtakes mark shifting priorities between specs."
    ),
    "wi_timeline": (
        "Animated contributions per work item, accumulating (or per meeting). Read: WIs appear, "
        "grow and plateau as they live and die — a bar stopping is normal end-of-life, not lost "
        "interest. Use single mode to see one meeting's WI load without accumulation hiding it."
    ),
    "scas_timeline": (
        "Animated SCAS contributions per contributor, accumulating (or per meeting). Read: who "
        "builds sustained SCAS presence vs one-meeting appearances; overtakes show the SCAS "
        "centre of gravity shifting between organisations."
    ),
    "delegate_timeline": (
        "Animated contributions per delegate, accumulating (or per meeting). Read: steadily "
        "growing bars = continuous contributors; flat-then-jumping bars = occasional authors. "
        "Only listed delegates appear — the chart tracks people, not total volume."
    ),
    "coop_timeline": (
        "Animated co-authored contributions per cooperation partner, accumulating (or per "
        "meeting); partners below 6 final docs fold into 'Other'. Read: partners whose bars keep "
        "growing are durable alliances; a sudden new bar is a new partnership forming. The final "
        "frame matches the static coop chart (plus the <6 tail in 'Other')."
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
