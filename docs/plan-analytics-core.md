# Plan: cleaner analytical core for 3GPP participation data

Status: implemented. Steps 1–6 (core, review workflow, time series, network
layer) and the README are in the repo. The legacy single-script files were
removed; `data/legacy_companies_mapped.csv` is kept only for the version-0
regression replay.

Repo: `/home/ben/Workspace/3gpp_stats_countries`
Scope: restructure `get_stats.py` + `company_country_mapper.py` into a layered,
replayable pipeline; add a time-series and a network layer; keep the existing
pie charts.

---

## 0. Why

Today `get_stats.py` mixes auth, fetching, org→country mapping, counting and
plotting in one script, and `company_country_mapper.py` resolves ownership with
a partial-substring fallback at 0.7 confidence. Consequences:

- Numbers cannot be recomputed after the mapping improves; the only way to fix a
  chart is to edit globals and re-run.
- The pie chart and the printed counters are separate implementations of the same
  count and can drift.
- A hardcoded country label policy (Taiwan/HK/Korea) is buried in the mapper.
- Unresolved entities silently become `unknown`/wrong countries instead of being
  reported as a coverage gap.
- People are stored as names, not stable `PersonId`s, so no longitudinal or
  network analysis is possible.

Goal: separate **ingestion** (append-only, dumb) from **interpretation**
(versioned, replayable). Keep the pie charts as a thin renderer over the same
aggregates the analysis uses.

Non-goals: changing the visual style of the charts; changing what data is
scraped; building a UI; adding new data sources.

---

## 1. Country policy (explicit decisions)

These are **classification choices**, not data facts. They live in
`config/labels.yaml` and are applied at aggregation time, never baked into the
raw mapping.

| Entity / keyword | bucket | note |
|---|---|---|
| Taiwan (incl. MediaTek, Acer, "Taiwan", "Taipei") | `Taiwan` | own country, **not** merged into China — supply-chain visibility |
| Hong Kong (incl. CKH, "Hong Kong", "Hongkong", "HK") | `China` | mapped to China |
| China (incl. PRC, mainland cities) | `China` | |
| Korea (Republic of) | `Korea (Republic of)` | own country; display label normalised from portal's `KOREA (REPUBLIC OF)` |
| Unresolved | `null` | **not** `other`, **not** `unknown-country` |

Rules:

- Taiwan must be checked **before** any `china` geographic match, and the
  keyword set must include `taiwan`, `taipei`, `taiwanese`. Add a unit test with
  a name like `Chunghwa Telecom` (Taiwan) and `China Airlines` (Taiwan-based,
  unresolved by name → manual review, do not guess China).
- Hong Kong keyword must beat a bare `china` match because it is longer; assert
  `CKH` and `Hong Kong Applied Science` → China.
- Korea: keep the portal's canonical string in the DB, render `Korea (Republic of)`.
  Do not let `korea` collide with `china` or fall into `others` due to a missing
  colour entry.
- Add `Taiwan` and `Korea (Republic of)` to the chart colour map so they are not
  lumped into the `others` slice.

Acceptance: `pytest tests/test_country_policy.py` covers at least these:

```
MediaTek            -> Taiwan
Acer                -> Taiwan
Chunghwa Telecom    -> Taiwan
CKH                 -> China
Hong Kong ...       -> China
Samsung             -> Korea (Republic of)
Huawei Technologies France -> China (owner), France (registration)
```

---

## 2. Target layout

```
gpp_stats/
  __init__.py
  cli.py                 # single entry point: python -m gpp_stats ...
  fetch/
    client.py            # session, login, cookie extraction, retries, rate limit
    meetings.py          # GetMeetings -> raw snapshot
    participants.py      # GetParticipants -> raw snapshot
  ingest/
    ledger.py            # snapshot table + fetch status
    normalize.py         # raw JSON -> canonical rows (pure, offline)
  resolve/
    entities.py          # org identity + aliases
    ownership.py         # versioned owner/country decisions
    seed.csv             # human-curated, reviewed aliases/owners
  analytics/
    facts.py             # attendance_fact builder
    series.py            # time-series metrics
    graph.py             # network metrics
    aggregates.py        # the ONLY place counts are computed
  render/
    pies.py              # matplotlib, same look, fed by aggregates
config/
  labels.yaml            # country policy, group codes, role classes
raw/                     # immutable snapshots (renamed from cache/)
db/3gpp.sqlite
tests/
  test_country_policy.py
  test_aggregates_regression.py
```

`cache/` is renamed to `raw/` and becomes **read-only forever**. The 96 MB of
already-fetched data is the backfill; no rescrape is required for steps 1–3.

