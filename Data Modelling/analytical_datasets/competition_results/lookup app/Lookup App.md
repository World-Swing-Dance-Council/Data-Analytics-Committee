# Lookup App

A small local web app for browsing the Competition Results data:

- search for a dancer, by name or WSDC id, or for an event;
- see a dancer's history, one row per competition;
- see every competition at an event;
- see each competition round by round, with judges' marks and WSDC's own record of the final.

It runs on your own computer, and only you can reach it.

## Setup (once)

You need Python 3.9 or newer. In a terminal, from this folder (`lookup app`, inside the Competition Results folder):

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
| `wsdc_aliases.csv` | No | The "Aliases" line on a dancer's page: other names a dancer competes under. |

When a new export arrives, replace the files and restart the app.

## Tips

- **Debug mode**, the checkbox at the top right of the page, is separate from the `--debug` option above. It shows extra columns for checking data quality: how each dancer was identified, row notes, counts, and the SQL for each round.
- **Notes** explain anything that isn't simply as printed. For example: a place ranked from the page's scores, a dancer only the scoresheet lists, a callback that differs between page and sheet, or a likely scratch. `schema.md` describes the columns.
