"""Converts the local copy of WSDC's own MySQL database backup ("wsdc
clone backup.sql" -- Navicat/mysqldump format, MySQL 8.0, 32 tables,
~406k rows; run fetch_wsdc_mysql_backup.py first, in 01_raw/, to sync it
from the shared drive) into a native DuckDB database file, so it can be
queried directly alongside this repo's own scraped data. See
"sql workspace.ipynb", which ATTACHes the resulting file.

Why not just feed the .sql file to DuckDB directly: DuckDB's own parser
rejects MySQL's backtick-quoted identifiers outright (confirmed live --
`CREATE TABLE ...(\x60id\x60 int...)` is a syntax error), and doesn't
understand MySQL's backslash string escaping (\\', \\\\, ...) the same
way SQL-standard '' escaping works. This parses the dump's CREATE TABLE
and INSERT statements itself, converting each MySQL literal into a real
Python value (None / str / int / float / bytes) with a proper character-
by-character tokenizer -- not regex-splitting the raw SQL text -- then
inserts via DuckDB's own parameter binding rather than re-serializing
into new SQL text. That matters: this dump has real apostrophes in real
data (e.g. an audit log entry for "Jack & Jill O'Rama"), and re-escaping
SQL text by hand is exactly the kind of thing that silently corrupts
data if you get it slightly wrong. Converting to a real Python value and
binding it is the same approach DuckDB's own driver always uses for `?`
parameters, so there's nothing to get wrong here.

No local MySQL server needed or installed (brew install mysql hit a
Command Line Tools version blocker on this machine -- Todd's own
direction: parse it directly instead of resolving that first).

Usage: py fetch_wsdc_mysql_backup.py && py load_wsdc_clone_backup.py
"""
import os
import re
import sys

import duckdb
import pandas as pd

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".."))
import config  # noqa: E402

SOURCE = os.path.join(config.dest_dir("01_raw", "wsdc_mysql_backup"), "wsdc_clone_backup.sql")
OUT_DIR = config.dest_dir("02_intermediate", "wsdc_mysql_backup")
OUT_DB = os.path.join(OUT_DIR, "wsdc_clone_backup.duckdb")

CREATE_RE = re.compile(r"^CREATE TABLE `(\w+)` \($")
COL_RE = re.compile(
    r"^\s*`(?P<name>[^`]+)`\s+"
    r"(?P<type>[a-zA-Z]+)"
    r"(?:\((?P<args>[^)]*)\))?"
    r"(?P<unsigned>\s+unsigned)?"
)
SKIP_RE = re.compile(r"^\s*(PRIMARY KEY|UNIQUE KEY|KEY|CONSTRAINT|FOREIGN KEY|INDEX)\b", re.I)
INSERT_RE = re.compile(r"^INSERT INTO `(\w+)` \(([^)]*)\) VALUES \((.*)\);\s*$")

# MySQL's own escape codes (mysqldump/Navicat default: backslash
# escaping, NOT the NO_BACKSLASH_ESCAPES sql_mode) -- an unrecognized
# `\x` pair falls back to just `x` per MySQL's own documented behavior
# (the backslash is dropped, not kept literally).
ESCAPES = {"0": "\0", "'": "'", '"': '"', "b": "\b", "n": "\n",
           "r": "\r", "t": "\t", "Z": "\x1a", "\\": "\\"}


def duckdb_type(mysql_type, args, unsigned):
    t = mysql_type.lower()
    if t in ("int", "integer", "mediumint"):
        return "UINTEGER" if unsigned else "INTEGER"
    if t == "bigint":
        return "UBIGINT" if unsigned else "BIGINT"
    if t in ("smallint", "tinyint"):
        # not assuming MySQL's tinyint(1)-means-boolean convention --
        # kept as a plain integer type so a value of 2+ (seen live in a
        # couple of "flag-ish" columns across this dump) round-trips
        # exactly rather than silently coercing to true/false.
        return "USMALLINT" if unsigned else "SMALLINT"
    if t in ("varchar", "char"):
        return "VARCHAR"
    if t in ("text", "mediumtext", "longtext", "tinytext", "json", "enum", "set"):
        return "VARCHAR"
    if t in ("decimal", "numeric"):
        return "DECIMAL(%s)" % args if args else "DOUBLE"
    if t in ("double", "float", "real"):
        return "DOUBLE"
    if t == "date":
        return "DATE"
    if t in ("datetime", "timestamp"):
        return "TIMESTAMP"
    if t == "year":
        return "INTEGER"
    if t in ("blob", "mediumblob", "longblob", "tinyblob", "binary", "varbinary"):
        return "BLOB"
    return "VARCHAR"  # safe fallback for anything unrecognized


def parse_create_tables(path):
    """[(table_name, [(col_name, duckdb_type), ...]), ...], in the order
    CREATE TABLE statements appear in the dump."""
    tables = []
    in_table = None
    cols = []
    with open(path, encoding="utf-8", errors="replace") as f:
        for line in f:
            line = line.rstrip("\n")
            if in_table is None:
                m = CREATE_RE.match(line)
                if m:
                    in_table = m.group(1)
                    cols = []
                continue
            if line.startswith(")"):
                tables.append((in_table, cols))
                in_table = None
                continue
            if SKIP_RE.match(line):
                continue
            cm = COL_RE.match(line)
            if cm:
                cols.append((cm.group("name"),
                              duckdb_type(cm.group("type"), cm.group("args"), bool(cm.group("unsigned")))))
    return tables


