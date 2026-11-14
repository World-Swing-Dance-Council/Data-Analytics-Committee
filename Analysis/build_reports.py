"""Build GitHub-readable reports from executed notebooks.

Each notebook in REPORTS becomes Analysis/Reports/<notebook name>.md, with its charts as PNGs in
Analysis/Reports/images/<notebook name>/ (GitHub renders the .md with its images when opened):
  - markdown cells are kept as they are;
  - code is left out; its outputs are kept: charts as images, tables (pandas' HTML) as Markdown
    tables, printed text as a code block;
  - tables longer than LONG_TABLE rows fold into a collapsible <details> section;
  - noise is dropped: a cell's bare return values like <duckdb.DuckDBPyConnection ...>, warnings.
The notebook is read as saved: run it first (it holds the outputs), then this. Figures from an
earlier build are removed, so a chart that's gone leaves no stale image behind.

Usage: python Analysis/build_reports.py                      # every notebook in REPORTS
       python Analysis/build_reports.py "Promotion Rates"    # just these
"""
import base64
import datetime
import html
import json
import os
import re
import sys
from html.parser import HTMLParser

HERE = os.path.dirname(os.path.abspath(__file__))
SCRATCH = os.path.join(HERE, "Todd's Scratch")
OUT_ROOT = os.path.join(HERE, "Reports")
REPORTS = ["Promotion Rates", "Competitor Counts"]
LONG_TABLE = 25
NOISE = re.compile(r"^<(_?duckdb\.|Figure size|matplotlib\.)")


class _Table(HTMLParser):
    """The rows of a pandas HTML table: header rows (thead) and body rows, as lists of cell text."""

    def __init__(self):
        super().__init__()
        self.head, self.body, self._row, self._cell, self._in = [], [], None, None, None

    def handle_starttag(self, tag, attrs):
        if tag in ("thead", "tbody"):
            self._in = tag
        elif tag == "tr":
            self._row = []
        elif tag in ("th", "td") and self._row is not None:
            self._cell = []
            span = dict(attrs).get("colspan")
            self._span = int(span) if span and span.isdigit() else 1

    def handle_endtag(self, tag):
        if tag in ("th", "td") and self._cell is not None:
            text = " ".join("".join(self._cell).split())
            self._row.extend([text] * self._span)
            self._cell = None
        elif tag == "tr" and self._row is not None:
            (self.head if self._in == "thead" else self.body).append(self._row)
            self._row = None

    def handle_data(self, data):
        if self._cell is not None:
            self._cell.append(data)


def md_table(html_text):
    """A pandas DataFrame's HTML as a Markdown table, and its row count. A plain 0, 1, 2 ... index
    is dropped; a named index stays as the first column."""
    t = _Table()
    t.feed(html_text)
    if not t.body:
        return None, 0
    width = max(len(r) for r in t.head + t.body)
    head = [r + [""] * (width - len(r)) for r in t.head] or [[""] * width]
    if len(head) > 1:  # pandas puts a named index on its own header row: fold it into the first
        names = head[-1]
        cols = [" ".join(x for x in col if x).strip() for col in zip(*head[:-1])]
        header = [names[i] or cols[i] for i in range(width)]
    else:
        header = head[0]
    body = [r + [""] * (width - len(r)) for r in t.body]
    # a pandas display cut short has a "..." row: it doesn't make the index a real column
    if all(re.fullmatch(r"\d+|\.\.\.", r[0] or "") for r in body) and not header[0]:
        header, body = header[1:], [r[1:] for r in body]
    esc = lambda s: (s or "").replace("|", "\\|")
    lines = ["| " + " | ".join(esc(h) for h in header) + " |",
             "|" + "|".join("---" for _ in header) + "|"]
    lines += ["| " + " | ".join(esc(c) for c in r) + " |" for r in body]
    return "\n".join(lines), len(body)


def build(name):
    path = os.path.join(SCRATCH, name + ".ipynb")
    nb = json.load(open(path, encoding="utf-8"))
    out_dir = OUT_ROOT
    fig_dir = os.path.join(OUT_ROOT, "images", name)
    fig_link = "images/%s/" % name.replace(" ", "%20")
    os.makedirs(fig_dir, exist_ok=True)
    for f in os.listdir(fig_dir):
        if f.endswith(".png"):
            os.remove(os.path.join(fig_dir, f))
    parts, n_fig = [], 0
    rel_nb = os.path.relpath(path, OUT_ROOT).replace(os.sep, "/")
    for cell in nb["cells"]:
        if cell["cell_type"] == "markdown":
            parts.append("".join(cell["source"]).strip())
            continue
        if cell["cell_type"] != "code":
            continue
        for o in cell.get("outputs", []):
            data = o.get("data", {})
            if "image/png" in data:
                n_fig += 1
                fn = "fig-%02d.png" % n_fig
                with open(os.path.join(fig_dir, fn), "wb") as f:
                    f.write(base64.b64decode(data["image/png"]))
                parts.append("![Figure %d](%s%s)" % (n_fig, fig_link, fn))
            elif "text/html" in data and "<table" in "".join(data["text/html"]):
                table, rows = md_table("".join(data["text/html"]))
                if table:
                    parts.append(table if rows <= LONG_TABLE else
                                 "<details><summary>Table: %d rows (click to show)</summary>\n\n%s\n\n</details>"
                                 % (rows, table))
            elif "text/plain" in data:
                text = "".join(data["text/plain"]).strip()
                if text and not NOISE.match(text):
                    parts.append("```\n%s\n```" % text)
            elif o.get("output_type") == "stream" and o.get("name") == "stdout":
                text = "".join(o.get("text", "")).strip()
                if text:
                    parts.append("```\n%s\n```" % text)
    note = ("> Built %s from [`%s`](%s) by `Analysis/build_reports.py`: the notebook's text and outputs, "
            "without its code. Rerun the notebook, then the script, to refresh it."
            % (datetime.date.today().isoformat(), name + ".ipynb", rel_nb.replace(" ", "%20")))
    # the note goes under the notebook's own title
    body = "\n\n".join(p for p in parts if p)
    if body.startswith("# "):
        title, _, rest = body.partition("\n")
        body = "%s\n\n%s\n%s" % (title, note, rest)
    else:
        body = note + "\n\n" + body
    report = os.path.join(out_dir, name + ".md")
    with open(report, "w", encoding="utf-8") as f:
        f.write(html.unescape(body).rstrip() + "\n")
    print("%s: %d figures -> %s" % (name, n_fig, os.path.relpath(report, HERE)))


if __name__ == "__main__":
    for name in sys.argv[1:] or REPORTS:
        build(name)
