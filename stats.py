#!/usr/bin/env python3
from __future__ import annotations

import argparse
import csv
import re
import sys
from pathlib import Path

import pandas as pd

from gppstats import animation
from gppstats.charts import ANIMATION_CHART_KEYS, STATIC_CHART_KEYS, render_chart, save_bar
from gppstats.config import SOURCE_PRESETS
from gppstats.descriptions import sidecar_path
from gpp_stats.config import DEFAULT_PERIOD_START, default_period_end
from gppstats.meetings import Meeting, load_meetings, read_registry
from gppstats.metrics import compute_meeting


def _figsize(value: str):
    try:
        width, height = value.lower().split("x")
        return float(width), float(height)
    except ValueError as error:
        raise argparse.ArgumentTypeError("expected WIDTHxHEIGHT, e.g. 12x7") from error


def _source(value: str):
    regex = SOURCE_PRESETS.get(value.lower(), value)
    try:
        re.compile(regex)
    except re.error as error:
        raise argparse.ArgumentTypeError(f"invalid source regex: {error}") from error
    label = {"bsi": "BSI", "huawei": "Huawei"}.get(value.lower(), value)
    return regex, label


def _variants(value: str) -> list[str]:
    return ["clean", "unclean"] if value == "both" else [value]


def _keys(value: str) -> set[str]:
    return {item.strip() for item in value.split(",") if item.strip()}


def _registry_path(args) -> Path:
    return Path(args.registry) if args.registry else Path(args.data_dir) / "meetings.toml"


def _is_adhoc(meeting: Meeting) -> bool:
    name = meeting.file.lower()
    return "adhoc" in name or "ad hoc" in name


def _resolve(entries: list[Meeting], token: str) -> int:
    token = token.strip()
    lowered = token.lower()

    matches = [
        index
        for index, meeting in enumerate(entries)
        if lowered
        in (meeting.label.lower(), Path(meeting.file).name.lower(), Path(meeting.file).stem.lower())
    ]
    if not matches:
        number = re.fullmatch(r"(?:sa3)?#?(\d+)", lowered)
        if number:
            matches = [index for index, meeting in enumerate(entries) if meeting.number == int(number.group(1))]
    if not matches:
        matches = [
            index
            for index, meeting in enumerate(entries)
            if lowered in meeting.label.lower() or lowered in Path(meeting.file).name.lower()
        ]
    if not matches:
        raise ValueError(f"unknown meeting: {token!r}")

    if len(matches) > 1:
        main = [index for index in matches if not _is_adhoc(entries[index])]
        if len(main) == 1:
            return main[0]
        options = ", ".join(entries[index].label for index in matches)
        raise ValueError(f"{token!r} matches multiple meetings: {options}")
    return matches[0]


def _select(entries: list[Meeting], args, parser) -> list[Meeting]:
    if args.step < 1:
        parser.error("--step must be at least 1")
    if args.last is not None:
        if args.from_meeting or args.to_meeting:
            parser.error("--last cannot be combined with --from/--to")
        if args.last < 1:
            parser.error("--last must be at least 1")
        selected = entries[-args.last :]
    else:
        try:
            start = _resolve(entries, args.from_meeting) if args.from_meeting else 0
            end = _resolve(entries, args.to_meeting) if args.to_meeting else len(entries) - 1
        except ValueError as error:
            parser.error(str(error))
        if start > end:
            parser.error("--from must not come after --to")
        selected = entries[start : end + 1]
    return selected[:: args.step]


def _load_metrics(meetings, variants, source_regex):
    return {
        variant: [compute_meeting(meeting.df, variant == "unclean", source_regex) for meeting in meetings]
        for variant in variants
    }


def _render_static(meetings, metrics_by_variant, keys, out, dpi, figsize, source_label, write_data, top, quiet, source_regex=None) -> None:
    for variant, metrics in metrics_by_variant.items():
        unclean = variant == "unclean"
        for key in keys:
            render_chart(key, meetings, metrics, unclean, out, dpi, source_label, figsize, write_data, top, source_regex)
            if not quiet:
                print(f"Rendered {key} ({variant})")


def _prepare_animation(graph, meetings, metrics, args):
    if args.mode == "auto":
        args.mode = "cumulative"
    args.sort = args.sort or "final"
    # Coop timeline: keep every partner with at least 6 final
    # contributions instead of the top-N cap (unless --min-value 0).
    if getattr(args, "min_value", None) is None:
        args.min_value = 6 if graph == "coop" else 0
    frames = animation.build_frames(graph, meetings, metrics, args.mode)
    return animation.prepare(graph, frames, args.mode, args.top, args.sort, args.min_value)