---

## 3. Canonical store (SQLite)

```sql
-- raw / provenance layer -------------------------------------------------
CREATE TABLE snapshot (
  id          INTEGER PRIMARY KEY,
  kind        TEXT NOT NULL,          -- 'meetings' | 'participants'
  key         TEXT NOT NULL,          -- 'all' | meeting_id
  fetched_at  TEXT NOT NULL,
  sha256      TEXT NOT NULL,
  body        TEXT NOT NULL,
  UNIQUE(kind, key, sha256)
);

CREATE TABLE fetch_log (
  id          INTEGER PRIMARY KEY,
  kind        TEXT NOT NULL,
  key         TEXT NOT NULL,
  status      TEXT NOT NULL,          -- ok | http_<code> | error
  fetched_at  TEXT NOT NULL,
  note        TEXT
);

-- identity ---------------------------------------------------------------
CREATE TABLE meeting (
  meeting_id  INTEGER PRIMARY KEY,
  tb_id       INTEGER,
  tb          TEXT,                   -- '3GPP RAN 1'
  group_code  TEXT,                   -- RAN1, SA4, CT3, ...  (from TB)
  type        TEXT,                   -- OR | WS | AH
  title       TEXT,
  short_title TEXT,
  start_date  TEXT,
  end_date    TEXT,
  location    TEXT,
  online      INTEGER,
  doc_count   INTEGER,
  cancelled   INTEGER DEFAULT 0
);

CREATE TABLE person (
  person_id   INTEGER PRIMARY KEY,    -- portal PersonId, stable
  display     TEXT,
  first_seen  TEXT,
  last_seen   TEXT
);

CREATE TABLE org (
  org_id         INTEGER PRIMARY KEY,
  canonical_name TEXT NOT NULL,
  kind           TEXT                 -- operator | vendor | sdo | gov | academic | unknown
);

CREATE TABLE org_alias (
  alias_id      INTEGER PRIMARY KEY,
  raw_name_norm TEXT NOT NULL UNIQUE, -- lowercased, whitespace-collapsed
  org_id        INTEGER NOT NULL REFERENCES org(org_id),
  seen_count    INTEGER DEFAULT 0,
  source        TEXT                  -- portal | seed | review
);

-- interpretation (versioned; append-only) --------------------------------
CREATE TABLE org_ownership (
  id                   INTEGER PRIMARY KEY,
  org_id               INTEGER NOT NULL REFERENCES org(org_id),
  version              INTEGER NOT NULL,
  ultimate_org_id      INTEGER,        -- NULL = unresolved
  registration_country TEXT,           -- portal Country.Name of the legal entity
  owner_country        TEXT,           -- curated parent HQ bucket
  worker_country       TEXT,           -- country of the delegate (if derivable)
  method               TEXT NOT NULL,  -- seed | alias | subsidiary | geographic | unresolved
  confidence           REAL NOT NULL,
  evidence_url         TEXT,
  decided_at           TEXT NOT NULL,
  decided_by           TEXT,
  UNIQUE(org_id, version)
);

-- facts ------------------------------------------------------------------
CREATE TABLE attendance (
  participant_id     INTEGER PRIMARY KEY,
  person_id          INTEGER NOT NULL,
  meeting_id         INTEGER NOT NULL,
  hiring_org_id      INTEGER NOT NULL,
  representing_org_id INTEGER,
  role_raw           TEXT,
  role_class         TEXT,             -- delegate | chair | vice_chair | subgroup_chair | secretary | staff
  presence_type      INTEGER,          -- 1 = f2f, 2 = online
  presence_confirmed INTEGER,          -- 0/1
  registered_at      TEXT,
  confirmed_at       TEXT,
  resolution_version INTEGER NOT NULL
);
```

Notes:

- `PersonId` and `ParticipantId` are both kept. `PersonId` is stable across
  meetings and employers; `ParticipantId` is per-meeting. The former enables the
  time-series and network layers.
- Three countries are kept separate: **registration** (legal entity),
  **owner** (parent HQ — what the pies want), **worker** (where the delegate is
  employed). Today they are collapsed into one variable, which is how
  "Huawei Technologies France" ends up counted as France.
- `role_raw` / `role_class`: current code only checks `=="Chair"` and
  `=="Vice Chair"`, dropping `Subgroup chair`, `Secretary`, `Staff`.
- `resolution_version` on every attendance row so old reports can be replayed
  and new mappings applied without re-scraping.

---

## 4. Ingestion

`fetch/client.py`

