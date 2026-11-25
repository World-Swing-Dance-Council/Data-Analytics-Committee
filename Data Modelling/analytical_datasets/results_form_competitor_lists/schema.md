# Results Form Competitor Lists

**One row for every name on a WSDC results form's competitor list.** An event's WSDC results form
(the spreadsheet the event sends WSDC after it) has a "Competitors List" sheet: the people who
competed in its Jack & Jills, and at many events everyone who competed at all. About half of the
forms since 2023 fill it in. Each name here is matched to a dancer.

It adds what the results can't show. Where our results for an event are only WSDC's record of the
finals, the list names the rest of the field: everyone knocked out in the prelims, and people who
entered only a Strictly, a routine or another non-Jack & Jill competition.

It goes with **Dancers** and **Competition Results** (the sibling folders): join `identity` to
`dancers.identity` or `results.identity`, and `event_edition_id` to either of them or to
**Event Editions**.

## Files

| File | What it is |
|---|---|
| `results_form_competitor_lists.parquet` | The dataset, with proper column types. |
| `results_form_competitor_lists.csv` | The same data as plain text; missing values are blank. |
| `Results Form Competitor Lists Examples.ipynb` | Example SQL queries and charts. |

## What to use for what

- **Who was at an event:** the edition's results' `identity` values together with this dataset's.
  Event Editions' `competitors` already counts them together, and `attendance_grade` says how
  complete that count is.
- **What the lists add:** rows where `in_results` is false: on the list, with no result at that edition.
- **People only the lists name:** in Dancers, `row_info.name.source = 'results_form_competitor_list'`.
- **How sure a match is:** `form_match`. A printed WSDC id (`id_given`) or the same name in the
  edition's own results (`edition`) is near certain. The name matches (`results_name`, `nearby_name`, `series_name`,
  `series_initial`, `nearby_initial`) were right about 99.7% of the time when tested on events whose
  answer was known.
- **Forms that give only initials or first names:** a name nothing matches is kept to its edition
  (`identity` ends in `@<event_edition_id>`), because every "A Davis" or "Alex" isn't one person. Count
  them for an edition's size, not as people.

## Columns

| Column | Type | Description |
|---|---|---|
| `event_edition_id` | text | The edition, as in Event Editions and Competition Results. |
| `identity` | text | The person, as in Dancers and Competition Results: a WSDC id, `n:<first_last>` for a dancer without one, `ambiguous:<first_last>` for a name several WSDC dancers share, or `n:<name>@<event_edition_id>` for an initials or first-names-only name nothing matched. |
| `competitor_name` | text | The person's name: WSDC's registered name, else the form's. |
| `form_name` | text | The name as the form prints it. |
| `wsdc_id_given` | text | The WSDC id the form prints beside the name, if any. |
| `form_match` | text | How the name was matched: `id_given` (the printed id, its registered name agreeing); `edition` / `edition_close` (the same or nearly the same name in this edition's results); `edition_pair` (an unmatched name and an unlisted Jack & Jill competitor that fit each other); `alias` (a confirmed other name); `registry_name` (exactly one WSDC registration with that name); `registry_ambiguous` (2+ registrations share it, or the results hold it as ambiguous: the ambiguous identity); `results_name` (the identity 90%+ of results rows with that name carry); `nearby_name` (the one dancer competing within a year whose name is another spelling of it); `series_name` (the one such dancer at the event's other years); for initials forms `edition_initial`, `series_initial` (the event's other years), `nearby_initial` (competing within a year); `unmatched` (a new name key). |
| `in_results` | boolean | They have a result at this edition. |
| `in_jj_results` | boolean | ... a WSDC Jack & Jill result: what the list is meant to cover. |