def _animation_args(**overrides):
    values = {
        "graph": None,
        "mode": "auto",
        "top": 15,
        "min_value": None,
        "sort": None,
        "scale": "fixed",
        "frame_duration": 1.0,
        "hold_last": 3.0,
        "hold_first": 0.0,
        "dpi": 120,
        "figsize": None,
        "no_loop": False,
        "no_labels": False,
        "title": None,
        "quiet": False,
        "output": None,
        "save_data": None,
        "no_data": False,
        "source_regex": None,
        "dry_run": False,
    }
    values.update(overrides)
    return argparse.Namespace(**values)


def cmd_plot(args, parser) -> None:
    requested = _keys(args.only) if args.only else set()
    skipped = _keys(args.skip) if args.skip else set()
    unknown = (requested | skipped) - set(STATIC_CHART_KEYS)
    if unknown:
        parser.error(f"unknown chart(s): {', '.join(sorted(unknown))}")
    keys = [key for key in STATIC_CHART_KEYS if (not requested or key in requested) and key not in skipped]
    if not keys:
        parser.error("no charts selected")

    try:
        source_regex, source_label = _source(args.source)
    except argparse.ArgumentTypeError as error:
        parser.error(str(error))

    data_dir = Path(args.data_dir)
    out = Path(args.output_dir)
    out.mkdir(parents=True, exist_ok=True)
    meetings = load_meetings(read_registry(data_dir, _registry_path(args)), data_dir, args.quiet)
    metrics_by_variant = _load_metrics(meetings, _variants(args.variant), source_regex)
    _render_static(
        meetings,
        metrics_by_variant,
        keys,
        out,
        args.dpi,
        args.figsize,
        source_label,
        not args.no_data,
        args.top,
        args.quiet,
        source_regex,
    )


def _save_frame_data(frames, path: Path) -> None:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(["frame", "meeting", "series", "category", "value"])
        for index, frame in enumerate(frames, 1):
            for category, value in frame.values.items():
                writer.writerow([index, frame.label, frame.primary_name, category, value])
            if frame.secondary:
                for category, value in frame.secondary.items():
                    writer.writerow([index, frame.label, frame.secondary_name, category, value])


def cmd_animate(args, parser) -> None:
    if args.last is not None and (args.from_meeting or args.to_meeting):
        parser.error("--last cannot be combined with --from/--to")
    if args.step < 1:
        parser.error("--step must be at least 1")
    if args.top < 0:
        parser.error("--top must be zero or greater")
    if getattr(args, "min_value", None) is not None and args.min_value < 0:
        parser.error("--min-value must be zero or greater")
    if args.hold_last < 0 or args.hold_first < 0:
        parser.error("--hold-last and --hold-first must not be negative")
    if args.fps is not None:
        if args.fps <= 0:
            parser.error("--fps must be greater than zero")
        args.frame_duration = 1 / args.fps
    elif args.frame_duration is None:
        args.frame_duration = 1.0
    if args.frame_duration <= 0:
        parser.error("--frame-duration must be greater than zero")
    if args.mode == "auto":
        args.mode = "cumulative"

    try:
        source_regex, source_label = _source(args.source)
    except argparse.ArgumentTypeError as error:
        parser.error(str(error))

    data_dir = Path(args.data_dir)
    entries = read_registry(data_dir, _registry_path(args))
    selected = _select(entries, args, parser)
    meetings = load_meetings(selected, data_dir, args.quiet)
    unclean = args.variant == "unclean"
    metrics = [compute_meeting(meeting.df, unclean, source_regex) for meeting in meetings]

    frames, order, colors = _prepare_animation(args.graph, meetings, metrics, args)

    output = Path(args.output) if args.output else Path(f"{args.graph}_timeline.gif")

    if args.dry_run:
        animation.print_dry_run(frames, args, output, source_label)
        return

    args.source_regex = source_regex
    if args.save_data:
        # --save-data is a raw (uncommented) CSV copy at an explicit path;
        # the commented sidecar next to the GIF is written by animation.render
        # unless it points to the same file, in which case the sidecar wins.
        explicit = Path(args.save_data)
        gif = output if output.suffix.lower() == ".gif" else output.with_suffix(".gif")
        if explicit.resolve() != sidecar_path(gif).resolve():
            _save_frame_data(frames, explicit)

    animation.render(
        args.graph,
        frames,
        order,
        colors,
        args,
        source_label,
        unclean,
        output,
        args.dpi,
        args.figsize or (12, 7),
    )


