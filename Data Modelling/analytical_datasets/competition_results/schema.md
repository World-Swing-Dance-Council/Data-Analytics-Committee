# Competition Results

West Coast Swing (and other) competition results from 1991 to
the present. These data combine WSDC's own points registry with results scraped from
four event-scoring platforms (eepro, danceconvention, scoring.dance,
World Dance Registry).

## What one row is

**One row for every result per round per competition per event edition.** A couple
in a final is two rows (leader and follower). A dancer who made the final
has a row for every round they danced (prelim, quarter, semi, final). Note
that if a competitor competed in a finals twice, they will have two rows for that
round.

Rows come from two kinds of source:

- **WSDC's registry** (`result_from_wsdc` = True): WSDC records **pointed results only**.
- **Scraped results** (`result_from_other_source` = True): Every round, with places,
  callbacks, judges' marks and field sizes where a scoring platform publishes
  them. Only events run on one of the four platforms (eepro, danceconvention, scoring.dance,
  World Dance Registry) are covered.


Where a scraped final and WSDC's record are the same result, they're
merged into one row (`result_from_wsdc` and `result_from_other_source` both
true), so nothing is double-counted.

## Files

| File | What it is |
|---|---|
| `results.parquet` | The dataset, with proper column types (dates, integers, booleans). |
| `results.csv` | The same data as plain text. Missing values are blank, dates are `YYYY-MM-DD`. |

Two sibling folders go with this one: **Event Editions** (one row per event edition -- dates,
location, venue, officials -- joined to `results` on `event_edition_id`) and **Lookup App** (a
local web app for browsing these results).

## Columns