- Single `requests.Session`, headers in one place (fix the `ozilla/5.0` typo).
- `login()` gets the `.DOTNETNUKE` cookie; raise on failure instead of `exit()`.
- `post_json(url, body)` with exponential backoff, a small sleep between calls,
  and a hard cap on retries.
- Password from `keyring.get_password("3gpp", username)`; never log it.

`fetch/meetings.py`, `fetch/participants.py`

- Write the raw response to `snapshot` **before** parsing.
- Skip if a snapshot with the same `(kind, key)` already exists (the current
  file-exists check, but in the DB).
- Record every attempt in `fetch_log`.

`ingest/normalize.py`

- Pure function `snapshot -> rows`; no network.
- `group_code` from `TB` (`'3GPP RAN 1' -> RAN1`), not a regex on `ShortTitle`.
- `cancelled` when `Status == 'Cancelled'` (sample: 16 cancelled meetings).
- Role mapping table:

```
Delegate, Staff             -> delegate, staff
Chair                       -> chair
Vice Chair                  -> vice_chair
Subgroup chair              -> subgroup_chair
Secretary                   -> secretary
```

- Idempotent: re-running over `raw/` produces the same DB.

Acceptance: `python -m gpp_stats ingest` on the existing `cache/` populates
`attendance` for all 300 matched meetings, with counts that reconcile to the old
script's per-country totals under the old mapping.

---

## 5. Resolution with provenance

Pipeline, evaluated in order, first hit wins:

```
1. seed.csv (human-reviewed)                     method=seed        1.00
2. exact alias (org_alias)                       method=alias       1.00
3. subsidiary rule: strip geo/R&D suffix, match   method=subsidiary  0.90
   exact alias
4. curated geographic keyword (longest match wins) method=geographic 0.60-0.70
5. otherwise                                      method=unresolved  NULL
```

Key changes vs. current mapper:

- **No substring fallback at 0.7.** The current `if company in base_name or
  base_name in company: return ... 0.7` is the source of "ABS → UNITED STATES".
  Sub-threshold means `owner_country = NULL`, and the row is written to a review
  queue.
- **Coverage is part of every aggregate:**

```python
@dataclass
class CountryShares:
    rows: list[tuple[str, int]]     # (country, n)
    total: int
    resolved: int
    unresolved: int
    version: int

    @property
    def resolved_share(self) -> float: ...
    def coverage_note(self) -> str: ...  # "94% resolved (41 unclassified)"
```

- `org_ownership` is append-only. Reviewing an org bumps `version`; reports
  re-run, the raw data is untouched.
- `resolve/review.csv` output is the replacement for
  `companies_manual_review.csv`: same idea, but each row carries method,
  confidence, candidate parent and evidence placeholder, and resolving a row
  writes to `seed.csv`.
- Migrate the existing 366 auto-mapped rows in `companies_mapped.csv` into
  `seed.csv` **only after review**; treat them as suggestions, not truth.

Acceptance: the 488 rows in `companies_manual_review.csv` become a review queue;
after review, `resolved_share` on the main series is reported and non-decreasing.

---

## 6. Time-series layer

`analytics/facts.py` exposes one grain:

```python
AttendanceFact(person_id, org_id, meeting_id, group_code, meeting_type,
               date, role_class, presence_type, presence_confirmed,
               owner_country, registration_country)
```

Parameters, not globals:

- `basis` ∈ {`owner`, `registration`, `worker`}
- `presence` ∈ {`registered`, `online`, `confirmed_f2f`}
- `meeting_class` ∈ {`all`, `plenary`, `working_group`, `ad_hoc`}
- `grain` ∈ {`week`, `quarter`, `year`}
- `weighted` ∈ {`raw`, `weighted`}

**Attendance definition (decided).** The default and only definition of
"attendance" is **confirmed physical presence**:
`presence_type == f2f AND presence_confirmed == 1`. Only this counts toward
participation and voting-rights metrics, because only confirmed physical
attendance carries the meeting/decision weight.

Registrations are still valuable but are reported **separately**, never merged:
`registered` (registered but did not confirm), `online` (remote participation),
and `confirmed_f2f` (the headline metric). Every report states which series it
is showing; no chart silently mixes them.

> Verification required before locking: confirm the numeric codes for
> `PresenceType` (assumed 1 = f2f, 2 = online) and `PresenceStatus`
> (assumed 1 = confirmed) against a known meeting. Add a calibration test that
> asserts a plenary's f2f count is plausible relative to `Attendeesf2f` on the
> meeting record.

