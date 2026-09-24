# Table schemas

Every CSV this pipeline produces, one section per file, grouped by folder
in pipeline order (matches `readme.md`'s "Pipeline stages" list). Column
descriptions are pulled from the code that writes them; where a value has
a subtlety worth knowing (blank meanings, a source-specific quirk, a type
that round-trips oddly through CSV), that's called out rather than just
named. Numbered references like `[41]` point to that entry in
`DECISIONS.md`.

This file describes what pipeline code actually writes today. Run
`readme.ipynb` for current row counts; this file doesn't carry numbers
that would go stale.

---

## 02_intermediate/eepro/

### eepro_results.csv

One row per individual competitor per division per round.

| Column | Description |
|---|---|
| `event` | Event name, read from the page's `<H2><center>` heading, or the URL slug if that's missing. |
| `event_year` | Parsed from the event's URL slug (e.g. `bigapple2026` → `2026`). eepro pages carry no other date; there is no `event_date` for this source. |
| `division` | Raw division text as the page's own header renders it (e.g. `"Jack & Jill WSDC Follower Novice Prelims"`). Not normalized here — level/role extraction happens downstream. |
| `place` | The row's placement. "Place"-header (finals) tables: a real rank straight from the page. "Count"-header (Y/N/Alt callback) tables: the page's own Count number, trusted as-is for every promoted row (`[60]` — it isn't a pure Sum-based rank, since the page's own tiebreaker text says ties can be "broken by head judge," info this scrape has no other access to); for the remaining, non-promoted rows (blank Count on the page), a **standard competition rank** (ties share a rank, next rank skips by the tie group's size, `[43]`/`[44]`) computed off the page's own "Sum" column, continuing the numbering after the last promoted row's Count value — sorted in whichever direction THIS table's own header legend says is better (`[64]`: NOT universal, e.g. `"Y=10, ALT1=4.5, ALT2=4.3, ALT3=4.2, N=0"` means a higher Sum wins, `"Y=1, ALT1=2.1, ALT2=2.2, ALT3=2.3, N=3"` means a lower Sum wins — both wordings share the exact same "lowest sum used as tiebreaker" boilerplate phrase regardless of which applies, so only the real `Y=`/`N=` numbers tell them apart). For "Competitor"-header (Pro-Am/percentage) tables, the site's own explicit `Place` is trusted for the top group; everyone below it is standard-ranked off the `Avg` column instead (`[44]`). |
| `competitors` | Competitor name, or `"name1 and name2"` for a final-round couple. |
| `callback` (`[59]`) | This row's advancement signal — `"Y"` (advance), `"A1"`/`"A2"`/... (alternate, in order), `"N"` (eliminated), or blank (finals and Pro-Am/percentage tables, which carry no advancement concept). Derived from "Count"-header tables' own `Promote` (`"X"` for any advancing row) and `Alt` (which alternate rank, if any) columns. |
| `judge_marks` | JSON object of `{judge name: mark}` — `Y`/`N`/`A1`/`A2`/`A3` for callback rounds, a numeric score for percentage-scored (Pro-Am) rounds. Empty if the row has no marks. |
| `source_url` | The exact eepro results page this row came from. |

### eepro_event_editions.csv

One row per distinct event instance (native id = the URL slug, e.g. `bigapple2026`).

| Column | Description |
|---|---|
| `native_event_id` | The URL slug identifying this specific event instance. |
| `event` | Event name (from any row belonging to this edition). |
| `event_year` | See `eepro_results.csv`. |
| `n_rows` | Total result rows across every division/round on this event's pages. |
| `n_competitors` | Count of distinct `competitors` values seen for this edition. |
| `divisions` | Every distinct `division` string seen, pipe-joined. |
| `competitor_names` | Every distinct `competitors` value seen, pipe-joined — this is what `event_crosswalk.py`'s roster-recall matching actually compares against. |
| `source_url` | The event's own results index page (`https://eepro.com/results/<slug>/`). |

### eepro_rejections.csv

One row per `(event, division, reason, source_url)` combination that was silently droppable but got logged instead, per `[32]`/`[36]`/`[45]`.

| Column | Description |
|---|---|
| `event` | Event name at the point of rejection (may be `"?"` if not yet known). |
| `division` | Division text, or a raw header snippet, at the point of rejection. |
| `reason` | Why the row/table was dropped — e.g. `"unrecognized division header"`, `"blank or stray name cell"`, `"row has too few cells"`. |
| `source_url` | The exact page this rejection happened on (`[45]`). |
| `count` | How many times this exact `(event, division, reason, source_url)` combination occurred. |

---

## 02_intermediate/danceconvention/

### dc_results.csv

One row per individual competitor per division per round. Every `divisionType` is captured, not just Jack & Jill (`[38]`).

| Column | Description |
|---|---|
| `event` | Event name, HTML-entity-decoded, with the year appended if not already present in the name. |
| `event_date` | Full date (`YYYY-MM-DD`), from the site's own event archive record — this source, unlike eepro/worlddanceregistry, has a real date. |
| `division` | Normalized division text (`norm_division_name()`  — e.g. spells out "J&J"/"JnJ" as "jack and jill" consistently), lowercased. |
| `round` | `"final"`, `"semis"`, `"quarters"`, or `"prelims"` — assigned final-first from however many rounds the raw data actually has (`round_labels()`). |
| `role` | `"leaders"` / `"followers"` (individual entries), `"couple"` (a final-round row combining both partners into one row, split downstream), or `"switch"` (`[48]` — leader/follower swaps dynamically within the dance; one row per person, never merged into a couple row, since DC's own `competitorRole` field is unreliable for these divisions — confirmed live it's literally always `"LEADER"` regardless of who actually led). |
| `place` | For a competitor's own elimination round: their real overall standing rank, straight from the site. For every EARLIER round they also danced (i.e. they advanced past it): `1` for everyone, not their eventual standing (`[51]`) — the raw data has no real per-round rank for these rows, only the fact that they advanced, so reusing the eventual number would imply precision that was never actually captured. |
| `competitors` | Competitor name, or `"name1 and name2"` when `role="couple"`. |
| `callback` (`[59]`) | A plain advanced-or-not flag, not the real Y/A1/A2/A3/N vocabulary the other three sources get from actual judge marks (this source has none — module docstring): `"N"` for a competitor's own elimination round, `"Y"` for every earlier round they also danced (mirrors `place`'s own `[51]` logic), blank for the final. |
| `judge_marks` | Always empty — this source never carries judge marks on the page it scrapes (only in per-round PDF scoresheets, deliberately not built; `DECISIONS.md` [2]). Blank here means "not available," not "no marks." |
| `source_url` | The event's results page (one page holds every contest for the whole event — this is a Nuxt.js SPA, so all rounds/divisions live on one URL). |

### dc_event_editions.csv

One row per distinct event instance (native id = the numeric `eventId`).

| Column | Description |
|---|---|
| `native_event_id` | danceconvention's own numeric event id. |
| `event` | Event name. |
| `event_date` | See `dc_results.csv`. |
| `n_rows` | Total result rows across every contest for this event. |
| `n_competitors` | Count of distinct `competitors` values. |
| `divisions` | Every distinct `division` string seen, pipe-joined. |
| `competitor_names` | Every distinct `competitors` value seen, pipe-joined. |
| `source_url` | The event's results page. |

### dc_rejections.csv

| Column | Description |
|---|---|
| `event` | Event name at the point of rejection. |
| `division` | Contest name at the point of rejection (or `"-"` if the rejection happened before a contest was reached, e.g. an unparseable event date). |
| `reason` | e.g. `"contest has no rankings"`, `"ranking row missing rank/role/name"`, `"unrecoverable event date"`, `"no results payload on page"`. |
| `source_url` | The event's results page (`[45]`). |
| `count` | Occurrences of this exact combination. |

---

## 02_intermediate/scoringdance/

### sd_results.csv

One row per individual competitor per division per round per table. No WCS-vs-other-style filter at this stage (`[38]`) — this source also hosts Bachata/Zouk events.

| Column | Description |
|---|---|
| `event` | Event name, from the page `<title>`. |
| `event_date` | Full date (`YYYY-MM-DD`), parsed from an "... at MM/DD/YYYY." sentence on the page. |
| `division` | Raw division text from the page title (e.g. `"Novice Jack&Jill semi"`). |
| `place` | Finals: the real ordinal placement (`"1st"` etc. in the page's own bolded cell). Prelim/semi: **standard competition rank** (`[43]`/`[44]`) computed from the bolded Σ (Sum of marks) cell — not row order, and not the Sum value itself (an earlier bug, `[41]`, briefly confused the Sum cell for the placement). |
| `competitors` | Competitor name, or `"name1 and name2"` for a final-round couple (leader listed first, by page convention). A name may read `"(name not provided)"` when the page itself left a genuine partner slot blank in an otherwise-paired final (`[57]`) — only inserted when other rows in that same division prove it really is a couple format, never for an inherently solo division whose page template happens to render an empty second column on every row. |
| `wsdc_ids` | The competitor's WSDC registry id(s) (`data-wsdc` links on the page), if scoring.dance itself linked them — pipe-joined `"leader_id|follower_id"` for finals (either side may be blank, e.g. `"|16570"`), a single id for non-final rows. This is the ONLY source that gives WSDC ids for free, straight from the page (`dancer_identity.py`'s "scraped_id" method, highest confidence). |
| `callback` (`[59]`) | This row's advancement signal, read straight off the page's own color-coded `<tr class>` for prelim/semi rows: `"Y"` (`class="callback"`, green), `"A1"`/`"A2"`/... (`class="alternate"`, yellow, numbered by the order alternate rows appear in the table), `"N"` (no class, grey/white). Blank for finals — no "next round" to advance out of. |
| `judge_marks` | JSON object of `{judge name: mark}` (`Y`/`N`/`A1`/`A2`/`A3` for prelim/semi, ordinal-derived marks for finals). |
| `role` | `"couple"` (`[55]`) for a final-round row whose `competitors` is a paired `"name1 and name2"` value. `"leader"` / `"follower"` for non-final rows, backfilled by `resolve_roles()`: first by cross-referencing the event's own final via shared wsdc_ids (`[41]`), then — if no id overlap exists at all, common for newcomer fields, since a wsdc_id is only issued after a first WSDC point — by matching `competitors` text against the final instead (`[56]`); left blank only if genuinely unresolvable either way (no one/nothing from that table's rows matches the final by id or name), not a bug. `"switch"` (`[48]`) for Switch/Switchly/Switch It Up divisions, both final and non-final, set directly and never run through `resolve_roles()`'s finals cross-reference (a switch dancer's own final row legitimately has their wsdc_id on both the leader and follower side across a division, which `resolve_roles()` explicitly excludes from contaminating other tables, `[50]`). Blank for solo-format final rows (e.g. Line Dance) with no couple/switch/division-text role signal at all. |
| `source_url` | The exact contest page this row came from. |