def _render_countries(out: Path, quiet: bool, data_dir: Path | None = None,
                      registry: Path | None = None, *, period=None,
                      presence: str = "confirmed_f2f", grain: str = "quarter",
                      basis: str = "owner", version: int = 1,
                      weighted: bool = False) -> None:
    """Generate every attendance/country and contribution image into ``out``.

    Reuses the ``gpp_stats`` CLI (country shares/roles, country timelines in
    F2F-only and F2F+remote variants, animated pies, group-bridge and
    org-lift reports) and then renders the contribution/company/country
    charts that join the SA3 TDoc lists to the attendance DB. The SQLite DB
    is built from the tracked ``cache/`` snapshots first when it does not
    exist yet (offline).

    ``period`` (a ``(start, end)`` pair of YYYY-MM-DD dates) restricts the
    attendance reports and the joined contribution charts to that range and
    defaults to 2016-01-01..today when not given (the ``countries``/``all``
    parsers pre-fill the same defaults); the graph report has no period
    option upstream and always uses the full DB.  ``presence``/``basis``/
    ``version``/``weighted`` are passed to
    the attendance reports (the two timeline/animate presence variants are
    always both rendered); ``grain`` selects the time bucketing there.
    """
    import contextlib
    import io

    from gpp_stats import config as country_config
    from gpp_stats.cli import main as country_main

    if period is None:
        period = (country_config.DEFAULT_PERIOD_START,
                  country_config.default_period_end())
    db = country_config.DEFAULT_DB
    if not db.exists():
        from gpp_stats.ingest import normalize

        if not quiet:
            print(f"Building country database {db} from {country_config.DEFAULT_RAW_DIR}")
        normalize.run(country_config.DEFAULT_RAW_DIR, db)
    db_arg = str(db)
    report_opts = ["--db", db_arg, "--version", str(version), "--basis", basis]
    if weighted:
        report_opts.append("--weighted")
    if period:
        report_opts += ["--start", period[0], "--end", period[1]]
    commands = [
        ["report", "pies", *report_opts, "--presence", presence,
         "--out", str(out / "country_shares.png"),
         "--roles-out", str(out / "role_shares.png")],
        ["report", "timeline", *report_opts, "--presence", "confirmed_f2f",
         "--grain", grain,
         "--out", str(out / "country_attendance_timeline_f2f.png")],
        ["report", "timeline", *report_opts, "--presence", "confirmed",
         "--grain", grain,
         "--out", str(out / "country_attendance_timeline_f2f_remote.png")],
        ["report", "animate", *report_opts, "--presence", "confirmed_f2f",
         "--grain", grain,
         "--out", str(out / "country_shares_timeline_f2f.gif")],
        ["report", "animate", *report_opts, "--presence", "confirmed",
         "--grain", grain,
         "--out", str(out / "country_shares_timeline_f2f_remote.gif")],
        ["graph", "report", "--db", db_arg, "--out-dir", str(out)],
    ]
    for command in commands:
        if quiet:
            with contextlib.redirect_stdout(io.StringIO()):
                result = country_main(command)
        else:
            result = country_main(command)
        if result:
            raise RuntimeError(f"gpp_stats {' '.join(command[:2])} failed with exit code {result}")

    # Contribution/company/country charts joining TDoc lists to attendance.
    from gpp_stats.analytics import contributions as contrib_analytics
    from gpp_stats.db import connect as country_connect
    from gpp_stats.render import contributions as contrib_render

    data_dir = data_dir or Path(".")
    data = contrib_analytics.load_contributions(data_dir, registry)
    if period:
        kept = {
            meeting.label
            for meeting in data.meetings
            if meeting.date and period[0] <= meeting.date <= period[1]
        }
        data.meetings = [m for m in data.meetings if m.label in kept]
        data.parts = [part for part in data.parts if part["meeting"] in kept]
        if not quiet:
            print(f"Restricting contribution charts to {period[0]}..{period[1]}: "
                  f"{len(data.meetings)} meeting(s)")
    con = country_connect(db)
    try:
        matched = contrib_analytics.match_attendance_meetings(con, data.meetings)
        att = (contrib_analytics.attendance_tables(con, matched, presence="confirmed_f2f")
               if matched else None)
        if att is not None:
            att["cross_group"] = contrib_analytics.cross_group_footprint(data.parts, con)
            (att["negative_host_all"],
             att["negative_host_all_by_year"]) = (
                contrib_analytics.negative_host_effect_all_groups_with_by_year(con))
        contrib_render.render_all(data, att, out)
    finally:
        con.close()
    if not quiet:
        print(f"Wrote contribution charts to {out}")


