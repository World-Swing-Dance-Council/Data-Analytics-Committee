"""Normalize the World Dance Registry JSON cache into one tidy results CSV.

Reads every cached event under "raw/scrapes/worlddanceregistry"
(written by wdr_scrape.py) and writes:

  wdr_results.csv         one row per competitor per round
  wdr_event_editions.csv  one row per distinct event (grouped by the
                          event's own UUID, embedded in every source_url)
                          -- same idea as wsdc_event_editions.csv, one
                          level up. Unlike the other three platforms this
                          source has no recurring native id to speak of --
                          each UUID already IS one specific edition, never
                          reused across years -- so this table has exactly
                          one row per cached event, but it's built the same
                          way for consistency with the other four sources'
                          editions tables the crosswalk step reads.

Payload anatomy:
    data.scoresData = {eventName, results: [round, ...]}
    round = {roundName, roundSubHeader, results: [block, ...]}
    block = {"data": [row, ...]}          row = [cell, ...]
    cell  = {"t": <type code>, "v": <string>}

Row 0 of a block is the HEADER row. A round holds one or more BLOCKS --
Jack & Jill prelims hold TWO (Leaders table, then Followers table), because
a J&J prelim scores each role separately. Every block is walked; skipping
the second would silently discard half of every J&J prelim.

Cell type codes actually used: 2 Callback (Y/N), 3 rank within block, 5
competitor name, 6 final placement, 9 judge column. `redacted: true` on a
round is INERT -- a redacted round still carries full names, bibs and marks,
so it is not treated as a reason to drop anything.

Cell type codes seen in the payload but deliberately NOT extracted (census
taken against the full cache, DECISIONS.md [35]): 4 Bib#, 7 "Scores Sum"
and 8 "Average" (both pure rollups of the type-9 judge marks already
captured -- redundant, not new information), 11 "Medal" (Gold/Silver/
Bronze; only seen on Pro-Am Strictly rounds, already out of scope), 12 a
per-opponent pairwise comparison grid (header like "1--1", "1--2", ...;
seen on finals rounds, including WSDC-pointed ones) -- genuinely
supplementary scoring detail beyond "who/what place/what marks," the same
granularity ceiling every other source's schema already has.

Two things this source does not give directly:
  - No date, anywhere (not even a year, most of the time) -- event_year is
    parsed from the event name when present and left blank otherwise. No
    WSDC-registry cross-reference, same simplification as eepro/dc.
  - Prelim judge marks are POINT VALUES (10.00 / 4.50 / 4.30 / 4.20 / 0.00),
    not the Y/A1/A2/A3/N vocabulary used elsewhere -- inverted back for
    consistency with the other three sources' judge_marks columns.

Kept, unlike wcs_elo's own normalizer: the CALLBACK column (cell type 2),
extended to the same concept added to the other three sources
(DECISIONS.md [59]). It's the advancement signal directly, already
sitting in the same payload at no extra cost -- wcs_elo left it out only
because wiring a new column into ITS specific downstream schema was out
of scope for that mission, not because it's not useful. Values are `Y`
(advance), `A1`/`A2`/... (alternate, in order), `S<n>` (eliminated --
collapsed to a plain `N` here, `[59]`: the number is WDR's own internal
stage/rank index for the eliminated group, not part of the Y/A1/A2/A3/N
vocabulary the other three sources share), or blank (finals, where
"advancement" isn't a meaningful concept). See ../../DECISIONS.md.

Usage: py wdr_clean.py
"""
import csv
import json
import os
import re
import sys
from collections import Counter, OrderedDict

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".."))
import config  # noqa: E402

DEST = config.dest_dir("raw", "scrapes", "worlddanceregistry")
CACHE = DEST  # raw cache and cleaned output now share one folder
OUT = os.path.join(DEST, "wdr_results.csv")
REJECTS = os.path.join(DEST, "wdr_rejections.csv")
EDITIONS_OUT = os.path.join(DEST, "wdr_event_editions.csv")

