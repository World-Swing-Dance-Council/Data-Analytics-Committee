# Lookup App

WSDC Lookup is a small local web app for browsing the Competition Results data:

- browse the events newest first, a year at a time (starting at the current one) or all at once -- by default those with WSDC results, or those without, or all -- and filtered by kind of dot if you like (the home page);
- search for a dancer, by name or WSDC id, or for an event;
- see a dancer's history, one row per competition;
- see every competition at an event;
- see each competition round by round, with judges' marks and WSDC's own record of the final.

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
| `wsdc_dancers.parquet` | No | Searching every WSDC dancer by their registered name. Without it, names come from the results. |
| `wsdc_aliases.csv` | No | Other names a dancer competes under: the "Also competes as" line on their page, and search by those names too. |
| `wsdc_logo.png` | No | The WSDC logo at the top left of every page. |

When a new export arrives, replace the files and restart the app.

## Tips

- **Light or dark**: the moon / sun button at the top right switches between them. The app starts with your computer's setting, and remembers your choice in this browser.
- **Dots** mark irregularities; hover over one (or tap it) to see what they are. A red dot means the sources disagree on a row that includes WSDC's data -- a WSDC record, or a page row that took WSDC's result (a yellow dot, the same disagreement on a row without WSDC data): the page and WSDC give different places; the page and its scoresheet differ on a place or callback (or the page shows a dancer out who the scoresheet called back and who danced the next round); a WSDC finalist is unmatched to results (dotted in the "Only in WSDC's record" table below the final); or the page printed a WSDC id that differs from the row's, with nothing at the event to settle which is right. A grey dot marks a minor source issue: a disqualification; the page and its scoresheet naming different dancers; an unmatched or shared name in an Intermediate, Advanced, All-Stars or Champions final; or a row that might be another WSDC dancer. Dots sit beside result rows and roll up to the competition and the event. A likely scratch (a dancer called back who isn't in the next round, or whom the scoresheet called back but the page shows out) is dotted on the dancer's own page only.
- **Full rows from results**, under each round on a competition page, shows every column of that round's rows; the **SQL** inside it, above the table, is the query that fetched them.
- **Notes** explain anything that isn't simply as printed. For example: a place ranked from the page's scores, a dancer only the scoresheet lists, a callback that differs between page and sheet, or a likely scratch. `schema.md` describes the columns.