def _countries_period(args, parser, start_name="start", end_name="end"):
    start = getattr(args, start_name, None)
    end = getattr(args, end_name, None)
    if bool(start) != bool(end):
        parser.error(f"--{start_name.replace('_', '-')} and "
                     f"--{end_name.replace('_', '-')} must be given together")
    return (start, end) if start else None


def cmd_countries(args, parser) -> None:
    period = _countries_period(args, parser)
    data_dir = Path(args.data_dir)
    out = Path(args.output_dir)
    out.mkdir(parents=True, exist_ok=True)
    _render_countries(out, args.quiet, data_dir,
                      _registry_path(args) if getattr(args, "registry", None) else None,
                      period=period, presence=args.presence, grain=args.grain,
                      basis=args.basis, version=args.version,
                      weighted=args.weighted)


def cmd_all(args, parser) -> None:
    try:
        source_regex, source_label = _source("bsi")
    except argparse.ArgumentTypeError as error:
        parser.error(str(error))

    data_dir = Path(args.data_dir)
    out = Path(args.output_dir)
    out.mkdir(parents=True, exist_ok=True)
    meetings = load_meetings(read_registry(data_dir, _registry_path(args)), data_dir, args.quiet)
    metrics_by_variant = _load_metrics(meetings, ["clean", "unclean"], source_regex)

    if not args.quiet:
        print("Generating static charts")
    _render_static(meetings, metrics_by_variant, STATIC_CHART_KEYS, out, 300, None, source_label, True, 15, args.quiet, source_regex)

    if not args.quiet:
        print("Generating animations")
    clean_metrics = metrics_by_variant["clean"]
    for key in ANIMATION_CHART_KEYS:
        anim_args = _animation_args(graph=key, quiet=args.quiet, source_regex=source_regex)
        frames, order, colors = _prepare_animation(key, meetings, clean_metrics, anim_args)
        animation.render(
            key,
            frames,
            order,
            colors,
            anim_args,
            source_label,
            False,
            out / f"{key}_timeline.gif",
            anim_args.dpi,
            anim_args.figsize or (12, 7),
        )

    if not getattr(args, "skip_countries", False):
        if not args.quiet:
            print("Generating attendance/country charts (gpp_stats)")
        try:
            _render_countries(out, args.quiet, data_dir,
                              _registry_path(args) if getattr(args, "registry", None) else None,
                              period=_countries_period(args, parser, "countries_start", "countries_end"),
                              presence=getattr(args, "countries_presence", "confirmed_f2f"),
                              grain=getattr(args, "countries_grain", "quarter"),
                              basis=getattr(args, "countries_basis", "owner"))
        except SystemExit:
            raise
        except Exception as error:  # SA3 outputs are already written; warn, don't lose them
            print(f"warning: attendance/country charts skipped: {error}", file=sys.stderr)


