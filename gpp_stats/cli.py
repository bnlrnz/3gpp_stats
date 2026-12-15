"""Command line entry point: ``python -m gpp_stats ...``."""

from __future__ import annotations

import argparse
import csv
import os
import sys
from pathlib import Path

from . import config
from .analytics import aggregates, graph, series
from .db import connect
from .fetch import meetings as fetch_meetings
from .fetch import participants as fetch_participants
from .fetch.client import Client, PortalError
from .ingest import normalize
from .render import animate, network, pies, timeline
from .resolve import workflow


def _add_db(p):
    p.add_argument("--db", default=str(config.DEFAULT_DB), help="SQLite database path")


def _add_raw(p):
    p.add_argument("--raw", default=str(config.DEFAULT_RAW_DIR),
                   help="immutable raw snapshot directory")


def _add_report_opts(p):
    _add_db(p)
    p.add_argument("--version", type=int, default=1)
    p.add_argument("--basis", choices=["owner", "registration"], default="owner")
    p.add_argument("--presence", choices=["registered", "online", "confirmed", "confirmed_f2f"],
                   default="confirmed_f2f")
    p.add_argument("--weighted", action="store_true")
    p.add_argument("--start", default=config.DEFAULT_PERIOD_START,
                   help="period start YYYY-MM-DD (default: %(default)s)")
    p.add_argument("--end", default=config.default_period_end(),
                   help="period end YYYY-MM-DD (default: %(default)s, today)")


def parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="gpp_stats")
    sub = p.add_subparsers(dest="command", required=True)

    # one-shot: fetch if needed, ingest, render (the old single-script workflow)
    run = sub.add_parser("run", help="fetch (if needed), ingest and render in one go")
    _add_raw(run)
    _add_db(run)
    run.add_argument("--user", default=os.environ.get("GPPSTATS_USER"),
                   help="portal username (default: $GPPSTATS_USER); needed only to fetch")
    run.add_argument("--no-fetch", action="store_true", help="use cache only")
    run.add_argument("--refresh", action="store_true", help="refetch existing meetings")
    run.add_argument("--presence", choices=["registered", "online", "confirmed", "confirmed_f2f"],
                     default="confirmed_f2f")
    run.add_argument("--basis", choices=["owner", "registration"], default="owner")
    run.add_argument("--version", type=int, default=1)
    run.add_argument("--weighted", action="store_true")
    run.add_argument("--start", default=config.DEFAULT_PERIOD_START,
                     help="period start YYYY-MM-DD (default: %(default)s)")
    run.add_argument("--end", default=config.default_period_end(),
                     help="period end YYYY-MM-DD (default: %(default)s, today)")
    run.add_argument("--out", default="out/country_shares.png")
    run.add_argument("--roles-out", default="out/role_shares.png")
    run.add_argument("--show", action="store_true")

    fetch = sub.add_parser("fetch", help="download raw data from the 3GPP portal")
    fetch_sub = fetch.add_subparsers(dest="what", required=True)
    fm = fetch_sub.add_parser("meetings")
    _add_raw(fm)
    fm.add_argument("--user", default=os.environ.get("GPPSTATS_USER"),
                    help="portal username (default: $GPPSTATS_USER)")
    fm.add_argument("--start", default=fetch_meetings.DEFAULT_START,
                    help="YYYY-MM-DD[ HH:MM:SS]; extend backwards here")
    fm.add_argument("--end", default=fetch_meetings.DEFAULT_END)
    fm.add_argument("--refresh", action="store_true",
                    help="rebuild meetings.json instead of merging")
    fp = fetch_sub.add_parser("participants")
    _add_raw(fp)
    fp.add_argument("--user", default=os.environ.get("GPPSTATS_USER"),
                    help="portal username (default: $GPPSTATS_USER)")
    fp.add_argument("--all", action="store_true", help="include non-RAN/SA/CT meetings")
    fp.add_argument("--refresh", action="store_true", help="refetch existing files")

    ing = sub.add_parser("ingest", help="parse raw snapshots into the database")
    _add_raw(ing)
    _add_db(ing)

    rep = sub.add_parser("report", help="produce reports")
    rep_sub = rep.add_subparsers(dest="what", required=True)
    for name in ("pies", "table"):
        r = rep_sub.add_parser(name)
        _add_report_opts(r)
        if name == "pies":
            r.add_argument("--out", default="out/country_shares.png")
            r.add_argument("--roles-out", default="out/role_shares.png")
            r.add_argument("--show", action="store_true")
    sr = rep_sub.add_parser("series")
    _add_report_opts(sr)
    sr.add_argument("--grain", choices=["month", "quarter", "year"], default="quarter")
    sr.add_argument("--out-dir", default="out/series")

    an = rep_sub.add_parser("animate")
    _add_report_opts(an)
    an.add_argument("--grain", choices=["month", "quarter", "year"], default="quarter")
    an.add_argument("--out", default="out/country_shares_timeline.gif")
    an.add_argument("--top", type=int, default=13)
    an.add_argument("--fps", type=float, default=1.5)

    tl = rep_sub.add_parser("timeline")
    _add_report_opts(tl)
    tl.set_defaults(presence="confirmed")
    tl.add_argument("--grain", choices=["month", "quarter", "year"], default="quarter")
    tl.add_argument("--out", default="out/country_attendance_timeline.png")
    tl.add_argument("--top", type=int, default=6)
    tl.add_argument("--smooth", type=int, default=4,
                    help="rolling-mean window in periods; 1 = raw")
    tl.add_argument("--min-attendees", type=float, default=0,
                    help="drop periods with fewer total attendees than this")
    tl.add_argument("--exclude-remote", action="store_true",
                    help="count only physical attendance (overrides --presence)")

    gr = sub.add_parser("graph", help="network layer")
    gr_sub = gr.add_subparsers(dest="what", required=True)
    gb = gr_sub.add_parser("build")
    _add_db(gb)
    gb.add_argument("--out-dir", default="out/graph")

    grp = gr_sub.add_parser("report")
    _add_db(grp)
    grp.add_argument("--out-dir", default="out/graph/report")
    grp.add_argument("--org-top", type=int, default=30)

    res = sub.add_parser("resolve", help="review unresolved organisations")
    res_sub = res.add_subparsers(dest="what", required=True)
    er = res_sub.add_parser("review")
    _add_db(er)
    er.add_argument("--out", default="resolve/review.csv")
    ar = res_sub.add_parser("apply")
    _add_db(ar)
    ar.add_argument("--input", default="resolve/review.csv")
    return p


