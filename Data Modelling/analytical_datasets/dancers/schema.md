# Dancers

**One row for every person in the results.** That's every WSDC dancer, plus the dancers who appear
in scraped results without a WSDC id yet. WSDC issues an id only with a dancer's first point, so
dancers without one are mostly Newcomers and others who haven't pointed. Plus the people named on
an event's WSDC results-form competitor list (Results Form Competitor Lists) who have no result
anywhere: a full name the lists alone give, matched to nobody in the results.

Each row gives who the person is (their name, the other names they appear under, their WSDC id), what
WSDC's registry says about them (their role and levels), and when and how much they've competed.

It goes with **Competition Results** (the sibling folder): join `results.identity` to `identity`.
Competitions and Event Editions join to the results.

## Files

| File | What it is |
|---|---|
| `dancers.parquet` | The dataset, with proper column types (dates, numbers, lists). |
| `dancers.csv` | The same data as plain text. Lists are joined with `|`, dates are `YYYY-MM-DD`, missing values are blank. |
| `Dancers Examples.ipynb` | Example SQL queries and charts. |

## What to use for what

- **A dancer's name:** `name`. In the results, `competitor_name` is the name as each results page
  printed it, so it varies from row to row; `name` is one name per person.
- **Finding someone:** search `name` and `other_names`. Other names include maiden and married names
  and other spellings results pages use.
- **Levels:** `required_level` and `allowed_level` are WSDC's for the dancer's dominant role, and
  `leader_level` / `follower_level` the highest level WSDC lists in each role. They're WSDC's registry
  as of the export, not a history.
- **Counting people:** count `identity`. Name-only dancers are real people who haven't earned a point
  yet; leave them out and you count only pointed dancers.
- **Activity:** `first_seen_date`, `last_seen_date` and `events` cover WSDC's records, every scraped
  round, and the events where only a results form's competitor list names them (knocked out in a round
  we don't have, or entered only outside the Jack & Jills).
- **People from the lists alone:** `row_info.name.source` is `results_form_competitor_list`. They have a
  name, events, dates and a home region, and nothing the results would give (levels, roles, points).
  To count only people with a result, leave them out.
- **Where they dance:** `home_region` / `home_subregion`: where most of their events were, over all
  their years of competing (the events' `subregion`, in Event Editions). Not where they live: WSDC
  doesn't record that, though it agrees with where dancers say they live about 81% of the time.

## Columns

| Column | Type | Description |
|---|---|---|
| `identity` | text | The person, as in `results.identity`: a WSDC id ("12345"), `n:<first_last>` for a dancer without one, or `ambiguous:<first_last>` where several WSDC dancers share a name and the results can't say which. |
| `wscid` | text | The WSDC id; blank for name-only and ambiguous identities. |
| `name` | text | WSDC's registered name; else the name the person's results rows use most. |
| `other_names` | list | Other names they appear under: aliases confirmed from the results (a maiden or married name), then other spellings in their results rows, most used first. |
| `identity_type` | text | `wsdc_id`, `name_only` or `ambiguous`. |
| `dominant_role` | text | `leader` or `follower`: WSDC's registry. Blank for name-only dancers. |
| `leader_level` | text | The highest level WSDC lists for them as a leader: Newcomer ... Champions. Blank where they have none. |
| `follower_level` | text | The same as a follower. |
| `required_level` | text | The level WSDC requires them to dance, in their dominant role. |
| `allowed_level` | text | The highest level WSDC allows them to dance, in their dominant role. |
| `is_pro` | boolean | WSDC lists them as a professional. |
| `first_wsdc_date` | date | Their first WSDC placement (West Coast Swing). WSDC's dates are months: the 1st of the month. |
| `last_wsdc_date` | date | Their latest WSDC placement. |
| `first_seen_date` | date | Their first appearance anywhere: a WSDC placement, any scraped round (prelims included), or a results form's competitor list. |
| `last_seen_date` | date | Their latest appearance anywhere. |
| `roles` | list | The roles they've competed in, from the results: `leader`, `follower`, `switch`. |
| `events` | integer | Event editions they've competed at: in the results, or named on the edition's results-form competitor list. |
| `events_judged` | integer | Event editions they've judged at, where the results form or a scoresheet names them and the name matched their WSDC id. |
| `row_info` | text | JSON: where `name` came from (`wsdc_registry`, `results`, or `results_form_competitor_list` for a person only the lists name), and how many of their results rows were matched to them by each method, e.g. `{"identity_methods": {"scraped_id": 12, "wsdc_record": 4}, "name": {"source": "wsdc_registry"}}`; `competitor_list` counts the events only a competitor list places them at. |
| `home_region` | text | The WCS region of most of their events over all their years of competing (Event Editions' `region`; ties: the most recent). Blank for a dancer with no WSDC event. |
| `home_subregion` | text | The sub-region, the same way. |

## Things to know

- **The registry columns are a snapshot.** They describe each dancer as of the export. For someone's
  level at an earlier date, use their results.
- **Scraped activity is fuller in recent years.** WSDC's placements are complete back to the 1990s
  but list only finalists. Scraped results add every round, and cover most events from about 2022.
  So `first_seen_date` for a dancer who started before then can be later than their real start, and
  a name-only dancer from earlier years may be missing.
- **One person, one row, but not always.** A dancer whose results couldn't be matched to their WSDC
  id can appear twice: once under their id and once as a name-only dancer. The pipeline matches
  names carefully and leaves doubtful cases apart, so a few remain.
- **Names are as public results show them.** Hidden names ("redacted") aren't people and are left
  out.
