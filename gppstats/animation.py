from __future__ import annotations

import tempfile
from dataclasses import dataclass, field
from pathlib import Path

import matplotlib

matplotlib.use("Agg")

import matplotlib.pyplot as plt
from PIL import Image

from .descriptions import frame_data, sidecar_path, write_text_table
from .meetings import Meeting
from .metrics import MeetingMetrics, _merge_case_variants, sum_dicts

PER_MEETING_CHARTS = {"meetings", "meetings-positive"}

AGG_GETTERS = {
    "spec": lambda metric: metric.spec,
    "wi": lambda metric: metric.wi,
    "scas": lambda metric: metric.scas,
    "delegate": lambda metric: metric.delegate,
    "coop": lambda metric: metric.coop,
}


@dataclass
class Frame:
    label: str
    values: dict[str, int] = field(default_factory=dict)
    secondary: dict[str, int] | None = None
    primary_name: str = "value"
    secondary_name: str = "positive"


def build_frames(key: str, meetings: list[Meeting], metrics: list[MeetingMetrics], mode: str) -> list[Frame]:
    cumulative = mode == "cumulative"
    frames: list[Frame] = []
    labels = [meeting.label for meeting in meetings]

    if key in PER_MEETING_CHARTS:
        for index, meeting in enumerate(meetings):
            values = {label: 0 for label in labels}
            secondary = {label: 0 for label in labels} if key == "meetings-positive" else None
            for position, metric in enumerate(metrics):
                if cumulative:
                    if position > index:
                        continue
                elif position != index:
                    continue
                values[labels[position]] = metric.bsi_count
                if secondary is not None:
                    secondary[labels[position]] = metric.bsi_positive
            frames.append(Frame(meeting.label, values, secondary))
        return frames

    getter = AGG_GETTERS[key]
    for index, meeting in enumerate(meetings):
        span = metrics[: index + 1] if cumulative else [metrics[index]]
        values = sum_dicts(getter(metric) for metric in span)
        if key == "coop":
            values = _merge_case_variants(values)
        frames.append(Frame(meeting.label, values))
    return frames


def _fold(values: dict[str, int], keep: set[str]) -> dict[str, int]:
    result = {key: value for key, value in values.items() if key in keep}
    other = sum(value for key, value in values.items() if key not in keep)
    if other:
        result["Other"] = other
    return result


def _final_values(frames: list[Frame], mode: str, secondary: bool = False) -> dict[str, int]:
    if mode == "cumulative":
        values = frames[-1].values
        if secondary and frames[-1].secondary is not None:
            values = dict(values)
            for key, value in frames[-1].secondary.items():
                values[key] = values.get(key, 0) + value
        return dict(values)

    total = sum_dicts(frame.values for frame in frames)
    if secondary:
        extra = sum_dicts(frame.secondary for frame in frames if frame.secondary is not None)
        for key, value in extra.items():
            total[key] = total.get(key, 0) + value
    return total


def prepare(
    key: str,
    frames: list[Frame],
    mode: str,
    top: int,
    sort: str,
    min_value: int = 0,
) -> tuple[list[Frame], list[str], dict[str, object]]:
    per_meeting = key in PER_MEETING_CHARTS

    if per_meeting:
        categories = list(frames[0].values)
    else:
        final = _final_values(frames, mode)
        categories = list(final)
        # min_value (coop timeline: all partners with >= 6 final
        # contributions) takes precedence over the top-N cap; the rest
        # folds into "Other".
        ranked = [item[0] for item in sorted(final.items(), key=lambda item: (-item[1], str(item[0]).lower()))]
        if min_value > 0:
            keep_keys = [name for name in ranked if final[name] >= min_value]
        elif top > 0 and len(final) > top:
            keep_keys = ranked[:top]
        else:
            keep_keys = ranked
        if len(keep_keys) < len(final):
            keep = set(keep_keys)
            frames = [Frame(frame.label, _fold(frame.values, keep), frame.secondary) for frame in frames]
            has_other = any(frame.values.get("Other", 0) for frame in frames)
            categories = keep_keys + (["Other"] if has_other else [])
            final = _final_values(frames, mode)

    if per_meeting:
        order = list(frames[0].values)
    elif sort == "name":
        order = sorted(categories, key=str.lower)
    else:
        order = sorted(categories, key=lambda category: (-final.get(category, 0), str(category).lower()))

    palette = plt.get_cmap("tab20")
    colors = {
        category: ("0.6" if category == "Other" else palette(index % 20))
        for index, category in enumerate(order)
    }
    return frames, order, colors