def _period(args):
    if getattr(args, "start", None) and getattr(args, "end", None):
        return (args.start, args.end)
    return None


def _write_csv(path: Path, rows: list[dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", newline="", encoding="utf-8") as f:
        if not rows:
            f.write("")
            return
        w = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
        w.writeheader()
        w.writerows(rows)


def _fetch(args) -> bool:
    raw = Path(args.raw)
    meetings_path = raw / "meetings.json"
    if not meetings_path.exists() and not args.user:
        print("error: no cached meetings.json and no --user given", file=sys.stderr)
        return False
    if args.no_fetch:
        if not meetings_path.exists():
            print("error: --no-fetch but no cached meetings.json", file=sys.stderr)
            return False
        return True
    if not args.user:
        print("no --user; using cached data only")
        return True
    client = Client(args.user)
    try:
        client.login()
        if not meetings_path.exists():
            path = fetch_meetings.fetch(client, raw)
            print(f"wrote {path}")
        stats = fetch_participants.fetch(client, raw, refresh=args.refresh)
        print(f"participants: {stats}")
    except PortalError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return False
    return True


def main(argv: list[str] | None = None) -> int:
    args = parser().parse_args(argv)

    if args.command == "run":
        if not _fetch(args):
            return 2
        print(f"ingested {normalize.run(args.raw, args.db)}")
        con = connect(args.db)
        shares = pies.report(con, version=args.version, basis=args.basis,
                             presence=args.presence, weighted=args.weighted,
                             period=_period(args), out=args.out, show=args.show)
        pies.plot_roles(con, version=args.version, basis=args.basis,
                        presence=args.presence, weighted=args.weighted,
                        period=_period(args), out=args.roles_out, show=args.show)
        print(f"wrote {args.out} and {args.roles_out}")
        print(shares.coverage_note())
        return 0

    if args.command == "fetch":
        if not args.user:
            print("error: no --user given and $GPPSTATS_USER is unset", file=sys.stderr)
            return 2
        client = Client(args.user)
        try:
            client.login()
            if args.what == "meetings":
                path = fetch_meetings.fetch(client, args.raw, start=args.start,
                                            end=args.end, refresh=args.refresh)
                print(f"wrote {path}")
            else:
                print(fetch_participants.fetch(client, args.raw,
                                               include_all=args.all,
                                               refresh=args.refresh))
        except PortalError as exc:
            print(f"error: {exc}", file=sys.stderr)
            return 2
        return 0

    if args.command == "ingest":
        print(f"ingested {normalize.run(args.raw, args.db)}")
        return 0

    if args.command == "resolve":
        con = connect(args.db)
        if args.what == "review":
            n = workflow.export_review(con, args.out)
            print(f"wrote {n} unresolved organisations to {args.out}")
        else:
            print(f"applied {workflow.apply_review(con, args.input)} decisions")
        return 0

    if args.command == "graph":
        con = connect(args.db)
        out = Path(args.out_dir)

        if args.what == "report":
            bridges = graph.group_bridges(con)
            _write_csv(out / "group_bridges.csv", bridges)
            network.group_heatmap(bridges, out / "group_bridges.png")

            ids, labels, matrix, lift_rows = graph.org_lift(con, args.org_top)
            _write_csv(out / "org_lift.csv", lift_rows)
            network.lift_heatmap(ids, labels, matrix, out / "org_lift.png")

            print(f"wrote graph report to {out}")
            print(f"bridges={len(bridges)} lift_rows={len(lift_rows)}")
            return 0

        orgs = graph.org_graph(con)
        _write_csv(out / "org_edges.csv",
                   [{"org_a": a, "org_b": b, "shared_meetings": w}
                    for a, nbrs in orgs.items() for b, w in nbrs.items() if a < b])
        bridges = graph.group_bridges(con)
        _write_csv(out / "group_bridges.csv", bridges)
        print(f"wrote graph tables to {out}")
        return 0

    con = connect(args.db)
    if args.what == "table":
        shares = aggregates.country_shares(
            con, version=args.version, basis=args.basis, presence=args.presence,
            weighted=args.weighted, period=_period(args))
        for country, n in shares.top(30).rows:
            print(f"{config.display_name(country):32s} {n:10.0f}")
        print(f"{'total':32s} {shares.total:10.0f}")
        print(shares.coverage_note())
        return 0

    if args.what == "series":
        rows = series.country_series(con, version=args.version, basis=args.basis,
                                     presence=args.presence, grain=args.grain,
                                     weighted=args.weighted, period=_period(args))
        out = Path(args.out_dir)
        _write_csv(out / "country_series.csv", rows)
        _write_csv(out / "hhi.csv", series.hhi_by_group(rows))
        _write_csv(out / "newcomers.csv", series.newcomers(con, args.version, args.basis))
        _write_csv(out / "f2f_ratio.csv", series.f2f_ratio(con, args.version, args.basis))
        _write_csv(out / "org_churn.csv", series.org_churn(con))
        print(f"wrote series tables to {out} ({len(rows)} rows)")
        return 0

    if args.what == "timeline":
        presence = "confirmed_f2f" if args.exclude_remote else args.presence
        path = timeline.make_timeline(
            con, out=args.out, grain=args.grain, top=args.top,
            smooth=args.smooth, min_attendees=args.min_attendees,
            presence=presence, basis=args.basis, version=args.version,
            weighted=args.weighted, period=_period(args))
        print(f"wrote {path}")
        return 0

    if args.what == "animate":
        path = animate.make_gif(
            con, out=args.out, grain=args.grain, top=args.top, fps=args.fps,
            presence=args.presence, basis=args.basis, version=args.version,
            weighted=args.weighted, period=_period(args))
        print(f"wrote {path}")
        return 0

    shares = pies.report(con, version=args.version, basis=args.basis,
                         presence=args.presence, weighted=args.weighted,
                         period=_period(args), out=args.out, show=args.show)
    pies.plot_roles(con, version=args.version, basis=args.basis,
                    presence=args.presence, weighted=args.weighted,
                    period=_period(args), out=args.roles_out, show=args.show)
    print(f"wrote {args.out} and {args.roles_out}")
    print(shares.coverage_note())
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
