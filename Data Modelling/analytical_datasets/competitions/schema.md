# Competitions

**One row for every competition at every event edition, per role.** A competition is one contest:
a WSDC division (Novice Jack & Jill) or anything else a scraped results page shows (Strictly Swing
Advanced, a Pro-Am, a routine). However a results site splits a competition up -- a page per round,
or per role -- its rounds are one competition here.

Each row gives the competition's size (entrants, finalists), its rounds, and for WSDC divisions the
tier and points. Entrant counts for WSDC divisions are WSDC's own: from its MySQL backup (every
division held from 2011 on) and its results forms (2023 on). Other competitions are counted from
their scraped results.

It goes with **Competition Results** and **Event Editions** (the sibling folders): join on
`event_edition_id`. To get a competition's results rows, match `results.source` to `source` and
`results.raw_division` to any of `source_divisions` (or, for WSDC's own records, `wsdc_division`).

## Files

| File | What it is |
|---|---|
| `competitions.parquet` | The dataset, with proper column types (dates, numbers, lists). |
| `competitions.csv` | The same data as plain text. Lists are joined with `|`, dates are `YYYY-MM-DD`, missing values are blank. |
| `Competitions Examples.ipynb` | Example SQL queries and charts. |

## What to use for what

- **Division sizes:** `entrants`, filtered to `wsdc_pointed` and a `wsdc_division`. From 2011 on every
  WSDC division has WSDC's own count; before 2011 there is none.
- **Leaders and followers:** each role is its own row, because the roles are counted, tiered and
  pointed separately. A couples contest (a Strictly, a routine) has both rows with the same counts:
  take one role when counting couples.
- **Tiers:** `tier`, for WSDC-pointed competitions. It's the tier WSDC scored the role in.
- **Joining to results:** `results.competition_id` (Competition Results folder) is this table's
  `competition_id`; join on it and `role`.
- **Who was in the field:** `ladder_entrants` and `entrants_allowed_to_move` (dancers who already held
  enough points to move up), and the winner's: `winner_allowed_to_move`, `winner_points_at_level_before`.
- **Counting dancers:** this dataset counts entries, not people. A dancer in two divisions is in two
  rows' `entrants`. For people, use the results.

## Columns

| Column | Type | Description |
|---|---|---|
| `event_edition_id` | text | The edition, as in `results` and `event_editions`. |
| `wsdc_event_id` | text | WSDC's id for the event; blank for events outside WSDC. |
| `event_edition_name` | text | The edition's name. |
| `event_edition_date` | date | As in `results`: the event's start date where a scraped page has it, else the 1st of WSDC's month. |
| `competition_id` | text | `<event_edition_id>|<key>`: the WSDC division, or the competition's name in lower case without round and role words. A second contest with the same key at one edition ends `#2`. |
| `competition` | text | Its name: the results page's, without round and role words ("Jack & Jill Novice"); for a WSDC record with no scraped page, "Novice Jack & Jill". |
| `wsdc_division` | text | Newcomer ... Champions, Masters, Sophisticated, Juniors, Invitational, Professional, Teacher. Blank for other competitions. |
| `competition_type` | text | Jack & Jill, Strictly, Pro-Am, Routine / Classic / Showcase, or Other: read from the name. |
| `competition_bucket` | text | As in `results`: `wsdc_pointed_leveled`, `wsdc_pointed_other`, `wsdc_event_other`, `non_wsdc_event`. |
| `wsdc_pointed` | boolean | WSDC recorded the competition (its placements, a count, or a results form). |
| `role` | text | `leader`, `follower` or `switch`; blank where the page gives none. |
| `entrants` | integer | Entrants in the role: WSDC's count (backup, else results form), else the page's largest round. |
| `finalists` | integer | Couples in the final: WSDC's count, else the scraped final, else WSDC's placements (the finalists who pointed). |
| `rounds` | list | The rounds held, in order, e.g. `[prelim, semi, final]`: the results form's contest format, else the scraped rounds, else `[final]`. |
| `tier` | integer | WSDC-pointed only: the tier (1-6) WSDC scored the role in, from the winner's points; else the tier the entrant count implies; else the form's declared tier. |
| `points_total` | integer | Points WSDC handed out in the role. |
| `winner_points` | integer | Points to 1st place in the role. |
| `source` | text | The results site the competition was scraped from; blank for a WSDC record alone. |
| `source_divisions` | list | The site's division names joined into this competition (`results.raw_division`). |
| `sources` | list | Where the row's values came from: `wsdc_backup`, `results_form`, `wsdc_registry` (WSDC's placements), and the site. |
| `row_info` | text | JSON: which source each value came from, and other sources' values where they differ. E.g. `{"entrants": {"source": "wsdc_backup", "scraped": 41}}`. |
| `ladder_entrants` | integer | Entrants with a WSDC id at a point-ladder level below Champions (Newcomer to All-Stars). Blank for a competition with none (Champions, Strictly, Pro-Am, ...). Dancers without a WSDC id aren't counted: they have no points. |
| `entrants_allowed_to_move` | integer | Of them, how many already held enough points to move up, under the rules on the day. |
| `entrants_required_to_move` | integer | Of them, how many held enough to be required to move up. |
| `winner_identity` | text | The winner (1st in the final), as in `results.identity`; blank if no one placed 1st, or a tie. |
| `winner_allowed_to_move` / `winner_required_to_move` | boolean | Whether the winner was allowed / required to move up going in; blank for a winner off the ladder or without a WSDC id. |
| `winner_points_at_level_before` | integer | The winner's WSDC points at the level from earlier events. |
| `winner_points_counted` | integer | The same, as the rule then in force counts them (within its window, where it has one). |

## Things to know

- **WSDC's counts and the scrapes agree closely.** Where both exist, the page's largest round equals
  WSDC's count for 88% of divisions and is within 2 for 97%. A page's largest round can miss
  no-shows or include late entries; WSDC's count is what points were scored on.
- **Tiers come from the points.** The tier implied by WSDC's entrant count matches the tier the
  winner's points were scored in on every division with both. The results forms' declared tier
  differs on under 1% (forms declaring Tier 6 for small divisions).
- **Before 2011** WSDC divisions have no entrant count: only finalists, tier and points.
- **Not every competition is here.** Competitions at events nobody scraped appear only if they are
  WSDC divisions.