def _values(frame: Frame, order: list[str]) -> list[int]:
    return [frame.values.get(category, 0) for category in order]


def _secondary_values(frame: Frame, order: list[str]) -> list[int]:
    return [frame.secondary.get(category, 0) for category in order] if frame.secondary else []


def _ymax(frames: list[Frame], order: list[str], secondary: bool) -> float:
    values = []
    for frame in frames:
        values.extend(_values(frame, order))
        if secondary:
            values.extend(_secondary_values(frame, order))
    top = max(values, default=0)
    return top * 1.08 if top else 1


def _frame_order(frame: Frame, order: list[str], sort: str) -> list[str]:
    if sort != "frame":
        return order
    return sorted(order, key=lambda category: (-frame.values.get(category, 0), str(category).lower()))


def _progress(mode: str, index: int, total: int) -> str:
    if mode == "cumulative":
        return f"cumulative through {index + 1}/{total}"
    return f"{index + 1}/{total}"


def _draw_bar(ax, frame, order, colors, limit, args, title, ylabel, index, total, mode) -> None:
    ax.clear()
    labels = _frame_order(frame, order, args.sort)
    values = _values(frame, labels)
    positions = range(len(labels))
    ax.bar(positions, values, color=[colors.get(label, "C0") for label in labels])
    if not args.no_labels:
        pad = limit / 100
        for position, value in zip(positions, values):
            ax.text(position, value + pad, str(value), ha="center", fontsize=8)
    ax.set_xticks(list(positions))
    ax.set_xticklabels(labels, rotation=90, fontsize=8)
    ax.set_xlim(-0.7, max(len(labels) - 0.3, 0.3))
    ax.set_ylim(0, limit)
    ax.set_ylabel(ylabel)
    ax.set_title(f"{title}\n{frame.label} · {_progress(mode, index, total)}", fontsize=11)
    ax.text(0.98, 0.98, f"Total: {sum(values)}", transform=ax.transAxes, ha="right", va="top")


def _draw_positive(ax, frame, order, limit, args, title, index, total, mode) -> None:
    ax.clear()
    totals = _values(frame, order)
    positives = _secondary_values(frame, order)
    positions = range(len(order))
    ax.bar(positions, totals, width=0.6, color="0.75")
    ax.bar(positions, positives, width=0.3, color="yellow")
    if not args.no_labels:
        for position, total_value, positive in zip(positions, totals, positives):
            ax.text(position, total_value + limit / 100, f"{positive}/{total_value}", ha="center", fontsize=8)
    ax.set_xticks(list(positions))
    ax.set_xticklabels(order, rotation=90, fontsize=8)
    ax.set_xlim(-0.7, max(len(order) - 0.3, 0.3))
    ax.set_ylim(0, limit)
    ax.set_ylabel("Contributions")
    ax.set_title(f"{title}\n{frame.label} · {_progress(mode, index, total)}", fontsize=11)
    ax.text(0.98, 0.98, f"Total: {sum(totals)}", transform=ax.transAxes, ha="right", va="top")


