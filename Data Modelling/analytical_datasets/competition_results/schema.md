# Competition Results

West Coast Swing Jack & Jill (and other) competition results from 1991 to
the present: WSDC's own points registry combined with results scraped from
four event-scoring platforms (eepro, danceconvention, scoring.dance,
World Dance Registry). Built by the WSDC Data Analytics Committee's
pipeline.

## Files

| File | What it is |
|---|---|
| `results.parquet` | The dataset, with proper column types (dates, integers, booleans). Use this one. |
| `results.csv` | The same data as plain text, for spreadsheets. Missing values are blank, dates are `YYYY-MM-DD`. |
| `Competition Results Examples.ipynb` | Example SQL queries and charts to get started. |
| `schema.md` | This file. |

Reading it in Python: `duckdb.sql("SELECT * FROM 'results.parquet'")` or
`pandas.read_parquet("results.parquet")`.

## What one row is

**One competitor in one round of one competition at one event.** A couple
in a final is two rows (leader and follower). A dancer who made the final
has a row for every round they danced (prelim, quarter, semi, final).

Rows come from two kinds of source:

- **Scraped results** (`source` is set): every round, with places,
  callbacks, judges' marks and field sizes where the platform publishes
  them. Only events run on one of the four platforms are covered.
- **WSDC's registry** (`source` is blank): WSDC records **finals only**,
  for **WSDC-pointed divisions only**, with the points awarded. These rows
  cover every WSDC event, scraped or not.

Where a scraped final and WSDC's record are the same result, they're
merged into one row (`result_from_wsdc` and `result_from_other_source` both
true), so nothing is double-counted.

## Columns

| Column | Type | Description |
|---|---|---|
| `event_edition_id` | text | One time an event ran. `wsdc:<id>:<Month YYYY>` when matched to WSDC's registry (e.g. `wsdc:96:June 2024`), otherwise `<source>:<platform's own id>`. Count distinct values to count events. |
| `wsdc_event_id` | text | WSDC's id for the event (the same across years). Blank for an event not matched to WSDC. |
| `event_edition_date` | date | The event's start date where a scraped source has it; otherwise the 1st of the month WSDC files the event under. Blank only for an event with neither -- a non-WSDC World Dance Registry event (that platform publishes no dates); currently just Bama Jamma 2024. |
| `event_edition_name` | text | The event's name as each row's own source gives it, so it can vary slightly between rows of the same event (WSDC-only rows use WSDC's name). |
| `raw_division` | text | The division exactly as the source page names it (e.g. "Jack & Jill Leader Novice Prelims"). Blank on WSDC-only rows. |
| `wsdc_division` | text | WSDC's division name — `Newcomer`, `Novice`, `Intermediate`, `Advanced`, `All-Stars`, `Champions`, `Masters`, `Sophisticated`, `Juniors`, `Invitational`, `Professional`, `Teacher` — when the competition is one WSDC recognizes. Blank for Strictly, Pro-Am, routines, other dance styles and so on. |
| `round` | text | `prelim`, `quarter`, `semi` or `final`. |
| `role` | text | `leader`, `follower`, or `switch` (contests where partners swap roles). |
| `total_competitors` | integer | How many dancers of this role danced this round. Blank on WSDC-only rows. |
| `place` | text | The placing: a number, or `F` when WSDC records only that the dancer was a finalist. Text because of the `F`; use `TRY_CAST(place AS INTEGER)` for numbers. In prelims, dancers who advanced are often all shown as place 1. |
| `callback` | text | For prelim/quarter/semi rows: `Y` (called back), `A1`/`A2`/`A3` (alternates) or `N`. Blank for finals. Some platforms only give Y/N. |
| `wsdc_result` | text | WSDC's own recorded result (a place or `F`), when this row matched a WSDC record. |
| `points` | integer | WSDC points awarded. Blank unless WSDC recorded points for this placement. |
| `identity` | text | Who the dancer is: a **WSDC id** (e.g. `8870`) for dancers matched to WSDC's registry (~89% of rows); `n:<name>` for a dancer whose name couldn't be matched (a best-effort key: same spelling, same value); or `redacted` when the platform hid the name — `redacted` is a single shared value, never one person. |
| `competitor_name` | text | The dancer's name as the source gives it. |
| `partner_identity` | text | The partner in this round, same conventions as `identity`. Blank when the partner isn't known (common in prelims). |
| `partner_name` | text | The partner's name. |
| `judge_marks` | text | Each judge's mark as JSON, e.g. `{"Judge A": "Y", "Judge B": "A1"}`, where the platform publishes them. |
| `source` | text | The platform this row was scraped from: `eepro`, `danceconvention`, `scoringdance` or `worlddanceregistry`. Blank for a WSDC-only row. |
| `source_url` | text | The results page the row came from. |
| `result_from_wsdc` | boolean | True when the row includes WSDC's own record of this result. |
| `result_from_other_source` | boolean | True when the row includes a scraped result. |
| `competition_bucket` | text | What kind of competition the row belongs to (see below). |

### `competition_bucket`

| Value | Meaning |
|---|---|
| `wsdc_pointed_leveled` | A WSDC point-ladder division (Newcomer → Champions) at a WSDC event, with WSDC placements confirming it. The core WSDC Jack & Jill data. |
| `wsdc_pointed_other` | Another WSDC-tracked division (Masters, Sophisticated, Juniors, Invitational, Professional, Teacher) at a WSDC event. |
| `wsdc_event_other` | Any other contest at a WSDC event — Strictly, Pro-Am, routines, non-pointed divisions. Scraped data only. |
| `non_wsdc_event` | A contest at an event not in WSDC's registry. Scraped data only. |

## Things to know before analysing

- **Count events** with `COUNT(DISTINCT event_edition_id)`; **count
  dancers** with `COUNT(DISTINCT identity)` restricted to WSDC ids
  (`regexp_matches(identity, '^[0-9]+$')`) — provisional `n:` ids and
  `redacted` aren't reliable people.
- **Coverage differs by source and year.** WSDC's registry covers every
  WSDC event since 1991, but finals only; full round-by-round data exists
  only where an event used one of the four platforms (mostly 2015 onward).
  A trend in prelim data can be a trend in platform adoption.
- **The latest year is partial** — the data runs to the date of the last
  pipeline run.
- **2020–2021 are thin** because of COVID.
- **Leaders and followers are separate**: WSDC tracks points per role, and
  a dancer can be in different divisions in each role.

Questions or corrections: the WSDC Data Analytics Committee.
