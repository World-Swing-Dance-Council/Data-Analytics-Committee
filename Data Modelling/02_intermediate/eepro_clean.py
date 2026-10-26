"""Normalize the eepro.com HTML cache into one tidy results CSV.

Reads every cached page under "01_raw/eepro" (written by
eepro_scrape.py) and writes:

  eepro_results.csv         one row per competitor per division/round
  eepro_event_editions.csv  one row per distinct event instance (grouped by
                            the event slug embedded in every source_url,
                            e.g. "bigapple2026") -- same idea as
                            wsdc_event_editions.csv, one level up: this is
                            "every time this event ran," per this platform.
                            Carries the deduped, pipe-joined competitor name
                            list per edition (competitor_names) -- the input
                            the crosswalk step's roster-recall matching
                            actually compares against.

Page anatomy: one page holds several division tables, each announced by a
colspan header cell reading "<division name> - N competed"; a header row
names the judge columns between the name column and "BIB"; each following
row is one competitor with their marks per judge.

An event's own results pages carry no date. Its start date comes from
eepro's per-year listing pages (cached by eepro_scrape.py as
year<YYYY>_index.html), which label every event with its date range --
"Dec 30-Jan 3, 2026 - Spotlight New Year's Celebration", listed on the
2025 page -> event_date 2025-12-30 (DECISIONS.md [83]). event_year (parsed from the slug, e.g.
"bigapple2026" -> 2026) is still emitted alongside it.

Usage: py eepro_clean.py
"""
import datetime
import html as html_lib
import json
import os
import re
import sys
from collections import Counter, OrderedDict

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".."))  # the repo root: config.py
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))  # Data Modelling: catalog.py
import config  # noqa: E402
import catalog  # noqa: E402

CACHE = config.dest_dir("01_raw", "eepro")
DEST = config.dest_dir("02_intermediate", "eepro")
OUT = catalog.path("eepro_results")
REJECTS = catalog.path("eepro_rejections")
EDITIONS_OUT = catalog.path("eepro_event_editions")


# "Dec 30-Jan 3, 2026", "Dec 26-31, 2019", "Nov 17-Nov20, 2022": start month and
# day, optional end month and day, then a year.
EVENT_DATES_RE = re.compile(
    r"^\s*([A-Za-z]+)\.?\s+(\d{1,2})(?:st|nd|rd|th)?\s*"
    r"(?:[-\u2013]\s*(?:([A-Za-z]+)\.?\s*)?(\d{1,2})(?:st|nd|rd|th)?)?\s*,?\s*(\d{4})")


def _month(name):
    for fmt, text in (("%B", name), ("%b", name[:3])):
        try:
            return datetime.datetime.strptime(text, fmt).month
        except ValueError:
            pass
    return None


def load_event_dates():
    """slug -> the event's start date, from the cached per-year listing pages.
    The start YEAR is the listing page's own year, not the label's: eepro
    isn't consistent across New Year -- the 2021-2023 pages write the start
    year ("December 30-January 2, 2021", WSDC's January 2022 edition), the
    2024-2025 pages the end year ("Dec 31-Jan 5, 2025" on the 2024 page) --
    and one label is simply mistyped ("June 5-8, 2024" for Disco America on
    the 2025 page). Every one of the 170 labels starts in its page's year."""
    dates = {}
    for fn in sorted(os.listdir(CACHE)):
        if not re.match(r"^year\d{4}_index\.html$", fn):
            continue
        page_year = int(fn[4:8])
        text = open(os.path.join(CACHE, fn), encoding="utf-8", errors="replace").read()
        for label, body in re.findall(r"<label[^>]*>(.*?)</label>(.*?)(?=<label|\Z)", text, re.S):
            m = EVENT_DATES_RE.match(html_lib.unescape(re.sub(r"<[^>]+>", "", label)))
            if not m or not _month(m.group(1)):
                continue
            start_month, start_day = m.group(1), int(m.group(2))
            for slug in set(re.findall(r'href="\.\./([a-zA-Z0-9_\-]+)/', body)):
                dates[slug] = datetime.date(page_year, _month(start_month), start_day)
    return dates


# A tier label the page put before a name: "R1 - Sam Vaden", "SV3 - Myles Munroe"
# (Summer Hummer 2026's NASDE Classic and Showcase finals) -- letters then a digit,
# so a first initial ("K. Jeselle Clark") is never taken for one (DECISIONS.md [138]).
TIER_LABEL_RE = re.compile(r"^\s*[a-z]{1,3}\d{1,2}\s*-\s+(?=\S)", re.I)