def unescape_mysql(s):
    out = []
    i, n = 0, len(s)
    while i < n:
        c = s[i]
        if c == "\\" and i + 1 < n:
            out.append(ESCAPES.get(s[i + 1], s[i + 1]))
            i += 2
            continue
        out.append(c)
        i += 1
    return "".join(out)


def split_top_level(s):
    """Split a MySQL value-tuple's inner text (between the outer parens)
    into raw tokens on top-level commas only -- i.e. commas OUTSIDE a
    quoted string are separators, commas inside one (or an escaped
    backslash-quote sequence) are just more of that string's content."""
    parts, buf = [], []
    in_str = False
    i, n = 0, len(s)
    while i < n:
        c = s[i]
        if in_str:
            buf.append(c)
            if c == "\\" and i + 1 < n:
                buf.append(s[i + 1])
                i += 2
                continue
            if c == "'":
                in_str = False
            i += 1
            continue
        if c == "'":
            in_str = True
            buf.append(c)
        elif c == ",":
            parts.append("".join(buf))
            buf = []
        else:
            buf.append(c)
        i += 1
    parts.append("".join(buf))
    return parts


def convert_token(tok):
    tok = tok.strip()
    if tok == "NULL":
        return None
    if len(tok) >= 2 and tok[0] == "'" and tok[-1] == "'":
        value = unescape_mysql(tok[1:-1])
        # MySQL's own "zero date" placeholder ("no date," historically
        # allowed there with no strict-mode validation) -- not a valid
        # date/timestamp under standard SQL, confirmed live (DuckDB
        # rejected it outright: "date field value out of range"). Treated
        # as NULL, which is what it actually means.
        if value in ("0000-00-00", "0000-00-00 00:00:00"):
            return None
        return value
    if tok.startswith("0x"):
        try:
            return bytes.fromhex(tok[2:])
        except ValueError:
            return tok
    if re.match(r"^-?\d+$", tok):
        return int(tok)
    try:
        return float(tok)
    except ValueError:
        return tok  # unrecognized literal -- pass through as text rather than dropping it


def main():
    if not os.path.exists(SOURCE):  # no dump fetched: carry on scrape-only ([206])
        print("no WSDC backup at %s -- nothing to load; the pipeline carries on with %s"
              % (SOURCE, "the existing %s" % OUT_DB if os.path.exists(OUT_DB) else "the registry scrape alone"))
        return
    print("parsing CREATE TABLE statements...", flush=True)
    tables = parse_create_tables(SOURCE)
    print("  %d tables found" % len(tables), flush=True)

    os.makedirs(OUT_DIR, exist_ok=True)
    if os.path.exists(OUT_DB):
        os.remove(OUT_DB)
    con = duckdb.connect(OUT_DB)

    for name, cols in tables:
        if not cols:
            continue
        col_defs = ", ".join('"%s" %s' % (c, t) for c, t in cols)
        con.execute('CREATE TABLE "%s" (%s)' % (name, col_defs))

    print("loading rows...", flush=True)
    con.execute("BEGIN TRANSACTION")
    buffers = {}  # (table, col_tuple) -> [row_tuple, ...]
    inserted = {}
    FLUSH_AT = 5000

    def flush(key):
        table, col_tuple = key
        rows = buffers[key]
        if not rows:
            return
        col_list = ", ".join('"%s"' % c for c in col_tuple)
        # one INSERT ... SELECT per batch: DuckDB's executemany plans every row as its own statement,
        # which took over an hour for the dump's 410k rows (2026-11-22). Values go in as text (or
        # bytes) and DuckDB casts each column to its declared type on insert.
        batch = pd.DataFrame([[v if v is None or isinstance(v, bytes) else str(v) for v in r] for r in rows],
                             columns=["c%d" % i for i in range(len(col_tuple))], dtype=object)
        try:
            con.register("batch", batch)
            con.execute('INSERT INTO "%s" (%s) SELECT * FROM batch' % (table, col_list))
        except duckdb.Error:  # a column mixing text and bytes: the slow way
            placeholders = ", ".join(["?"] * len(col_tuple))
            con.executemany('INSERT INTO "%s" (%s) VALUES (%s)' % (table, col_list, placeholders), rows)
        finally:
            con.unregister("batch")
        inserted[table] = inserted.get(table, 0) + len(rows)
        buffers[key] = []

    line_no = 0
    with open(SOURCE, encoding="utf-8", errors="replace") as f:
        for line in f:
            line_no += 1
            m = INSERT_RE.match(line.rstrip("\n"))
            if not m:
                continue
            table, col_str, values_str = m.groups()
            col_tuple = tuple(re.findall(r"`([^`]+)`", col_str))
            values = tuple(convert_token(t) for t in split_top_level(values_str))
            if len(values) != len(col_tuple):
                print("  SKIP line %d: %d columns but %d values (%s)"
                      % (line_no, len(col_tuple), len(values), table), flush=True)
                continue
            key = (table, col_tuple)
            buffers.setdefault(key, []).append(values)
            if len(buffers[key]) >= FLUSH_AT:
                flush(key)

    for key in list(buffers):
        flush(key)
    con.execute("COMMIT")

    print("rows loaded per table:", flush=True)
    for name, _ in tables:
        print("  %-28s %d" % (name, inserted.get(name, 0)), flush=True)
    con.close()
    print("wrote %s" % OUT_DB)


if __name__ == "__main__":
    main()
