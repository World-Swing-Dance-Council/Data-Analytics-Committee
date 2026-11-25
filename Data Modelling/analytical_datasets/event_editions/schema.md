# Event Editions

**One row for every time a West Coast Swing event ran, or is scheduled to.** That's every
WSDC-registered event edition since 1991 -- with or without results: cancelled, on hiatus, and
scheduled ones through 2030 -- and every event outside WSDC whose results we scraped. Most fields
come from WSDC's own event database (its MySQL backup); the officials come from WSDC's results
forms; dates also from scraped results pages.

It goes with the **Competition Results** dataset (the sibling folder): every `event_edition_id`
in `results` has a row here. Join on `event_edition_id`.

## Files

| File | What it is |
|---|---|
| `event_editions.parquet` | The dataset, with proper column types (dates, numbers, lists). |
| `event_editions.csv` | The same data as plain text. Lists are joined with `|`, dates are `YYYY-MM-DD`, missing values are blank. |
| `Event Editions Examples.ipynb` | Example SQL queries and charts. |

## What to use for what

- **Counting events:** one row is one edition; filter `edition_status = 'occurred'` for events that
  ran (the rest are cancelled, on hiatus, scheduled, or never published results).
- **Following an event over the years:** group by `event_series_id` (or `event_series_name`).
  WSDC sometimes gave one event several ids, or renamed it; the series puts them together.
- **Counting events per city:** use `metro`. `city` is the town that year (Lombard, Waltham);
  `metro` groups neighbouring towns under the main city (Chicago, Boston).
- **Maps:** `latitude` / `longitude`; `coordinates_precision` says whether the point is the
  venue or only the city.
- **Regions:** `region` (North America, Europe, Asia-Pacific, Russia) and `subregion` (US
  Northeast, Canada, Nordic & Baltic, ...): groups of events that share their dancers, found from who
  goes where, not drawn on a map. The state or province is `state_province`.
- **How many competed:** `competitors`, the results and the results form's competitor list together.
  Use it where `attendance_grade` is A or B (A-C for a count that can take initials); before 2022
  most editions are E, where it counts only the finalists WSDC records.

## Columns