def strip_tier_labels(competitors):
    """The competitors text with a tier label removed from each name (left
    exactly as it was when there's none)."""
    parts = re.split(r"(?i)(\s+and\s+)", competitors or "", maxsplit=1)
    if not any(TIER_LABEL_RE.match(p) for p in parts[::2]):
        return competitors
    return "".join(TIER_LABEL_RE.sub("", p) if i % 2 == 0 else p for i, p in enumerate(parts))


def strip_tags(h):
    # unescape AFTER stripping tags -- an entity-decoded name could
    # theoretically contain "<"/">" text, which must not be re-parsed as a tag
    text = re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", h)).strip()
    return html_lib.unescape(text)


def parse_tables(html, event, url, rej):
    """Yield (division, data_rows) per division table chunk on a page.

    `event`/`url`/`rej` exist ONLY so a header this function fails to
    recognize gets logged -- see the `else` branch below. [32] found 1,043
    division tables silently dropped here with zero trace in
    eepro_rejections.csv, precisely because this generator had no way to
    record anything; any FUTURE unrecognized template deserves better
    visibility than that took."""
    chunks = re.split(r"(<td colspan\s*=\s*['\"]?\d+['\"]?>)", html)
    for i in range(1, len(chunks) - 1, 2):
        body = chunks[i + 1]
        full_head = strip_tags(body.split("</td>")[0]).replace("&amp;", "&")
        head = strip_tags(body.split("<br>")[0].split("</td>")[0])
        head = head.replace("&amp;", "&")
        m = re.match(r"(.+?)\s*-\s*\d+\s+competed", head)
        if m:
            division = m.group(1).strip()
        elif head.lower().startswith("division:"):
            division = head.split(":", 1)[1].strip()
        elif re.search(r"\b(?:Prelims?|Finals?|Semis?|Quarters?)\s*$", head, re.I):
            # A second, undocumented eepro page template ("Event Express Pro
            # Print Prelims Interface" / "... Floor Interface" -- distinct
            # from the standard results-page template) headers each table
            # "<division> Prelims<br>When marks are tied..." with no "- N
            # competed" count at all, so neither pattern above ever matches.
            # See DECISIONS.md [32].
            division = head.strip()
        else:
            if head:
                rej[(event, head[:80], "unrecognized division header", url)] += 1
            continue
        # "Count"-header (Y/N/Alt callback) tables state their own point
        # scale right here in the header cell -- confirmed NOT universal
        # across the corpus (DECISIONS.md [64]): e.g. "Y=10, ALT1=4.5,
        # ALT2=4.3, ALT3=4.2, N=0" (a HIGHER sum wins, 3,036 of 3,408
        # tables) vs "Y=1, ALT1=2.1, ALT2=2.2, ALT3=2.3, N=3" (a LOWER
        # sum wins, the other 372) -- both share the exact same "lowest
        # sum used as tiebreaker" boilerplate phrase regardless of which
        # one actually applies here, so that phrase can't be used to
        # tell them apart; only the real Y=/N= numbers can.
        ynm = re.search(r"Y=([\d.]+).*?N=([\d.]+)", full_head)
        higher_is_better = float(ynm.group(1)) > float(ynm.group(2)) if ynm else None

        rows = re.findall(r"<tr>(.*?)</tr>", body, re.S)
        parsed = []
        for r in rows:
            cells = [strip_tags(c) for c in
                     re.findall(r"<td[^>]*>(.*?)</td>", r, re.S)]
            if cells:
                parsed.append(cells)
        yield division, higher_is_better, parsed


def drop_duplicate_pages(rows, rej):
    """One copy of each division an event publishes on more than one page ([158]).
    An event can leave an older version of a page online ("jackjillprelimsold.html"
    beside "jackjillprelims.html", Freedom Swing 2020 -- its results differ: the
    old one is superseded), serve one page under two addresses ("strictly.html" /
    "strictlyfinals.html", Northeast Swing Classic 2025), or print a division on a
    combined page and its own (Swingover 2023's Pro-Am finals). Per (event,
    division): an "...old" page goes when its current page has the division; of
    the rest, the page with the fewest divisions (the division's own) is kept.
    Every dropped copy is a rejection."""
    by_div = OrderedDict()
    page_divs = Counter()
    for r in rows:
        # the event by its address (its slug): two of its pages can head it differently
        slug = r["source_url"].rsplit("/", 2)[-2]
        by_div.setdefault((slug, r["division"]), OrderedDict()).setdefault(r["source_url"], []).append(r)
    for (ev, div), pages in by_div.items():
        for u in pages:
            page_divs[u] += 1
    drop = set()
    for (ev, div), pages in by_div.items():
        if len(pages) < 2:
            continue
        urls = list(pages)
        current = {re.sub(r"old(\.html?)$", r"\1", u, flags=re.I) for u in urls if not re.search(r"old\.html?$", u, re.I)}
        old = [u for u in urls if re.search(r"old\.html?$", u, re.I)
               and re.sub(r"old(\.html?)$", r"\1", u, flags=re.I) in current]
        for u in old:
            drop.add((ev, div, u))
            rej[(ev, div, "older copy of a page the event still has (superseded)", u)] += len(pages[u])
        rest = sorted((u for u in urls if u not in old), key=lambda u: (page_divs[u], u))
        for u in rest[1:]:
            same = sorted(r["competitors"] for r in pages[u]) == sorted(r["competitors"] for r in pages[rest[0]])
            drop.add((ev, div, u))
            rej[(ev, div, "also on %s%s" % (rest[0].rsplit("/", 1)[-1], "" if same else " (with different results)"), u)] += len(pages[u])
    return [r for r in rows if (r["source_url"].rsplit("/", 2)[-2], r["division"], r["source_url"]) not in drop]