| Column | Type | Description |
|---|---|---|
| `event_edition_id` | text | Unique identifier for each time an event ran. `wsdc:<id>:<Month YYYY>` when matched to WSDC's registry (e.g. `wsdc:96:June 2024`), otherwise `<source>:<platform's own id>`. Count distinct values to count events. |
| `wsdc_event_id` | text | WSDC's id for the event (the same across years). Blank for an event not matched to WSDC. |
| `event_edition_date` | date | The edition's start date, from the Event Editions dataset's `start_date`: WSDC's own dates where it has them (most editions since about 2014), else a scraped page's, else the 1st of the month WSDC files the event under. Events over New Year start in December, the year before the month WSDC files them under. |
| `event_edition_name` | text | The event's name that year, the same on every row of an edition: WSDC's name for the edition, else the name most of its scraped rows use. Events that rename keep their old name on old editions (River City Swing to 2023, Jax Westie Fest from 2024); use the Event Editions dataset's `event_series_name` to group across renames. |
| `raw_division` | text | The division exactly as the source page names it (e.g. "Jack & Jill Leader Novice Prelims"). Blank on rows from the WSDC only. |
| `wsdc_division` | text | WSDC's division name — `Newcomer`, `Novice`, `Intermediate`, `Advanced`, `All-Stars`, `Champions`, `Masters`, `Sophisticated`, `Juniors`, `Invitational`, `Professional`, `Teacher` — when the competition is one WSDC recognizes. Blank for Strictly, Pro-Am, routines, other dance styles and so on. |
| `round` | text | `prelim`, `quarter`, `semi` or `final`. |
| `role` | text | `leader`, `follower`, or `switch` (contests where partners swap roles). |
| `total_competitors` | integer | How many rows of this role this round has (in a Pro-Am, pros are counted too). Blank on rows from the WSDC only -- except in a final whose results page lists fewer finalists than WSDC records (some pages show only the top 5); there it's WSDC's count, on every row of that final. |
| `scoresheet_place` | text | The place the source gives: for danceconvention finals, the round's scoresheet (a tie as printed, e.g. `5-6` -- both couples share 5th); otherwise the results page. **Most prelim/semi places are computed, not printed** -- every dancer, callbacks included, ranked by the pipeline from the judges' scores: the page's (scoring.dance, eepro, worlddanceregistry) or the round's scoresheet (danceconvention: its printed Sum, else the judges' marks); ties share a place (1, 1, 3). `row_info`'s `result.place_source` says which for every row. Blank on rows from the WSDC only (see `wsdc_place`). Use `TRY_CAST(regexp_extract(scoresheet_place, '^[0-9]+') AS INTEGER)` for numbers. |
| `wsdc_place` | text | WSDC's record of the placing: a number, or `F` when WSDC records only that the dancer was a finalist. Finals only; blank where WSDC has no record. WSDC's number is its points placing, which can skip ineligible dancers, so it can differ from `scoresheet_place`. For one place per row, use `scoresheet_place`, else `wsdc_place`. |
| `callback` | text | For prelim/quarter/semi rows: `Y` (called back), `A1`/`A2`/`A3` (alternates) or `N`. Blank for finals. Some platforms only give Y/N. |
| `points` | integer | WSDC points awarded. Blank unless WSDC recorded points for this placement. |
| `identity` | text | Unique identifier for the competitor. A **WSDC id** (e.g. `8870`) for dancers matched to WSDC's registry (~89% of rows); `n:<name>` for a dancer whose name couldn't be matched (a best-effort key: same spelling, same value); `ambiguous:<name>` for a name that two or more WSDC dancers share, where the results don't say which one it was (the candidates are in `row_info`'s `identity.alternatives`) -- don't treat it as one person; or `redacted` when the platform hid the name — `redacted` is a single shared value, never one person. |
| `competitor_name` | text | The dancer's name as the source gives it. |
| `couple_key` | text | Shared by the two rows of one couple (a set-partner final or Strictly). The partner is the other row with the same `couple_key`: `LEFT JOIN results p ON p.couple_key = r.couple_key AND p.identity <> r.identity`. Blank when there's no set partner (e.g. Jack & Jill prelims). |
| `proam_side` | text | Pro-Am contests only: `amateur` or `pro`. Both partners of a Pro-Am couple have a row, the pro dancing the opposite role. Blank for every other contest, and for the few Pro-Am rows where the source doesn't make the side clear. **For results about competitors, filter to `proam_side = 'amateur'`** — one pro can hold several places in the same final. `total_competitors` counts every row, pros included. |
| `judge_marks` | text | Each judge's mark as JSON, e.g. `{"Judge A": "Y", "Judge B": "A1"}`, where the platform publishes them. |
| `judge_wsdc_ids` | text | The judges' WSDC ids as JSON, `{judge name as in judge_marks: WSDC id}`, for the judges that could be matched (about 87% of marks). A first name or initials are matched where the event's other sheets or its WSDC results form name that judge in full -- or, failing that, to the only frequent judge going by that first name at the time (a reasoned guess: `row_info` doesn't record it, but the pipeline's `judge_identity` table does). |
| `source` | text | The platform this row was scraped from: `eepro`, `danceconvention`, `scoringdance` or `worlddanceregistry`. Blank for a WSDC-only row. |
| `source_url` | text | The results page the row came from. |
| `result_from_wsdc` | boolean | True when the row includes WSDC's own record of this result. |
| `result_from_other_source` | boolean | True when the row includes a scraped result. |
| `competition_bucket` | text | What kind of competition the row belongs to (see below). |
| `competition_id` | text | The competition the row belongs to: join to `competitions.competition_id` (and `role`) in the sibling Competitions folder. Every row has one. |

### `competition_bucket`

| Value | Meaning |
|---|---|
| `wsdc_pointed_leveled` | A WSDC point-ladder division (Newcomer → Champions) at a WSDC event, with WSDC placements confirming it. The core WSDC Jack & Jill data. |
| `wsdc_pointed_other` | Another WSDC-tracked division (Masters, Sophisticated, Juniors, Invitational, Professional, Teacher) at a WSDC event. |
| `wsdc_event_other` | Any other contest at a WSDC event — Strictly, Pro-Am, routines, non-pointed divisions. Scraped data only. |
| `non_wsdc_event` | A contest at an event not in WSDC's registry. Scraped data only. |