BASE = "https://scores.worlddanceregistry.com"
UUID_RE = re.compile(r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$")

POINTS_TO_MARK = {"10.00": "Y", "10": "Y", "4.50": "A1", "4.5": "A1",
                  "4.30": "A2", "4.3": "A2", "4.20": "A3", "4.2": "A3",
                  "0.00": "N", "0": "N"}


def role_word(header):
    """The role a prelim block scores, read off its name column header.

    J&J prelims label the column 'Leaders' or 'Followers'; other rounds
    don't carry a recognizable role word here and get "".
    """
    names = [c.get("v", "") for c in header if c.get("t") == 5]
    if len(names) == 1:
        n = names[0].strip().lower()
        if n.startswith("leader"):
            return "Leaders"
        if n.startswith("follower"):
            return "Followers"
    return ""


def unique_judge_keys(header):
    """Judge column labels, de-duplicated (a panel can repeat a first name)."""
    keys, seen = [], Counter()
    for c in header:
        if c.get("t") != 9:
            continue
        name = (c.get("v") or "").strip() or "judge"
        seen[name] += 1
        keys.append(name if seen[name] == 1 else "%s#%d" % (name, seen[name]))
    return keys


def normalize_round(uuid, event_name, event_year, rd, rows_out, rej):
    url = "%s/%s/rounds" % (BASE, uuid)
    name = (rd.get("roundName") or "").strip()
    sub = rd.get("roundSubHeader") or ""
    if not name:
        rej[(event_name, "?", "round with no roundName", url)] += 1
        return
    marks_are_points = "sum of yes" in sub.lower()

    for block in (rd.get("results") or []):
        rows = block.get("data") or []
        if len(rows) < 2:
            rej[(event_name, name, "block with no data rows", url)] += 1
            continue
        header = rows[0]
        rw = role_word(header)
        division = "%s - %s" % (name, rw) if rw else name
        judges = unique_judge_keys(header)
        types = [c.get("t") for c in header]
        has_final_place = any(c.get("t") == 6 for c in header)

        block_rows = []  # collected first, so a rank-fallback block can be
        # dense-ranked off the WHOLE block's scores before place is decided
        for row in rows[1:]:
            names, marks, place, rank, callback, sum_score, avg_score = \
                [], {}, None, None, "", None, None
            ji = 0
            for i, cell in enumerate(row):
                t = cell.get("t") if cell.get("t") is not None else (
                    types[i] if i < len(types) else None)
                v = (cell.get("v") or "").strip()
                if t == 5:
                    if v:
                        names.append(v)
                elif t == 6:
                    place = v
                elif t == 3:
                    rank = v
                elif t == 2:
                    callback = v
                elif t == 7:
                    sum_score = v
                elif t == 8:
                    avg_score = v
                elif t == 9:
                    key = judges[ji] if ji < len(judges) else "judge%d" % ji
                    ji += 1
                    if not v:
                        continue
                    marks[key] = POINTS_TO_MARK.get(v, v) if marks_are_points else v
            if not names:
                rej[(event_name, division, "row without competitor name", url)] += 1
                continue
            competitors = " and ".join(names[:2]) if len(names) >= 2 else names[0]
            block_rows.append({
                "competitors": competitors, "callback": callback,
                "marks": marks, "place": place, "rank": rank,
                "sum_score": sum_score, "avg_score": avg_score,
            })

        # Standard competition rank (RANK(), gaps -- 1,2,2,4, not dense
        # rank's 1,2,2,3) by total score for rank-fallback (non-final)
        # blocks -- DECISIONS.md [43]/[44]: WDR's own "#" column (cell
        # type 3) is plain row order, not a rank -- confirmed live, 19
        # competitors sharing the maximum possible "Scores Sum" (all
        # judges said Yes) were numbered 1-19 straight down the table
        # instead of all sharing 1st. Recomputed here off the "Scores Sum"
        # cell (type 7, redundant with judge_marks and so never its own
        # output column per [35], but exactly the signal a real rank
        # needs) -- descending, ties sharing the rank of the first (best)
        # tied row, the next distinct score's rank skipping ahead by the
        # tie group's size. Verified against the whole corpus before
        # shipping: every rank-fallback row across all 7 cached events has
        # a parseable Scores Sum.
        rank_by_score = {}
        if not has_final_place:
            sorted_scores = sorted(
                (round(float(r["sum_score"]), 2) for r in block_rows
                 if r["sum_score"] not in (None, "")),
                reverse=True)
            for i, score in enumerate(sorted_scores):
                rank_by_score.setdefault(score, i + 1)

        # Fallback for blocks with neither a genuine placement cell (type
        # 6) nor a Scores Sum to rank by (type 7) -- confirmed live
        # (DECISIONS.md [46]): 133 rows across 4 blocks, all percentage-
        # scored Pro-Am/All-American rounds, which carry an "Average" cell
        # (type 8) instead of Y/N callback marks and so never populate
        # sum_score at all. Same standard (gapped) rank convention as
        # Scores Sum above, computed off Average descending. Verified
        # against the whole corpus before shipping: all 133 previously-
        # rejected rows have a parseable Average.
        rank_by_avg = {}
        if not has_final_place:
            sorted_avgs = sorted(
                (round(float(r["avg_score"]), 2) for r in block_rows
                 if r["avg_score"] not in (None, "")),
                reverse=True)
            for i, score in enumerate(sorted_avgs):
                rank_by_avg.setdefault(score, i + 1)

        for r in block_rows:
            if r["place"]:
                p = r["place"]
            elif rank_by_score and r["sum_score"] not in (None, ""):
                p = rank_by_score[round(float(r["sum_score"]), 2)]
            elif rank_by_avg and r["avg_score"] not in (None, ""):
                p = rank_by_avg[round(float(r["avg_score"]), 2)]
            else:
                p = r["rank"]
            try:
                p = int(re.sub(r"[^0-9]", "", str(p)))
            except (TypeError, ValueError):
                rej[(event_name, division, "row with no usable placement", url)] += 1
                continue
            # S<n> ("eliminated, stage/rank n" -- WDR's own internal
            # numbering for the non-advancing group) collapses to a plain
            # N here (DECISIONS.md [59]): the shared Y/A1/A2/A3/N
            # vocabulary only cares THAT they didn't advance, not WDR's own
            # elimination-order number.
            raw_callback = r["callback"]
            callback = "N" if raw_callback.startswith("S") else raw_callback
            rows_out.append({
                "event": event_name,
                "event_year": event_year,
                "division": division,
                "place": p,
                "competitors": r["competitors"],
                "callback": callback,
                "judge_marks": json.dumps(r["marks"]) if r["marks"] else "",
                "source_url": url,
            })


def main():
    if not os.path.isdir(CACHE):
        raise SystemExit("no cache at %s -- run wdr_scrape.py first" % CACHE)
    files = sorted(f for f in os.listdir(CACHE)
                   if f.endswith(".json") and UUID_RE.match(f[:-5]))
    print("cached events: %d" % len(files))

    rows_out = []
    rej = Counter()

    for fn in files:
        uuid = fn[:-5]
        with open(os.path.join(CACHE, fn), encoding="utf-8", errors="replace") as f:
            doc = json.load(f)
        sd = ((doc.get("data") or {}).get("scoresData") or {})
        event_name = (sd.get("eventName") or "").strip()
        if not event_name:
            rej[("?", uuid, "event with no eventName", "%s/%s/rounds" % (BASE, uuid))] += 1
            continue
        ym = re.search(r"\b(20\d\d)\b", event_name)
        event_year = ym.group(1) if ym else ""
        for rd in sd.get("results") or []:
            normalize_round(uuid, event_name, event_year, rd, rows_out, rej)

    os.makedirs(DEST, exist_ok=True)
    with open(REJECTS, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["event", "round", "reason", "source_url", "count"])
        for (ev, rn, why, u), c in sorted(rej.items()):
            w.writerow([ev, rn, why, u, c])

    fieldnames = ["event", "event_year", "division", "place", "competitors",
                  "callback", "judge_marks", "source_url"]
    with open(OUT, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=fieldnames)
        w.writeheader()
        w.writerows(rows_out)

    # one row per distinct event instance (native id = the event's own UUID)
    editions = OrderedDict()
    for r in rows_out:
        m = re.search(r"/([0-9a-f-]{36})/rounds", r["source_url"])
        native_id = m.group(1) if m else r["source_url"]
        ed = editions.get(native_id)
        if ed is None:
            editions[native_id] = {
                "native_event_id": native_id,
                "event": r["event"],
                "event_year": r["event_year"],
                "n_rows": 1,
                "competitors": {r["competitors"]},
                "divisions": {r["division"]},
                "source_url": r["source_url"],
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
            "n_rows": ed["n_rows"],
            "n_competitors": len(ed["competitors"]),
            "divisions": "|".join(sorted(ed["divisions"])),
            "competitor_names": "|".join(sorted(ed["competitors"])),
            "source_url": ed["source_url"],
        })
    with open(EDITIONS_OUT, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=[
            "native_event_id", "event", "event_year", "n_rows",
            "n_competitors", "divisions", "competitor_names", "source_url"])
        w.writeheader()
        w.writerows(editions_out)

    print("rows kept: %d, rejected: %d" % (len(rows_out), sum(rej.values())))
    print("wrote %s" % OUT)
    print("event editions: %d -> %s" % (len(editions_out), EDITIONS_OUT))


if __name__ == "__main__":
    main()