def main():
    if not os.path.isdir(CACHE):
        raise SystemExit("no cache at %s -- run eepro_scrape.py first" % CACHE)
    files = sorted(f for f in os.listdir(CACHE)
                    if f.endswith(".html") and not f.endswith("_index.html"))
    rows_out = []
    rej = Counter()
    event_dates = load_event_dates()
    for fn in files:
        slug = fn.split("_")[0]
        event_date = event_dates.get(slug)
        text = open(os.path.join(CACHE, fn), encoding="utf-8",
                    errors="replace").read()
        em = re.search(r"<H2><center>(.*?)</center></H2>", text, re.S | re.I)
        event = strip_tags(em.group(1)) if em else slug
        # slug first (the common case, e.g. "bigapple2026" -> 2026) -- a
        # handful of slugs carry no year at all (e.g.
        # "palmspringsdanceclassic", 515 rows), so fall back to a 4-digit
        # year in the event's own heading, which is usually right there
        # anyway (e.g. "Palm Springs Swing and Hustle Dance Classic -
        # 2019").
        year_m = re.search(r"(\d{4})$", slug) or re.search(r"\b(20\d\d)\b", event)
        year = year_m.group(1) if year_m else ""
        url = "https://eepro.com/results/%s/%s" % (slug, fn.split("_", 1)[1])

        for division, higher_is_better, rows in parse_tables(text, event, url, rej):
            if not rows:
                rej[(event, division, "empty table", url)] += 1
                continue
            header = None
            for cells in rows:
                joined = " ".join(cells).lower()
                if "competitor" in joined or "couple" in joined:
                    header = cells
                    break
            if not header:
                rej[(event, division, "no header row", url)] += 1
                continue
            low = [c.lower() for c in header]
            name_idx = next((i for i, c in enumerate(low)
                             if "competitor" in c or "couple" in c), 1)
            bib_idx = next((i for i, c in enumerate(low) if c == "bib"),
                           len(header))
            judges = [header[i] for i in range(name_idx + 1, bib_idx)]
            # "Count"-header tables are the Y/N/Alt callback prelim layout
            # (verified against the whole corpus: every one of them also
            # carries a "Sum" column); "Place"-header tables are finals,
            # already individually ranked with no ties to reconcile.
            # "Competitor"-header tables (no leading rank column at all --
            # Pro-Am/Average-scored rounds) are a third layout: place
            # actually lives in a trailing "Place" column, populated by
            # the site ONLY for the top group (always a clean 1..k, no
            # ties or gaps -- verified against the whole corpus) and left
            # blank below that (DECISIONS.md [43]).
            is_count_table = low[0].strip() == "count"
            is_avg_table = low[0].strip() == "competitor"
            sum_idx = next((i for i, c in enumerate(low) if c.strip() == "sum"), None)
            avg_idx = next((i for i, c in enumerate(low) if c.strip() == "avg"), None)
            site_place_idx = next((i for i, c in enumerate(low) if c.strip() == "place"), None)
            # "Count"-header tables only (verified against the whole
            # corpus: every one of the 3,408 of them has both) -- Promote
            # holds "X" for every advancing row (outright Y or alternate
            # alike); Alt then narrows an "X" row down to which alternate
            # rank it is ("ALT1"/"ALT2"/...), blank for an outright Y.
            # DECISIONS.md [59].
            promote_idx = next((i for i, c in enumerate(low) if c.strip() == "promote"), None)
            alt_idx = next((i for i, c in enumerate(low) if c.strip() == "alt"), None)

            table_rows = []
            for cells in rows:
                if cells is header:
                    continue
                if len(cells) < name_idx + 2:
                    rej[(event, division, "row has too few cells", url)] += 1
                    continue
                name = cells[name_idx]
                if (not name or name.lower() in ("competitor", "couple")
                        or "competed" in name.lower()):
                    rej[(event, division, "blank or stray name cell", url)] += 1
                    continue
                marks = {}
                for j, jn in enumerate(judges):
                    ci = name_idx + 1 + j
                    if ci < len(cells) and cells[ci]:
                        marks[jn] = cells[ci].upper()
                sum_val = None
                if sum_idx is not None and sum_idx < len(cells) and cells[sum_idx].strip():
                    try:
                        sum_val = float(cells[sum_idx].strip())
                    except ValueError:
                        sum_val = None
                avg_val = None
                if avg_idx is not None and avg_idx < len(cells) and cells[avg_idx].strip():
                    try:
                        avg_val = float(cells[avg_idx].strip())
                    except ValueError:
                        avg_val = None
                site_place = None
                if site_place_idx is not None and site_place_idx < len(cells):
                    site_place = cells[site_place_idx].strip() or None
                promoted = (promote_idx is not None and promote_idx < len(cells)
                            and cells[promote_idx].strip().upper() == "X")
                alt_val = None
                if alt_idx is not None and alt_idx < len(cells):
                    alt_val = cells[alt_idx].strip().upper() or None
                table_rows.append({
                    "name": name, "marks": marks, "lead": cells[0].strip(),
                    "sum_val": sum_val, "avg_val": avg_val, "site_place": site_place,
                    "promoted": promoted, "alt_val": alt_val,
                })

            # "Count"-header tables: the leading Count cell is trusted
            # AS-IS for every promoted row (Promote="X") rather than
            # recomputed -- DECISIONS.md [60]. It already reflects the
            # site's real tie handling, which this scrape can't always
            # reproduce from Sum alone: the page's own footer text reads
            # "lowest sum used as tiebreaker ... all ties broken by head
            # judge," and verified against the whole corpus, 2,899 of
            # 3,408 Count-header tables already show a clean standard
            # (gapped) rank straight off the page (e.g.
            # "1,1,1,1,1,1,7,8,8,...,8,18,..."); the rest have some
            # same-Sum rows broken into distinct consecutive numbers by
            # something beyond Sum (the head-judge override the footer
            # text describes), which a Sum-only recomputation could never
            # reproduce. A standard (gapped) rank by Sum is still computed
            # for the rows the page gives NO Count number at all --
            # everyone below the callback line -- continuing the
            # numbering after the last explicit Count value, in whichever
            # direction THIS table's own point scale says is better
            # (`higher_is_better`, parsed from this same header cell's
            # "Y=.../N=..." legend -- DECISIONS.md [64]). NOT universal:
            # confirmed live, 3,036 of 3,408 Count-header tables use
            # "Y=10, ALT1=4.5, ALT2=4.3, ALT3=4.2, N=0" (a HIGHER sum
            # wins), the other 372 use "Y=1, ALT1=2.1, ALT2=2.2,
            # ALT3=2.3, N=3" (a LOWER sum wins) -- a previous version of
            # this code assumed lower-is-better UNIVERSALLY (`[60]`,
            # verified only against one lower-is-better table), backwards
            # for the 89% majority: confirmed live, "DC Swing eXperience
            # 2024"'s "Jack & Jill Leader Advanced Prelims" (a
            # higher-is-better table) had its single BEST non-promoted
            # competitor ("Brittney Bush," sum=24.2, the closest of
            # anyone to the callback line) at `place=41`, dead last of
            # the non-promoted group, instead of `place=27`, right after
            # the promoted group.
            rank_by_sum = {}
            explicit_max = 0
            if is_count_table:
                explicit_leads = [int(r["lead"]) for r in table_rows
                                   if r["promoted"] and r["lead"].isdigit()]
                explicit_max = max(explicit_leads, default=0)
                sorted_sums = sorted((r["sum_val"] for r in table_rows
                                       if r["sum_val"] is not None and not r["promoted"]),
                                      reverse=bool(higher_is_better))
                for i, score in enumerate(sorted_sums):
                    rank_by_sum.setdefault(score, explicit_max + i + 1)

            # "Competitor"-header (Avg-scored) tables: trust the site's own
            # explicit Place for the top group as-is (it's more precise
            # than the rounded, displayed Avg -- verified live: two rows
            # both displaying Avg=92.20 still got different site places, 1
            # and 2, so treating equal DISPLAYED Avg as a genuine tie would
            # be wrong here, unlike the exact discrete Y/N-derived Sum
            # values above). Below that explicit group, Avg is the only
            # signal available at all, so it drives a standard (gapped)
            # rank for everyone left -- continuing the numbering after the
            # site's own top group, not restarting at 1.
            rank_by_avg = {}
            if is_avg_table:
                explicit = [r for r in table_rows if r["site_place"]]
                avg_rank_start = len(explicit) + 1
                sorted_avgs = sorted((r["avg_val"] for r in table_rows
                                       if r["avg_val"] is not None and not r["site_place"]),
                                      reverse=True)
                for i, score in enumerate(sorted_avgs):
                    rank_by_avg.setdefault(score, avg_rank_start + i)

            place_ctr = 0
            for r in table_rows:
                place_ctr += 1
                if is_count_table and r["promoted"] and r["lead"].isdigit():
                    place = int(r["lead"])
                elif is_count_table and r["sum_val"] is not None and rank_by_sum:
                    place = rank_by_sum[r["sum_val"]]
                elif is_avg_table and r["site_place"]:
                    place = int(r["site_place"])
                elif is_avg_table and r["avg_val"] is not None and rank_by_avg:
                    place = rank_by_avg[r["avg_val"]]
                else:
                    # place: leading cell if numeric (finals), else running order
                    pm = re.match(r"^(\d+)(st|nd|rd|th)?$", r["lead"])
                    place = int(pm.group(1)) if pm else place_ctr
                if is_count_table:
                    if r["alt_val"]:
                        m = re.match(r"^ALT(\d+)$", r["alt_val"])
                        callback = "A%s" % m.group(1) if m else r["alt_val"]
                    else:
                        callback = "Y" if r["promoted"] else "N"
                else:
                    # finals ("Place"-header) and Pro-Am/Average-scored
                    # ("Competitor"-header) tables carry no advancement
                    # signal at all -- there's no "next round" to advance
                    # out of (DECISIONS.md [59]).
                    callback = ""
                rows_out.append({
                    "event": event,
                    "event_year": year,
                    "event_date": event_date,
                    "division": division,
                    "place": place,
                    "competitors": strip_tier_labels(r["name"]),
                    # the page's own text, kept when a tier label was stripped from it ([148])
                    "page_competitors": r["name"] if strip_tier_labels(r["name"]) != r["name"] else "",
                    "callback": callback,
                    "judge_marks": json.dumps(r["marks"]) if r["marks"] else "",
                    "source_url": url,
                })

    rows_out = drop_duplicate_pages(rows_out, rej)

    os.makedirs(DEST, exist_ok=True)
    catalog.save("eepro_rejections", [
        {"event": ev, "division": div, "reason": why, "source_url": u, "count": c}
        for (ev, div, why, u), c in sorted(rej.items())])

    catalog.save("eepro_results", rows_out)

    # one row per distinct event instance (native id = the URL slug)
    editions = OrderedDict()
    for r in rows_out:
        m = re.search(r"/results/([^/]+)/", r["source_url"])
        native_id = m.group(1) if m else r["source_url"]
        ed = editions.get(native_id)
        if ed is None:
            editions[native_id] = {
                "native_event_id": native_id,
                "event": r["event"],
                "event_year": r["event_year"],
                "event_date": r["event_date"],
                "n_rows": 1,
                "competitors": {r["competitors"]},
                "divisions": {r["division"]},
                "source_url": "https://eepro.com/results/%s/" % native_id,
            }
        else:
            ed["n_rows"] += 1
            ed["competitors"].add(r["competitors"])
            ed["divisions"].add(r["division"])
    editions_out = []
    for ed in editions.values():
        editions_out.append({
            "native_event_id": ed["native_event_id"],
            "event": ed["event"],
            "event_year": ed["event_year"],
            "event_date": ed["event_date"],
            "n_rows": ed["n_rows"],
            "n_competitors": len(ed["competitors"]),
            "divisions": sorted(ed["divisions"]),
            "competitor_names": sorted(ed["competitors"]),
            "source_url": ed["source_url"],
        })
    catalog.save("eepro_event_editions", editions_out)

    dropped = sum(rej.values())
    print("rows kept: %d, tables rejected: %d" % (len(rows_out), dropped))
    undated = sorted({e["native_event_id"] for e in editions_out if not e["event_date"]})
    print("events with a start date: %d of %d%s" % (len(editions_out) - len(undated), len(editions_out),
          (" (no date for: %s)" % ", ".join(undated)) if undated else ""))
    print("wrote %s" % OUT)
    print("event editions: %d -> %s" % (len(editions_out), EDITIONS_OUT))


if __name__ == "__main__":
    main()