def cmd_single(args, parser) -> None:
    data_dir = Path(args.data_dir)
    path = Path(args.file)
    if not path.is_absolute():
        path = data_dir / path
    if not path.exists():
        parser.error(f"file not found: {path}")

    entries = read_registry(data_dir, _registry_path(args))
    match = next((entry for entry in entries if Path(entry.file).name == path.name), None)
    label = match.label if match else Path(path.name).stem.removeprefix("TDoc_List_Meeting_")
    date = match.date if match else None
    meeting = Meeting(file=path.name, label=label, date=date)
    meeting.df = pd.read_excel(path, header=0, dtype={"Spec": str})

    try:
        source_regex, source_label = _source(args.source)
    except argparse.ArgumentTypeError as error:
        parser.error(str(error))

    out = Path(args.output_dir)
    out.mkdir(parents=True, exist_ok=True)
    clean = compute_meeting(meeting.df, False, source_regex)

    print(f"File: {path}")
    print(f"{source_label} Contributions: {clean.bsi_total}")
    print(f"{source_label} Contributions (cleaned): {clean.bsi_clean}")
    print(f"{source_label} Contributions to Specs: {clean.spec}")
    print(f"Documents per Agenda Item: {clean.agenda}")
    print(f"{source_label} Contributions per WIs: {clean.wi}")
    print(f"Contributions to SCAS: {clean.scas}")
    print(f"{source_label} Cooperations: {sorted(clean.coop.items(), key=lambda item: item[1], reverse=True)}")

    # Clean only: no unclean_ variants for single-meeting charts.
    # Same-stem naming (see gppstats.descriptions): the meeting file's
    # ".xlsx" suffix drops out so only the final extension differs
    # between image and sidecar, e.g. "..._SA3#131.png" / "..._SA3#131.txt".
    stem = path.stem
    settings = {
        "variant": "clean",
        "source": source_label,
        "source_filter": source_regex,
        "meeting_file": path.name,
        "meeting_label": label,
        "meeting_date": date or "",
    }
    png = out / f"contributions_per_WI_{stem}.png"
    save_bar(
        clean.wi,
        f"Work Items of contributions of {source_label} to the specifications",
        "WI of Contribution",
        "Contributions",
        png,
        sidecar_path(png),
        ("Work Item", "BSI-Contributions"),
        args.dpi,
        chart_class="single-wi",
        kind="single_meeting_chart",
        settings=settings,
    )
    agenda_png = out / f"contributions_per_agenda_{stem}.png"
    save_bar(
        clean.agenda,
        "Documents per Agenda Item",
        "Agenda Item",
        "Documents",
        agenda_png,
        sidecar_path(agenda_png),
        ("Agenda item", "Documents"),
        args.dpi,
        chart_class="single-agenda",
        kind="single_meeting_chart",
        settings=settings,
    )
    if not args.quiet:
        print(f"Wrote {png}")
        print(f"Wrote {agenda_png}")


def cmd_meetings(args, parser) -> None:
    data_dir = Path(args.data_dir)
    entries = read_registry(data_dir, _registry_path(args))
    print(f"{'#':>3}  {'Label':<28} {'Date':<12} File")
    for index, meeting in enumerate(entries):
        missing = "" if (data_dir / meeting.file).exists() else "  (missing)"
        print(f"{index:>3}  {meeting.label:<28} {meeting.date or '':<12} {meeting.file}{missing}")