**Meeting weighting (decided).** Raw counts are always reported. Weighted
metrics apply `config/labels.yaml`:

```yaml
meeting_weights:
  plenary:        1.0   # TSG plenary (OR)
  working_group:  1.0   # normal TSG/WG meetings
  ad_hoc:         0.5   # AH
  e_meeting:      0.5   # online-only sessions
```

`meeting_class` is derived from `type` (`OR` → plenary, `WS` → working_group,
`AH` → ad_hoc) plus `online` for e-meetings. A meeting that is both ad-hoc and
online takes the lower weight (0.5), not the product. Both raw and weighted
figures are emitted side by side so the weighting never hides the underlying
counts.

Metrics in `analytics/series.py` (each a small aggregate over facts):

| metric | purpose |
|---|---|
| `country_series(basis, grain, group, role_class, presence, weighted)` | the pie data as a time series; default presence = `confirmed_f2f` |
| `registered_series(...)` | registrations only — interest without confirmed attendance |
| `online_series(...)` | remote participation, reported separately from attendance |
| `weighted_country_series(...)` | meeting-weighted index (plenary/WG 1.0, ad-hoc/e 0.5) |
| `chair_share_by_country(...)` | agenda control |
| `share_delta(...)` = chair_share − delegate_share | over/under-representation |
| `hhi(country_series)` per group per period | concentration / one-state risk |
| `newcomers(...)` first-seen persons per country per group | delegation surges |
| `retention(...)` share still active after N periods | sustained vs one-off push |
| `f2f_ratio(...)` | travel investment, not just dial-in |
| `org_churn(...)` persons changing `org_id` | re-badging / talent moves |

All aggregations live in `aggregates.py`; `series.py` composes them. No ad-hoc
counter dicts anywhere else.

Acceptance: `aggregates.country_shares(...)` reproduces the current pie numbers
under `resolution_version = 0` (the legacy mapping); this is the regression test.

---

## 7. Network layer

`analytics/graph.py`, built from `attendance`:

```python
G_person : person co-attendance, weight = shared meetings (same group only)
G_org    : org co-presence per group-quarter
G_chair  : bipartite chair/delegate by group
G_move   : directed person mobility  org_a -> org_b over time
```

Analyses:

- **Communities** (`networkx.algorithms.community.louvain_communities`) on
  `G_org` and `G_person`: do national blocs form per working group, and is the
  structure hardening year over year?
- **Betweenness / brokerage**: individuals bridging otherwise separate
  clusters. These are often the informal negotiators and are invisible in the
  pies — the most interesting name list the dataset produces.
- **Chair–delegate bipartite**: whether a chair's organisation has
  disproportionate delegate mass under it.
- **Mobility**: net importers/exporters of experienced delegates; detects
  re-badging where `person_id` stays constant but `hiring_org_id` changes.
- **Temporal snapshots**: run the same community detection per year and compare
  modularity / bloc composition.

Implementation constraints:

- Build only from `attendance`; no new scraping.
- Keep the graph builders pure and memoised; write derived node/edge tables back
  to SQLite (`graph_person_edge`, `graph_move_edge`) so results are inspectable.
- Do not emit personal email addresses in any derived artefact; use
  `person_id` and display name only.

Acceptance: `python -m gpp_stats graph build --year 2025` produces tables and a
top-20 brokerage list; running twice gives identical output.

---

## 8. Rendering (keep the pies)

`render/pies.py` keeps the current look — `plt.pie`, `radius=1.2`,
`startangle=0`, legend outside, same titles — but consumes
`aggregates.country_shares(...)`:

```python
shares = aggregates.country_shares(con, basis="owner",
                                   period=("2024-01-01", "2026-09-01"))
plot_pie(shares.top(13),
         title="Sum of all registered delegates ... grouped by country\n"
               "01.01.2024 bis 01.09.2026",
         note=shares.coverage_note())
```

- Top-N + `others` logic moves into `aggregates` (currently inline in
  `get_stats.py`).
- Colour map gains `Taiwan` and `Korea (Republic of)`; `others` keeps its own
  colour.
- The coverage note (e.g. `94% resolved, 41 unclassified`) is printed on or
  under the chart so the mapping gap cannot be hidden.
- The debug print `if country != "CHINA" and "Huawei" in ...` is removed; that
  intent becomes a documented `org_ownership` review rule.

Acceptance: chart output is visually equivalent for the legacy mapping, and the
chart and the printed table are produced from the same function call.

---

## 9. Migration order

1. `ingest/normalize.py` over existing `cache/` → `db/3gpp.sqlite`. Offline,
   testable.
