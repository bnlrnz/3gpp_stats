# 3GPP SA3 contribution statistics

Turn the SA3 `TDoc_List_Meeting_SA3#NNN.xlsx` exports into static charts and animated
GIF timelines.

All analysis lives in `stats.py`; there is no notebook step.

This repo also contains the attendance/country statistics tool
(`gpp_stats`, see [Attendance and country statistics](#attendance-and-country-statistics)):
delegate shares by country, timelines, animated pies, group-bridge and
org-lift reports, and contribution/company/country charts joining the
TDoc lists to the portal participant data. Both tools share the
sidecar format described below.

## Install

Python 3.11 or newer is required (the meeting registry uses `tomllib`).

```bash
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

With Nix:

```bash
nix develop   # dev shell with all dependencies and pytest
```

## Quick start

```bash
# List the configured meetings
python stats.py meetings

# Regenerate every static chart, both clean and revision-inclusive
python stats.py plot

# Animate cumulative BSI contributions per specification
python stats.py animate spec

# Generate every static chart and every animation
python stats.py all
```

Excel loading prints one progress line per file, with row count and load time.
Use `-q` to suppress progress output.

## Generate everything

```bash
python stats.py all
python stats.py all --output-dir output -q
```

`all` writes the static charts for both variants and one clean GIF per chart.
Animations use the normal defaults: all meetings, cumulative,
1 second per frame, and a 3 second final hold.

`all` then also generates every attendance/country image and animation from
the `gpp_stats` tool (see [Attendance and country
statistics](#attendance-and-country-statistics)) with that tool's defaults,
into the same output directory: `country_shares.png`, `role_shares.png`,
the country attendance timelines in F2F-only and F2F+remote variants
(`country_attendance_timeline_f2f.png`,
`country_attendance_timeline_f2f_remote.png`), the animated country pies
in both variants, the graph report (`group_bridges.png`, `org_lift.png`,
plus its CSVs), and the contribution/company/country charts (see
[Contribution, company and country statistics](#contribution-company-and-country-statistics)).
If the country SQLite DB does not exist yet, it is
built offline from `cache/` first. Use `--skip-countries` for the SA3 outputs
only.

The country charts can also be generated on their own. The analytics
period defaults (pre-filled) to **2016-01-01 through today** in both
`stats.py` (`countries`/`all`) and the `gpp_stats` report/run commands;
override either date independently:

```bash
python stats.py countries --output-dir output
python stats.py countries --output-dir output --start 2025-01-01 --end 2025-12-31 --grain month
python stats.py all --countries-start 2025-01-01 --countries-end 2025-12-31
```

`--start`/`--end` (or `--countries-start`/`--countries-end` for `all`)
restrict the attendance reports and the joined contribution charts to that
default 2016-01-01..today range; `--presence`, `--basis`, `--version` and `--weighted` are passed to
the attendance reports, `--grain` selects their time bucketing. The graph
report has no period option upstream and always uses the full DB. Unlike
`all`, a failing `countries` run exits non-zero instead of only warning.

## Meetings

Meetings are listed in `meetings.toml`, in timeline order:

```toml
meetings = [
  { file = "TDoc_List_Meeting_SA3#130.xlsx", label = "SA3#130-Prague", date = "2026-10-23" },
  { file = "TDoc_List_Meeting_SA3#131.xlsx", label = "SA3#131-Calgary", date = "2026-11-23" },
]
```

Add a new meeting by adding one line. `label` is used in chart axes and `date` is
shown in animated frame titles. If `meetings.toml` is missing, the script falls
back to every `TDoc_List_Meeting_SA3#*.xlsx` file in `--data-dir`, sorted by
meeting number.

The Excel files must contain the columns used by the original analysis:
`Source`, `Spec`, `Type`, `TDoc Status`, `Related WIs`, `Agenda item description`,
`Contact`, and `Title`.

## Static charts

```bash
python stats.py plot
python stats.py plot --variant clean
python stats.py plot --only spec,wi,scas
python stats.py plot --skip wi
python stats.py plot --source huawei --variant unclean
```

`plot` writes both PNG charts and companion `.txt` tables (commented CSV, see
[Sidecar text files](#sidecar-text-files)). The default `--variant both` writes
the normal set and the `unclean_` set, matching the files already in the
repository.

| Key | Output |
|---|---|
| `meetings` | `contributions_per_meeting.png` |
| `meetings-positive` | `contributions_per_meeting_positive.png` |
| `spec` | `contributions_per_spec.png` |
| `wi` | `contributions_per_WI.png` |
| `scas` | `contributions_scas_per_contributor.png` |
| `delegate` | `contributions_per_delegate.png` |
| `coop` | `contributions_coop.png` |

There is no global per-agenda chart (agenda items are shown per meeting by `single`).

Options:

| Option | Default | Meaning |
|---|---|---|
| `--variant clean\|unclean\|both` | `both` | Exclude revisions, include them, or write both |
| `--only A,B` | all | Generate only these charts |
| `--skip A,B` | none | Skip these charts |
| `--output-dir DIR` | `.` | Output directory |
| `--source bsi\|huawei\|REGEX` | `bsi` | Source filter |
| `--top N` | `15` | (reserved; kept for CLI compatibility) |
| `--dpi N` | `300` | PNG resolution |
| `--figsize WxH` | per chart | Override figure size |
| `--no-data` | data saved | Skip the `.txt` tables |

## Timeline animations

`animate` renders one frame per meeting and assembles them into a GIF.

```bash
# All meetings, 1 second per frame, final frame held for 3 seconds
python stats.py animate spec

# The last 12 meetings
python stats.py animate wi --last 12

# A range, every second meeting
python stats.py animate delegate --from 115 --to 131 --step 2

# Per-meeting values instead of cumulative values
python stats.py animate meetings-positive --mode single

# Faster animation, longer final pause
python stats.py animate spec --fps 2 --hold-last 5

# Only the 10 largest final categories
python stats.py animate scas --top 10 --output animations/scas.gif

# See what would be rendered
python stats.py animate spec --last 5 --dry-run
```

### Frame meaning

- `--mode cumulative`: frame *i* shows everything accumulated from the first
  selected meeting through meeting *i*. The last frame is the full timeline.
- `--mode single`: each frame shows only that meeting's contributions.
- `--mode auto` (default): `cumulative`.

For the per-meeting charts (`meetings`, `meetings-positive`),
cumulative mode reveals the bars meeting by meeting.

### Stable visuals

The animation is designed so frames are comparable:

- Categories, bar order, and colours are chosen once from the final frame.
- A category keeps the same colour for the whole animation, even when its value
  or position changes.
- `--top N` keeps the N largest final categories. Other charts group the rest
  into `Other`. Exception: the `coop` timeline keeps every partner with at
  least 6 final contributions (`--min-value 6`, default for `coop` only).
- The Y-axis is fixed across the whole animation (`--scale fixed`, default).
- Every frame has the same pixel size, so the GIF does not jump.

Use `--sort frame` to re-rank bars on every frame, `--sort name` for alphabetical
order, or `--scale frame` for a growing Y-axis.

### Options

| Option | Default | Meaning |
|---|---|---|
| `graph` | required | `meetings`, `meetings-positive`, `spec`, `wi`, `scas`, `delegate`, `coop` |
| `--variant clean\|unclean` | `clean` | Exclude or include revisions |
| `--source bsi\|huawei\|REGEX` | `bsi` | Source filter |
| `--from MEETING` | first | First meeting, inclusive |
| `--to MEETING` | last | Last meeting, inclusive |
| `--last N` | — | Last N meetings; cannot be combined with `--from`/`--to` |
| `--step N` | `1` | Every Nth meeting |
| `--mode auto\|cumulative\|single` | `auto` | `cumulative` |
| `--top N` | `15` | Keep the top N final categories; `0` keeps all. Agenda drops the remainder instead of using `Other` |
| `--min-value N` | `6` for `coop`, else `0` | Keep categories with at least N final contributions instead of `--top`; `0` disables |
| `--sort final\|frame\|name` | `final` | Bar ordering |
| `--scale fixed\|frame` | `fixed` | Shared Y-axis or per-frame Y-axis |
| `--frame-duration SEC` | `1.0` | Seconds per frame |
| `--fps N` | — | Alternative to `--frame-duration` |
| `--hold-last SEC` | `3.0` | Extra time on the final frame |
| `--hold-first SEC` | `0.0` | Extra time on the first frame |
| `--output PATH` | `<graph>_timeline.gif` | Output GIF |
| `--dpi N` | `120` | GIF resolution |
| `--figsize WxH` | `12x7` | Figure size |
| `--no-loop` | loops forever | Play the GIF once |
| `--no-labels` | labels shown | Hide the value labels |
| `--title TEXT` | automatic | Override the chart title |
| `--save-data PATH` | — | Also write frame values as a raw (uncommented) CSV to PATH |
| `--no-data` | sidecar written | Do not write the `.txt` sidecar next to the GIF |
| `--dry-run` | off | Print the timeline and exit |

Meeting selectors accept a number (`109`), a label (`SA3#109-Toulouse`), a
filename, or a unique fragment. If a number matches both a main meeting and an
ad-hoc meeting, the main meeting is used; name the ad-hoc file explicitly to
select it.

## Single meeting

```bash
python stats.py single TDoc_List_Meeting_SA3#131.xlsx
```

Prints the meeting summary and writes the per-WI and per-agenda-item bar charts:
`contributions_per_WI_TDoc_List_Meeting_SA3#131.png` and
`contributions_per_agenda_TDoc_List_Meeting_SA3#131.png` (each with the
same-stem `.txt` sidecar; the source file's `.xlsx` suffix is dropped so only
the final extension differs). `single` is clean-only: work items are
shown per meeting because WIs are short-lived; there are no `unclean_`
per-meeting files.

## Semantics worth knowing

- `--variant clean` excludes rows whose `TDoc Status` contains `revised`.
- `delegate` and `coop` intentionally keep their historical behaviour and do not
  filter revisions; only their column header reflects the variant.
- `single`'s agenda chart counts all documents (every source) in that one
  meeting, clean only.
- `coop` parses the Source cell with
  `gpp_stats.resolve.source_bridge.split_sources` (commas/semicolons outside
  parentheses only; legal-suffix fragments like `Inc` merge back onto the
  previous organisation — never split on spaces). Every BSI spelling
  (`BSI`, `BSI (DE)`, `BSI(DE)`, `BSI (Germany)`, `Federal Office … (BSI)`)
  is the selected source itself, not a partner. Partners differing only in
  case ( Vivo/vivo) merge to the most frequent spelling, and further
  aliases (Qualcomm Incorporated, Rakuten Mobile Inc., …) consolidate via
  `COOP_GROUPING` in `gppstats/config.py` — the same grouping idea as
  `company_key` in the source bridge.

- `scas` counts all sources, but `--variant` still controls revisions.
- `meetings-positive` overlays positive outcomes (`approved`, `agreed`,
  `merged`, `endorsed`) on the total per-meeting counts.

## Output naming

- Static files use the names listed above.
- Revision-inclusive files use the `unclean_` filename prefix.
- Animations default to `<graph>_timeline.gif`.
- `--save-data` writes long-format rows:
  `frame,meeting,series,category,value`.

## Sidecar text files

Every generated image (PNG or GIF) is accompanied by a plain-text sidecar
with the **same stem**: only the final extension differs
(`gppstats.descriptions.sidecar_path`).

```
contributions_per_spec.png          <-> contributions_per_spec.txt
unclean_contributions_per_spec.png  <-> unclean_contributions_per_spec.txt
spec_timeline.gif                   <-> spec_timeline.txt
country_contributions.png        <-> country_contributions.txt
contributions_per_WI_TDoc_List_Meeting_SA3#131.png <-> contributions_per_WI_TDoc_List_Meeting_SA3#131.txt
```

Suppress with `--no-data` (`plot` and `animate`). `animate --save-data PATH`
additionally writes a raw, uncommented CSV to an explicit path.

`gppstats/descriptions.py` holds `DESCRIPTIONS`, a map from every
chart/animation class this tool can create to a generic description of the
resulting image: the static chart keys (`meetings`, `meetings-positive`,
`spec`, `wi`, `scas`, `delegate`, `coop`), the animation keys (the same
set) suffixed `_timeline` for the GIF animations,
`single-wi`/`single-agenda` for the single-meeting charts, and `timeline` as
the umbrella animation class.

Each sidecar starts with a machine-readable comment header (one
`# key: value` line per setting, then a `# ---` separator), followed by the
CSV data shown in the image. Read it with e.g.
`pandas.read_csv(path, comment="#")`. Example:

```
# chart_class: spec_timeline
# kind: animation_timeline
# description: Animated timeline of contributions per specification: ...
# image_file: spec_timeline.gif
# variant: clean
# source: BSI
# source_filter: BSI \(DE\)|...
# mode: cumulative
# top: 15
# sort: final
# scale: fixed
# frame_duration_s: 1.0
# ...
# ---
frame,meeting,series,category,value
1,SA3#109-Toulouse,value,33.501,4
```

Settings recorded per class: variant, source label/filter, meetings
(count, first/last, full list), dpi, figsize and chart type for static
charts; mode, top,
sort, scale, frame/hold durations, loop/labels and frame count for
animations (data in long format, as displayed including `Other` folding);
meeting file/label/date for single-meeting charts. There is deliberately
no timestamp, so regenerating with the same settings yields identical
sidecars.

## Attendance and country statistics

The `gpp_stats` package (merged in from the former `3gpp_stats_countries`
repo) scrapes 3GPP meeting participant lists and reports delegate, chair
and vice-chair shares by country. Pipeline: **fetch → ingest → resolve →
aggregate → render**; each stage re-runs independently. Raw portal
snapshots are immutable in `cache/`, organisation names map to an owner
country in `gpp_stats/resolve/` (policy in `config/labels.yaml`), and
`gpp_stats/analytics/` is the only place counts are computed. The design
doc is `docs/plan-analytics-core.md`.

```bash
# Portal credentials (only needed to fetch). Either store the password in
# the OS keyring once (interactive use)…
python -c "import keyring; keyring.set_password('3gpp', '<username>', '<password>')"
# …or pass them via the environment (headless services, e.g. sops/systemd):
export GPPSTATS_USER='<username>' GPPSTATS_PASSWORD='<password>'

python -m gpp_stats fetch meetings     --user <username>   # --user defaults to $GPPSTATS_USER
python -m gpp_stats fetch participants --user <username>
python -m gpp_stats ingest                               # cache/ -> db/3gpp.sqlite (offline)

python -m gpp_stats report pies --out out/country_shares.png --roles-out out/role_shares.png
python -m gpp_stats report timeline --out out/country_attendance_timeline_f2f.png --presence confirmed_f2f
python -m gpp_stats report timeline --out out/country_attendance_timeline_f2f_remote.png --presence confirmed
python -m gpp_stats report animate --out out/country_shares_timeline_f2f.gif
python -m gpp_stats graph report --out-dir out/graph/report
```

On NixOS, the flake's `nixosModules.default` (`services.3gpp-stats`)
provisions the writable data plane (`dataDir` with `cache/`, `db/`, seeded
`meetings.toml`) and an optional `3gpp-stats-fetch` timer that runs the
fetch + ingest pipeline above with credentials read from files (typically
sops secrets):

```nix
{
  services."3gpp-stats" = {
    enable = true;
    dataDir = "/var/lib/3gpp-stats";
    portal = {
      usernameFile = config.sops.secrets.gppstats-username.path;
      passwordFile = config.sops.secrets.gppstats-password.path;
    };
    fetch = {
      enable = true;
      interval = "weekly";
    };
  };
}
```

Seed `TDoc_List_Meeting_*.xlsx` into `dataDir` once; generation commands
never fetch portal data. Consumers (e.g. the 3GPP Hub) should use the
flake's `stats` package (source tree under `share/3gpp-stats`) with the
default python package as interpreter and `dataDir` as the tool data dir.

Use `--no-fetch` on `run` to work purely from `cache/`. (`run` renders only
the country/role shares; for everything — shares, both attendance
timelines (F2F only and F2F+remote), both animated pies, the graph report
(group bridges and org lift) and the contribution charts — use
`python stats.py all`, optionally with `--skip-countries` to skip this
tool.) Shared report
options: `--presence confirmed|confirmed_f2f|online|registered` (default
`confirmed_f2f`; timeline defaults to `confirmed`), `--basis
owner|registration`, `--version 1|0`, `--weighted`, `--start`/`--end`.
Every generated image gets a same-stem `.txt` sidecar in the format above
(flat `# key: value` header, `# ---`, CSV body, no timestamp); chart
classes and descriptions live in `gpp_stats/render/sidecar.py`
(`CHART_DESCRIPTIONS`): `country_pie`, `roles_pie`, `country_timeline`,
`animated_pie`, `group_bridges_heatmap`, `org_lift_heatmap`.

## Contribution, company and country statistics

Since the two tools merged, SA3 TDoc lists can be joined to companies,
owner countries and attendance. The bridge lives in
`gpp_stats/resolve/source_bridge.py`: multi-source cells
(`Huawei, HiSilicon`, `BSI (DE), Deutsche Telekom`) are split and each
company part gets weight 1/n; SDOs and functional roles (`SA WG3 Chair`,
`MCC`, `RAN2`, ...) classify as institutions and are excluded from
company/country charts; unresolved companies stay unresolved (no guessing).
Analytics live in `gpp_stats/analytics/contributions.py`, rendering in
`gpp_stats/render/contributions.py`; `python stats.py all` generates them
into the output directory (or call `render_all` directly).

| Output | Meaning |
|---|---|
| `country_contributions.png` / `country_contributions_timeline.gif` | Clean contributions by owner country (all sources, 1/n split), static + cumulative animation |
| `country_leverage.png` / `country_leverage_zoom.png` | Contribution share vs F2F delegate share per country (matched SA3 meetings; above the diagonal = punches above its weight); the `_zoom` variant restricts to both shares ≤5% so the small countries clustered near the origin don't overlap |
| `country_outcomes.png`, `company_outcomes.png` | Positive/pending/negative mix of clean technical contributions |
| `contribution_concentration.png` | Per-meeting HHI / top-5 shares of contributions (country + company) and of attendance |
| `host_effect.png` | Host-country share of contributions per meeting |
| `negative_host_effect.png` / `negative_host_effect_all.png` | Host × delegate-country heatmaps of confirmed-F2F presence ratios (actual vs non-host baseline, host excluded from denominators; SA3-matched and all-3GPP-groups variants). Major delegate countries only (at least the 10 largest by attendance; beyond those ≥2% of delegates; ≥30 baseline-expected people per cell) so small-country noise doesn't dominate. Cells ≪1 mean a country's delegates are largely absent in person in that host country — consistent with visa/entry barriers for the pair. US Gov / UK Gov overlay columns on the right aggregate direct agency employers (same agency keys as the company cooperation heatmap), use the same non-host denominator and ratio scale, and get a lower expected-people cutoff (≥5 vs ≥30) because those groups are small subsets of US/UK delegates; their own home-host cell is masked like the country diagonal |
| `negative_host_effect_all_<year>.png` (one per year with usable meetings) | Additive per-calendar-year variants of `negative_host_effect_all.png` (e.g. `negative_host_effect_all_2025.png`): same ratio definition and thresholds, but actual and baseline meetings are both pooled only over meetings starting in that year — delegate-country selection is likewise within-year, so columns can differ between years, and sparse hosts/years fall grey more often. All years share one fixed colour scale (`vmax` 2.0, recorded in the sidecar) so colours are comparable across years. The pooled complete-period `negative_host_effect_all.png` is generated unchanged alongside them; each per-year sidecar records `year`, `period` and that year's coverage counts. Programmatically: `negative_host_effect_all_groups(con, year=2025)` for one year, `negative_host_effect_all_groups_by_year(con)` for `{year: payload}` |
| `company_efficiency.png` | Clean contributions vs distinct F2F delegates per company (bubble = meetings attended) |
| `country_spec_heatmap.png`, `company_spec_heatmap.png` | Row-normalised spec mix per country/company |
| `country_wi_heatmap.png`, `company_wi_heatmap.png` | Row-normalised WI mix per country/company |
| `country_cooperation.png`, `company_cooperation.png` | Co-authorship lift heatmaps (clean documents) |
| `presence_effect.png` | Contributions and country concentration per meeting, online meetings highlighted |
| `rework_rate.png` | Revised (unclean) docs per clean doc by company (companies with ≥10 clean weighted docs) |
| `company_lifecycle.png` | New / departing / active SA3-contributing companies per meeting (companies with ≥5 clean weighted docs) |
| `company_cross_group.png` | Top SA3 contributors vs attendance in other 3GPP groups (distinct groups and confirmed F2F people outside SA3) |

Company display names are stable per company key
(`company_display_names`: exact-normalised spelling, else `base_name`
match, else shortest), so e.g. `huawei` renders “Huawei” and the
separate `hisilicon` entity renders “HiSilicon”. Source junk (bare
TDoc numbers like `C4-224418`, status text, rapporteur wrappers) is
classified as institution/junk in the bridge and excluded; unresolved
companies stay unresolved (no guessing) with their weight reported in
the sidecars.

Attendance-side charts match SA3 registry meetings to portal meetings by
number (`SA3#129` in the portal title); meetings not yet in the portal DB
(e.g. SA3#130/#131 at the time of writing) are skipped there and noted in
the sidecars. Matching prefers ordinary meetings for main meetings and
ad-hocs for `*-adhoc-e` registry files.

## Troubleshooting

- **Missing `tomllib`**: use Python 3.11 or newer.
- **Empty or shifted charts after an Excel update**: check that the column names
  in the export still match the list above.
- **GIF is large**: lower `--dpi` (for example `--dpi 90`), reduce `--top`, or
  shorten the timeline with `--last`.
- **Wrong meeting order**: reorder the entries in `meetings.toml`.
- **Nix environment issues**: use `nix-shell`; `shell.nix` pins Python 3.13 with
  pandas, matplotlib, openpyxl, Pillow, numpy, requests, keyring, PyYAML, pytest.

## Tests

```bash
python -m unittest discover -s tests   # SA3 contribution tool
python -m pytest -q                    # attendance/country tool (also collects the above)
```

## Layout

```
stats.py                 CLI entry point (SA3 contributions)
gppstats/
  config.py              source regexes, contributor groups, delegates
  meetings.py            registry loading and Excel reading
  metrics.py             all calculations
  descriptions.py        chart-class descriptions and .txt sidecars
  charts.py              static chart rendering
  animation.py           timeline frames and GIF assembly
meetings.toml            SA3 meeting registry
gpp_stats/               attendance/country statistics (python -m gpp_stats)
  fetch/ ingest/ resolve/ (incl. source_bridge.py) analytics/ render/
  analytics/contributions.py + render/contributions.py: TDoc<->company/
  country/attendance charts
config/labels.yaml       country policy, display names, weights, colours
cache/                   immutable portal snapshots (login-gated; fetched, never committed)
data/                    frozen legacy country mapping (version 0 replay)
docs/plan-analytics-core.md
requirements.txt
flake.nix               NixOS flake (runtime env package + dev shell)
```

### Portal data

This repository is public — the portal snapshots in `cache/` (participant
names, affiliations, presence) are login-gated 3GPP data and are **not**
committed. They are fetched with a 3GPP account (see above); fetching is
incremental (existing files are skipped unless `--refresh`), so an empty
checkout bootstraps with one `fetch meetings` + `fetch participants` run
and then only downloads new meetings. The TDoc-list spreadsheets
(`TDoc_List_Meeting_SA3#*.xlsx`, needed in `--data-dir`) are likewise kept
out of git and supplied by the deployment. Generated charts and their
`.txt` sidecars are also not committed; regenerate with `stats.py all`.

Deployments that run the code from a read-only location (e.g. the Nix
store) can point the data at a writable directory: `GPPSTATS_DATA_DIR`
selects the base (default: the code tree), with `GPPSTATS_RAW_DIR` and
`GPPSTATS_DB` as individual overrides (`gpp_stats/config.py`).
