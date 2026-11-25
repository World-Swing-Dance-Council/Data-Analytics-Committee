# Lookup App

WSDC Lookup is a small local web app for browsing the Competition Results data:

- browse the events newest first, a year at a time (starting at the current one) or all at once -- by default those with WSDC results, or those without, or all -- and filtered by kind of dot or by WCS region or sub-region if you like (the home page);
- search for a dancer, by name or WSDC id, or for an event;
- see a dancer's history, one row per competition, with the events only a WSDC results form's competitor list places them at (knocked out in a round we don't have, or entered only outside the Jack & Jills) -- and a page for each person a list names who has no result at all;
- see every competition at an event;
- see each competition round by round, with judges' marks and WSDC's own record of the final;
- see where and when each event ran (dates, city, venue, hotel, website, map), how big each competition was (WSDC's own entrant counts, tiers, finals), and every edition of an event on one page, with its size over the years;
- see where in the WCS world each event and dancer sits: an event's region and sub-region, an event's on its every-edition page (by edition where they differ), and a dancer's home sub-region (where most of their entries were in their latest two years of competing) with how many events they entered in each sub-region;
- see who judged: judges' names link to their page wherever they're matched to a WSDC dancer, an event lists its judging panel, and a dancer's page shows their judging history.

It runs on your own computer, and only you can reach it.

## Setup (once)

You need Python 3.9 or newer. In a terminal, from this folder (`Lookup App`, beside the Competition Results folder it reads its results from):

```
pip install -r requirements.txt
```

This installs Flask (the web server) and DuckDB (the query engine).

## Run it

From this folder:

```
python lookup_app.py
```

It finds `results.parquet` in the Competition Results folder, one level up.

It loads the data (a few seconds), prints an address such as `http://127.0.0.1:8050/`, and opens it in your browser. Stop it with Ctrl+C.

If you keep the data somewhere else, point the app at it:

```
python lookup_app.py --data "/path/to/Competition Results"
python lookup_app.py --results /path/to/results.parquet
```

Other options:

| Option | Effect |
|---|---|
| `--port 8060` | Use a different port. If the chosen port is busy, the app picks a free one. |
| `--no-browser` | Don't open a browser tab. |
| `--debug` | Flask's debug mode, for developing the app. Never use it if anyone else can reach your machine. |

## Data it reads

`results.parquet` is in the Competition Results folder; the WSDC files are in this one:

| File | Needed? | Used for |
|---|---|---|
| `results.parquet` (or `results.csv`) | Yes | Everything |
| `dancers.parquet` (in the Dancers folder) | Yes | Search: every dancer by their name and the other names they go by (maiden and married names, other spellings), the "Also competes as" line on a dancer's page, and a dancer's home sub-region. |
| `wsdc_logo.png` | No | The WSDC logo at the top left of every page. |
| `competitions.parquet` (in the Competitions folder) | No | Which competition each scraped division belongs to, and its name -- so a competition's rounds (an eepro page per round and role) show together. Without it, each scraped division shows as its own competition. |
| `judge_alignment.parquet` | No | Each judge's agreement with the rest of the panel, per round -- the Alignment figures in a dancer's Judging section. Without it, they're left out. |
| `event_editions.parquet` (in the Event Editions folder) | No | Each event's judging panel from its WSDC results form (2023 on), with rounds judged and the chief judge -- on the event page and in a dancer's judging history. Also each edition's place and WCS region and sub-region (the event pages, the events list's Region filter, a dancer's events by sub-region). Without it, judges come from the scoresheets alone and regions are left out. |

When a new export arrives, replace the files and restart the app.

## Tips

- **Light or dark**: the moon / sun button at the top right switches between them. The app starts with your computer's setting, and remembers your choice in this browser.
- **Dots** mark irregularities; hover over one (or tap it) to see what they are. A red dot means the sources disagree on a row that includes WSDC's data -- a WSDC record, or a page row that took WSDC's result (a yellow dot, the same disagreement on a row without WSDC data): the page and WSDC give different places; the page and its scoresheet differ on a place or callback (or the page shows a dancer out who the scoresheet called back and who danced the next round); a WSDC finalist is unmatched to results (dotted in the "Only in WSDC's record" table below the final); or the page printed a WSDC id that differs from the row's, with nothing at the event to settle which is right. A grey dot marks a minor source issue: a disqualification; the page and its scoresheet naming different dancers; an unmatched or shared name in an Intermediate, Advanced, All-Stars or Champions final; or a row that might be another WSDC dancer. Dots sit beside result rows and roll up to the competition and the event. A likely scratch (a dancer called back who isn't in the next round, or whom the scoresheet called back but the page shows out) is dotted on the dancer's own page only.
- **Judges**: on a competition page the judges' names head the marks columns; a dotted underline means the name is matched to a WSDC dancer, and clicking it opens their judging history. An event page lists its judges (numbers: rounds judged, from the results form). A dancer's page adds a **Judging** section when they've judged: each event, whether chief judge, and the scoresheets they marked (click to open). Judges are matched by name (DECISIONS.md [207]); a first name or initials are matched only where the event names that judge in full elsewhere.
- **Alignment** (in a judge's Judging section): beside each scoresheet, per round, how closely the judge's marks agreed with the *rest* of the panel -- the share of head-to-head pairs of competitors they put in the same order as the other judges' consensus (50% a coin toss, 100% complete agreement) -- and, in brackets, the difference from the other judges' own alignment in the same round, in percentage points (e.g. 75% (+4.9 pts); 1 pt is 1 pair in 100). The shading follows the bracket: blue above the other judges, orange below, grey about level; hover for the counts. The Alignment column pools each event's rounds, and the line under the heading pools all of them, weighted by pairs. It measures agreement with colleagues, not correctness (DECISIONS.md [210]).
- **Full rows from results**, under each round on a competition page, shows every column of that round's rows; the **SQL** inside it, above the table, is the query that fetched them.
- **Notes** explain anything that isn't simply as printed. For example: a place ranked from the page's scores, a dancer only the scoresheet lists, a callback that differs between page and sheet, or a likely scratch. `schema.md` describes the columns.