2. `analytics/aggregates.py` reproduces today's numbers; diff against the old
   script (regression test).
3. Switch `render/pies.py` to the new aggregate. **Pie charts unchanged, now
   trustworthy.**
4. Move the 366 auto-mapped + 488 review rows into `seed.csv` with provenance;
   retire the partial-match fallback.
5. Add `series.py`.
6. Add `graph.py`.

Steps 1–3 keep the deliverable identical; 5–6 are additive.

---

## 10. README (draft for the repo)

The README will be created at repo root when this plan is executed. Content:

````markdown
# 3GPP participation statistics

Scrapes 3GPP meeting participant lists and reports delegate, chair and
vice-chair shares by country, as pie charts and time series.

## Usage

### 1. Prerequisites

- Python 3.11+ and the packages in `shell.nix` (or `pip install requests
  keyring matplotlib numpy networkx`)
- A 3GPP portal account, with the password stored in the OS keyring:

```bash
python -c "import keyring; keyring.set_password('3gpp', '<username>', '<password>')"
```

### 2. Fetch data (network, cached)

```bash
python -m gpp_stats fetch meetings
python -m gpp_stats fetch participants
```

Responses are stored in `raw/` (write-once) and logged in `db/3gpp.sqlite`.
Re-running skips anything already fetched.

### 3. Normalise

```bash
python -m gpp_stats ingest
```

Parses `raw/` into the `attendance`, `meeting`, `person` and `org` tables.
Offline and idempotent.

### 4. Review unresolved organisations

```bash
python -m gpp_stats resolve review
# edit resolve/review.csv, then:
python -m gpp_stats resolve apply
```

Unresolved organisations are **not** guessed; they appear as a coverage gap on
every report.

### 5. Reports

```bash
python -m gpp_stats report pies     # the existing pie charts
python -m gpp_stats report series   # CSV + charts by quarter
python -m gpp_stats graph build     # network tables
```

## Architecture in brief

- **Fetch** (`fetch/`) talks to the portal; **ingest** (`ingest/`) is pure and
  offline. Raw snapshots are immutable.
- **Resolve** (`resolve/`) maps an organisation alias to an entity and an
  entity to an owner country. Decisions are versioned and append-only, each
  with a method and confidence.
- **Analytics** (`analytics/`) computes all counts in one place.
- **Render** (`render/`) only draws; it never counts.
- **Country policy** — Taiwan is its own bucket; Hong Kong is mapped to China;
  Korea (Republic of) is its own bucket. The policy lives in
  `config/labels.yaml`, not in code.

### Data model in one line

`attendance(participant) -> person, meeting, hiring_org, role, presence`,
with `meeting -> group_code` and `hiring_org -> org_ownership(version)
-> owner_country`.

### Country policy

| source | bucket |
|---|---|
| Taiwan, Taipei, MediaTek, Acer | Taiwan |
| Hong Kong, CKH | China |
| mainland China | China |
| Korea (Republic of) | Korea (Republic of) |
| unresolved | null (reported as coverage gap) |
````

---

## 11. Open questions / risks

1. **Presence semantics (resolved).** Default attendance = confirmed physical
   presence (`f2f` + confirmed). `registered` and `online` are separate reported
   series, never merged. Remaining task: verify the numeric `PresenceType` /
   `PresenceStatus` codes against a known plenary (see calibration test in §6).
2. **Ad-hoc/WG weighting (resolved).** Plenary and normal TSG/WG meetings weight
   1.0; ad-hoc and e-meetings 0.5; both ad-hoc and online take 0.5. Raw counts
   are always reported alongside weighted ones.
3. **Terms of use.** Data is login-gated. Keep request volume low, personal data
   confined to `raw/`, and no derived artefact with personal emails.
4. **Retention.** `raw/` holds names, emails and timestamps indefinitely. Add a
   retention policy and a note in the README.
5. **"China Airlines" / "Chunghwa".** Name-based geographic inference is
   imperfect; these go to review rather than being auto-assigned.
````

## 12. Definition of done

- `python -m gpp_stats ingest` rebuilds the DB from `raw/` with no network.
- Pie charts render from `aggregates.country_shares`, with a coverage note.
- `tests/test_country_policy.py` passes with the Taiwan / Hong Kong / Korea
  cases above.
- `tests/test_aggregates_regression.py` matches legacy totals under
  `resolution_version = 0`.
- `series.py` outputs country × quarter × group, chair share and HHI.
- `graph.py` outputs person/org/mobility tables and a brokerage ranking.
- README at repo root documents usage first, architecture second.