def build_parser() -> argparse.ArgumentParser:
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--data-dir", default=".", help="directory containing the .xlsx files")
    common.add_argument("--registry", default=None, help="meeting registry TOML, defaults to <data-dir>/meetings.toml")
    common.add_argument("-q", "--quiet", action="store_true", help="suppress progress output")

    parser = argparse.ArgumentParser(description="3GPP SA3 contribution statistics and timeline GIFs")
    subparsers = parser.add_subparsers(dest="command", required=True)
    formats = argparse.ArgumentDefaultsHelpFormatter

    plot = subparsers.add_parser("plot", parents=[common], help="write static PNG charts", formatter_class=formats)
    plot.add_argument("--variant", choices=["clean", "unclean", "both"], default="both")
    plot.add_argument("--only", default=None, help="comma-separated chart keys")
    plot.add_argument("--skip", default=None, help="comma-separated chart keys to skip")
    plot.add_argument("--output-dir", default=".")
    plot.add_argument("--dpi", type=int, default=300)
    plot.add_argument("--figsize", type=_figsize, default=None)
    plot.add_argument("--source", default="bsi", help="bsi, huawei, or a source regex")
    plot.add_argument("--top", type=int, default=15, help="kept for compatibility (no longer used by static charts)")
    plot.add_argument("--no-data", action="store_true", help="do not write the .txt data files")
    plot.set_defaults(func=cmd_plot)

    animate = subparsers.add_parser("animate", parents=[common], help="write a timeline GIF", formatter_class=formats)
    animate.add_argument("graph", choices=ANIMATION_CHART_KEYS)
    animate.add_argument("--variant", choices=["clean", "unclean"], default="clean")
    animate.add_argument("--source", default="bsi", help="bsi, huawei, or a source regex")
    animate.add_argument("--from", dest="from_meeting", default=None, help="first meeting")
    animate.add_argument("--to", dest="to_meeting", default=None, help="last meeting")
    animate.add_argument("--last", type=int, default=None, help="use the last N meetings")
    animate.add_argument("--step", type=int, default=1, help="use every Nth meeting")
    animate.add_argument(
        "--mode",
        choices=["auto", "cumulative", "single"],
        default="auto",
        help="auto uses cumulative",
    )
    animate.add_argument("--top", type=int, default=15, help="keep the top N final categories (0 = all)")
    animate.add_argument("--min-value", type=int, default=None,
                         help="keep categories with at least N final contributions instead of --top (coop default: 6; 0 disables)")
    animate.add_argument("--sort", choices=["final", "frame", "name"], default=None)
    animate.add_argument("--scale", choices=["fixed", "frame"], default="fixed")
    timing = animate.add_mutually_exclusive_group()
    timing.add_argument("--frame-duration", type=float, default=1.0, help="seconds per frame")
    timing.add_argument("--fps", type=float, default=None, help="frames per second")
    animate.add_argument("--hold-last", type=float, default=3.0, help="extra seconds on the final frame")
    animate.add_argument("--hold-first", type=float, default=0.0, help="extra seconds on the first frame")
    animate.add_argument("--output", default=None, help="output GIF path")
    animate.add_argument("--dpi", type=int, default=120)
    animate.add_argument("--figsize", type=_figsize, default=None)
    animate.add_argument("--no-loop", action="store_true", help="play the GIF once")
    animate.add_argument("--no-labels", action="store_true", help="hide value labels")
    animate.add_argument("--title", default=None, help="override the chart title")
    animate.add_argument("--save-data", default=None, help="also write frame values as a raw CSV to this path")
    animate.add_argument("--no-data", action="store_true", help="do not write the .txt sidecar next to the GIF")
    animate.add_argument("--dry-run", action="store_true", help="print the timeline without rendering")
    animate.set_defaults(func=cmd_animate)

    all_charts = subparsers.add_parser(
        "all",
        parents=[common],
        help="write all static charts and timeline GIFs, plus all attendance/country images and animations",
        formatter_class=formats,
    )
    all_charts.add_argument("--output-dir", default=".")
    all_charts.add_argument("--skip-countries", action="store_true",
                            help="skip the attendance/country (gpp_stats) charts and animations")
    all_charts.add_argument("--countries-start", default=DEFAULT_PERIOD_START,
                            help="start date YYYY-MM-DD for the country charts (default: %(default)s)")
    all_charts.add_argument("--countries-end", default=default_period_end(),
                            help="end date YYYY-MM-DD for the country charts (default: %(default)s, today)")
    all_charts.add_argument("--countries-presence", default="confirmed_f2f",
                            choices=["registered", "online", "confirmed", "confirmed_f2f"],
                            help="attendance presence filter for the country pies")
    all_charts.add_argument("--countries-grain", default="quarter",
                            choices=["month", "quarter", "year"],
                            help="time bucketing for country timelines/animations")
    all_charts.add_argument("--countries-basis", default="owner",
                            choices=["owner", "registration"],
                            help="delegate attribution basis for the country reports")
    all_charts.set_defaults(func=cmd_all)

    countries = subparsers.add_parser(
        "countries",
        parents=[common],
        help="write only the attendance/country charts and animations (gpp_stats)",
        formatter_class=formats,
    )
    countries.add_argument("--output-dir", default=".")
    countries.add_argument("--start", default=DEFAULT_PERIOD_START,
                           help="start date YYYY-MM-DD (default: %(default)s)")
    countries.add_argument("--end", default=default_period_end(),
                           help="end date YYYY-MM-DD (default: %(default)s, today)")
    countries.add_argument("--presence", default="confirmed_f2f",
                           choices=["registered", "online", "confirmed", "confirmed_f2f"],
                           help="attendance presence filter for the country pies")
    countries.add_argument("--grain", default="quarter",
                           choices=["month", "quarter", "year"],
                           help="time bucketing for country timelines/animations")
    countries.add_argument("--basis", default="owner",
                           choices=["owner", "registration"],
                           help="delegate attribution basis for the country reports")
    countries.add_argument("--version", type=int, default=1,
                           help="portal data version for the country reports")
    countries.add_argument("--weighted", action="store_true",
                           help="weight country reports by publications")
    countries.set_defaults(func=cmd_countries)

    single = subparsers.add_parser("single", parents=[common], help="analyse one meeting file (clean variant only)", formatter_class=formats)
    single.add_argument("file")
    single.add_argument("--source", default="bsi", help="bsi, huawei, or a source regex")
    single.add_argument("--output-dir", default=".")
    single.add_argument("--dpi", type=int, default=300)
    single.set_defaults(func=cmd_single)

    meetings = subparsers.add_parser("meetings", parents=[common], help="list configured meetings", formatter_class=formats)
    meetings.set_defaults(func=cmd_meetings)
    return parser


def main() -> None:
    parser = build_parser()
    args = parser.parse_args()
    args.func(args, parser)


if __name__ == "__main__":
    main()
