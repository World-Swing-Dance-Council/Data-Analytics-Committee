# Table schemas

Every dataset this pipeline produces, one section per dataset, grouped by
folder in pipeline order (matches `readme.md`'s "Pipeline stages" list).
From `02_intermediate` on, each dataset is written as `<name>.parquet` --
the typed file every script and notebook reads -- plus a `<name>.csv` copy
for reading by eye only (lists pipe-joined, dates ISO, missing values
blank). The **Type** column comes from `catalog.py`, the single source of
truth for every column's type; values are cast to it once, when
`02_intermediate` is written (DECISIONS.md `[82]`). "text" identifiers
(wscid, event ids) are labels, not numbers. Column descriptions are pulled
from the code that writes them; where a value has a subtlety worth knowing
(blank meanings, a source-specific quirk), that's called out rather than
just named. Numbered references like `[41]` point to that entry in
`DECISIONS.md`.

**Data quality outputs live in one folder.** The review datasets -- every
`*_rejections`, `dc_score_failures`, `scoring_software_unmatched`, `event_crosswalk_unmatched`,
`dancer_aliases_conflicts`, `wsdc_aliases`, `merge_conflicts`, `identity_review` and `export_losses` -- are written to the data root's `Data Quality Checks/` folder rather than
beside their stage, named `<layer>_<folder>_<name>` to keep their
provenance, e.g. `Data Quality Checks/03_primary_merge_merge_conflicts.csv`
(`catalog.REVIEW_DATASETS`, DECISIONS.md `[112]`), as CSV only -- no
parquet; `catalog.load()` casts them back to their declared types
(`[113]`). They're still documented below under the stage that writes them.

This file describes what pipeline code actually writes today. Run
`readme.ipynb` for current row counts; this file doesn't carry numbers
that would go stale.

---

## 02_intermediate/eepro/

### eepro_results

One row per individual competitor per division per round. A division an event publishes on more than one page is kept once (`[158]`): an "...old" page goes when the event still has its current page (Freedom Swing 2020), and of the rest the page with the fewest divisions -- the division's own -- is kept (a combined page and a level's own, Swingover 2023; one page under two addresses, Northeast Swing Classic 2025). Every dropped copy is in `eepro_rejections`.