| Column | Type | Description |
|---|---|---|
| `event_edition_id` | text | One time an event ran: `wsdc:<id>:<Month YYYY>` for WSDC editions (the month WSDC files it under -- the month it **ends**), else `<platform>:<platform's id>`. As in `results`. |
| `wsdc_event_id` | text | WSDC's id for the event, the same across years. Blank for events outside WSDC. |
| `event_series_id` | text | One id for an event across WSDC's old and duplicate ids (Swingtime in the Rockies, id 66, and SwingTime Denver, id 47, are series `47`). Usually equal to `wsdc_event_id`. For events outside WSDC, the edition's own id. |
| `event_series_name` | text | The series' name at its latest edition -- the same on every edition of the series. |
| `series_created_at` | date | The day WSDC first entered the event in its database -- the same on every edition of the series. A new event appears once its organiser sends the details (name, dates, venue), usually a few months after WSDC approves it. Use it to count new events by month. 24 Nov 2010 means the event already existed when the database was built, so count from 2011. Blank for events outside WSDC. |
| `event_edition_name` | text | The edition's own name that year (River City Swing to 2023, Jax Westie Fest from 2024). WSDC's name, without status notes like "(Unconfirmed)"; for events outside WSDC, the results page's. |
| `wsdc_event_name` | text | WSDC's name for the edition, exactly as WSDC has it. |
| `wsdc_competitionevent_ids` / `source_event_ids` | list | The edition's records in WSDC's database, and the results pages we scraped for it (`<platform>:<id>`). |
| `start_date` / `end_date` | date | When it ran. |
| `date_precision` | text | `day`, or `month` when only the month is known (mostly before 2014): `start_date` is then the 1st and `end_date` blank. |
| `date_source` | text | `wsdc_backup` (WSDC's database), `scraped_page`, or `wsdc_month` (only WSDC's month). |
| `city` / `state_province` / `country` | text | Where it was held that year (US states as 2-letter codes). |
| `metro` | text | `city` grouped with neighbouring cities within 40 km, named after the main city (Newton, Waltham, Framingham -> `Boston`). Use it to count events per city. |
| `location_source` | text | How `city` was found: `wsdc_backup` (WSDC's record for that edition, 2018 on); `nearest_edition` (WSDC's record for the nearest other edition with the same name -- most editions before 2018); `event_current` (only where the event is held now was known). Blank for events outside WSDC, which have no location. |
| `location_raw` | text | WSDC's location text, untouched. |
| `latitude` / `longitude` | decimal | The edition's location. Blank for about 1% of WSDC editions (no usable city) and for events outside WSDC. |
| `coordinates_precision` | text | `venue`: the point is the venue itself (WSDC geocodes the venue's address; mostly 2016 on). `city`: the city's point. |
| `coordinates_source` | text | `wsdc_backup` (WSDC's point, checked against the city), `geonames` (the city's point from a city list) or `other_edition` (another edition of the event in the same city, where the city list lacks it). |
| `venue_name` / `venue_address` / `venue_url` | text | The venue, as the organiser entered it (not standardised: "Brookstreet" and "Brookstreet hotel"). From about 2016; nearly complete from 2020. |
| `venue_type` | text | `Hotel`, `Conference Center`, `Studio` or `Other` (from 2024). |
| `accommodation_hotel` | text | Where dancers stay, where WSDC records it (from 2024); often the venue. |
| `edition_status` | text | `occurred` (it has results), `scheduled`, `unconfirmed`, `cancelled`, `hiatus`, or `no_results` (in the past, nothing published). |
| `registry_status` | text | `registry`, `trial`, `non_registry`, `member_activity` -- as WSDC listed the edition -- or `not_wsdc`. Blank where WSDC's record doesn't say (most editions before 2018). |
| `cancelled_covid` | boolean | WSDC's flag for an edition cancelled by COVID. |
| `has_wsdc_results` | boolean | WSDC published placements for this edition. |
| `scraped_sources` | list | Platforms we have results from: `eepro`, `danceconvention`, `scoringdance`, `worlddanceregistry`. |
| `scoring_software` | text | The scoring software, from WSDC's results form (mostly 2023 on). |
| `chief_judge` / `scoreperson` | text | From WSDC's results form, 2023 on. |
| `chief_judge_wsdc_id` | text | The chief judge's WSDC id, where matched. |
| `judges` / `judge_rounds` | list | The judging panel from the results form (2023 on), most rounds first where the form counts them; `judge_rounds[i]` is the rounds `judges[i]` judged (blank on forms that don't say). The form lists at most 42 judges. Names are as the form spells them; one judge the form lists under several spellings ("Melodie Paletta", "Mélodie Paletta") is one entry, rounds added. |
| `judge_wsdc_ids` | list | Each judge's WSDC id, in the same order as `judges` -- blank where the name couldn't be matched to one dancer (about 5%). Use it to count or follow judges across events: `unnest(judges)` and `unnest(judge_wsdc_ids)` together give one row per judge. |
| `url` | text | The event's website. |
| `row_info` | text | JSON notes on how dates, names, locations and the sub-region were settled, e.g. a corrected WSDC date or a city taken from another edition. `row_info.subregion.source` says how `subregion` was decided: `map` (2022-2026: the event's crowd, grouped with the events sharing its dancers), `vote` (other years: where this edition's dancers competed in the two years before it), `previous_edition` (held in the same place as the edition before, and the vote wasn't clear), `place` or `series` (no vote to go on). |
| `region` | text | The WCS region the edition belongs to: North America, Europe, Asia-Pacific or Russia. Blank for events outside WSDC. |
| `subregion` | text | Its sub-region: US West, US Northeast, US Southeast, US Midwest, Texas, Canada; Central & Eastern Europe; France, Belgium & Iberia; Germany, Netherlands & Switzerland; Nordic & Baltic; UK & Ireland; Australia & New Zealand; East & Southeast Asia; Russia. How it was decided: `row_info.subregion.source`. |
| `competitors` | integer | Everyone known to have competed at the edition: in the results, or named on its WSDC results form's competitor list (Results Form Competitor Lists). Blank for an edition with neither. How complete it is: `attendance_grade`. |
| `attendance_grade` | text | How complete `competitors` is: `A` the results hold 90%+ of WSDC's own entrant counts; `B` the competitor list completes the field (full names); `C` the same, initials only; `D` first names only; `E` neither -- for an edition whose results are WSDC's finalists alone, a floor. |

## Things to know

- **Regions follow the dancers, not the border.** A sub-region is the events whose crowds overlap, so
  an event usually, not always, sits in its own area's sub-region: SwingCouver's Vancouver editions are
  in US West, where its dancers also compete. An event that moves takes its new crowd's sub-region.
- **Before 2018, locations are mostly inferred.** WSDC's records only name each edition's city from
  2018; earlier editions take the city of the nearest edition with the same name
  (`location_source`). Events that moved before 2018 can show their later city.
- **WSDC files an event under the month it ends** (`event_edition_id`), but `start_date` is when it
  starts -- New Year's events start in December of the year before.
- **List columns** (`judges`, `scraped_sources`, ...) are real lists in the parquet: in DuckDB,
  `unnest(judges)` gives one row per judge; `judges[1]` is the first.