def render(
    key: str,
    frames: list[Frame],
    order: list[str],
    colors: dict[str, object],
    args,
    source: str,
    unclean: bool,
    output: Path,
    dpi: int,
    figsize: tuple[float, float],
) -> None:
    output = output if output.suffix.lower() == ".gif" else output.with_suffix(".gif")
    output.parent.mkdir(parents=True, exist_ok=True)

    titles = {
        "meetings": f"{source} Contributions per Meeting",
        "meetings-positive": f"{source} Contributions per Meeting (positive outcome)",
        "spec": f"Contributions of {source} to the specifications",
        "wi": f"Work Items of contributions of {source} to the specifications",
        "scas": "Contributions per Contributor to SCAS related Work Items",
        "delegate": "Contributions per delegate",
        "coop": "Contributions with cooperations",
    }
    title = args.title or (("[unclean] " if unclean else "") + titles[key])

    secondary = key == "meetings-positive"
    fixed_limit = _ymax(frames, order, secondary)

    fig, ax = plt.subplots(figsize=figsize)
    fig.subplots_adjust(left=0.10, right=0.98, bottom=0.28, top=0.84)

    with tempfile.TemporaryDirectory() as directory:
        paths = []
        total = len(frames)
        for index, frame in enumerate(frames):
            limit = fixed_limit if args.scale == "fixed" else _ymax([frame], order, secondary)
            if key == "meetings-positive":
                _draw_positive(ax, frame, order, limit, args, title, index, total, args.mode)
            else:
                _draw_bar(ax, frame, order, colors, limit, args, title, "Contributions", index, total, args.mode)

            path = Path(directory) / f"{index:04d}.png"
            fig.savefig(path, dpi=dpi)
            paths.append(path)
            if not args.quiet:
                print(f"Rendering frame {index + 1}/{total}: {frame.label}")

        plt.close(fig)

        images = []
        for path in paths:
            with Image.open(path) as image:
                images.append(image.convert("RGB").convert("P", palette=Image.Palette.ADAPTIVE, colors=256))

        milliseconds = [int(args.frame_duration * 1000)] * len(images)
        milliseconds[-1] += int(args.hold_last * 1000)
        milliseconds[0] += int(args.hold_first * 1000)
        save_args = dict(save_all=True, append_images=images[1:], duration=milliseconds, optimize=True)
        if not args.no_loop:
            save_args["loop"] = 0
        images[0].save(output, **save_args)

    if not getattr(args, "no_data", False):
        labels = [frame.label for frame in frames]
        settings: dict[str, object] = {
            "variant": "unclean" if unclean else "clean",
            "source": source,
            "chart_type": "bar_overlay_positive" if key == "meetings-positive" else "bar",
            "mode": args.mode,
            "top": getattr(args, "top", 0),
            **({"min_value": args.min_value} if getattr(args, "min_value", 0) else {}),
            "sort": getattr(args, "sort", None),
            "scale": getattr(args, "scale", "fixed"),
            "frame_duration_s": getattr(args, "frame_duration", 1.0),
            "hold_first_s": getattr(args, "hold_first", 0.0),
            "hold_last_s": getattr(args, "hold_last", 3.0),
            "loop": not getattr(args, "no_loop", False),
            "labels_shown": not getattr(args, "no_labels", False),
            "title": title,
            "dpi": dpi,
            "figsize": f"{figsize[0]:g}x{figsize[1]:g}",
            "frames_count": len(frames),
            "meetings_count": len(labels),
            "meetings_first": labels[0] if labels else "",
            "meetings_last": labels[-1] if labels else "",
            "meetings": labels,
            "data_format": "long (frame, meeting, series, category, value); values as displayed, including Other folding for --top",
        }
        if getattr(args, "source_regex", None) is not None:
            settings["source_filter"] = args.source_regex
        write_text_table(
            sidecar_path(output),
            frame_data(frames),
            chart_class=f"{key}_timeline",
            kind="animation_timeline",
            settings=settings,
            image_path=output,
        )

    if not args.quiet:
        print(f"Wrote {output} ({output.stat().st_size / 1_000_000:.1f} MB)")


def print_dry_run(frames: list[Frame], args, output: Path, source: str) -> None:
    output = output if output.suffix.lower() == ".gif" else output.with_suffix(".gif")
    duration = len(frames) * args.frame_duration + args.hold_last + args.hold_first
    print(f"Graph:   {args.graph} ({source})")
    print(f"Mode:    {args.mode}")
    print(f"Meetings: {len(frames)} ({frames[0].label} ... {frames[-1].label})")
    print(f"Frames:  {len(frames)} at {args.frame_duration:g}s + {args.hold_last:g}s hold = {duration:g}s")
    print(f"Output:  {output}")