### sd_event_editions.csv

One row per distinct event instance (native id = the numeric event id, shared across that event's several contest pages).

| Column | Description |
|---|---|
| `native_event_id` | scoring.dance's own numeric event id. |
| `event` | Event name. |
| `event_date` | See `sd_results.csv`. |
| `n_rows` | Total result rows across every division/round for this event. |
| `n_competitors` | Count of distinct `competitors` values. |
| `divisions` | Every distinct `division` string seen, pipe-joined. |
| `competitor_names` | Every distinct `competitors` value seen, pipe-joined. |
| `wsdc_ids_seen` | Every distinct WSDC id linked anywhere on this event's pages, pipe-joined — a free, ready-made signal `event_crosswalk.py` prefers over name-based roster recall whenever it's non-empty. |
| `source_url` | The event's own results index page. |

### sd_rejections.csv

| Column | Description |
|---|---|
| `event` | Event name at the point of rejection. |
| `division` | Division text at the point of rejection (or a filename, or division root, depending on the reason). |
| `reason` | e.g. `"no date on page"`, `"row with no usable competitor-name cell"`, `"table block with no <tbody>"`, `"prelim/semi table role ambiguous (tied leader/follower overlap)"` (see `[50]` for what that last one actually means and how narrow it now is). |
| `source_url` | The exact page(s) involved — pipe-joined when the reason spans more than one page (the ambiguous-role case can span a division's prelim AND semi page at once). |
| `count` | Occurrences of this exact combination. For the ambiguous-role reason specifically, this counts flagged TABLES, not rows — one flagged group can represent many real competitor rows all left with blank role. |

---

## 02_intermediate/worlddanceregistry/

### wdr_results.csv

One row per individual competitor per division per round.

| Column | Description |
|---|---|
| `event` | Event name. |
| `event_year` | Parsed from the event name when a 4-digit year is present; blank otherwise. No date at all for this source, not even a month. |
| `division` | Division text, built from the round name plus a `"- Leaders"`/`"- Followers"` suffix when the block's own header names a role. |
| `place` | Finals: real placement, straight from the payload. Prelim/semi: **standard competition rank** (`[43]`/`[44]`), computed from whichever real score signal the block has — the "Scores Sum" cell for Y/N callback rounds, or the "Average" cell for percentage-scored Pro-Am/All-American rounds (`[46]`) when no Sum exists. The payload's own "#" cell is plain row order, never used directly (`[43]`). |
| `competitors` | Competitor name, or `"name1 and name2"` for a couple. |
| `callback` (`[59]`) | This row's advancement signal, straight from the payload: `"Y"` (advance), `"A1"`/`"A2"`/... (alternate, in order), `"N"` (eliminated — collapsed here from the payload's own `"S<n>"` values, WDR's internal elimination-order number for the non-advancing group, since only "did they advance" is part of the shared vocabulary the other three sources use), or blank (finals). |
| `judge_marks` | JSON object of `{judge name: mark}`. Prelim marks arrive as point values (10/4.5/4.3/4.2/0) and are converted to the `Y`/`A1`/`A2`/`A3`/`N` vocabulary the other sources use, for consistency. |
| `source_url` | The event's `/rounds` page (`https://scores.worlddanceregistry.com/<uuid>/rounds`) — this source has no per-round URL, every round for an event lives at one address. |

### wdr_event_editions.csv

One row per cached event (this source has no recurring native id — each UUID already IS one specific edition, never reused across years).

| Column | Description |
|---|---|
| `native_event_id` | The event's UUID. |
| `event` | Event name. |
| `event_year` | See `wdr_results.csv`. |
| `n_rows` | Total result rows for this event. |
| `n_competitors` | Count of distinct `competitors` values. |
| `divisions` | Every distinct `division` string seen, pipe-joined. |
| `competitor_names` | Every distinct `competitors` value seen, pipe-joined. |
| `source_url` | The event's `/rounds` page. |

### wdr_rejections.csv

| Column | Description |
|---|---|
| `event` | Event name at the point of rejection. |
| `round` | Round name at the point of rejection. |
| `reason` | e.g. `"round with no roundName"`, `"row without competitor name"`, `"row with no usable placement"` (as of `[46]`, this only fires when a block has neither a Scores Sum nor an Average to rank by at all — every previously-affected row now resolves). |
| `source_url` | The event's `/rounds` page. |
| `count` | Occurrences of this exact combination. |

---

## 02_intermediate/wsdc_registry/

The ground truth. Brute-force sweep of every WSCID, not name-seeded like the other four sources.

### wsdc_dancers.csv

One row per dancer — profile summary.

| Column | Description |
|---|---|
| `wscid` | WSDC's own numeric dancer id — the canonical identity every other source's `dancer_aliases.csv` resolves toward. |
| `first_name` / `last_name` | Dancer's name, as WSDC has it on file. |
| `dominate_role` / `non_dominate_role` | e.g. `"Primary Role Leader"` / `"Secondary Role Follower"` — WSDC's own primary/secondary role designation for this dancer. |
| `dominate_required` / `dominate_allowed` | Division abbreviations describing the dancer's required vs. allowed competing level in their dominant role. |
| `dominate_role_highest_level` / `non_dominate_role_highest_level` | Highest division name (e.g. `"Advanced"`) the dancer has reached in each role; `"N/A"` if they've never competed in that role. |
| `is_pro` | `"1"` if WSDC lists this dancer as a professional, else `"0"`. |
| `recent_year` | Most recent year WSDC has activity on file for this dancer. |

### wsdc_placements.csv

One row per (dancer, role, event) result — WSDC's own placement records, treated as a genuine fifth source at merge time.

| Column | Description |
|---|---|
| `wscid` | The dancer this placement belongs to. |
| `role` | `"leader"` or `"follower"` (lowercase — different casing convention from `dc_results.csv`'s `"leaders"`/`"followers"`). |
| `dance_style` | e.g. `"West Coast Swing"` — this file also carries Lindy results (1,551 of 198,939), filtered out everywhere downstream since no scraped source in this pipeline could ever reach them. |
| `division_abbr` | WSDC's own division code — `NEW`/`NOV`/`INT`/`ADV`/`ALS`/`CHMP` (point ladder) or `MSTR`/`SPH`/`INV`/`JRS`/`PRO`/`TCH` (real, tracked, non-laddered). This is the vocabulary every join key and routing decision downstream compares on. |
| `division_name` | The human-readable version of `division_abbr` (e.g. `"Advanced"`) — used only to translate the abbreviation back to a readable name at final write time (`05_model_input/route_competitions.py`). |
| `event_id` | WSDC's numeric event id — identifies the FRANCHISE (e.g. "Canadian Swing Championships"), recurs across years. |
| `event_name` | Event name as WSDC has it. |
| `event_location` | Free-text location string. |
| `event_date` | Registry-native month/year text (e.g. `"May 2026"`) — day-precision is never resolved for this source. Combined with `event_id`, identifies one specific edition. |
| `points` | Points earned toward the WSDC ladder for this result; `0` for non-point-earning divisions/results. |
| `result` | The placement: a digit string, or `"F"` for "finalist, no numeric rank." |
| `event_url` | The EVENT ORGANIZER's own website — not a WSDC page, and often blank. |

### wsdc_event_editions.csv

One row per distinct `(event_id, event_date)` pair — one row per actual running of an event, not per franchise.

| Column | Description |
|---|---|
| `event_id` | WSDC's numeric event id (the franchise). |
| `event_name` | Event name. |
| `event_date` | See `wsdc_placements.csv`. |
| `event_location` | Free-text location. |
| `event_url` | See `wsdc_placements.csv`. |
| `n_placements` | How many placement rows reference this edition. |
| `divisions_awarded` | Every distinct `division_abbr` with a placement at this edition, pipe-joined. |

### wsdc_rejections.csv

| Column | Description |
|---|---|
| `wscid` | Dancer id at the point of rejection. |
| `dance_style` | Dance style at the point of rejection. |
| `reason` | Currently only `"placements value is not a dict"` — a defensive check never actually triggered across 27,820 cached records as of `[36]`, kept for visibility if a future malformed record appears. |
| `source_url` | The WSDC lookup form (`https://points.worldsdc.com/lookup2020/`) — NOT a deep link to this specific `wscid`; this source's data comes from a POST API, not a fetchable per-record page, so there is no real per-record URL to point at (`[45]`). `wscid` is the real, precise pointer into the local raw cache. |
| `count` | Occurrences of this exact combination. |

---

## 02_intermediate/wsdc_results_forms/

Extracted from a local, incrementally-synced copy of the WSDC shared
drive's "WSDC Results Form" spreadsheets (`01_raw/fetch_wsdc_results_forms.py`
syncs `01_raw/wsdc_results_forms/`; `02_intermediate/extract_scoring_software.py`
does the extraction — `[67]`/`[68]`/`[68a]`/`[71]`).

### scoring_software.csv

One row per WSDC event edition confidently matched to a results-form file.

| Column | Description |
|---|---|
| `wsdc_event_id` | The matched WSDC event id — same id space as `wsdc_event_editions.csv`/`merged_results.csv`. |
| `scoring_software` | The value of that file's own "Scoring Software:" field, verbatim. |

### scoring_software_unmatched.csv

One row per results-form file that couldn't be confidently resolved to a single `wsdc_event_id` — logged, not guessed.

| Column | Description |
|---|---|
| `filename` | The results-form file's name. |
| `extracted_event_name` | The file's own "Event Name:" field value. |
| `extracted_scoring_software` | The file's own "Scoring Software:" field value, if present. |
| `reason` | Why the match wasn't trusted (below `MIN_RATIO`, or too close to the runner-up candidate). |

---

## 02_intermediate/wsdc_mysql_backup/

`01_raw/fetch_wsdc_mysql_backup.py` syncs WSDC's own MySQL database
backup ("wsdc clone backup.sql") into `01_raw/wsdc_mysql_backup/`, and
`02_intermediate/load_wsdc_clone_backup.py` (`[67]`/`[71]`) converts that
local copy into a native DuckDB file.

### wsdc_clone_backup.duckdb

32 tables (`dancers`, `placements`, `competitions`, `events`, `tiers`, ...),
WSDC's own real, converted column types (INTEGER/TIMESTAMP/etc, not
all-VARCHAR like the CSV tables above) — see the script's own docstring for
the MySQL-to-DuckDB type mapping. Not a CSV; ATTACHed directly in
`Analysis/Todd's Scratch/sql workspace.ipynb` under a `wsdc_clone.` schema
prefix, distinct from this repo's own `wsdc_registry` scrape tables.

---

## 03_primary/crosswalks/

### event_crosswalk.csv

One row per scraped event instance that found a confident WSDC match, via roster recall (`event_crosswalk.py`).

| Column | Description |
|---|---|
| `source` | Which of the four scraped platforms this instance came from. |
| `native_event_id` | That platform's own id for the event instance. |
| `scraped_event_name` | Event name as that source has it. |
| `scraped_date` | Event date/year as that source has it (whatever precision that source provides). |
| `matched_wsdc_event_id` | The WSDC edition this instance was matched to. |
| `matched_wsdc_event_name` | WSDC's own name for that edition. |
| `matched_wsdc_event_date` | WSDC's own date text for that edition. |
| `match_method` | `"roster_recall"` (matched by comparing competitor name overlap) or `"wsdc_id"` (matched by scoring.dance's own linked WSDC ids overlapping the candidate's roster — preferred whenever available, a stronger signal than names). |
| `recall` | Fraction (0-1) of the WSDC edition's roster that also appears in the scraped field (or the id-overlap fraction, for `wsdc_id` matches) — must clear `RECALL_FLOOR` (0.5) to count as a match. |
| `confidence` | `"id"` (matched via `wsdc_id`), `"high"` (recall ≥ 0.8), or `"medium"` (recall between 0.5 and 0.8). |
| `n_scraped_competitors` | Size of the scraped field being matched. |
| `n_wsdc_roster` | Size of the matched WSDC edition's own roster. |
| `source_url` | A representative URL for this scraped instance. |

### event_crosswalk_unmatched.csv

One row per scraped event instance that did NOT find a confident WSDC match — kept, never dropped; these events still flow through to `non_wsdc_event_competitions.csv`.

| Column | Description |
|---|---|
| `source` | Which platform. |
| `native_event_id` | That platform's own id. |
| `scraped_event_name` | Event name. |
| `scraped_date` | Event date/year, whatever precision available. |
| `n_scraped_competitors` | Size of the scraped field. |
| `source_url` | A representative URL. |
| `reason` | Always `"no WSDC edition within year+/-1 cleared recall >= 0.50"` — the single fixed reason this method ever produces a miss. |

### dancer_aliases.csv

One row per distinct scraped name with a resolved WSDC dancer id (`dancer_identity.py`).

| Column | Description |
|---|---|
| `scraped_name` | The normalized scraped competitor name (lowercased, accent-stripped). |
| `wscid` | The WSDC dancer id this name resolved to. |
| `method` | `"scraped_id"` (scoring.dance's own linked id, highest confidence), `"placement_triangulation"` (name-blind: exactly one scraped name and one WSDC dancer occupied the identical final slot), `"name_match"` (plain normalized-name lookup, lowest confidence), or `"supermajority"` (conflicting evidence, but one candidate held a dominant majority of the votes). |
| `n_votes` | How many independent pieces of evidence (events/slots) pointed at this `wscid` for this name. |
| `evidence` | Up to 5 example vote sources, pipe-joined, for spot-checking. |

### dancer_aliases_conflicts.csv

One row per scraped name where different evidence pointed at genuinely different WSDC dancers, left unresolved rather than guessed.

| Column | Description |
|---|---|
| `scraped_name` | The normalized scraped competitor name. |
| `wscid_votes` | Every candidate `wscid` and its vote count, so the split is visible without re-deriving it. |
| `evidence` | Example vote sources for each candidate, for spot-checking. |

---

## 03_primary/merge/

Stages 1 and 2 of the merge pipeline (`[49]` — split out of what used to be one file, `Modelling/merge_sources.py`). `constants.py` in this folder holds the small set of things genuinely shared between these files and `05_model_input/route_competitions.py` (the WSDC division-set constants, and loader helpers) — it writes no CSV of its own.

### normalized_results.csv

Stage 1 output (`normalize_sources.py`): one row per individual competitor per round per source, in one common schema — no cross-source logic applied yet.

| Column | Description |
|---|---|
| `event_edition_id` | The matched WSDC edition's `"wsdc:<event_id>:<event_date>"` when `event_crosswalk.py` found one (so two platforms' scrapes of the same real event collapse onto the same id), else a per-source `"<source>:<native_event_id>"`. |
| `wsdc_event_id` / `wsdc_event_date` | The matched WSDC edition's own identifiers, blank if unmatched. |
| `event` | Event name, from the originating source's own results file. |
| `raw_division` | The untouched, as-scraped division string. |
| `division` | The WSDC-recognized abbreviation (`NEW`/`NOV`/.../`TCH`) ONLY when the division text normalizes to one WSDC actually uses, else blank — never backfilled with raw text, since an unrecognized division is a different kind of thing entirely, not a lesser version of a WSDC one (`[42]`). |
| `is_recognized` | Whether `division` is non-blank, as literal text `"True"`/`"False"` (a Python bool at generation time, stringified by the CSV round-trip — `merge_wsdc.py` converts it back explicitly, since both strings are otherwise truthy). Only a text-match candidate signal, gating which rows attempt a WSDC join downstream — never proof of a confirmed WSDC competition. |
| `round` | `"prelim"`, `"semi"`, or `"final"`. |
| `role` | `"leader"` / `"follower"` / `"switch"` (`[48]`) / blank, per-source convention normalized (see each source's own `role` docs above). |
| `total_competitors` (`[61]`) | How many individuals of THIS ROLE competed in this exact round — e.g. `50` leaders vs `62` followers if the field's uneven, not a couple count. Grouped by `(source, event_edition_id, raw_division, round, role)`: within one source's own scrape of one division/round, never across sources (`merge_wsdc.py` never deduplicates prelim/semi rows between platforms), and keyed on `raw_division` rather than the normalized `division`, which would lump unrelated WSDC-unrecognized divisions together under a shared blank. |
| `place` | Placement, per-source convention (see each source's own `place` docs above). |
| `callback` (`[59]`) | This row's advancement signal (`"Y"`/`"A1"`/`"A2"`/.../`"N"`/blank), per-source convention normalized (see each source's own `callback`/`result` docs above) — couple-splitting duplicates the source row's single value onto both the leader and follower slot. |
| `identity` | A wscid from `dancer_aliases.csv` where resolved, else a provisional `"n:<name-slug>"`, or `"redacted"` for a name the source itself starred out. |
| `raw_name` | The original, unnormalized competitor name. |
| `partner_identity` / `partner_name` (`[65]`) | Whoever `split_couple()` paired this row with (and that name's own resolved identity), straight from the source's own `"X and Y"` text — captured here, not reconstructed later from place/role, so it isn't thrown off by ties or by danceconvention's carried-forward rows (which all share `place=1`). Blank when `split_couple()` never applied at all (a J&J prelim/semi round — randomly re-drawn partners each heat, no fixed pairing on any source — or danceconvention's switch divisions, which never call `split_couple()` in the first place, `[48]`) or when the "partner" would be the same person as the row itself (a data bug, or two people who both carry the source's own identical redaction placeholder). |
| `judge_marks` | Passed through from the source, verbatim. |
| `source` | Which of the four platforms this row came from. |
| `source_url` | The exact page/URL this row came from. |

### merged_results.csv

Stage 2 output (`merge_wsdc.py`): every row after cross-source identity-conflict resolution and the WSDC 5th-source merge. `division` is still the abbreviation (or blank) here, not yet translated to a full name — this is an intermediate file, not a final output.

| Column | Description |
|---|---|
| `event_edition_id`, `wsdc_event_id`, `wsdc_event_date`, `event`, `raw_division`, `division`, `round`, `role`, `identity`, `raw_name`, `judge_marks`, `source`, `source_url` | Same as `normalized_results.csv` (`is_recognized` is dropped here — nothing downstream needs it once the WSDC join has already run). |
| `wsdc_division` (`[63]`) | `division`'s own WSDC abbreviation translated to its full name (e.g. `"ADV"` → `"Advanced"`), added alongside `division` rather than replacing it — `division` itself stays the abbreviation on purpose, since `route_competitions.py`'s routing lookup compares on it. Blank wherever `division` is blank (an unrecognized division has no WSDC name to translate to). |
| `partner_identity` / `partner_name` (`[65]`) | Same as `normalized_results.csv` when a scraped source captured one. For a row with NO scraped partner at all (most commonly a brand-new WSDC-only row) this file ALSO backfills both from WSDC's own placement records — matching `(wsdc_event_id, wsdc_event_date, division, OPPOSITE role, place)` against the same unambiguous-only WSDC finals index the identity-conflict tiebreak already uses. Still blank when that's not a single, confident answer either (an asymmetric field with no one on the opposite side at that exact place, a genuine tie, or a non-numeric `place` like `"F"` with no specific slot to match against). |
| `total_competitors` (`[61]`) | Same as `normalized_results.csv`, passed through unchanged. Blank for a brand-new WSDC-only row appended by the 5th-source merge — no scraped round to count. |
| `place` | The scraped place, UNLESS it was blank and WSDC supplied one (numeric or `"F"`) — a scraped row's own numeric place is never overwritten. |
| `wsdc_result` (`[62]`) | WSDC's own raw `result` value (`wsdc_placements.csv`'s own column — a number or `"F"`), verbatim, whenever this row matched a WSDC finals record; blank otherwise. Distinct from `place` on purpose: `place` shows whichever side is more specific (an `"F"` vs `11` slot shows `11` in `place`), so this is the only column that always shows literally what WSDC itself recorded. |
| `callback` (`[59]`) | Same as `normalized_results.csv`, passed through unchanged. Blank for a brand-new WSDC-only row appended by the 5th-source merge — WSDC's own placement records carry no per-round advancement concept, only a final standing. |
| `points` | From WSDC only (blank when `result_from_wsdc` is false) — there is no scraped equivalent. |
| `result_from_wsdc` | `"True"`/`"False"` (see the `is_recognized` note above — same stringification, but this one was ALREADY stringified in the original single-file pipeline too, so nothing downstream was ever treating it as a real bool). Whether this row's data includes a WSDC placement. |
| `result_from_other_source` | `"True"`/`"False"`. Whether this row's data includes a scraped source. Exactly one of `result_from_wsdc`/`result_from_other_source` is false for a WSDC-only or scraped-only row; both are true where they overlap. |

### merge_conflicts.csv

Cases dropped from `merged_results.csv` rather than guessed: two sources disagree on who was in a finals slot with no WSDC record to settle it (`conflict_type="identity"`), or WSDC and a scraped source both gave a specific, different numeric place (`conflict_type="place"`). Two different shapes share this file — each leaves the other shape's columns blank.

| Column | Description |
|---|---|
| `conflict_type` | `"identity"` or `"place"`. |
| `event_edition_id`, `wsdc_event_id`, `event_date` | Same meaning as `merged_results.csv`. |
| `raw_division` | The untouched source text — for an identity conflict (multiple disagreeing sources), every distinct value among them, pipe-joined. |
| `wsdc_division` | WSDC's full division name, translated at write time (unlike `merged_results.csv`, this file is terminal — nothing downstream reads it). |
| `role`, `place` | The contested slot. |
| `identities` | *(identity conflicts only)* Every distinct `identity` that claimed this slot, pipe-joined. |
| `sources` | *(identity conflicts only)* Every source that disagreed, pipe-joined. |
| `raw_names` | *(identity conflicts only)* Every distinct raw competitor name involved, pipe-joined. |
| `wsdc_id` | *(place conflicts only)* The dancer's WSDC id. |
| `competitor_name` | *(place conflicts only)* The dancer's raw name. |
| `wsdc_place` | *(place conflicts only)* WSDC's own numeric place. |
| `other_place` | *(place conflicts only)* The scraped source's numeric place. |
| `other_source` / `other_source_url` | *(place conflicts only)* Which scraped source disagreed, and its URL. |

---

## 05_model_input/

Stage 3 (`route_competitions.py`): each competition is routed into exactly ONE of four files, by confirmed WSDC evidence only — never by division-text guessing (`[39]`). All four files share the identical schema below; no column encodes which file a row came from (the filename already says that).

| Column | Description |
|---|---|
| `event_edition_id` | See `normalized_results.csv`. |
| `wsdc_event_id` | The matched WSDC edition's id, blank if unmatched (only possible in `non_wsdc_event_competitions.csv`). |
| `event_date` | The matched WSDC edition's own date text. |
| `event_name` | Event name. |
| `raw_division` | The untouched, as-scraped division text — blank only for WSDC-only rows (a placement no scraper captured, so there's no scraped page to take text from). |
| `wsdc_division` | WSDC's own full division name (e.g. `"Advanced"`), translated from the internal abbreviation at write time (`[42]`) — blank when the division doesn't map to a real WSDC one. Recognizing the text and confirming which file a row lands in are deliberately separate questions; text alone is never used to decide the file. |
| `role` | `"leader"` / `"follower"` / `"switch"` (`[48]`), per-source convention. |
| `round` | `"prelim"` / `"semi"` / `"final"`. |
| `total_competitors` (`[61]`) | How many individuals of THIS ROLE competed in this exact round (e.g. `50` leaders vs `62` followers if uneven) — see `normalized_results.csv`'s own docs above for the exact grouping. Blank when WSDC is the only source (no scraped round to count). |
| `place` | See each source's own `place` docs above for what this means per source — danceconvention's non-elimination-round rows are `1` for everyone who advanced (`[51]`), NOT a judged rank. |
| `callback` (`[59]`) | This row's advancement signal (`"Y"`/`"A1"`/`"A2"`/.../`"N"`/blank), per-source convention — see each source's own `callback` docs above. Blank when WSDC is the only source (no per-round advancement concept in WSDC's own placement records). |
| `points` | From WSDC only, blank otherwise. |
| `wsdc_id` | A real wscid, or a provisional `"n:<slug>"`, or `"redacted"`. |
| `competitor_name` | Raw competitor name. |
| `result_from_wsdc` | Whether this row includes WSDC's own placement data. |
| `result_from_other_source` | Whether this row includes a scraped source's data. |
| `other_source` | Which scraped platform, blank when WSDC is the only source. |
| `other_source_url` | That platform's URL for this result, blank when WSDC is the only source. |
| `judge_marks` | Passed through from the scraped source, blank when WSDC is the only source or the source never carries marks (danceconvention, always). |

The four files, and what routes a competition into each one:

- **`wsdc_event_pointed_leveled_competitions.csv`** — WSDC-matched event, WSDC has a confirmed placement for this competition, and it's one of the six point-ladder divisions (Newcomer → Champion). Can produce rows in `merge_conflicts.csv`.
- **`wsdc_event_pointed_other_competitions.csv`** — same as above, but for WSDC's other real, tracked-but-not-laddered divisions (Masters, Sophisticated, Invitational, Juniors, Professional, Teacher). Same treatment, same conflicts file.
- **`wsdc_event_other_competitions.csv`** — WSDC-matched event, but THIS competition has no WSDC placement evidence at all (Strictly, Routine, Pro-Am, Switch, ...). Scraped data only, no WSDC join attempted, never produces conflicts.
- **`non_wsdc_event_competitions.csv`** — the event itself never crosswalk-matched to a WSDC edition at all. Scraped data only, same as above.