| Column | Type | Description |
|---|---|---|
| `event` | text | Event name, read from the page's `<H2><center>` heading, or the URL slug if that's missing. |
| `event_year` | integer | Parsed from the event's URL slug (e.g. `bigapple2026` → `2026`). |
| `event_date` (`[83]`) | date | The event's start date. An event's own results pages carry no date, so it comes from eepro's per-year listing pages ("Dec 30-Jan 3, 2026 - Spotlight New Year's Celebration"), with the start year taken from the listing page's own year -- eepro writes New Year ranges inconsistently. |
| `division` | text | Raw division text as the page's own header renders it (e.g. `"Jack & Jill WSDC Follower Novice Prelims"`). Not normalized here — level/role extraction happens downstream. |
| `place` | integer | The row's placement. "Place"-header (finals) tables: a real rank straight from the page. "Count"-header (Y/N/Alt callback) tables: the page's own Count number, trusted as-is for every promoted row (`[60]` — it isn't a pure Sum-based rank, since the page's own tiebreaker text says ties can be "broken by head judge," info this scrape has no other access to); for the remaining, non-promoted rows (blank Count on the page), a **standard competition rank** (ties share a rank, next rank skips by the tie group's size, `[43]`/`[44]`) computed off the page's own "Sum" column, continuing the numbering after the last promoted row's Count value — sorted in whichever direction THIS table's own header legend says is better (`[64]`: NOT universal, e.g. `"Y=10, ALT1=4.5, ALT2=4.3, ALT3=4.2, N=0"` means a higher Sum wins, `"Y=1, ALT1=2.1, ALT2=2.2, ALT3=2.3, N=3"` means a lower Sum wins — both wordings share the exact same "lowest sum used as tiebreaker" boilerplate phrase regardless of which applies, so only the real `Y=`/`N=` numbers tell them apart). For "Competitor"-header (Pro-Am/percentage) tables, the site's own explicit `Place` is trusted for the top group; everyone below it is standard-ranked off the `Avg` column instead (`[44]`). |
| `competitors` | text | Competitor name, or `"name1 and name2"` for a final-round couple. |
| `callback` (`[59]`) | text | This row's advancement signal — `"Y"` (advance), `"A1"`/`"A2"`/... (alternate, in order), `"N"` (eliminated), or blank (finals and Pro-Am/percentage tables, which carry no advancement concept). Derived from "Count"-header tables' own `Promote` (`"X"` for any advancing row) and `Alt` (which alternate rank, if any) columns. |
| `judge_marks` | text | JSON object of `{judge name: mark}` — `Y`/`N`/`A1`/`A2`/`A3` for callback rounds, a numeric score for percentage-scored (Pro-Am) rounds. Empty if the row has no marks. |
| `source_url` | text | The exact eepro results page this row came from. |
| `page_competitors` (`[148]`) | text | The page's own text when a tier label was stripped from `competitors` (`[138]`); blank otherwise. |

### eepro_event_editions

One row per distinct event instance (native id = the URL slug, e.g. `bigapple2026`).

| Column | Type | Description |
|---|---|---|
| `native_event_id` | text | The URL slug identifying this specific event instance. |
| `event` | text | Event name (from any row belonging to this edition). |
| `event_year` | integer | See `eepro_results`. |
| `event_date` | date | See `eepro_results`. |
| `n_rows` | integer | Total result rows across every division/round on this event's pages. |
| `n_competitors` | integer | Count of distinct `competitors` values seen for this edition. |
| `divisions` | list of text | Every distinct `division` string seen. |
| `competitor_names` | list of text | Every distinct `competitors` value seen — this is what `event_crosswalk.py`'s roster-recall matching actually compares against. |
| `source_url` | text | The event's own results index page (`https://eepro.com/results/<slug>/`). |

### eepro_rejections

One row per `(event, division, reason, source_url)` combination that was silently droppable but got logged instead, per `[32]`/`[36]`/`[45]`.

| Column | Type | Description |
|---|---|---|
| `event` | text | Event name at the point of rejection (may be `"?"` if not yet known). |
| `division` | text | Division text, or a raw header snippet, at the point of rejection. |
| `reason` | text | Why the row/table was dropped — e.g. `"unrecognized division header"`, `"blank or stray name cell"`, `"row has too few cells"`. |
| `source_url` | text | The exact page this rejection happened on (`[45]`). |
| `count` | integer | How many times this exact `(event, division, reason, source_url)` combination occurred. |

---

## 02_intermediate/danceconvention/

### dc_results

One row per individual competitor per division per round. Every `divisionType` is captured, not just Jack & Jill (`[38]`). Built scoresheet-first (`[149]`, `dc_clean_sheets.py`, run by `dc_clean.py`): a round with a parsed scoresheet has one row per sheet line -- its callback, marks and place -- each matched to the page's row for the same dancer, whose name it keeps; dancers the page has and the sheet doesn't are added from the page. Rounds with no parsed sheet, switch and team contests are the page's, completed by the sheet as before (`[121]`). Every row is printed by the page or the sheet: a dancer who advanced is carried back into earlier rounds only to match their sheet lines, and a carried row no sheet line takes is not output (`[164]`).

| Column | Type | Description |
|---|---|---|
| `event` | text | Event name, HTML-entity-decoded, with the year appended if not already present in the name. |
| `event_date` | date | Full date (`YYYY-MM-DD`), from the site's own event archive record — this source, unlike eepro/worlddanceregistry, has a real date. |
| `division` | text | Normalized division text (`norm_division_name()`  — e.g. spells out "J&J"/"JnJ" as "jack and jill" consistently), lowercased. |
| `division_type` (`[73]`) | text | DC's own `divisionType` for the contest, verbatim: `RANDOM_PARTNER` (Jack & Jill), `OPEN_COUPLE` (Strictly), `PROAM_JNJ`, `PROAM_MIXED`, `PROAM_STRICTLY`, `RANDOM_COUPLE`, `PERM_COUPLE`, `SWITCH_JNJ` or `TEAM`. Only `RANDOM_PARTNER` rows can get a WSDC `division` downstream (`extract_level()`) — the division name alone can't tell "AM Intermediate" (`PROAM_JNJ`) from a real Intermediate J&J. |
| `round` | text | `"final"`, `"semis"`, `"quarters"`, or `"prelims"` — assigned final-first from however many rounds the raw data actually has (`round_labels()`). |
| `role` | text | `"leaders"` / `"followers"` (individual entries), `"couple"` (a row combining both partners, split downstream -- finals, and every round of a fixed-couple format; a Jack & Jill's finalists are individual rows in its earlier rounds, `[123]`), or `"switch"` (`[48]` — leader/follower swaps dynamically within the dance; one row per person, never merged into a couple row, since DC's own `competitorRole` field is unreliable for these divisions — confirmed live it's literally always `"LEADER"` regardless of who actually led). |
| `place` | integer | A final: the scoresheet's place (else the page's). A prelim/semi on a parsed scoresheet: every dancer's rank by the sheet's own score -- its printed Sum (or vector norm), else the judges' marks totalled -- among the round's dancers of that role, ties shared (1, 1, 3), callbacks included (`[164]`, replacing `[51]`'s `1` for everyone who advanced); `place_basis` says which score. A dancer the sheet leaves out for having no marks (`[124]`) ranks where every judge's NO puts them. Otherwise the page's place for the dancer's own elimination round. |
| `competitors` | text | Competitor name, or `"name1 and name2"` when `role="couple"`. |
| `callback` (`[59]`) | text | `"N"` for a competitor's own elimination round, `"Y"` for an earlier round they also danced, blank for the final. Where the round's scoresheet parsed (`[121]`), an alternate reads `"A1"`/`"A2"`/… instead of `"N"`. |
| `judge_marks` | text | Each judge's mark as JSON (`{"Judge name": "10", ...}`; initials only on sheets with no judge legend), from the round's scoresheet PDF (`[121]`/`[123]`) — every format but Switch and Team, where the sheet parsed cleanly. A couple row carries the couple's marks. Blank where there's no usable sheet or the dancer couldn't be matched to it. |
| `source_url` | text | The event's results page (one page holds every contest for the whole event — this is a Nuxt.js SPA, so all rounds/divisions live on one URL). |
| `origin` (`[148]`/`[149]`) | text | Where the row comes from when it isn't simply on both the round's scoresheet and the page: on the sheet, the page listing them only in a later round; on the sheet only; on the page only (the sheet leaves out dancers with no marks; tied for the round's last place -- registered, likely didn't dance; unexplained); or a name one side hides and the other gives. Blank when both list it. |
| `bib` (`[149]`) | integer | The scoresheet's bib (a couple final's: one partner's). Blank for page-only rows. |
| `sheet_competitors` (`[149]`) | text | The scoresheet's name(s) where they differ from the page's (spelling, Cyrillic, a married name, a different partner). |
| `page_place` (`[149]`) | integer | The page's place, where the scoresheet's differs. |
| `page_callback` (`[149]`) | text | The page's callback, where the scoresheet's differs (mostly `N` on the page for a dancer the sheet calls back or has dancing the next round). |
| `place_range` (`[151]`) | text | A final's tie as the scoresheet prints it (`"5-6"`, relative placement couldn't split the couples); `place` is the better place, 5, as ties are everywhere. Becomes `results.place` (`[153]`/`[155]`). |
| `place_basis` (`[164]`) | text | A prelim/semi place ranked from the round's scoresheet: `sum` (its printed Sum), `score` (its printed vector norm) or `marks` (the judges' marks totalled; "1 = YES ... 3 = NO" sheets rank lowest first). Blank where the place is the page's. |
| `proam_amateur` (`[92]`) | text | Couple rows of PROAM_* contests only: `"leader"` or `"follower"`, whichever side of `competitors` is the amateur (the page's own Leaders/Followers header — the ranked competitor is always the amateur). Blank elsewhere, including PERM_COUPLE/OPEN_COUPLE "Pro-Am" contests, which carry no role. |

### dc_event_editions

One row per distinct event instance (native id = the numeric `eventId`).

| Column | Type | Description |
|---|---|---|
| `native_event_id` | text | danceconvention's own numeric event id. |
| `event` | text | Event name. |
| `event_date` | date | See `dc_results.csv`. |
| `n_rows` | integer | Total result rows across every contest for this event. |
| `n_competitors` | integer | Count of distinct `competitors` values. |
| `divisions` | list of text | Every distinct `division` string seen. |
| `competitor_names` | list of text | Every distinct `competitors` value seen. |
| `source_url` | text | The event's results page. |

### dc_dancer_locations

Each named dancer's home as danceconvention's results page gives it (`[228]`): every ranking entry carries the competitor's and partner's `CityAndState` and `Country`, as the dancer registered them. One row per event, name and location. Dancers who hid their name (`*******`) hid their location too and are left out; so are entries with no location. Personal data: keep it city level and out of shared outputs.

| Column | Type | Description |
|---|---|---|
| `native_event_id` | text | danceconvention's own numeric event id. |
| `event` | text | Event name, as in `dc_results`. |
| `event_date` | date | As in `dc_results`. |
| `name` | text | The dancer's name as the page prints it (before any scoresheet spelling). |
| `city_state` | text | As registered, untidied: `"Moskva"`, `"Moscow, Moscow"`, `"San Antonio, TX"`. Blank when only a country is given. |
| `country` | text | Two-letter country code as given (`"RU"`, `"US"`). |
| `n_own_entries` | integer | The dancer's own ranking entries at the event (any round) that gave this location. |
| `n_partner_entries` | integer | Entries listing them as someone's partner that gave it; can be stale or spelled differently, so the dancer's own entries win where they disagree. A name with two locations at one event has two rows: a partner entry's different spelling, or two people with one name. |
| `source_url` | text | The event's results page. |

### dc_rejections

| Column | Type | Description |
|---|---|---|
| `event` | text | Event name at the point of rejection. |
| `division` | text | Contest name at the point of rejection (or `"-"` if the rejection happened before a contest was reached, e.g. an unparseable event date). |
| `reason` | text | e.g. `"contest has no rankings"`, `"ranking row missing rank/role/name"`, `"unrecoverable event date"`, `"no results payload on page"`. |
| `source_url` | text | The event's results page (`[45]`). |
| `count` | integer | Occurrences of this exact combination. |

---

## 02_intermediate/danceconvention_scores/ (`[121]`)

Parsed from each round's scoresheet PDF (`/eventdirector/en/roundscores/<roundId>.pdf`, fetched by `01_raw/dc_scores_scrape.py` into `01_raw/danceconvention_scores/`) by `02_intermediate/dc_scores_clean.py` — the parser is wcs_elo's `dc_scores_parse.py`, ported, with finals whose header the column parser misreads read by position (`[150]`). Consumed by `dc_clean.py` (above).

### dc_score_sections

One row per scoresheet section (a prelim's Leaders and Followers are two sections of one PDF).

| Column | Type | Description |
|---|---|---|
| `pdf_id` / `section_index` | integer | The PDF (= danceconvention's round id) and the section within it. |
| `event_id` / `contest_id` / `contest_name` / `division_type` | text | From the event cache's own round entry. |
| `round_id` / `round_name` / `is_final` | text / text / boolean | The round this sheet belongs to — joins to the event cache's `roundId`. |
| `section_title` / `event_name` / `score_legend` | text | As printed. |
| `judge_count` / `judges` | integer / text | Judges, as `initials=Full Name` pipe-joined. |
| `n_competitors` / `n_pages` | integer | |
| `omits_no_marks` | boolean | The sheet says dancers with no Yes/Alternate marks are omitted. |
| `judge_names_listed` | boolean | `false` when the sheet prints only the judges' initials as column headers, with no legend of full names (older sheets, e.g. Shooba Dooba Swing 2018) — kept, judges by initials (`[122]`). |
| `parse_status` / `fail_reason` | text | `ok`, or `fail` and why (e.g. `row-pattern`, `bad-mark-vocab`, `results-not-dense`, `header-misread`). Only `ok` sections feed the other two tables; the failures are also listed in `dc_score_failures`. |

### dc_score_failures (`[122]`)

Review list, written to `Data Quality Checks/02_intermediate_danceconvention_scores_dc_score_failures.csv`: every scoresheet section that didn't parse, and every sheet the site refused to serve — each a round that keeps only what the results page shows.

| Column | Type | Description |
|---|---|---|
| `pdf_id` / `section_index` | integer | The sheet (= round id) and section (blank for a sheet never downloaded). |
| `event_id` / `event_name` / `contest_name` / `round_name` / `division_type` | text | Which round. |
| `problem` | text | `did not parse: <reason>` or `not downloaded: HTTP 403`. |
| `pdf_url` / `results_url` | text | The sheet, and the event's results page. |

### dc_score_competitors

| Column | Type | Description |
|---|---|---|
| `pdf_id` / `section_index` / `event_id` / `round_id` | | As above. |
| `bib` | integer | Competitor (finals: couple) number. |
| `name` | text | Prelims: the dancer. Finals: `"leader\|follower"`. |
| `leader_name` / `follower_name` | text | Finals (and couple-format prelims) only. |
| `sum` | text | Prelims: the judges' total, as printed. |
| `result_raw` / `result` | text | As printed / normalized: finals the place; prelims `callback`, `alt` or `none`. |
| `matrix` | text | Finals: the relative-placement tally, pipe-joined. |
| `field_size` | integer | Competitors in the section. |

### dc_score_marks

One row per competitor per judge.

| Column | Type | Description |
|---|---|---|
| `pdf_id` / `section_index` / `event_id` / `round_id` / `bib` | | As above. |
| `judge_initials` / `judge_name` | text | From the sheet's judge legend. |
| `mark_raw` / `mark_num` | text / float | The mark as printed (`"10"`, `"4.3"`, `"0"`, a placement) and its number. |

---

## 02_intermediate/scoringdance/

### sd_results

One row per individual competitor per division per round per table. No WCS-vs-other-style filter at this stage (`[38]`) — this source also hosts Bachata/Zouk events.

| Column | Type | Description |
|---|---|---|
| `event` | text | Event name, from the page `<title>`. |
| `event_date` | date | Full date (`YYYY-MM-DD`), parsed from an "... at MM/DD/YYYY." sentence on the page. |
| `division` | text | Raw division text from the page title (e.g. `"Novice Jack&Jill semi"`). Where an event uses one division name on more than one results page (different contests: Ceroc Champs 2025's "Lucky Dip prelim", SwingCouver 2025's "Strictly Champions final"), each gets its page's number, `"Strictly Champions final (page 2984)"` (`[158]`). |
| `place` | integer | Finals: the real ordinal placement (`"1st"` etc. in the page's own bolded cell). Prelim/semi: **standard competition rank** (`[43]`/`[44]`) computed from the bolded Σ (Sum of marks) cell — not row order, and not the Sum value itself (an earlier bug, `[41]`, briefly confused the Sum cell for the placement). |
| `competitors` | text | Competitor name, or `"name1 and name2"` for a couple -- any final, and a prelim/semi table where at least half the rows name two dancers (strictlies, drawn couples; `[132]`). Leader first: the page's convention, and a table the page lists follower first is put back in that order from the dancers' WSDC role histories (`[132]`; [97]'s WSDC-placement check covers the rest). A name may read `"(name not provided)"` when the page itself left a genuine partner slot blank in an otherwise-paired final (`[57]`) — only inserted when other rows in that same division prove it really is a couple format, never for an inherently solo division whose page template happens to render an empty second column on every row. |
| `wsdc_ids` | list of text | The competitor's WSDC registry id(s) (`data-wsdc` links on the page), if scoring.dance itself linked them — positional `[leader_id, follower_id]` for a couple row (either side may be null, e.g. `[null, "16570"]`), a single id for a one-dancer row, empty when none. This is the ONLY source that gives WSDC ids for free, straight from the page (`dancer_identity.py`'s "scraped_id" method, highest confidence). |
| `callback` (`[59]`) | text | This row's advancement signal, read straight off the page's own color-coded `<tr class>` for prelim/semi rows: `"Y"` (`class="callback"`, green), `"A1"`/`"A2"`/... (`class="alternate"`, yellow, numbered by the order alternate rows appear in the table), `"N"` (no class, grey/white). Blank for finals — no "next round" to advance out of. A prelim/semi table the page colours no row of says nothing about who advanced: its callbacks are blank, not `N` (`[158]`, Arousa Westie Fest 2026's leaders). |
| `judge_marks` | text | JSON object of `{judge name: mark}` (`Y`/`N`/`A1`/`A2`/`A3` for prelim/semi, ordinal-derived marks for finals). |
| `role` | text | `"couple"` (`[55]`, `[132]`) for a row whose `competitors` is a paired `"name1 and name2"` value, in any round. `"leader"` / `"follower"` for one-dancer non-final rows, backfilled by `resolve_roles()`: first by cross-referencing the event's own final via shared wsdc_ids (`[41]`), then — if no id overlap exists at all, common for newcomer fields, since a wsdc_id is only issued after a first WSDC point — by matching `competitors` text against the final instead (`[56]`); left blank only if genuinely unresolvable either way (no one/nothing from that table's rows matches the final by id or name), not a bug. `"switch"` (`[48]`) for Switch/Switchly/Switch It Up divisions, both final and non-final, set directly and never run through `resolve_roles()`'s finals cross-reference (a switch dancer's own final row legitimately has their wsdc_id on both the leader and follower side across a division, which `resolve_roles()` explicitly excludes from contaminating other tables, `[50]`). Blank for solo-format final rows (e.g. Line Dance) with no couple/switch/division-text role signal at all. |
| `source_url` | text | The exact contest page this row came from. |
| `role_source` (`[145]`) | text | How `role` was inferred when the page doesn't say: a table matched to the contest's final by WSDC ids or names, the table's dancers' WSDC role histories, or a couples table put back leader first. Blank when the page says. |

### sd_event_editions

One row per distinct event instance (native id = the numeric event id, shared across that event's several contest pages).

| Column | Type | Description |
|---|---|---|
| `native_event_id` | text | scoring.dance's own numeric event id. |
| `event` | text | Event name. |
| `event_date` | date | See `sd_results.csv`. |
| `n_rows` | integer | Total result rows across every division/round for this event. |
| `n_competitors` | integer | Count of distinct `competitors` values. |
| `divisions` | list of text | Every distinct `division` string seen. |
| `competitor_names` | list of text | Every distinct `competitors` value seen. |
| `wsdc_ids_seen` | list of text | Every distinct WSDC id linked anywhere on this event's pages — a free, ready-made signal `event_crosswalk.py` prefers over name-based roster recall whenever it's non-empty. |
| `source_url` | text | The event's own results index page. |

### sd_rejections

| Column | Type | Description |
|---|---|---|
| `event` | text | Event name at the point of rejection. |
| `division` | text | Division text at the point of rejection (or a filename, or division root, depending on the reason). |
| `reason` | text | e.g. `"no date on page"`, `"row with no usable competitor-name cell"`, `"table block with no <tbody>"`, `"prelim/semi table role ambiguous (tied leader/follower overlap)"` (see `[50]` for what that last one actually means and how narrow it now is). |
| `source_url` | text | The exact page(s) involved — pipe-joined when the reason spans more than one page (the ambiguous-role case can span a division's prelim AND semi page at once). |
| `count` | integer | Occurrences of this exact combination. For the ambiguous-role reason specifically, this counts flagged TABLES, not rows — one flagged group can represent many real competitor rows all left with blank role. |

---

## 02_intermediate/worlddanceregistry/

### wdr_results

One row per individual competitor per division per round.

| Column | Type | Description |
|---|---|---|
| `event` | text | Event name. |
| `event_year` | integer | Parsed from the event name when a 4-digit year is present; blank otherwise. No date at all for this source, not even a month. |
| `division` | text | Division text, built from the round name plus a `"- Leaders"`/`"- Followers"` suffix when the block's own header names a role. |
| `place` | integer | Finals: real placement, straight from the payload. Prelim/semi: **standard competition rank** (`[43]`/`[44]`), computed from whichever real score signal the block has — the "Scores Sum" cell for Y/N callback rounds, or the "Average" cell for percentage-scored Pro-Am/All-American rounds (`[46]`) when no Sum exists. The payload's own "#" cell is plain row order, never used directly (`[43]`). |
| `competitors` | text | Competitor name, or `"name1 and name2"` for a couple. |
| `callback` (`[59]`) | text | This row's advancement signal, straight from the payload: `"Y"` (advance), `"A1"`/`"A2"`/... (alternate, in order), `"N"` (eliminated — collapsed here from the payload's own `"S<n>"` values, WDR's internal elimination-order number for the non-advancing group, since only "did they advance" is part of the shared vocabulary the other three sources use), or blank (finals). |
| `judge_marks` | text | JSON object of `{judge name: mark}`. Prelim marks arrive as point values (10/4.5/4.3/4.2/0) and are converted to the `Y`/`A1`/`A2`/`A3`/`N` vocabulary the other sources use, for consistency. |
| `source_url` | text | The event's `/rounds` page (`https://scores.worlddanceregistry.com/<uuid>/rounds`) — this source has no per-round URL, every round for an event lives at one address. |
| `proam_labelled` (`[93]`) | boolean | True when the block's name columns are headed "Am" (and "Pro"): the first name in `competitors` is the amateur, stated by the page. True for every Pro-Am row, false for everything else. |

### wdr_event_editions

One row per cached event (this source has no recurring native id — each UUID already IS one specific edition, never reused across years).

| Column | Type | Description |
|---|---|---|
| `native_event_id` | text | The event's UUID. |
| `event` | text | Event name. |
| `event_year` | integer | See `wdr_results.csv`. |
| `n_rows` | integer | Total result rows for this event. |
| `n_competitors` | integer | Count of distinct `competitors` values. |
| `divisions` | list of text | Every distinct `division` string seen. |
| `competitor_names` | list of text | Every distinct `competitors` value seen. |
| `source_url` | text | The event's `/rounds` page. |

### wdr_rejections

| Column | Type | Description |
|---|---|---|
| `event` | text | Event name at the point of rejection. |
| `round` | text | Round name at the point of rejection. |
| `reason` | text | e.g. `"round with no roundName"`, `"row without competitor name"`, `"row with no usable placement"` (as of `[46]`, this only fires when a block has neither a Scores Sum nor an Average to rank by at all — every previously-affected row now resolves). |
| `source_url` | text | The event's `/rounds` page. |
| `count` | integer | Occurrences of this exact combination. |

---

## 02_intermediate/wsdc_registry/

The ground truth. Brute-force sweep of every WSCID, not name-seeded like the other four sources.

### wsdc_dancers

One row per dancer — profile summary.

| Column | Type | Description |
|---|---|---|
| `wscid` | text | WSDC's own numeric dancer id — the canonical identity every other source's `dancer_aliases.csv` resolves toward. |
| `first_name` / `last_name` | text | Dancer's name, as WSDC has it on file. |
| `dominate_role` / `non_dominate_role` | text | e.g. `"Primary Role Leader"` / `"Secondary Role Follower"` — WSDC's own primary/secondary role designation for this dancer. |
| `dominate_required` / `dominate_allowed` | text | Division abbreviations describing the dancer's required vs. allowed competing level in their dominant role. |
| `dominate_role_highest_level` / `non_dominate_role_highest_level` | text | Highest division name (e.g. `"Advanced"`) the dancer has reached in each role; `"N/A"` if they've never competed in that role. |
| `is_pro` | boolean | `"1"` if WSDC lists this dancer as a professional, else `"0"`. |
| `recent_year` | integer | Most recent year WSDC has activity on file for this dancer. |

### wsdc_placements

One row per (dancer, role, event) result — WSDC's own placement records, treated as a genuine fifth source at merge time.

| Column | Type | Description |
|---|---|---|
| `wscid` | text | The dancer this placement belongs to. |
| `role` | text | `"leader"` or `"follower"` (lowercase — different casing convention from `dc_results.csv`'s `"leaders"`/`"followers"`). |
| `dance_style` | text | e.g. `"West Coast Swing"` — this file also carries Lindy results (1,551 of 198,939), filtered out everywhere downstream since no scraped source in this pipeline could ever reach them. |
| `division_abbr` | text | WSDC's own division code — `NEW`/`NOV`/`INT`/`ADV`/`ALS`/`CHMP` (point ladder) or `MSTR`/`SPH`/`INV`/`JRS`/`PRO`/`TCH` (real, tracked, non-laddered). This is the vocabulary every join key and routing decision downstream compares on. |
| `division_name` | text | The human-readable version of `division_abbr` (e.g. `"Advanced"`) — used only to translate the abbreviation into `wsdc_division`, at write time in `merge_wsdc.py`. |
| `event_id` | text | WSDC's numeric event id — identifies the FRANCHISE (e.g. "Canadian Swing Championships"), recurs across years. |
| `event_name` | text | Event name as WSDC has it. |
| `event_location` | text | Free-text location string. |
| `event_date` | date | Registry-native month/year text (e.g. `"May 2026"`) — day-precision is never resolved for this source. Combined with `event_id`, identifies one specific edition. |
| `points` | integer | Points earned toward the WSDC ladder for this result; `0` for non-point-earning divisions/results. |
| `result` | text | The placement: a digit string, or `"F"` for "finalist, no numeric rank." |
| `event_url` | text | The EVENT ORGANIZER's own website — not a WSDC page, and often blank. |
| `record_source` (`[206]`) | text | `backup` (WSDC's MySQL backup) or `scrape` (the public lookup, for an edition the backup doesn't have yet or has fewer placements for). |

### wsdc_event_editions

One row per distinct `(event_id, event_date)` pair — one row per actual running of an event, not per franchise.

| Column | Type | Description |
|---|---|---|
| `event_id` | text | WSDC's numeric event id (the franchise). |
| `event_name` | text | Event name. |
| `event_date` | date | See `wsdc_placements.csv`. |
| `event_location` | text | Free-text location. |
| `event_url` | text | See `wsdc_placements.csv`. |
| `n_placements` | integer | How many placement rows reference this edition. |
| `divisions_awarded` | list of text | Every distinct `division_abbr` with a placement at this edition. |

### wsdc_rejections

| Column | Type | Description |
|---|---|---|
| `wscid` | text | Dancer id at the point of rejection. |
| `dance_style` | text | Dance style at the point of rejection. |
| `reason` | text | Currently only `"placements value is not a dict"` — a defensive check never actually triggered across 27,820 cached records as of `[36]`, kept for visibility if a future malformed record appears. |
| `source_url` | text | The WSDC lookup form (`https://points.worldsdc.com/lookup2020/`) — NOT a deep link to this specific `wscid`; this source's data comes from a POST API, not a fetchable per-record page, so there is no real per-record URL to point at (`[45]`). `wscid` is the real, precise pointer into the local raw cache. |
| `count` | integer | Occurrences of this exact combination. |

---

### wsdc_source_differences (`[206]`)

Written to `Data Quality Checks/` by `02_intermediate/compare_wsdc_sources.py`, which builds `wsdc_placements` from both WSDC sources -- the scrape's cache and the MySQL backup -- and lists every placement they disagree on. Placements are matched on (`wscid`, `role`, `division_abbr`, `event_id`, `event_date`); points and result are compared only where that key is unique on both sides.

| Column | Type | Description |
|---|---|---|
| `check` | text | `only_in_backup` (our scrape is missing it: a cached dancer not re-downloaded yet, `[205]`), `only_in_scrape` (newer than the backup, or changed since), `points`, `result`. |
| `wscid` / `role` / `division_abbr` / `event_id` / `event_date` | text / date | The placement. |
| `scrape_value` / `backup_value` | text | For `points` / `result`: each source's value. |
| `event_name` | text | The edition's name. |
| `after_backup` | boolean | The event month is newer than the backup's newest. |

`wsdc_dancers`, `wsdc_placements`, `wsdc_event_editions` and `wsdc_rejections` above combine both WSDC sources (`wsdc_clean.py`, `[206]`): per edition, the backup's placements (`02_intermediate/wsdc_from_backup.py`: one row per dancer and role from its `placements`, `event_date` the 1st of the month the edition ends, hidden dancers left out and counted in `wsdc_rejections`), unless the scrape has more for that edition -- an event newer than the backup -- when the scrape's are used; dancers from the backup (levels from `wsdc_alloweds`, the lookup's cache, which can lag) plus those registered since, from the scrape. `wsdc_placements.record_source` is `backup` or `scrape`. Either source alone when the other is missing.

## 02_intermediate/wsdc_results_forms/

Extracted from a local, incrementally-synced copy of the WSDC shared
drive's "WSDC Results Form" spreadsheets (`01_raw/fetch_wsdc_results_forms.py`
syncs `01_raw/wsdc_results_forms/`; `02_intermediate/extract_scoring_software.py`
does the extraction — `[67]`/`[68]`/`[68a]`/`[71]`).

### scoring_software

One row per WSDC event edition confidently matched to a results-form file.

| Column | Type | Description |
|---|---|---|
| `filename` | text | The form. One per WSDC edition: when an event filed more than one, the most recently saved is kept and the others are listed in `scoring_software_unmatched` as superseded (`[105]`). |
| `wsdc_event_id` | text | The matched WSDC event id — same id space as `wsdc_event_editions.csv`/`merged_results.csv`. |
| `wsdc_event_date` | date | The matched WSDC edition (1st of its month), so forms can be counted by year (`[103]`). |
| `matched_by` | text | `finalist ids` — the WSDC IDs on the form's division tabs, matched to the edition whose own placements hold >= 80% of them, 25+ points clear of the next edition — or `event name`, the name fallback when a form has no ids or they're inconclusive (`[103]`). |
| `scoring_software` | text | The file's "Scoring Software:" (or, on the 2023 template, "Scoring System:") field, with spellings of the same system merged to one name — e.g. `danceConvention.net` for "DanceConvention", "Dance Convention"… (`[100]`). |
| `scoring_software_raw` | text | That field exactly as the form wrote it (blank when the value came from "Form Completed by:"). |
| `scoring_software_from` | text | `label` (the form's software field), or `form completed by` — the field was blank or missing, and the form's "Form Completed by:" row names a scoring system or uses its support email — or `form completed by: person`, signed by someone confirmed to run one system (Mark Slater → Step Right Solutions) (`[101]`). |

### results_form_officials (`[200]`)

One row per WSDC edition with a matched results form (the latest form, as `scoring_software`), whether or not the form names its scoring software. Names are as the form gives them.

| Column | Type | Description |
|---|---|---|
| `filename` | text | The form. |
| `wsdc_event_id` / `wsdc_event_date` | text / date | The matched WSDC edition. |
| `chief_judge` | text | The "Chief Judge:" field; else the judge marked 👑 in the panel (forms written by scoring software). |
| `scoreperson` | text | The "Scoreperson:" field ("Score person", "Scorekeeper"). |
| `judges` | list of text | The judging panel: the names under the form's "Judges" heading, left of "Competitions / Divisions Offered". Most rounds judged first where the form counts them, else the form's order. The form holds at most 42 names (two columns of 21), so bigger panels are cut off there. |
| `judge_rounds` | list of text | Rounds each of `judges` judged, in the same order ("Charles Brown (38 rounds)"); blank where the form doesn't say (hand-filled forms, about 60%). |

### results_form_divisions (`[211]`)

One row per WSDC division held and role on each matched results form (the latest form, as `scoring_software`). Read from the Info Summary's "WSDC Jack & Jill Contestants Recap" (found by its header labels: the templates put it on different rows) and each division's own tab. The counts agree with WSDC's MySQL backup on 99.7% of rows. Contact details on the forms are not read.

| Column | Type | Description |
|---|---|---|
| `filename` | text | The form. |
| `wsdc_event_id` / `wsdc_event_date` | text / date | The matched WSDC edition. |
| `division` | text | WSDC's name: Newcomer ... Champions, Masters, Juniors, Sophisticated. |
| `role` | text | `leader` / `follower`. A role with 0 or no entrants isn't listed. |
| `entrants` | integer | The recap's "Number of Contestants" for the role, else the division tab's "How many initial competitors". |
| `entrants_from` | text | `recap` or `division tab`. |
| `entrants_tab` | integer | The division tab's own count, to check against the recap. |
| `tier_declared` | integer | The tier the division tab says the role was scored in ("Which Tier is this contest"). |
| `prelims` / `quarters` / `semis` | boolean | The recap's contest format (Yes/No). |
| `finals_couples` | integer | Couples in the final: the recap's, else the division tab's. |

### results_form_competitors (`[225]`)

One row per name on each matched results form's "Competitors List" sheet (the latest form per edition, as `results_form_officials`): every dancer the event says entered a WSDC Jack & Jill, not only the finalists. `02_intermediate/extract_competitor_lists.py`, after `extract_scoring_software.py`. The layouts vary (names only; danceconvention's Bib# | Competitor | WSDC ID export with divisions on the rows below; headers naming the columns; registration exports with one row per contest), so columns are found by their header, else each row's first cell that reads as a person's name. One row per name per form. 7 forms left the sheet empty and the 4 Numbers files aren't read. Contact details are not read.

| Column | Type | Description |
|---|---|---|
| `filename` | text | The form. |
| `wsdc_event_id` / `wsdc_event_date` | text / date | The matched WSDC edition. |
| `layout` | text | `names only` or `header`. |
| `name_style` | text | The form's: `full names`; `initials` (the "wsdc-surcharge-report" export, 60 forms: "S Troy", zero-width characters removed); `first names only` (6 forms). |
| `raw_name` | text | As the form has it ("Last, First" turned round). |
| `wsdc_id_given` | text | The WSDC id the form prints beside the name, if any. Typed in by the event and unchecked here. |
| `divisions` | list of text | The contests the form lists for the dancer, if it does. |

### scoring_software_unmatched

One row per results-form file that couldn't be confidently resolved to a single `wsdc_event_id` — logged, not guessed.

| Column | Type | Description |
|---|---|---|
| `filename` | text | The results-form file's name. |
| `event_name` | text | The file's own "Event Name:" field value. |
| `scoring_software` | text | The file's "Scoring Software:"/"Scoring System:" field, merged name as above, if present. |
| `reason` | text | Why the match wasn't trusted (below `MIN_RATIO`, or too close to the runner-up candidate). |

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

### event_crosswalk

One row per scraped event instance that found a confident WSDC match, via roster recall (`event_crosswalk.py`).

| Column | Type | Description |
|---|---|---|
| `source` | text | Which of the four scraped platforms this instance came from. |
| `native_event_id` | text | That platform's own id for the event instance. |
| `scraped_event_name` | text | Event name as that source has it. |
| `scraped_date` | text | Event date/year as that source has it (whatever precision that source provides). |
| `matched_wsdc_event_id` | text | The WSDC edition this instance was matched to. |
| `matched_wsdc_event_name` | text | WSDC's own name for that edition. |
| `matched_wsdc_event_date` | date | WSDC's own date text for that edition. |
| `match_method` | text | `"roster_recall"` (matched by comparing competitor name overlap) or `"wsdc_id"` (matched by scoring.dance's own linked WSDC ids overlapping the candidate's roster — preferred whenever available, a stronger signal than names). |
| `recall` | decimal | Fraction (0-1) of the WSDC edition's roster that also appears in the scraped field (or the id-overlap fraction, for `wsdc_id` matches) — must clear `RECALL_FLOOR` (0.5) to count as a match. |
| `confidence` | text | `"id"` (matched via `wsdc_id`), `"high"` (recall ≥ 0.8), or `"medium"` (recall between 0.5 and 0.8). |
| `n_scraped_competitors` | integer | Size of the scraped field being matched. |
| `n_wsdc_roster` | integer | Size of the matched WSDC edition's own roster. |
| `source_url` | text | A representative URL for this scraped instance. |

### event_crosswalk_unmatched

One row per scraped event instance that did NOT find a confident WSDC match — kept, never dropped; these events still flow through to `results` with `competition_bucket="non_wsdc_event"`.

| Column | Type | Description |
|---|---|---|
| `source` | text | Which platform. |
| `native_event_id` | text | That platform's own id. |
| `scraped_event_name` | text | Event name. |
| `scraped_date` | text | Event date/year, whatever precision available. |
| `n_scraped_competitors` | integer | Size of the scraped field. |
| `source_url` | text | A representative URL. |
| `reason` | text | Either `"no WSDC edition within year+/-1 cleared recall >= 0.50"`, or (`[74]`) `"best match WSDC <id> (<date>, recall <r>) already taken by <other instance> (recall <r>)"` — the instance's best WSDC edition was also the best match for a higher-recall instance from the SAME source (typically the following year's scrape of the same event, when WSDC has no edition for this one's own year), and each WSDC edition is matched by at most one instance per source. |

### event_crosswalk_rescued (`[91]`)

Written by `03_primary/merge/normalize_sources.py`, not the crosswalk script: unmatched instances given a second chance once dancer identities are resolved. An instance is matched here when its finalists' WSDC ids cover >= 0.75 (the crosswalk's `HIGH_CONFIDENCE_RECALL`) of a WSDC edition's roster within its year +/-1, and no instance from the same source already holds that edition. Its rows in `results` carry the WSDC edition; it still appears in `event_crosswalk_unmatched` (that file records the name-based crosswalk's own verdict).

| Column | Type | Description |
|---|---|---|
| `source` / `native_event_id` / `scraped_event_name` / `scraped_date` | text | As in `event_crosswalk_unmatched`. |
| `matched_wsdc_event_id` / `matched_wsdc_event_name` | text | The WSDC event matched. |
| `matched_wsdc_event_date` | date | That edition's WSDC date (1st of its month). |
| `recall` | float | Share of the edition's WSDC roster among the instance's finalists. |
| `n_shared` / `n_wsdc_roster` | integer | The overlap, and the roster size. |

### judge_identity (`[207]`)

`03_primary/crosswalks/judge_identity.py` (after `merge_wsdc.py`): one row per judge's name per edition, as a results form or a scoresheet writes it, with the WSDC id settled for it. Full names are matched on their own, carefully: a name Todd confirmed (`Manual Inputs/confirmed_name_changes.csv`); exactly one dancer's registered name (accents, case, punctuation ignored; Cyrillic transliterated; ł, ø, ß, æ spelled out; umlauts either dropped or German-style, ö = oe; dotted initials as one word, B.J. = BJ); a name results show the dancer using (`wsdc_aliases`, resembling names only); first and last swapped; the whole registered name inside a longer one (an added married surname); one dancer with the surname whose first name is a spelling or nickname of it, or its first initial -- the initial only when that dancer is also matched confidently, by another method, as a judge somewhere (a second pass; Todd's rule); a near spelling (>= 0.9, surname >= 0.85 and first name >= 0.8 alike) of one Advanced-or-above dancer. Several candidates: the only Advanced-or-above one, else none. Short or unmatched scoresheet names (first names, initials) are matched against the edition's known judges -- its results-form panel plus the full-name scoresheet judges matched there -- taking the one known judge the name fits (Todd's idea): a first name the judge goes by (as written, their registered first name, or one they're matched under as a judge anywhere -- `[209]`), a same-letter spelling or 3-4 letter short form of it; never when a known judge without an id could have it too. An initial several dancers fit is settled by a first name among the event's judges ("K Rudd" + "Keerigan"). A name holding two people ("/", "&", "and") is never one judge. Last, a lone first name nothing at the event settles takes the only frequent judge (matched by their own name at 5+ events) who goes by exactly that first name and judged within 2 years of the event (`[209]`); otherwise it stays unmatched.

| Column | Type | Description |
|---|---|---|
| `event_edition_id` | text | The edition. |
| `judge_name` | text | As written. |
| `where_named` | text | `results form` or `scoresheet`. |
| `wscid` | text | The WSDC id; blank where none could be settled. |
| `method` | text | How it was settled; for a known-judge match, the known judge's name in brackets. |
| `n_marks` | integer | Scoresheet: rows of `judge_marks` naming the judge at the edition. |

### judge_identity_review (`[207]`)

Written to `Data Quality Checks/`: each name left without an id, with why (`no WSDC dancer by that name`, `ambiguous: ...`, `surname and first initial only, and that dancer isn't matched confidently as a judge` (the candidate in `candidates`), `too short to match without known judges`, `short name fits none or several known judges`), how often (`n`), and `candidates` where several dancers fit. A name that is a dancer goes in `confirmed_name_changes.csv` as `same person`.

### wsdc_aliases (`[135]`)

`03_primary/crosswalks/`, written by `dancer_identity.py`: every name a WSDC dancer is listed under that isn't plainly their registered name (any `name_relation()` but `same`), and whether it's in use. An alias resolves that name to the wscid everywhere it appears. Sorted aliases first.

| Column | Type | Description |
|---|---|---|
| `wscid` / `wsdc_name` | text | The WSDC dancer and their registered name. |
| `alias` | text | The normalized scraped name. |
| `relation` | text | `surname differs`, `surname only`, `first name differs`, `nothing alike` or `not a WSDC id`. |
| `n_events` / `n_wsdc_backed` / `n_printed` | integer | Independent events naming this dancer under this name; of them, those where WSDC's own placement in that final slot did (triangulation) and those where the page printed the id. |
| `first_year` / `last_year` | integer | Years the alias appears in scraped results. |
| `status` | text | `alias` (in use); `lost tie-break: resolves to <wscid>` / `contested` (the name's other evidence wins); `rejected: <why>` -- `both names in one competition` (two people), `the name is registered to another dancer`, `too little evidence` (a first-name-differs alias needs 2+ events, or one where the printed id and WSDC's slot agree; a nothing-alike one 3+ events or both kinds of evidence), `not a WSDC id`, `confirmed different people`. |
| `evidence` | text | Example votes. |

### identity_votes (`[133]`)

`03_primary/crosswalks/`, written by `dancer_identity.py`: every identity vote cast -- one per scraped name, wscid and event -- and what became of it. `normalize_sources.py` attaches a row's own event's votes for its name to the row's `row_info.identity`, so an id the name check dropped or that was outvoted stays visible.

| Column | Type | Description |
|---|---|---|
| `scraped_name` | text | The normalized scraped name. |
| `wscid` | text | The id voted for. |
| `method` | text | `scraped_id`, `placement_triangulation`, `name_match`, `loose_end`, `confirmed` (`[162]`) or `spelling_variant` (`[140]`; a held-back variant is listed once per event the name appears at, outcome `dropped: <why>`, never a vote). |
| `source` / `native_id` | text | The event the vote came from (`native_id` is `name_match` for a plain name match, which isn't tied to one event). |
| `note` | text | The vote's evidence, e.g. `scoringdance/375 printed id`. |
| `outcome` | text | `kept` (the name resolved to this id), `outvoted` (it resolved to another), `contested` (the name is in `dancer_aliases_conflicts`), or `dropped: <why>` (`[127]`'s name check). |

### dancer_aliases

One row per distinct scraped name with a resolved WSDC dancer id (`dancer_identity.py`).

| Column | Type | Description |
|---|---|---|
| `scraped_name` | text | The normalized scraped competitor name (lowercased, accent-stripped). |
| `wscid` | text | The WSDC dancer id this name resolved to. |
| `method` | text | `"scraped_id"` (scoring.dance's own linked id, highest confidence), `"placement_triangulation"` (name-blind: exactly one scraped name and one WSDC dancer occupied the identical final slot), `"name_match"` (plain normalized-name lookup, lowest confidence), `"supermajority"` (conflicting evidence, but one candidate held a dominant majority of the votes), `"name_verified"` (conflicting evidence, but exactly one candidate's WSDC name is this name -- the others are someone else's or unregistered ids, listed in `evidence`; `[110]`), `"loose_end"` (the one unresolved name beside the one unclaimed WSDC finalist in a final, names alike; `[129]`), `"spelling_variant"` (an unresolved name one letter from exactly one registration, under `[140]`'s guards), or `"confirmed"` (a name with no other evidence that `confirmed_name_changes.csv` says is this dancer -- a changed surname, `[162]`). |
| `n_votes` | integer | How many independent pieces of evidence (events/slots) pointed at this `wscid` for this name. |
| `evidence` | text | Up to 5 example vote sources, pipe-joined, for spot-checking. |

### dancer_aliases_conflicts

One row per scraped name where different evidence pointed at genuinely different WSDC dancers, left unresolved rather than guessed.

| Column | Type | Description |
|---|---|---|
| `scraped_name` | text | The normalized scraped competitor name. |
| `n_votes` | integer | Total votes across all candidates -- one per name, candidate and event (`[127]`). The file is sorted by this, most contested first. |
| `candidate_wscids` | text[] | The candidate wscids, most votes first. |
| `conflict_type` | text | `possible duplicate registration` (every candidate carries this name and none ever placed in the same role at one event -- one dancer registered twice, or two people who never met; highlighted only), `different people, same name` (two candidates placed in the same role at one event), or `id belongs to someone else` (a candidate's WSDC name isn't this name, or the id isn't registered -- a mistyped or misattributed id). For every type, a row that states its wscid -- a valid scoring.dance printed id or the WSDC dancer in that final placing -- gets it when it's registered under this name (`[111]`); the rest stay `n:`, the candidates listed in their `identity_info` (`[133]`) and in `identity_review` (`[136]`). `[109]` |
| `likely_duplicate_registration` | text | For possible duplicate registrations: why, with each candidate's WSDC placement count. Blank otherwise. |
| `wscid_votes` | text | Every candidate `wscid` with WSDC's name for it and its vote count, e.g. `7758 (Jamie Singley):8 \| 7762 (Jean Paul Marchand):6`, so the split is visible without re-deriving it. An id WSDC's registry doesn't have shows `(not in WSDC registry)`. |
| `evidence` | text | Example vote sources for each candidate, for spot-checking. |

---

## 03_primary/editions/ (`[194]`)

### primary_event_editions

`event_editions` until `[219]`; 05's `event_editions` is this table plus each edition's WCS region (see `05_model_input/analytical/`). One row per time an event ran or is scheduled to (`03_primary/editions/event_editions.py`, run after `merge_wsdc.py` and before `calculated_fields.py`). Every `results` row's `event_edition_id` has a row here. The editions are every WSDC registry edition, every scraped edition never matched to WSDC, and every edition in WSDC's MySQL backup (`competitionevents`) with no registry results yet: future, cancelled, on hiatus, or without results.

Registry editions are matched to backup editions by shared dancers: a backup edition of the same WSDC event that holds at least 80% of the registry edition's dancers (or 80% of its own), dated within a month of it. Anything left is matched by date (the registry month is the backup's start or end month). WSDC's registry dates an event that crosses a month boundary by the month it **ends**, so a backup-only edition's id uses its end month.

| Column | Type | Description |
|---|---|---|
| `event_edition_id` | text | As in `results`: `wsdc:<event_id>:<Month YYYY>`, else `<source>:<native id>`. |
| `wsdc_event_id` | text | WSDC's event id, as WSDC gives it. Blank for events outside WSDC. |
| `event_series_id` | text | One id for an event across WSDC's legacy and duplicate ids (`Manual Inputs/event_series.csv`); `wsdc_event_id` when the file doesn't list it; the edition id for events outside WSDC. Group by it to follow an event over the years. |
| `wsdc_competitionevent_ids` | list of text | The edition's row(s) in the backup's `competitionevents`. More than one where WSDC's backup has duplicate rows; `row_info.backup.primary_row` names the one used. |
| `source_event_ids` | list of text | Scraped pages of this edition, `<source>:<native id>`, from the crosswalk. |
| `event_edition_name` | text | The edition's own name: WSDC's name for the edition (registry, else backup) with status notes ("(Cancelled due to Covid-19)", "(Unconfirmed)", "(On Hiatus)", …) removed, else the name most of its scraped rows carry. WSDC names each edition separately, so renamed events read correctly over time (River City Swing to 2023, Jax Westie Fest from 2024). |
| `event_series_name` | text | The name at the series' latest edition that ran, the same on every edition of the series. |
| `series_created_at` | date | The day WSDC first entered the series in its database: the earliest backup `events.created_at` across the series' WSDC ids, the same on every edition. A new event's record is made when its organiser first sends the details (name, dates, venue), usually months after WSDC approves it. 2010-11-24 marks the 162 series loaded when the database was built, so count new events from 2011. Blank for events outside WSDC and without the backup. |
| `wsdc_event_name` | text | WSDC's name for the edition, untouched. |
| `start_date` / `end_date` | date | The backup's dates where they're day dates and check out (start on or before end, at most 14 days, and the registry month is the start or end month); a mistyped year is corrected when a one-year shift makes them check out (`row_info.dates.backup`). Else the earliest scraped start date (no `end_date`), else the 1st of WSDC's month. |
| `date_source` | text | `wsdc_backup`, `scraped_page` or `wsdc_month`. |
| `date_precision` | text | `day` or `month`. Backup rows before about 2014 hold only the 1st of the month. |
| `city` / `state_province` / `country` | text | Where the edition was held (US states as 2-letter codes). |
| `latitude` / `longitude` | decimal | Where the edition was held, as far as known: see `coordinates_source`. Blank when nothing reliable exists (no city, a city geonames lacks, or several same-name cities with none near the event's other editions). |
| `coordinates_source` (`[196]`/`[199]`) | text | `wsdc_backup`: the backup's point (the edition's own or, for `nearest_edition`, that edition's), believed because it's within 50 km of a city of that name and country in the backup's `geonames_cities`, or of another believed edition of the same event (a neighbourhood geonames lacks). `geonames`: that city's geonames point, used where the backup has none or a wrong one. A US city is looked up inside its state (geonames has no state column, so states' bounding boxes stand in), a misspelt name is matched to the closest city name in that state, and "Ft."/"St."/"Mt.", "Washington Dc" and "A/B" names are tried spelled out or split. When candidates remain in different places, the one within 300 km of the event's other editions is used. A state or another country given as the city ("Michigan, MI", "Sweden") gets no point. A Canadian city is looked up inside its province the same way; where the province rules out Canada's only place of that name, the label is taken as wrong ("Edmonton, ON"). A US name geonames has only inside a longer one in the state is matched to it ("Lake Tahoe": South Lake Tahoe). For a city geonames lacks, a backup point is also checked against the venue address's place names, and the backup's point is dropped when WSDC gave the same point to an edition of the event in a differently named place. `other_edition` ([222]): a city geonames lacks takes the point of another edition of the event in the same city ("Togliatty"); failing that, `geonames` fills it from another place the edition names: its venue address, its region ("Seoul" for Sinchon) or the registry's city for the event when that is in the same state ("Cincinnati, Ohio" for West Chester, OH). |
| `coordinates_precision` (`[198]`) | text | `venue`: the point is the edition's own venue -- the edition's own backup row, which WSDC geocodes from the venue address, on a row that records a venue. `city`: any other point (a geonames city, another year's edition, or a backup row with no venue recorded, which is usually the city centre). Blank when there are no coordinates. |
| `location_raw` | text | WSDC's location text, untouched. The registry gives one location per event, its **current** one, on every past edition. |
| `location_source` | text | `wsdc_backup` (the backup's own row, 2018 on; a row naming a country but no city, or only a postcode, is ignored, and "United States" on a row whose own text names another country is replaced by it); `nearest_edition` (the nearest edition of the same series and name that the backup locates, `row_info.location.nearest_edition`); `event_current` (only the event's current location was available: the registry's text, parsed). Blank for events outside WSDC. |
| `metro` (`[202]`) | text | The city grouped with its neighbours, for counting events per city. Each city (with state/province and country) is the mean of its editions' points; cities with the most editions come first, and each becomes a metro centre unless it's within 40 km of a centre already made in the same country, which it then joins. The metro is named after the city its editions' registry text names most when that city is in the metro (Newton, Waltham and Framingham editions say "Boston, MA"), else its centre; spelled as most editions write it, first part of "A/B". A city without coordinates is its own metro. 509 cities form 215 metros. |
| `venue_name` (`[197]`) | text | Where the edition was held (the backup's `hotel`), as the organiser typed it: names aren't normalised ("Brookstreet" / "Brookstreet hotel"). From the edition's own backup row only, never another year's; filled from about 2016 (about a third of 2016-19, 90% of 2020-23, 97% from 2024). Placeholders ("TBD", "TBC", "N/A") are blank. |
| `venue_address` | text | The venue's street address (the backup's `address`). |
| `venue_type` | text | `Hotel`, `Conference Center`, `Studio` or `Other` (the backup's `hotel_type`, recorded from 2024). |
| `venue_url` | text | The venue's website (the backup's `hotel_url`). |
| `accommodation_hotel` | text | The hotel dancers stay at, where WSDC records one (the backup's `sleeping_hotel_name`, 2024 on); often the venue itself. |
| `edition_status` | text | `occurred` (WSDC or scraped results exist), else from the backup: `cancelled`, `hiatus`, `scheduled` / `unconfirmed` (the month hasn't passed), or `no_results` (it has, and nothing was published). |
| `registry_status` | text | The backup's event type for the edition: `registry`, `trial`, `non_registry`, `member_activity`; `not_wsdc` for events outside WSDC. Blank where the backup doesn't say (most editions before 2018). |
| `cancelled_covid` | boolean | The backup's flag. |
| `has_wsdc_results` | boolean | WSDC published placements for the edition. |
| `scraped_sources` | list of text | Platforms with results for the edition. |
| `scoring_software` | text | From the WSDC results form (`scoring_software`). |
| `url` | text | The backup's URL for the edition, else the registry's. |
| `chief_judge` / `scoreperson` (`[200]`) | text | From the edition's WSDC results form (`results_form_officials`), 2023 on. |
| `judge_wsdc_ids` / `chief_judge_wsdc_id` (`[207]`) | list of text / text | Each of `judges`' WSDC id, in the same order, and the chief judge's (`judge_identity`); blank where not matched. A judge the form lists under several spellings ("Melodie Paletta 9", "Melodie paletta 5", "Mélodie Paletta 1") is one entry here: merged on the WSDC id, or the name ignoring case and accents, rounds added, the spelling with most rounds kept. |
| `judges` / `judge_rounds` (`[200]`) | list of text | The judging panel and rounds each judged, from the same form; see `results_form_officials`. Empty where there's no form or it lists no judges. |
| `row_info` | text | JSON: `backup` (rows matched, `matched_by` dancers / date / duplicate row / backup only), `dates` (a corrected or unusable backup date; a scraped start date that disagrees), `name` (status notes removed), `location` (nearest edition, a replaced country), `id_history` (ids this edition had in earlier runs, e.g. a scheduled event that moved month, or a scraped id replaced once WSDC published), `wsdc_edition` (a scraped edition's WSDC edition, when WSDC has no results for it, `[201]`). |

### event_editions_review

Written to `Data Quality Checks/`. One row per thing to look at: `backup_dates_corrected`, `backup_dates_unusable`, `scraped_date_differs` (the scraped page's start is more than 3 days outside the backup's dates; also catches crosswalk matches to the wrong year), `scraped_without_wsdc_results` (a scraped edition joined to its WSDC backup edition, `[201]`), `wsdc_results_incomplete` (the registry holds under 90% of the placements WSDC's backup has for the edition: our registry scrape is behind, `[205]`), `backup_duplicate_rows`, `backup_coordinates_wrong` (a backup point far from its city -- a US or Canadian city looked for in its own state or province, the state taken from the edition's location text when the backup leaves it blank, `[227]` -- or from the event's other editions where geonames lacks the city; dropped and refilled from geonames where possible), `backup_row_without_date` (left out), `registry_edition_unmatched`, `id_changed`, `results_edition_missing`.

| Column | Type | Description |
|---|---|---|
| `check` | text | Which check. |
| `event_edition_id` / `event_edition_name` / `start_date` | text / text / date | The edition. |
| `detail` | text | What was found. |

### primary_competitions (`[211]`)

`competitions` until `[219]`; 05's `competitions` adds who was in each field. Written by `03_primary/editions/competitions.py`: one row per competition per role at every event edition. A competition is a WSDC division or any other contest a scraped page shows; however a site splits it (a page per round or per role) its rounds are one competition, and the lookup app reads this grouping. The columns are documented for the shared copy in `analytical_datasets/competitions/schema.md`. Each value's source is in `row_info`, not in columns: entrants from WSDC's backup, else the results form, else the page's largest round; finalists from the backup, form, scraped final, else WSDC's placements; rounds from the form's contest format, else the scrape; tier (WSDC-pointed only) from the winner's points, else the entrant count, else the form's declaration. The three tiers agree almost everywhere (scored = implied on every row with both; the form's declaration differs on 0.8%), so there is one `tier` column. Before 2011 WSDC divisions have no entrant count.

### competition_divisions (`[219]`)

Written by `03_primary/editions/competitions.py`: which competition each results division belongs to. One row per distinct (`event_edition_id`, `source`, `raw_division`, `wsdc_division`) in `primary_results`, with its `competition_id`, `matched_by` `scraped` (the competition built from that scraped division) or `wsdc` (a WSDC record alone: the edition's WSDC-pointed competition for its division), or `fallback` (neither: a stand-in id, none so far). Every results row matches exactly one. 05's `results` and `dancer_entries` take `competition_id` from it, so the matching lives in one place.

### competitions_review

Written to `Data Quality Checks/`. One row per disagreement between sources: `declared tier differs` (the form against the winner's points), `form and backup counts differ`, `scraped entrants differ from WSDC's count` (by more than 2 and 10%). Columns: `check`, `event_edition_id`, `competition`, `role`, `value`, `compared_with`, `detail`.

---

## 03_primary/dancers/

### primary_dancers (`[218]`)

`dancers` until `[219]`; 05's `dancers` adds each dancer's home region. Written by `03_primary/dancers/dancers.py`: one row per person -- every identity in `results` (a WSDC id, `n:<name>`, `ambiguous:<name>`; hidden names left out) and every WSDC id in `wsdc_dancers`, `wsdc_placements` or `judge_identity`. One name per person (WSDC's registered name, else the name their rows use most), other names, WSDC's registry as a snapshot (dominant role, highest level per role, required and allowed level), first/last WSDC placement and appearance, roles, events competed and judged. The columns are documented for the shared copy in `analytical_datasets/dancers/schema.md`. Without the registry (scrape-only) the registry columns are blank.

### dancers_review

Written to `Data Quality Checks/`. `one WSDC id, two registered names`; `name-only identity with a registered dancer's name` (an `n:` key whose name is exactly a registered dancer's: the identity pipeline left them apart, worth a look). Columns: `check`, `identity`, `name`, `detail`.

---

## 03_primary/merge/

Three stages of the merge pipeline (`[49]`/`[72]` — split out of what used to be one file, `Modelling/merge_sources.py`). `constants.py` in this folder holds the small set of things genuinely shared between them (the WSDC division-set constants, and loader helpers) — it writes no CSV of its own.

### normalized_results

Stage 1 output (`normalize_sources.py`): one row per individual competitor per round per source, in one common schema — no cross-source logic applied yet.

| Column | Type | Description |
|---|---|---|
| `event_edition_id` | text | The matched WSDC edition's `"wsdc:<event_id>:<event_date>"` when `event_crosswalk.py` found one (so two platforms' scrapes of the same real event collapse onto the same id), else a per-source `"<source>:<native_event_id>"`. |
| `wsdc_event_id` / `wsdc_event_date` | text / date | The matched WSDC edition's own identifiers, blank if unmatched. `wsdc_event_date` is the 1st of WSDC's event month (WSDC only gives a month). |
| `event` | text | Event name, from the originating source's own results file. |
| `raw_division` | text | The untouched, as-scraped division string. |
| `division` | text | The WSDC-recognized abbreviation (`NEW`/`NOV`/.../`TCH`) ONLY when the division text normalizes to one WSDC actually uses, else blank — never backfilled with raw text, since an unrecognized division is a different kind of thing entirely, not a lesser version of a WSDC one (`[42]`). A hand-verified `DIVISION_OVERRIDES` entry (`dancer_identity.py`, keyed on source + native event id + raw division) takes precedence over the text rule (`[75]`). |
| `is_recognized` | boolean | Whether `division` is non-blank. |
| `round` | text | `"prelim"`, `"quarter"`, `"semi"`, or `"final"` (`[77]`). Rounds are named counting back from the final: the first round is always a prelim, and quarters/semis only exist when the field needs them (final / prelim → final / prelim → semi → final / prelim → quarter → semi → final). Read from each site's own round label (eepro, scoringdance) or round structure (danceconvention); worlddanceregistry only numbers its prelim rounds, so its last numbered round becomes the semi (2+ rounds) and the one before it the quarter (3+). A competition with no prelim at all (per event, division, role) has its earliest round relabeled prelim, counting back from the final (`[80]`). |
| `role` | text | `"leader"` / `"follower"` / `"switch"` (`[48]`) / blank, per-source convention normalized (see each source's own `role` docs above). |
| `total_competitors` (`[61]`) | integer | How many individuals of THIS ROLE competed in this exact round — e.g. `50` leaders vs `62` followers if the field's uneven, not a couple count. Grouped by `(source, event_edition_id, raw_division, round, role)`: within one source's own scrape of one division/round, never across sources (`merge_wsdc.py` never deduplicates prelim/semi rows between platforms), and keyed on `raw_division` rather than the normalized `division`, which would lump unrelated WSDC-unrecognized divisions together under a shared blank. |
| `place` | integer | Placement, per-source convention (see each source's own `place` docs above). |
| `callback` (`[59]`) | text | This row's advancement signal (`"Y"`/`"A1"`/`"A2"`/.../`"N"`/blank), per-source convention normalized (see each source's own `callback`/`result` docs above) — couple-splitting duplicates the source row's single value onto both the leader and follower slot. |
| `identity` | text | A wscid from `dancer_aliases.csv` where resolved, else a provisional `"n:<name-slug>"` -- or `"ambiguous:<name-slug>"` where 2+ registered WSDC dancers share the name and nothing settles which (`[159]`) -- or `"redacted"` for a name the source itself starred out. |
| `raw_name` | text | The original, unnormalized competitor name. |
| `row_info` | text | JSON: how the row's identity, result, role and round were settled (`[133]`/`[145]`) -- `{"identity": {...}, "result": {...}, "role": {...}, "round": {...}}`; `identity` is on every row, the others only where something was inferred or overridden. **identity**: `{"method", "basis", "detail", "alternatives": [{"wscid", "reasons": [{"reason", "detail"}]}]}` -- `method`: `wsdc_record`, `printed_id`, `wsdc_placing`, `same_competition` (`[165]`: an earlier round's row of a name WSDC's record settles in that competition's final), `hidden_finalist`, `loose_end`, the `dancer_aliases` method (`scraped_id`, `placement_triangulation`, `name_match`, `supermajority`, `name_verified`, `loose_end`, `confirmed` -- `[162]`), or `unresolved` / `hidden_name`, or `spelling_variant` (`[140]`), or `name_variant` (`[234]`: a name key folded into the one dancer competing within a year whose name is another spelling of it; `[236]`: a name key whose exact name a WSDC id's own explicit rows carry, a spelling of its registered name, never in the same round; `[237]`: a name key spelling a WSDC dancer's registered name, at the same events but never in the same round, the years, levels, area and role agreeing). `basis`: `explicit_wsdc` (WSDC's record of this result names this id), `explicit_page` (the page printed it on this row), `inferred`, `none`. Alternative `reason`s: `printed_id_differs`, `printed_id_contradicted` (their `detail` names whose id the page printed and why the row shows another or none, `[163]`), `name_check_dropped`, `outvoted`, `contested_name`, `wsdc_record_same_slot`, `scraped_row_same_slot`, `loose_end_skipped`, `page_resolved_id`, `spelling_variant`, `page_name_differs` (`[141]`: the page named this dancer, but its scoresheet's backed dancer was taken). Full definitions: `Data Modelling/03_primary/merge/identity_info.py`. Here: everything from `normalize_sources.py`; `merge_wsdc.py` adds the WSDC side. **result** (`[145]`): `method` (a tie WSDC broke, `[98]`/`[116]`/`[117]`, with `page_place`; a place from WSDC where the page gives none; page and WSDC disagreeing), `tie_break_place` (a tie on the page WSDC breaks -- `place` keeps the page's tie, `[148]`), `next_round` (a dancer called back who isn't in the next round's results -- usually a scratch, `[158]`; not noted when the next round hides at least as many names as are missing), `place_source` (every scraped row with a place: where `scoresheet_place` comes from -- see `results.scoresheet_place`, `[155]`), `page_place` / `page_callback` (danceconvention: the page's place or callback where the round's scoresheet, which `results` shows, differs, `[149]`), `place_range` (danceconvention: a final's tie as the scoresheet prints it, "5-6" -- the couples share 5, `[151]`), `total_competitors_wsdc` (WSDC records more finalists than the page lists; `total_competitors` keeps the page's count, `[148]`), a disqualification noted on the page (`method`, `page_note`: the page's text, `[144]`/`[148]`). **role** (`[145]`): `method` -- how an inferred role was settled: a scoring.dance table matched to its final by ids or names (`[41]`/`[56]`), WSDC role histories (`[118]`), a follower-first table or contest flipped (`[132]`/`[97]`), a Pro-Am contest naming no role (`[90]`-`[94]`). **source** (`[148]`): what the page itself says where `results` shows something else -- `method` (danceconvention: not on the page for this round, carried forward from the round the dancer reached, `[51]`/`[65]`; from the round's scoresheet only, or a name the scoresheet gives where the page hides it, `[121]`; scoring.dance: blurred on the page, `[137]`), `page_name` (the page's name where the row shows another: a scoresheet's dancer, `[141]`; a note stripped, `[144]`), `page_text` (eepro's text before a tier label was stripped, `[138]`), `sheet_text` (danceconvention: the round scoresheet's name(s) where they differ from the page's, which `results` shows, `[149]`). **round** (`[145]`): `method`, `page_label` -- an eepro round from the file name or by default (`[108]`), a worlddanceregistry numbered prelim counted back from the final (`[77]`), a one-round contest made a final (`[130]`), a semi relabelled when there's no prelim (`[77]`/`[80]`, with `page_round`). |
| `partner_identity` / `partner_name` (`[65]`) | text | Whoever `split_couple()` paired this row with (and that name's own resolved identity), straight from the source's own `"X and Y"` text — captured here, not reconstructed later from place/role, so it isn't thrown off by ties or by danceconvention's carried-forward rows (which all share `place=1`). Blank when `split_couple()` never applied at all (a J&J prelim/semi round — randomly re-drawn partners each heat, no fixed pairing on any source — or danceconvention's switch divisions, which never call `split_couple()` in the first place, `[48]`) or when the "partner" would be the same person as the row itself (a data bug, or two people who both carry the source's own identical redaction placeholder). |
| `couple_key` (`[134]`) | text | Shared by the rows one scraped couple entry split into (`<source>:<n>`); blank for a one-dancer row. |
| `proam_side` (`[94]`) | text | Pro-Am rows only: `"amateur"` or `"pro"`. Both partners of a Pro-Am couple get a row, the pro in the opposite role to the amateur. Blank for every non-Pro-Am row and for a Pro-Am row whose side couldn't be told (an unresolved danceconvention couple, a lone name in a scoring.dance prelim naming no role). `total_competitors` counts every row of the role, pros included (`[156]`; it was amateurs only, a pro row carrying its amateurs' count). |
| `judge_marks` | text | Passed through from the source, verbatim. |
| `source` | text | Which of the four platforms this row came from. |
| `source_url` | text | The exact page/URL this row came from. |

### name_variant_merges (`[234]`)

Review list, in `Data Quality Checks/` (CSV): every name key `normalize_sources.merge_name_variants()` folded into another identity -- `name_key`, its `names`, `merged_into` (a WSDC id or a name key) and its `merged_into_names`, `rows`, `years`, and `how` (into a WSDC id; or two name keys, each the other's only match). A key joins the one dancer competing within a year whose name is `dancer_identity.names_alike()`, never one at the same edition, never one dancing the other main role, never where both give different middle names. To undo one, add a line to `confirmed_name_changes.csv`: `scraped_name` the name, `wscid` the `merged_into` value (a name key works too), `decision` `different people`; rerun from `dancer_identity.py`.

### identity_review (`[136]`)

`03_primary/merge/`, written by `calculated_fields.py`: every `results` row whose `row_info.identity` names another id -- the one review list for identities (replaces `dancer_aliases_name_review`, `contested_rows_unresolved` and `loose_end_review`). Sorted by `identity_rows`, most first, so a fix that settles many rows is reviewed first. To settle a name, fill in its `decision` in `confirmed_name_changes.csv` (in the repo, `Data Modelling/Manual Inputs/`, `[166]`; columns `scraped_name`, `wscid`, `wsdc_name`, `decision` = `same person` / `different people`, `note`, plus evidence columns) and rerun from `dancer_identity.py`. `calculated_fields.py` appends every new name/id pair worth a decision there, decision blank (`[143]`): an alternative whose reason asks whether the name is that dancer (`contested_name`, `spelling_variant`, `name_check_dropped`, `page_name_differs`, `loose_end_skipped`, `outvoted`, `printed_id_differs`), a registered wscid, on 2+ rows across 2+ events. Existing lines are never changed; a blank decision does nothing. A `same person` decision for a name nothing else resolved resolves it outright (method `confirmed`, `[162]`).

| Column | Type | Description |
|---|---|---|
| `identity` / `competitor_name` | text | The row's identity and name, as in `results`. |
| `event_edition_id` / `event` / `event_date` | text / text / date | The event. |
| `raw_division` / `wsdc_division` / `round` / `role` / `place` | text | The row. |
| `method` / `basis` | text | How `identity` was chosen (`row_info.identity`). |
| `alternatives` | text | Each other id with its reasons: `<id>: <reason> (<detail>); <reason> ... \| <id>: ...`. |
| `source` / `source_url` | text | Where the row came from. |
| `identity_rows` | integer | Rows of this identity in the list. |

### merged_results

Stage 2 output (`merge_wsdc.py`): every row after cross-source identity-conflict resolution and the WSDC 5th-source merge. `division` is still the abbreviation (or blank) here, not yet translated to a full name — this is an intermediate file, not a final output.

| Column | Type | Description |
|---|---|---|
| `event_edition_id`, `wsdc_event_id`, `wsdc_event_date`, `event`, `raw_division`, `division`, `round`, `role`, `identity`, `raw_name`, `row_info`, `judge_marks`, `source`, `source_url` | as in `normalized_results` | Same as `normalized_results.csv` (`row_info` gains the WSDC side and the `result` section: `basis` becomes `explicit_wsdc` where WSDC's placement joins, WSDC-only rows are `wsdc_record`, and same-slot / loose-end alternatives are added, `[133]`) (`is_recognized` is dropped here — nothing downstream needs it once the WSDC join has already run). |
| `wsdc_division` (`[63]`) | text | `division`'s own WSDC abbreviation translated to its full name (e.g. `"ADV"` → `"Advanced"`), added alongside `division` rather than replacing it — `division` itself stays the abbreviation on purpose, since `calculated_fields.py`'s `competition_bucket` lookup compares on it. Blank wherever `division` is blank (an unrecognized division has no WSDC name to translate to). |
| `partner_identity` / `partner_name` (`[65]`) | text | Same as `normalized_results.csv` when a scraped source captured one. For a row with NO scraped partner at all (most commonly a brand-new WSDC-only row) this file ALSO backfills both from WSDC's own placement records — matching `(wsdc_event_id, wsdc_event_date, division, OPPOSITE role, place)` against the same unambiguous-only WSDC finals index the identity-conflict tiebreak already uses. Still blank when that's not a single, confident answer either (an asymmetric field with no one on the opposite side at that exact place, a genuine tie, or a non-numeric `place` like `"F"` with no specific slot to match against). |
| `proam_side` (`[94]`) | text | Same as `normalized_results.csv`, passed through unchanged; blank on WSDC-only rows. |
| `total_competitors` (`[61]`) | integer | Same as `normalized_results.csv`, passed through unchanged. Blank for a brand-new WSDC-only row appended by the 5th-source merge — no scraped round to count. |
| `place` | text | The scraped place, UNLESS it was blank and WSDC supplied one (numeric or `"F"`) — a scraped row's own numeric place is never overwritten. |
| `wsdc_result` (`[62]`) | text | WSDC's own raw `result` value (`wsdc_placements.csv`'s own column — a number or `"F"`), verbatim, whenever this row matched a WSDC finals record; blank otherwise. Distinct from `place` on purpose: `place` shows whichever side is more specific (an `"F"` vs `11` slot shows `11` in `place`), so this is the only column that always shows literally what WSDC itself recorded. Carried into `results` as `wsdc_place` (`[153]`; it was kept here only, `[88]`). |
| `callback` (`[59]`) | text | Same as `normalized_results.csv`, passed through unchanged. Blank for a brand-new WSDC-only row appended by the 5th-source merge — WSDC's own placement records carry no per-round advancement concept, only a final standing. |
| `points` | integer | From WSDC only (blank when `result_from_wsdc` is false) — there is no scraped equivalent. |
| `result_from_wsdc` | boolean | Whether this row's data includes a WSDC placement. |
| `result_from_other_source` | boolean | Whether this row's data includes a scraped source. Exactly one of `result_from_wsdc`/`result_from_other_source` is false for a WSDC-only or scraped-only row; both are true where they overlap. |

### merge_conflicts

Cases dropped from `merged_results.csv` rather than guessed: two sources disagree on who was in a finals slot with no WSDC record to settle it (`conflict_type="identity"`), or WSDC and a scraped source both gave a specific, different numeric place (`conflict_type="place"`). Two different shapes share this file — each leaves the other shape's columns blank.

| Column | Type | Description |
|---|---|---|
| `conflict_type` | text | `"identity"` or `"place"`. |
| `event_edition_id`, `wsdc_event_id`, `event_date` | text, text, date | Same meaning as `merged_results.csv`. |
| `raw_division` | text | The untouched source text — for an identity conflict (multiple disagreeing sources), every distinct value among them, pipe-joined. |
| `wsdc_division` | text | WSDC's full division name, translated at write time (unlike `merged_results.csv`, this file is terminal — nothing downstream reads it). |
| `role`, `place` | text, integer | The contested slot. |
| `identities` | list of text | *(identity conflicts only)* Every distinct `identity` that claimed this slot. |
| `sources` | list of text | *(identity conflicts only)* Every source that disagreed. |
| `raw_names` | list of text | *(identity conflicts only)* Every distinct raw competitor name involved. |
| `wsdc_id` | text | *(place conflicts only)* The dancer's WSDC id. |
| `competitor_name` | text | *(place conflicts only)* The dancer's raw name. |
| `wsdc_place` | integer | *(place conflicts only)* WSDC's own numeric place. |
| `other_place` | integer | *(place conflicts only)* The scraped source's numeric place. |
| `other_source` / `other_source_url` | text | *(place conflicts only)* Which scraped source disagreed, and its URL. |

### primary_results

`results` until `[219]`; 05's `results` is this table plus `competition_id`. The merge's final table (stage 3, `calculated_fields.py`; `[72]`, renamed from `competitions` in `[83]`). One row per competitor per round, every `merged_results` row, with columns renamed and reordered for readers, `division` dropped once it has decided `competition_bucket` (`wsdc_division` carries the division), and `event_edition_name` / `event_edition_date` taken from `event_editions` (`[194]`).

| Column | Type | Description |
|---|---|---|
| `event_edition_id` | text | One time an event ran: `wsdc:<id>:<Month YYYY>` when matched to a WSDC edition, else `<source>:<native id>`. |
| `wsdc_event_id` | text | The matched WSDC event's id; blank for an event never matched to WSDC. |
| `event_edition_date` (`[83]`/`[194]`) | date | The edition's start date, from `event_editions.start_date`: WSDC's backup where it has day dates, else the scraped page's, else the 1st of WSDC's month. Events crossing New Year start in December, so their date falls in the year before WSDC's month. Blank only for an edition with neither (currently Bama Jamma 2024, worlddanceregistry). |
| `event_edition_name` (`[114]`/`[194]`) | text | One name per edition, on every row of it, from `event_editions.event_edition_name`: WSDC's own name for that edition (status notes like "(Unconfirmed)" removed), else the name most of its scraped rows carry. Each row's own source name is still `event` in `merged_results`. |
| `raw_division` | text | The untouched division text from the source page; blank on WSDC-only rows. |
| `wsdc_division` (`[63]`) | text | WSDC's own division name (`"Novice"`, `"All-Stars"`, ...) when the division is one WSDC recognizes, else blank. |
| `round` | text | `prelim`, `quarter`, `semi` or `final` (`[77]`/`[80]`). |
| `role` | text | `leader`, `follower` or `switch`. |
| `total_competitors` | integer | Rows of this role in this exact round (`[61]`; rows, Pro-Am pros included, since `[156]` -- it was distinct amateurs); blank on WSDC-only rows -- except in a WSDC-pointed final whose scraped page lists fewer finalists than WSDC records, where every row of that final (scraped and WSDC-only) carries WSDC's count (`[119]`). |
| `scoresheet_place` (`[153]`/`[157]`) | text | The scraped source's place: a danceconvention final's from its round scoresheet (a tie as printed, `"5-6"`: the couples share 5), else the results page's. **Not always printed by the source** -- about half are the pipeline's own: `row_info.result.place_source` says which on every row: `results page`, `scoresheet`, `ranked from the page's scores` (`[43]`/`[44]`) (scoring.dance's prelim/semi places, eepro's cut dancers, worlddanceregistry's prelims -- standard competition ranks from the page's score totals), or `ranked from the scoresheet's Sum` / `score` / `marks` (`[164]`) (danceconvention prelims/semis: every dancer, callbacks included, ranked from the round's scoresheet). Blank where the source gives none, including WSDC-only rows (their place is `wsdc_place`). |
| `wsdc_place` (`[153]`) | text | WSDC's record of this placing (`merged_results.wsdc_result`): a number, or `"F"` (finalist, unranked); WSDC's number is its points placing, which can skip ineligible dancers. Blank where WSDC records none (every prelim/semi, and finals WSDC doesn't point). Kept beside `place` so the two can be compared (`[153]`/`[155]`). |
| `callback` (`[59]`) | text | Advancement signal for non-final rounds (`Y`/`A1`../`N`); blank for finals. |
| `points` | integer | WSDC points for this placement; blank unless WSDC recorded one. |
| `identity` | text | A WSDC id; a provisional `n:<name>` for a scraped name not matched to WSDC; `ambiguous:<name>` for a name 2+ registered WSDC dancers share, where nothing settles which one the row is -- the candidates are the row's `row_info.identity.alternatives` (`contested_name`), `method` `ambiguous` (`[159]`); or `redacted` for a name hidden at source (danceconvention's placeholder, worlddanceregistry's `***`, eepro's blank names) -- one shared value, never one person. |
| `competitor_name` | text | The competitor's name as the source gives it (WSDC-only rows: WSDC's name). |
| `row_info` | text | JSON: how the row's identity, result, role and round were settled (`[133]`/`[145]`) -- `{"identity": {...}, "result": {...}, "role": {...}, "round": {...}}`; `identity` is on every row, the others only where something was inferred or overridden. **identity**: `{"method", "basis", "detail", "alternatives": [{"wscid", "reasons": [{"reason", "detail"}]}]}` -- `method`: `wsdc_record`, `printed_id`, `wsdc_placing`, `same_competition` (`[165]`: an earlier round's row of a name WSDC's record settles in that competition's final), `hidden_finalist`, `loose_end`, the `dancer_aliases` method (`scraped_id`, `placement_triangulation`, `name_match`, `supermajority`, `name_verified`, `loose_end`, `confirmed` -- `[162]`), or `unresolved` / `hidden_name`, or `spelling_variant` (`[140]`), or `name_variant` (`[234]`: a name key folded into the one dancer competing within a year whose name is another spelling of it; `[236]`: a name key whose exact name a WSDC id's own explicit rows carry, a spelling of its registered name, never in the same round; `[237]`: a name key spelling a WSDC dancer's registered name, at the same events but never in the same round, the years, levels, area and role agreeing). `basis`: `explicit_wsdc` (WSDC's record of this result names this id), `explicit_page` (the page printed it on this row), `inferred`, `none`. Alternative `reason`s: `printed_id_differs`, `printed_id_contradicted` (their `detail` names whose id the page printed and why the row shows another or none, `[163]`), `name_check_dropped`, `outvoted`, `contested_name`, `wsdc_record_same_slot`, `scraped_row_same_slot`, `loose_end_skipped`, `page_resolved_id`, `spelling_variant`, `page_name_differs` (`[141]`: the page named this dancer, but its scoresheet's backed dancer was taken). Full definitions: `Data Modelling/03_primary/merge/identity_info.py`. **result** (`[145]`): `method` (a tie WSDC broke, `[98]`/`[116]`/`[117]`, with `page_place`; a place from WSDC where the page gives none; page and WSDC disagreeing), `tie_break_place` (a tie on the page WSDC breaks -- `place` keeps the page's tie, `[148]`), `next_round` (a dancer called back who isn't in the next round's results -- usually a scratch, `[158]`; not noted when the next round hides at least as many names as are missing), `place_source` (every scraped row with a place: where `scoresheet_place` comes from -- see `results.scoresheet_place`, `[155]`), `page_place` / `page_callback` (danceconvention: the page's place or callback where the round's scoresheet, which `results` shows, differs, `[149]`), `place_range` (danceconvention: a final's tie as the scoresheet prints it, "5-6" -- the couples share 5, `[151]`), `total_competitors_wsdc` (WSDC records more finalists than the page lists; `total_competitors` keeps the page's count, `[148]`), a disqualification noted on the page (`method`, `page_note`: the page's text, `[144]`/`[148]`). **role** (`[145]`): `method` -- how an inferred role was settled: a scoring.dance table matched to its final by ids or names (`[41]`/`[56]`), WSDC role histories (`[118]`), a follower-first table or contest flipped (`[132]`/`[97]`), a Pro-Am contest naming no role (`[90]`-`[94]`). **source** (`[148]`): what the page itself says where `results` shows something else -- `method` (danceconvention: not on the page for this round, carried forward from the round the dancer reached, `[51]`/`[65]`; from the round's scoresheet only, or a name the scoresheet gives where the page hides it, `[121]`; scoring.dance: blurred on the page, `[137]`), `page_name` (the page's name where the row shows another: a scoresheet's dancer, `[141]`; a note stripped, `[144]`), `page_text` (eepro's text before a tier label was stripped, `[138]`), `sheet_text` (danceconvention: the round scoresheet's name(s) where they differ from the page's, which `results` shows, `[149]`). **round** (`[145]`): `method`, `page_label` -- an eepro round from the file name or by default (`[108]`), a worlddanceregistry numbered prelim counted back from the final (`[77]`), a one-round contest made a final (`[130]`), a semi relabelled when there's no prelim (`[77]`/`[80]`, with `page_round`). |
| `couple_key` (`[134]`) | text | Shared by the two rows of one couple entry -- a scraped couple's split, or a WSDC-only leader and follower WSDC places together. The partner is the other row with this key; its `identity` is the partner's identity (`partner_identity` was dropped from `results` in `[134]`: resolved separately from the partner's own row, it disagreed with it on 142 rows). Blank when the row has no partner. The partner is the other row with this key -- `results` carries no partner name or id of its own (`[157]`: `partner_name` dropped; it could go stale, e.g. still "******* *******" after the partner's own row was named from a scoresheet). |
| `proam_side` (`[94]`) | text | Pro-Am only: `"amateur"` or `"pro"` (the pro keeps a row too, in the opposite role); blank otherwise or when unknown. Filter to `"amateur"` for competitor analyses. |
| `judge_marks` | text | JSON object of `{judge: mark}` where the source carries them. |
| `judge_wsdc_ids` (`[207]`) | text | JSON object of `{judge, as in judge_marks: WSDC id}` for the judges matched (`judge_identity`); blank when none is. |
| `source` / `source_url` | text | The scraped platform and page this row came from; blank on WSDC-only rows. |
| `result_from_wsdc` / `result_from_other_source` | boolean | Whether this row's data includes a WSDC placement / a scraped source; both true where they overlap. |
| `competition_bucket` (`[39]`/`[72]`) | text | Which of four confirmed-WSDC-evidence categories this row's competition falls into — never decided by division-text guessing alone. See values below. Computed from `wsdc_index` (same source `merge_wsdc.py`'s own identity-conflict resolution uses) independently of which rows happened to join or end up WSDC-only, so a prelim row or an unresolved identity still gets the right bucket by way of any other record in the same (WSDC event, division) competition that does. |

`competition_bucket` values:

- **`wsdc_pointed_leveled`** — WSDC-matched event, WSDC has a confirmed placement for this competition, and it's one of the six point-ladder divisions (Newcomer → Champion). Can have rows in `merge_conflicts.csv`.
- **`wsdc_pointed_other`** — same as above, but for WSDC's other real, tracked-but-not-laddered divisions (Masters, Sophisticated, Invitational, Juniors, Professional, Teacher). Same treatment, same conflicts file.
- **`wsdc_event_other`** — WSDC-matched event, but THIS competition has no WSDC placement evidence at all (Strictly, Routine, Pro-Am, Switch, ...). Scraped data only, no WSDC join attempted, never produces conflicts.
- **`non_wsdc_event`** — the event itself never crosswalk-matched to a WSDC edition at all. Scraped data only, same as above.

---

## 04_feature/progression/ (`[171]`)

Tables derived from the data above for analysis. Code: `Data Modelling/04_feature/`.

### level_spells

One row per dancer, role and point-ladder level (Newcomer → Champions): the dancer's time at that level. Built from WSDC's own records (`wsdc_placements`, West Coast Swing only), so it covers every dancer back to the 1990s, independent of scrape coverage; `results` only extends how long we watched a dancer. A dancer who only ever had 0-point records at a level gets no row there. Used by `Analysis/Todd's Scratch/Division Progression.ipynb`.

| Column | Type | Description |
|---|---|---|
| `wscid` | text | The dancer's WSDC id. |
| `role` | text | `leader` or `follower` -- each role is its own ladder. |
| `level` | text | WSDC's abbreviation: `NEW`, `NOV`, `INT`, `ADV`, `ALS`, `CHMP` (`wsdc_rules.LEVELS`). |
| `first_point_date` | date | The spell's start: the dancer's first WSDC record with points at this level in this role (a month -- the 1st). |
| `entered_from` | text | The highest level below with a record before the start; blank = their first level in this role. |
| `came_down` | boolean | They already had a record ABOVE this level before the start (an All-Star moved back to Advanced, or a dancer who danced up and returned). Exclude from progression analysis. |
| `advanced` | boolean | They have a record at any higher level on or after the start. |
| `advanced_to` / `advanced_date` | text / date | That first higher record's level (skipping one counts) and month. Blank when not advanced. |
| `censored_at` | date | Not advanced: the later of `last_seen_wsdc` and `last_seen_scraped` -- the last time we could have seen them move up. Blank when advanced. |
| `months` | integer | Whole months from `first_point_date` to `advanced_date`, or to `censored_at`. 0 = the same month. |
| `pointed_results` / `points` | integer | Records with points at the level, and their points, from the start up to and including the month they moved up (all of them, if not advanced). WSDC keeps a few duplicate records of one dancer at one edition; they count as recorded. |
| `points_all_time` | integer | Every point at the level, including after moving up or back down. |
| `last_result_date` | date | The last record at the level within the spell. |
| `last_seen_wsdc` | date | The dancer's last WSDC record in this role, any division. |
| `last_seen_scraped` | date | Their last scraped round in this role (prelims included, any division); blank if never scraped. |
| `rule_period` / `rule_allowed` / `rule_required` / `rule_window_months` | text / integer | `wsdc_rules.advancement_rule(level, first_point_date)`: the rule in force when the spell started (blank: no rule then, or set by each event). Before 2015 `rule_allowed` was a recommended or minimum stay, not a cap (`wsdc_rules` `advisory`). |
| `rule_changed_during` | boolean | That rule ended before the spell did (moved up or censored). |
| `data_end` | date | The latest WSDC record month: the data's horizon. |
| `allowed_date` | date | The first month the dancer's points at the level reached the allowed mark of the rule then in force (the required mark where there's no allowed one), checked at every month they earned points there and at every later rule change; points all-time, or within 36 active months where the rule has a window. Over all their records at the level, so it can fall after `advanced_date`. Blank for Champions (its marks are for entering it) and where never reached (`[218]`). |
| `allowed_by` | text | `points` or `rule_change`: a rule change counts the points held before its month, and wins a tie (the dancer was already over the mark). |
| `allowed_mark` / `allowed_advisory` | integer / boolean | The mark reached; it was a recommendation, not a cap (most levels before 2015). |
| `required_date` / `required_by` | date / text | The same for the required mark (not the 2023 rules' "1 point one level up", which is the move itself). |

### dancer_entries (`[218]`)

One row per dancer, role and competition entered at an edition (`results` joined to `competitions`; hidden names left out). `furthest_round`, `reached_final`, `final_place` (the scoresheet's, else WSDC's), `wsdc_place`, `points` (WSDC's; they sum to `results`' total), `in_wsdc`, `scraped` (the dancer is on a scraped page), `division_scraped` (the competition was scraped in this role: filter on it to count entries, as an unscraped division shows only WSDC's finalists), `division_scraped_complete`, `entrants`, `tier`. On the ladder, for WSDC ids: `points_at_level_before` (WSDC points at the level from editions with an earlier date), `points_36_months_before` (the same in 36 active months, the April 2020 - June 2021 pause excluded), `next_level_points_before`, the rule in force on the entry's date (`rule_period`, `rule_allowed`, `rule_required`, `rule_window_months`, `rule_advisory`), `points_counted` (window or all-time, as the rule says), `allowed_to_move` / `required_to_move` going in (the required mark, or the rule's next-level points), `allowed_after_entry` (with the entry's own points: the last entry before a move says whether they held the points when they moved). Champions has no move-up flags.

### competition_eligibility (`[219]`)

Written by `04_feature/competition_eligibility.py` (after `dancer_entries.py`): one row per competition per role, who was in the field on the point ladder, from `dancer_entries`. 05's `competitions` joins it on.

| Column | Type | Description |
|---|---|---|
| `competition_id` / `role` | text | As in `competitions`. |
| `ladder_entrants` | integer | Entrants with a WSDC id at a ladder level below Champions (Newcomer to All-Stars, the levels with move-up marks). Blank for a competition with none (Champions, Strictly, Pro-Am, ...). Name-only dancers aren't counted: they have no WSDC points. |
| `entrants_allowed_to_move` / `entrants_required_to_move` | integer | Of them, how many were allowed / required to move up going in (`dancer_entries.allowed_to_move` / `required_to_move`). |
| `winner_identity` | text | 1st in the final (`dancer_entries.final_place = 1`); blank if no one, or a tie for 1st. |
| `winner_allowed_to_move` / `winner_required_to_move` | boolean | The winner's, going in; blank for a winner off the ladder or without a WSDC id. |
| `winner_points_at_level_before` / `winner_points_counted` | integer | The winner's points at the level going in, all-time and as the rule counts them (`dancer_entries`). |

### division_fields (`[173]`, `[213]`)

One row per WSDC-pointed leveled division (Newcomer → Champions) at an event edition, per role: how many entered, how many reached the final and earned points, and the points handed out. Built from `competitions` and `wsdc_placements`. Since `[213]` every division WSDC recorded is here, scraped or not, with WSDC's own entrant count (every division from 2011); before, only scraped divisions were, with our scraped counts. Used by `Analysis/Todd's Scratch/Division Progression.ipynb`, `Entrants Per Division.ipynb`, `Promotion Rates.ipynb` and `Points System Proposals.ipynb`.

| Column | Type | Description |
|---|---|---|
| `event_edition_id` / `wsdc_event_id` / `event_edition_name` / `event_edition_date` | text / text / text / date | The edition, as in `results`. |
| `wsdc_division` / `role` | text | The division (`Novice`, ...) and `leader` / `follower`. |
| `scraped_rounds` | integer | Rounds of this division we scraped, in this role (0: not scraped). |
| `entrants` | integer | WSDC's count of entrants in the role (its backup, else its results form); else the scraped page's largest round. Blank before 2011 for a division we never scraped. |
| `entrants_wsdc` | boolean | `entrants` is WSDC's own count. |
| `entrants_scraped` | integer | The scraped page's largest round (distinct dancers); blank if not scraped. |
| `scraped_complete` | boolean | Scraped, and within 2 entrants (or 10%) of WSDC's count: the scrape holds the whole field, so every entrant can be ranked from it. Analyses that rank entrants filter on this. |
| `finalists` | integer | Couples in the final: WSDC's count, else the scraped final, else WSDC's placements. |
| `pointed` / `points` | integer | Finalists WSDC recorded with points, and their total. |
| `winner_points` | integer | WSDC's points for 1st place. |
| `tier_wsdc` | integer | `wsdc_rules.tier_from_winner()`: the tier WSDC scored the division in, read from the winner's points. |
| `tier_entrants` | integer | `wsdc_rules.tier_for(entrants)`: the tier the entrant count implies (was `tier_scraped`). Tiers counted couples (the smaller role) until 2011. |
| `usable` | boolean | WSDC's own count, its tier matching the winner's, from 2009. 99% of divisions since 2018. (Before `[213]`: a scraped count in WSDC's tier.) |
| `table_points` | integer | `wsdc_rules.division_points(entrants, finalists)`: the total the table in force hands out for that size of division and final. |

## 04_feature/regions/ (`[219]`)

WCS regions (North America, Europe, Asia-Pacific, Russia) and sub-regions (US Northeast, Canada, Nordic & Baltic, ...), found from where the same dancers go: `04_feature/regions.py` (after `dancer_entries.py`). How they're found and tested: `Analysis/Todd's Scratch/Region Determination.ipynb`; travel between them: `Regional Trends.ipynb`. Names come from `Manual Inputs/subregion_names.csv`.

### subregion_map

One row per WSDC event series (`event_series_id`). Series held in the map's window (`map_from`-`map_to`, pinned: 2022-2026) with 30+ dancers are grouped by their crowd: the cosine similarity of their dancer lists, each dancer weighted by ln(series / series they went to), clustered (average linkage) and cut twice -- regions at distance 0.97, sub-regions at 0.905, a sub-region of fewer than 5 series joining the one in its region it shares most dancers with. No location goes in. Other series are placed by their place (US state, else country), else the nearest grouped series within 800 km (one in the same country first). Columns: `event_series_id`, `series_name`, `place` (where it's held now: a US state code, else the country), `country`, `latitude` / `longitude`, `region`, `subregion`, `placed_by` (`crowd` / `place` / `nearest`; blank: unplaced), `dancers` (distinct dancers in the window, crowd-placed series), `map_from` / `map_to`.

### event_edition_regions

One row per WSDC event edition: its own region and sub-region, so an event that moved is placed where it was each year. In order: `map` (in the map's window, a crowd-grouped series: the series' sub-region); `vote` (its entrants' entries at other series in the 24 months before it vote among the sub-regions -- each entrant's vote divided by the other series they went to, each sub-region's total by the square root of its share of all votes -- taken with 10+ voters and half the votes); `previous_edition` (its previous edition's, if held in the same place); `vote` again with 10+ voters and any share; `place`; `series`. Columns: `event_edition_id`, `event_series_id`, `start_date`, `place`, `region`, `subregion`, `assigned_by`, `vote_subregion` (the vote's winner, taken or not), `vote_share`, `voters`.

### dancer_reported_locations

Where dancers say they live (`[229]`): danceconvention's reported hometowns (`dc_dancer_locations`) matched to dancers and placed with GeoNames' populated places. One row per dancer, edition and place; every report is kept, so moves show. Personal data: city level, kept out of shared outputs.

| Column | Type | Description |
|---|---|---|
| `identity` | text | The dancer, as in `results`: the identity the results give that name at the same event. |
| `event_edition_id` | text | The edition the report comes from. |
| `event_date` | date | Its date. |
| `city` | text | GeoNames' name for the place (`"Moscow"` for "Moskva"); blank when only a state was given; the text as typed when it couldn't be placed. |
| `state` | text | State, province or region (`"Texas"`, `"New South Wales"`). |
| `country` | text | Two-letter country code: as given, except a list's unchosen first entry (Afghanistan) or no valid code. |
| `latitude`, `longitude` | float | The place's point; blank when not placed or only a state. |
| `geonames_id` | text | The GeoNames place. |
| `place_method` | text | `region` (the place in the state the text names), `largest` (the most populous of that name in the country), `region_only`, `close` (a misspelt town of 20,000+), `country_fixed`, `unplaced`. |
| `name_match` | text | `page` (the name's one identity at the event), `page_id` (one WSDC id; the rest unlinked rows of the same name), `page_close` (a very close spelling, e.g. a Cyrillic letter typed in a Latin name). |
| `reported_city_state`, `reported_country` | text | As the dancer typed them. |
| `n_own_entries`, `n_partner_entries` | integer | As in `dc_dancer_locations`. |

### dancer_reported_homes

One row per dancer in `dancer_reported_locations` (`[230]`), joined onto `dancers`. Private (`catalog.PRIVATE_COLUMNS`): not exported.

| Column | Type | Description |
|---|---|---|
| `identity` | text | The dancer. |
| `reported_home_city`, `reported_home_state`, `reported_home_country` | text | The place of their latest spell (city blank when only a state was given). |
| `reported_locations` | text (JSON) | Every spell, oldest first. A spell is a run of consecutive editions reporting the same place: `{city, state, country, latitude, longitude, first_seen, last_seen, reported_as: [the spellings typed], events: [{event_edition_id, date, own_entries, partner_entries, also_reported?}]}`. Where one edition gives two places, the one the dancer entered more themselves (then more in all) is the edition's place; the other is kept on the event as `also_reported`. A one-event spell between two of the same place is usually the event's city typed as home, kept as reported. |

### dancer_reported_locations_review

Reports left out, and places worth a look: `issue` is `name: several dancers` (two WSDC ids, or an `ambiguous:` identity, carry the name at that event), `name: not in the event's results`, `place: not found`, or `place: country changed to XX`. Columns: `issue`, `event`, `event_date`, `name`, `city_state`, `country`, `candidates` (the identities).

### dancer_regions

One row per dancer with an entry (`identity`). `home_region` / `home_subregion`: the sub-region of most of their entries over all their years (ties: the most recent), from `event_edition_regions` (`[231]`); `home_share` (the share of their entries there), `entries` (their entries with a sub-region). Entries are editions they competed at: in the results, or on the results form's competitor list (`edition_competitors`, `[232]`); each edition's vote counts the lists too. Homes follow the editions' sub-regions -- where a dancer's events' crowds belong, usually but not always where the events are (SwingCouver's Vancouver editions vote US West).

### subregion_map_review

Written to `Data Quality Checks/`. `a group no name fits`, `two groups take one name` (add a row to `Manual Inputs/subregion_names.csv`), `sub-region changed since the last run` (a series that moved between runs: expected only after the window changes). Columns: `check`, `event_series_id`, `series_name`, `detail`.

## 04_feature/edition_competitors/ (`[225]`)

`04_feature/edition_competitors.py` (after `dancers.py`): every competitor at every edition, from the results and the results forms' competitor lists. For editions whose results are WSDC's alone (finalists), the lists give the rest of the field: the median such edition goes from 70 known competitors to about 175.

### edition_competitors

One row per edition and competitor (`event_edition_id`, `identity`). A form's name takes the identity the results use, by the first rule that applies: `id_given` (the printed WSDC id, when its registry name agrees: close, same surname and initial, same first name, or a surname inside a hyphenated one); `edition` (a dancer in the edition's own results with the same name, word order, accents and bracketed nicknames ignored); `edition_close` (difflib >= 0.9 and clearly the closest); `alias` (`dancer_aliases`); `registry_name` (exactly one WSDC registration); `registry_ambiguous` (2+ registrations share the name, or the results hold it as ambiguous, and nothing here settles which: the results' `ambiguous:<name>`, [235]); `results_name` (the identity 90%+ of the results' rows with that name carry); `nearby_name` (exactly one dancer competing elsewhere within a year of the edition, not at it, with the same surname and a first name that is the same, a short form, a listed nickname or a spelling variant, middle names ignored; or the same first name and a near-identical surname: [233]); `series_name` (exactly one dancer at the event's other editions, not this one, whose name fits that way -- a full name's `series_initial`, [235]); else `unmatched`, `n:<name>` as the results write it (a one-word name kept to its edition, `n:<name>@<edition>`, [235]). Before matching ([235]): a couple on one line ("Sepp & Heidi") is two names; a square-bracketed country tag ("[HU]") goes; a team or a division's label caught in the list ("All-European Avalanche", "Country Swing (Leader)", "... with") is left out. Initials forms use only `id_given`, `edition_initial` (one dancer in the edition's results with that initial and surname) `series_initial` (none there, and exactly one at the event's other years) and `nearby_initial` (exactly one competing elsewhere within a year, [233]); first-names-only forms only `id_given`; on both, a name nothing matches is kept to the edition (`n:<name>@<edition>`, initials since [235]): every "A Davis" isn't one person. Then, within each edition, a form name still unmatched and a Jack & Jill competitor the form doesn't list are one row when their names fit each other and nobody else (nickname, hyphen, initial: `edition_pair`); an unmatched form name that fits several such competitors is one of them, already counted, and its row goes. A form's printed id against a different results id is listed in `edition_competitors_review` (one dancer registered twice?), not merged. Where an edition has both full scraped lists and a full-names form, 99.9% of its Jack & Jill competitors are on the form and nearly every form name is matched. Many forms list every competitor at the event, not only Jack & Jill entrants ([233]): `in_form_list` without `in_jj_results` can be a Strictly or routine entrant.

| Column | Type | Description |
|---|---|---|
| `event_edition_id` / `identity` | text | The edition and the competitor, as in `results`. |
| `competitor_name` | text | WSDC's name for the dancer, else the results' or the form's. |
| `in_results` | boolean | Has any result at the edition. |
| `in_jj_results` | boolean | Has a WSDC Jack & Jill result there (`competition_bucket` `wsdc_pointed_leveled` / `wsdc_pointed_other`): what the form's list covers. |
| `in_form_list` | boolean | On the edition's results form list. |
| `form_match` | text | How the form's name was matched (above); blank when not on the form. |
| `form_name` / `wsdc_id_given` | text | The form's name and printed id. |

### edition_competitor_lists

One row per edition: `form_name_style` (blank: no form list), `results_coverage` (the share of WSDC's own entrant counts, per WSDC Jack & Jill division and role, the results hold; blank where WSDC gives none), `attendance_grade` -- `A` the results hold the field (coverage 90%+, or scraped where there are no counts), else the form's list makes it whole: `B` full names, `C` initials (identities only where matched), `D` first names (counts only); `E` neither, leave out of attendance. A partial scrape (worlddanceregistry's, at some editions) isn't an A. Then `competitors` (both sources), `in_results`, `in_jj_results`, `in_form_list`, `form_only` (on the form, not in the results), `jj_results_not_on_form`, `form_unmatched`. Use it to pick editions whose lists are complete. 05's `event_editions` carries `competitors` and `attendance_grade` ([235]).

### dancer_list_events (`[235]`)

One row per person on a form's list at an edition where they have no result: `identity`, `name` (the name the lists give them most), `list_events` (those editions), `first_list_date`, `last_list_date`. Edition-scoped keys (`@`), `ambiguous:` and `redacted` left out. 05's `dancers` counts these editions in `events` and first/last seen, and adds the people with no result anywhere.

---

## 05_model_input/analytical/ (`[219]`)

The tables people use: each 03 table with its 04 features joined on, under the plain name (`05_model_input/model_input.py`). The notebooks, the lookup app and the export read these; the pipeline's own stages read the `primary_` tables. Each keeps its primary table's rows and columns in the same order, with the new columns at the end; a row with nothing to join gets blanks -- except `dancers`, which then adds the people only a competitor list names ([235]).

| Table | Is | Adds |
|---|---|---|
| `event_editions` | `primary_event_editions` | `region`, `subregion` (`event_edition_regions`), and `assigned_by` into `row_info` as `row_info.subregion.source` (how a value was settled goes in `row_info`, [221]). Blank for editions outside WSDC. `competitors`, `attendance_grade` (`edition_competitor_lists`, [235]): the whole field, results and list together, and how complete it is. |
| `dancers` | `primary_dancers` | `home_region`, `home_subregion` (`dancer_regions`), blank for a dancer with no entry; `reported_home_city`, `reported_home_state`, `reported_home_country`, `reported_locations` (`dancer_reported_homes`, `[230]`), blank for a dancer danceconvention never listed. The reported columns are private (`catalog.PRIVATE_COLUMNS`): the export leaves them out, so the shared Dancers folder and the lookup app don't have them. From `dancer_list_events` ([235]): `events`, `first_seen_date` and `last_seen_date` count the editions only a competitor list places someone at (`row_info.identity_methods.competitor_list`: how many), and each person a list names with no result anywhere is a row of their own -- `identity_type` `name_only`, a name, events, dates and home region; `row_info.name.source` `results_form_competitor_list`. |
| `results` | `primary_results` | `competition_id` (`competition_divisions`): the competition each row belongs to, as in `competitions`. |
| `results_form_competitor_lists` | `edition_competitors` | Its rows with `in_form_list` ([235]): every name on a WSDC results form's competitor list, matched to a dancer -- `event_edition_id`, `identity`, `competitor_name`, `form_name`, `wsdc_id_given`, `form_match`, `in_results`, `in_jj_results`. Exported as its own folder, Results Form Competitor Lists. |
| `competitions` | `primary_competitions` | `competition_eligibility`'s columns: `ladder_entrants`, `entrants_allowed_to_move`, `entrants_required_to_move`, `winner_identity`, `winner_allowed_to_move`, `winner_required_to_move`, `winner_points_at_level_before`, `winner_points_counted`. |

---

## analytical_datasets/competition_results/ (`[191]`)

### export_losses

Written by `export.py` to `Data Quality Checks/analytical_datasets_competition_results_export_losses.csv`, only when the new export would lose something the shared Drive's copy of `results` has (the file is removed when the check passes). While it lists anything, the upload is refused, unless run with `--allow-shrink`.

| Column | Type | Description |
|---|---|---|
| `check` | text | `missing_event` (every page of a scraped event, or a WSDC-only edition, is gone), `missing_pages` (some of an event's pages are gone), `fewer_rows` (a source's rows in a year fell by more than 1% and 50 rows), `fewer_wsdc_ids` (distinct WSDC ids fell by more than 1%). |
| `source` | text | The source, `wsdc` for WSDC-only rows. |
| `year` | integer | `fewer_rows` only: the year of `event_edition_date`. |
| `event_edition_id` / `event_edition_name` / `event_edition_date` | text / text / date | The event, as in the Drive's copy. |
| `source_url` | text | The (first) missing page. |
| `detail` | text | e.g. `2 of 7 pages`. |
| `on_drive` | integer | Rows (or, for `fewer_wsdc_ids`, ids) in the Drive's copy that the new export lacks; for `fewer_rows`, the Drive copy's rows. |
| `in_new_export` | integer | The new export's count (0 for missing pages and events). |

## 04_feature/judging/ (`[210]`)

### judge_alignment

Written by `04_feature/judge_alignment.py`: how closely each judge's marks in a round agree with the **rest** of the panel's. One row per judge per panel (a role's competitors in a Jack & Jill round; a couple, counted once, where both partners' rows carry the same marks). For every pair of competitors, did the judge put them in the same order as the mean of the *other* judges' marks? Pairs the judge marked equal, or the others' consensus has level, are left out. Callback marks count Y 10, A1 4.5, A2 4.3, A3 4.2, N 0; ranks and scores are turned so better is higher, by which way round lines them up with the actual placings. Scored where at least 3 judges each have usable marks on at least 4 competitors (about 94% of panels with marks). It measures agreement with colleagues, not correctness.

| Column | Type | Description |
|---|---|---|
| `event_edition_id`, `source`, `division`, `wsdc_division`, `round` | text | The round, as in `results` (`division` is `raw_division`). |
| `panel` | text | `leader` / `follower` (a Jack & Jill round), or `couple`. |
| `judge_name` | text | As in `results.judge_marks`. |
| `judge_wsdc_id` | text | From `results.judge_wsdc_ids`; blank where not matched. Every judge is scored, so each consensus is complete. |
| `mark_type` | text | `callback` (Y/A1-A3/N), `rank` or `score`. |
| `judges` | integer | Judges scored in the panel. |
| `competitors` | integer | Competitors the judge gave a usable mark. |
| `pairs` | integer | Pairs both the judge and the others' consensus put in an order. |
| `agreed` | integer | Of those, ordered the same way. |
| `alignment` | float | `agreed / pairs`: 0.5 a coin toss, 1.0 complete agreement. |
| `panel_alignment` | float | The mean `alignment` of the panel's other judges. |
| `relative` | float | `alignment - panel_alignment`: above 0, closer to the consensus than colleagues in the same round. |
| `method_version` | text | Bumped when the method changes. |

## 04_feature/participation/ (`[193]`)

### competitor_counts

Written by `04_feature/competitor_counts.py`: the estimated number of unique competitors in WSDC's ladder Jack & Jill divisions (Newcomer to Champions) each calendar year. Slices overlap -- a dancer who leads and follows counts once overall and once in each role, and a dancer in two divisions counts in both -- so **rows don't add up**: the role rows sum to more than the overall row, and so on. Estimate = WSDC's pointed dancers (complete) + the no-point dancers our scrapes saw, scaled up by how many a scrape at that year's coverage sees (curves from thinning 2025 and 2026, extended to full coverage). Coverage is measured as the share of WSDC's recorded entries the scrapes saw (`entry_capture`, from `competitions`; method 2, `[212]`). 2018–2024 estimates are then corrected for the bias the selection test measures (method 3, `[214]`). A row exists only when the estimate passed both tests: the random hide-the-data test (90% of 40 runs within 10%) and the selection test (2025 and 2026 cut to the event series scraped in that year: both runs within 10%); years before 2018 and 2020–21 are not estimated. The current year is a part year (`partial_year`).

| Column | Type | Description |
|---|---|---|
| `year` | integer | Calendar year. |
| `breakdown` | text | `overall`, `role`, `division` or `division_role`. |
| `division` | text | `Newcomer` … `Champions`, or `All divisions`. |
| `role` | text | `leader`, `follower`, or `both`. |
| `pointed` | integer | Dancers WSDC recorded with a point in the slice that year. Complete; the floor. |
| `seen` / `seen_pointed` / `seen_unpointed` | integer | Dancers our scrapes saw in the slice, with and without a point in it that year. |
| `capture_rate` | float | `seen_pointed / pointed` (method 1's coverage measure; kept for reference). |
| `wsdc_entries` / `seen_entries` | integer | WSDC's recorded entries in the slice (one dancer in one division and role at one edition), and how many of them our scrapes saw. |
| `entry_capture` | float | `seen_entries / wsdc_entries`: the coverage the estimate is read at. |
| `event_coverage` | float | Share of WSDC's event editions with the division (any ladder division, for `All divisions`) we scraped. |
| `estimate` | integer | Estimated unique competitors. |
| `entries_per_dancer` | float | `wsdc_entries / estimate`: entries per competitor the estimate implies. |
| `selection_adjustment_pct` | float | The correction for the selection test's bias, applied to `estimate` (`[214]`): 2018–2024 estimates are divided by 1 + the mean of their two selection runs' errors. 0 for 2025–26. |
| `low` / `high` | integer | The range both tests' errors imply (the holdout's 10th–90th percentiles, widened to the selection runs' errors), never below `pointed + seen_unpointed`. |
| `quality` | text | `high` (we saw 80%+ of the slice's entries), `medium` (50–80%), `low` (under 50%). |
| `test_runs` / `test_within_10pct` | integer / float | The test runs for this slice and year, and the share within 10%. |
| `partial_year` / `data_to` | boolean / date | The current year, still under way, and the year's last WSDC event date. |
| `method_version` / `built_on` | text / date | Which method and when. |

### competitor_count_tests

Every test behind `competitor_counts`, passed or not: `holdout` (the hide-the-data test per slice and year: `within_10pct`, error percentiles, `passed`), `selection` (per slice and older year: the two runs' mean, lowest (`p10_error_pct`) and highest (`p90_error_pct`) errors, `passed` when both are within 10%; `[212]`), `full_coverage` (the line that extends the curves to full coverage, predicting each calibration year from its 80% and 90% thinnings; `mean_error_pct`), and `consistency` (a whole is at least as large as each part and no larger than their sum; `mean_error_pct` is how far the parts' sum is above the whole, negative when below).
