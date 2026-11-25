"""Stage 3 of the merge/clean/model pipeline (DECISIONS.md [72] --
replaces 05_model_input/route_competitions.py, which used to split
merged_results.csv into four separate files by the same evidence this
computes; Todd's own correction, that a competition's category is a
per-row fact, not a reason to fragment the table): adds ONE computed
column, competition_bucket, to every row -- Todd's redesign (DECISIONS.md
[39]/[49]) still applies to how it's decided: the crosswalk match and
WSDC's own placement evidence, not division-text guessing.

Reads merged_results (this folder, produced by merge_wsdc.py) plus
wsdc_placements, and writes `results` -- the pipeline's final,
consumer-facing table (DECISIONS.md [83], formerly `competitions`): every
merged_results row, with columns renamed and reordered for readers
(RESULTS_COLUMNS below; `division` is dropped once it has decided the
bucket -- `wsdc_division` carries it), `event_edition_name` and
`event_edition_date` taken from event_editions (DECISIONS.md [194]), and
competition_bucket, one of:

  wsdc_pointed_leveled  WSDC-matched event, WSDC has a confirmed
                        placement for this competition, and it's one of
                        the six point-ladder divisions (Newcomer ->
                        Champion).
  wsdc_pointed_other    same as above but for WSDC's other real,
                        tracked-but-not-laddered divisions (Masters,
                        Sophisticated, Invitational, Juniors,
                        Professional, Teacher).
  wsdc_event_other      WSDC-matched event, but THIS competition
                        (division) has no WSDC placement evidence at all
                        (Strictly, Routine, Pro-Am, ...). Scraped data
                        only.
  non_wsdc_event        the event itself never crosswalk-matched to a
                        WSDC edition at all. Scraped data only.

## How competition_bucket is decided

Computed from confirmed WSDC evidence only -- never from `is_recognized`/
the join outcome, so a prelim row or a finalist whose own identity never
resolved (neither has a WSDC placement of their own) still gets the right
bucket by way of ANY other record in the same (WSDC event, division)
competition that does. `wsdc_competition_kind`, built directly from
wsdc_index (independent of which rows happened to join or end up
WSDC-only), maps every (event, division) WSDC has real placement evidence
for to "wsdc_pointed_leveled" or "wsdc_pointed_other"; every row's
(wsdc_event_id, wsdc_event_date, division) is looked up in it -- an
uncrosswalked event (blank wsdc_event_id) can never be a hit, so
non_wsdc_event falls out of this same mechanism rather than needing a
separate check.

merged_results.csv already carries `wsdc_division` (division's WSDC full
name, e.g. "ADV" -> "Advanced" -- DECISIONS.md [63], added by
merge_wsdc.py) alongside the `division` abbreviation everything here
still joins on, so this file does no column renaming or translation of
its own -- it only adds competition_bucket, on top of whatever
merged_results.csv already has.

Usage: py calculated_fields.py
"""
import datetime
import json
import os
import re
import sys
from collections import Counter, defaultdict

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", ".."))  # the repo root: config.py
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".."))  # Data Modelling: catalog.py
import config  # noqa: E402
import catalog  # noqa: E402

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from constants import load_wsdc_index, WSDC_POINTED_DIVISIONS  # noqa: E402
import identity_info as II  # noqa: E402

OUT = catalog.path("primary_results")

# results column -> merged_results column it comes from (DECISIONS.md [83]); results' own order.
# `division` is used above for competition_bucket and dropped here -- wsdc_division carries it.
RESULTS_COLUMNS = {
    "event_edition_id": "event_edition_id",
    "wsdc_event_id": "wsdc_event_id",
    "event_edition_date": None,  # from event_editions ([194])
    "event_edition_name": "event",
    "raw_division": "raw_division",
    "wsdc_division": "wsdc_division",
    "round": "round",
    "role": "role",
    "total_competitors": "total_competitors",
    "scoresheet_place": "scoresheet_place",  # the scraped source's place (a scoresheet's tie as printed, "5-6");
                                             # where it comes from is row_info.result.place_source ([155]/[157])
    "wsdc_place": "wsdc_result",  # WSDC's record of the placing ([62]/[153])
    "callback": "callback",
    "points": "points",
    "identity": "identity",
    "competitor_name": "raw_name",
    "row_info": "row_info",
    "couple_key": "couple_key",  # the partner is the other row with this key ([134]); partner_identity dropped
    "proam_side": "proam_side",
    "judge_marks": "judge_marks",
    "judge_wsdc_ids": None,  # computed: {judge name: wscid} from judge_identity ([207])
    "source": "source",
    "source_url": "source_url",
    "result_from_wsdc": "result_from_wsdc",
    "result_from_other_source": "result_from_other_source",
    "competition_bucket": "competition_bucket",
}


def edition_names_and_dates():
    """event_edition_id -> (name, start date), from event_editions (DECISIONS.md [194]): WSDC's own
    name for the edition (status notes removed), else the name most of its scraped rows carry; the
    start date from WSDC's backup, else a scraped page, else the 1st of WSDC's month. Replaces
    [114]'s majority-of-scraped-rows name and [83]'s scraped-else-WSDC-month date."""
    return {e["event_edition_id"]: (e["event_edition_name"], e["start_date"]) for e in catalog.load("primary_event_editions")}


def final_field_sizes(rows):
    """(event_edition_id, wsdc_division, role) -> size of a WSDC-pointed final whose
    scraped page lists fewer finalists than WSDC records (DECISIONS.md [119]). Some
    platforms publish only the ranked top 5 -- danceconvention's Korea Westival 2018
    Novice final has 5 couples, WSDC 15 followers (10 as "F") -- so the scraped
    total_competitors (5) undercounts. The size is the larger of the two counts, never
    their sum: an unmatched scraped name's WSDC record is a WSDC-only row of its own,
    and adding them would count that dancer twice."""
    scraped, wsdc = {}, {}
    for r in rows:
        if r["round"] != "final" or r["role"] not in ("leader", "follower") or not r["wsdc_division"]:
            continue
        key = (r["event_edition_id"], r["wsdc_division"], r["role"])
        if r["source"] and r["total_competitors"] is not None:
            scraped[key] = max(scraped.get(key, 0), r["total_competitors"])
        if r["result_from_wsdc"]:
            wsdc[key] = wsdc.get(key, 0) + 1
    return {k: wsdc[k] for k in scraped if wsdc.get(k, 0) > scraped[k]}


def main():
    print("loading merged rows, WSDC index...", flush=True)
    merged_rows = catalog.load("merged_results")
    wsdc_index = load_wsdc_index()
    print("  %d merged rows, %d WSDC placement (event,division,role,wscid) keys"
          % (len(merged_rows), len(wsdc_index)), flush=True)

    wsdc_competition_kind = {}
    for (event_id, event_date, division_abbr, role, wscid) in wsdc_index:
        kind = "wsdc_pointed_leveled" if division_abbr in WSDC_POINTED_DIVISIONS else "wsdc_pointed_other"
        wsdc_competition_kind[(event_id, event_date, division_abbr)] = kind

    counts = {}
    for r in merged_rows:
        if not r["event_edition_id"].startswith("wsdc:"):
            bucket = "non_wsdc_event"
        else:
            bucket = wsdc_competition_kind.get(
                (r["wsdc_event_id"], r["wsdc_event_date"], r["division"]), "wsdc_event_other")
        r["competition_bucket"] = bucket
        counts[bucket] = counts.get(bucket, 0) + 1
    print("  " + ", ".join("%s: %d" % (k, counts[k]) for k in
          ("wsdc_pointed_leveled", "wsdc_pointed_other", "wsdc_event_other", "non_wsdc_event")), flush=True)

    editions = edition_names_and_dates()
    missing = {r["event_edition_id"] for r in merged_rows} - set(editions)
    if missing:
        raise SystemExit("event_editions lacks %d of results' editions (e.g. %s) -- run "
                         "03_primary/editions/event_editions.py first" % (len(missing), sorted(missing)[0]))
    folded = merge_context_spellings(merged_rows)
    print("  name keys at the same events as a WSDC dancer whose name they spell, the context agreeing, folded in "
          "(DECISIONS.md [237]): %d (%s)" % (len(folded), ", ".join("%s -> %s" % kv for kv in sorted(folded.items())[:6])),
          flush=True)
    sizes = final_field_sizes(merged_rows)
    judge_ids = {(j["event_edition_id"], j["judge_name"]): j["wscid"] for j in catalog.load("judge_identity")
                 if j["where_named"] == "scoresheet" and j["wscid"]}
    results = []
    for r in merged_rows:
        row = {col: r[src] for col, src in RESULTS_COLUMNS.items() if src}
        if r["round"] == "final" and (r["event_edition_id"], r["wsdc_division"], r["role"]) in sizes:
            # the page's count stays; WSDC's larger one is noted ([148]; was the value, [119])
            info = json.loads(row["row_info"]) if row["row_info"] else {}
            info.setdefault("result", {}).update(
                total_competitors_wsdc=sizes[(r["event_edition_id"], r["wsdc_division"], r["role"])])
            row["row_info"] = II.dumps(info)
        name, start = editions[r["event_edition_id"]]
        row["event_edition_name"] = name or r["event"]
        row["event_edition_date"] = start
        row["judge_wsdc_ids"] = None
        if r["judge_marks"] and judge_ids:
            try:
                ids = {k: judge_ids[(r["event_edition_id"], k)] for k in json.loads(r["judge_marks"])
                       if (r["event_edition_id"], k) in judge_ids}
            except ValueError:
                ids = {}
            row["judge_wsdc_ids"] = json.dumps(ids, ensure_ascii=False) if ids else None
        results.append(row)
    print("  finals where WSDC records more finalists than the page lists (noted in row_info): %d" % len(sizes),
          flush=True)
    print("  event_edition_name/_date from event_editions; %d rows without a date"
          % sum(1 for r in results if not r["event_edition_date"]), flush=True)
    catalog.save("primary_results", results)
    review = identity_review(results)
    catalog.save("identity_review", review)
    n_new = append_name_candidates(review)
    print("  confirmed_name_changes.csv: %d new name/id pairs to decide appended (DECISIONS.md [143])" % n_new,
          flush=True)
    n_alias = append_alias_candidates(results)
    print("  confirmed_name_changes.csv: %d near-miss aliases to decide appended (DECISIONS.md [168])" % n_alias,
          flush=True)
    n_evid = append_evidence_name_candidates(results)
    print("  confirmed_name_changes.csv: %d name keys a WSDC id's own evidence names, to decide, appended "
          "(DECISIONS.md [236])" % n_evid, flush=True)
    print("  identity_review: %d rows whose row_info.identity names other ids, %d identities"
          % (len(review), len({r["identity"] for r in review})), flush=True)

    print("wrote %s" % OUT)


LEVEL_RANK = {"Newcomer": 1, "Novice": 2, "Intermediate": 3, "Advanced": 4, "All-Stars": 5, "Champions": 6}


def merge_context_spellings(rows):
    """A name key that spells a WSDC dancer's registered name (names_alike: a nickname, a short form, a
    one-letter variant) and competes at the same events joins that dancer when the context agrees
    (DECISIONS.md [237]). [234]'s merge never folds two identities seen at one event; here sharing
    events is evidence for, not against, when everything else fits: Sam / Samuel Lucas, Matt / Matthew
    Grevett. All of: the two never danced in the same round; their years within 3 of each other; their
    levels fit (in the same or an adjacent year, never two or more levels apart); their main area is the
    same (where most of their events were: the state or province in the US, Canada and Australia, else
    the country); their main role is the same (80%+ of rows), where both have one; they never partnered
    each other; Todd hasn't said they're different people; and the dancer is the key's only such
    candidate. Checked against WSDC dancers whose results carry two names (the same person) and pairs
    of registrations sharing a surname (different people): with names this alike, the different-people
    pairs that pass were one person registered twice. A different first name (a married name, a family
    member) isn't a spelling, and context can't tell those apart: they aren't matched here.
    In place; returns the keys folded."""
    import statistics
    sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "crosswalks"))
    import dancer_identity
    from dancer_identity import names_alike, norm_name, load_confirmed, build_wsdc_display_names
    if not dancer_identity.NICKNAMES:
        dancer_identity.NICKNAMES.update(dancer_identity.load_nicknames())
    confirmed, display = load_confirmed(), build_wsdc_display_names()
    area = {}
    for e in catalog.load("primary_event_editions"):
        c, st = e.get("country"), e.get("state_province")
        area[e["event_edition_id"]] = ("%s/%s" % (c, st)) if st and c in ("US", "USA", "United States", "CA", "Canada",
                                                                          "AU", "Australia") else c
    year = lambda r: r["wsdc_event_date"].year if r["wsdc_event_date"] else None  # noqa: E731
    prof = defaultdict(lambda: {"rounds": set(), "events": set(), "years": set(), "roles": Counter(),
                                "areas": Counter(), "levels": defaultdict(list), "names": Counter(), "partners": set()})
    for r in rows:
        ident = r["identity"] or ""
        if not ident or ident == "redacted" or ident.startswith("ambiguous:"):
            continue
        p = prof[ident]
        p["rounds"].add((r["event_edition_id"], r["source"], r["raw_division"], r["division"], r["round"], r["role"]))
        if r["event_edition_id"] not in p["events"]:
            p["events"].add(r["event_edition_id"])
            if area.get(r["event_edition_id"]):
                p["areas"][area[r["event_edition_id"]]] += 1
        y = year(r)
        if y:
            p["years"].add(y)
            if r["wsdc_division"] in LEVEL_RANK:
                p["levels"][y].append(LEVEL_RANK[r["wsdc_division"]])
        if r["role"] in ("leader", "follower"):
            p["roles"][r["role"]] += 1
        if ident.startswith("n:"):
            p["names"][norm_name(r["raw_name"] or "")] += 1
        if r.get("partner_identity"):
            p["partners"].add(r["partner_identity"])

    def main_of(c, share=0.8):
        t = sum(c.values())
        if not t:
            return None
        k, n = c.most_common(1)[0]
        return k if n >= share * t else None

    def levels_fit(a, b):
        diffs = []
        for y, la in a["levels"].items():
            for dy in (0, -1, 1):
                if b["levels"].get(y + dy):
                    diffs.append(abs(statistics.median(la) - statistics.median(b["levels"][y + dy])))
                    break
        return bool(diffs) and max(diffs) <= 1

    by_surname = defaultdict(set)
    reg = {}
    for w, n in display.items():
        if w in prof:
            reg[w] = norm_name(n).split()
            if len(reg[w]) >= 2:
                by_surname[reg[w][-1]].add(w)
    target = {}
    for key, p in prof.items():
        if not key.startswith("n:") or not p["names"] or not p["years"]:
            continue
        name = p["names"].most_common(1)[0][0]
        a = name.split()
        if len(a) < 2 or len(a[0]) < 2:
            continue
        found = []
        for w in by_surname.get(a[-1], ()):
            q, b = prof[w], reg[w]
            mid_a, mid_b = [x for x in a[1:-1] if len(x) > 1], [x for x in b[1:-1] if len(x) > 1]
            if not names_alike(a, b) or (mid_a and mid_b and not set(mid_a) & set(mid_b)):
                continue
            if not p["events"] & q["events"] or p["rounds"] & q["rounds"] or not q["years"]:
                continue
            if max(min(q["years"]) - max(p["years"]), min(p["years"]) - max(q["years"])) > 3:
                continue
            ra, rb = main_of(p["roles"]), main_of(q["roles"])
            if (ra and rb and ra != rb) or key in q["partners"] or w in p["partners"]:
                continue
            if not levels_fit(p, q) or not p["areas"] or not q["areas"] \
                    or p["areas"].most_common(1)[0][0] != q["areas"].most_common(1)[0][0]:
                continue
            if confirmed.get((name, w)) == "different people":
                continue
            found.append(w)
        if len(found) == 1:
            target[key] = found[0]
    for r in rows:
        new = target.get(r["identity"])
        if new:
            info = json.loads(r["row_info"]) if r["row_info"] else {}
            info.setdefault("identity", {}).update(
                method="name_variant", basis="inferred",
                detail="'%s' here; %s at the same events, never in the same round, at the same level, in the same "
                       "area and role: the same dancer ([237])" % (r["raw_name"], display.get(new) or new))
            r["row_info"] = II.dumps(info)
            r["identity"] = new
        if r.get("partner_identity") in target:
            r["partner_identity"] = target[r["partner_identity"]]
    return target


# Alternatives that ask "is this name that dancer?" -- the ones a line in
# confirmed_name_changes.csv settles ([143]). Same-slot pairings and the like are
# settled by the merge rules, not a name decision.
NAME_REASONS = {"contested_name", "spelling_variant", "name_check_dropped", "page_name_differs",
                "loose_end_skipped", "outvoted", "printed_id_differs"}


def append_name_candidates(review):
    """Adds to Todd's confirmed_name_changes.csv every name/id pair worth a
    decision that isn't in it yet, decision blank (DECISIONS.md [143]): an
    alternative id in identity_review whose reason asks whether the name is that
    dancer (NAME_REASONS), registered with WSDC, on 2+ rows across 2+ events --
    one event is usually one mistyped entry. Lines already in the file are never
    changed; a blank decision does nothing until filled in. Returns how many
    lines it added."""
    import csv
    sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "crosswalks"))
    from dancer_identity import CONFIRMED_PATH, CONFIRMED_COLUMNS, norm_name, is_redacted, build_wsdc_display_names
    display = build_wsdc_display_names()
    have = set()
    if os.path.exists(CONFIRMED_PATH):
        with open(CONFIRMED_PATH, encoding="utf-8", newline="") as f:
            have = {(norm_name(r.get("scraped_name") or ""), (r.get("wscid") or "").strip()) for r in csv.DictReader(f)}
    years = {}
    for p in catalog.load("wsdc_placements"):
        y = years.setdefault(p["wscid"], [p["event_date"].year, p["event_date"].year])
        y[0], y[1] = min(y[0], p["event_date"].year), max(y[1], p["event_date"].year)
    pairs = {}
    for r in review:
        name = norm_name(r["competitor_name"] or "")
        if not name or is_redacted(name):
            continue
        for part in (r["alternatives"] or "").split(" | "):
            wscid, _, reasons = part.partition(": ")
            wscid = wscid.strip()
            found = set(re.findall(r"(?:^|; )([a-z_]+)", reasons)) & NAME_REASONS
            if not found or wscid not in display or (name, wscid) in have:
                continue
            p = pairs.setdefault((name, wscid), {"rows": 0, "events": set(), "reasons": Counter(), "identity": r["identity"],
                                                  "years": set()})
            p["rows"] += 1
            p["events"].add(r["event_edition_id"])
            p["reasons"].update(found)
            if r["event_date"]:
                p["years"].add(r["event_date"].year)
    new = sorted(((k, v) for k, v in pairs.items() if v["rows"] >= 2 and len(v["events"]) >= 2),
                 key=lambda kv: (-kv[1]["rows"], kv[0]))
    if not new:
        return 0
    columns = CONFIRMED_COLUMNS + ["n_events", "rows", "scraped_name_years", "wsdc_name_years"]
    with open(CONFIRMED_PATH, encoding="utf-8", newline="") as f:
        header = next(csv.reader(f), None) or columns
    with open(CONFIRMED_PATH, "rb") as f:
        f.seek(0, 2)
        size = f.tell()
        f.seek(max(size - 1, 0))
        ends_with_newline = size == 0 or f.read(1) == b"\n"
    with open(CONFIRMED_PATH, "a", encoding="utf-8", newline="") as f:
        if not ends_with_newline:
            f.write("\r\n")
        w = csv.DictWriter(f, fieldnames=header, lineterminator="\r\n", extrasaction="ignore")
        today = datetime.date.today().isoformat()
        for (name, wscid), v in new:
            wy = years.get(wscid)
            w.writerow({
                "scraped_name": name, "wscid": wscid, "wsdc_name": display.get(wscid, ""), "decision": "",
                "note": "added by the pipeline %s: currently %s; evidence on %d rows at %d events -- %s"
                        % (today, v["identity"], v["rows"], len(v["events"]),
                           ", ".join("%s x%d" % kv for kv in v["reasons"].most_common())),
                "n_events": len(v["events"]), "rows": v["rows"],
                "scraped_name_years": "%d-%d" % (min(v["years"]), max(v["years"])) if v["years"] else "",
                "wsdc_name_years": "%d-%d" % tuple(wy) if wy else ""})
    return len(new)


def append_evidence_name_candidates(results):
    """Adds to confirmed_name_changes.csv each name key (`n:<name>`) whose exact name a WSDC id's own
    explicit rows carry -- the id printed beside it, or WSDC's record of the result -- when no other id's
    rows do and the two never danced in the same round (DECISIONS.md [236]): Arthur Scott, a name key
    on 40 rows, is the name 18322 (Loki Scott) has printed beside it. merge_name_variants() folds in
    the ones that are spellings of the registered name; what's left is a married name, a chosen name
    or a nickname -- or a partner's id on the wrong row (Larry / Rebecca Hammett), so Todd decides.
    Decision blank; lines already in the file are never changed. Returns how many lines it added."""
    import csv
    sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "crosswalks"))
    from dancer_identity import CONFIRMED_PATH, CONFIRMED_COLUMNS, norm_name, build_wsdc_display_names
    display = build_wsdc_display_names()
    have = set()
    if os.path.exists(CONFIRMED_PATH):
        with open(CONFIRMED_PATH, encoding="utf-8", newline="") as f:
            have = {(norm_name(r.get("scraped_name") or ""), (r.get("wscid") or "").strip()) for r in csv.DictReader(f)}
    sorted_key = lambda n: " ".join(sorted(norm_name(n or "").split()))  # noqa: E731
    evidence = defaultdict(lambda: defaultdict(set))  # name -> WSDC id -> editions where its explicit rows carry it
    keys = defaultdict(lambda: {"rows": 0, "events": set(), "years": set(), "name": None})
    rounds = defaultdict(set)
    for r in results:
        ident = r["identity"] or ""
        rounds[ident].add((r["event_edition_id"], r["source"], r["raw_division"], r["wsdc_division"], r["round"], r["role"]))
        if re.fullmatch(r"[0-9]+", ident):
            info = r["row_info"] if isinstance(r["row_info"], dict) else json.loads(r["row_info"] or "{}")
            if (info.get("identity") or {}).get("basis") in ("explicit_page", "explicit_wsdc"):
                k = sorted_key(r["competitor_name"])
                if k and k != sorted_key(display.get(ident)):
                    evidence[k][ident].add(r["event_edition_id"])
        elif ident.startswith("n:"):
            k = keys[ident]
            k["rows"] += 1
            k["events"].add(r["event_edition_id"])
            k["name"] = k["name"] or r["competitor_name"]
            if r["event_edition_date"]:
                k["years"].add(r["event_edition_date"].year)
    years = {}
    for p in catalog.load("wsdc_placements"):
        y = years.setdefault(p["wscid"], [p["event_date"].year, p["event_date"].year])
        y[0], y[1] = min(y[0], p["event_date"].year), max(y[1], p["event_date"].year)
    new = []
    for key, v in keys.items():
        ids = evidence.get(sorted_key(v["name"]), {})
        if len(ids) != 1:
            continue
        wscid, eds = next(iter(ids.items()))
        name = norm_name(v["name"])
        if wscid not in display or (name, wscid) in have or rounds[key] & rounds[wscid]:
            continue
        new.append((name, wscid, key, v, len(eds)))
    if not new:
        return 0
    with open(CONFIRMED_PATH, encoding="utf-8", newline="") as f:
        header = next(csv.reader(f), None) or CONFIRMED_COLUMNS
    with open(CONFIRMED_PATH, "rb") as f:
        f.seek(0, 2)
        size = f.tell()
        f.seek(max(size - 1, 0))
        ends_with_newline = size == 0 or f.read(1) == b"\n"
    today = datetime.date.today().isoformat()
    with open(CONFIRMED_PATH, "a", encoding="utf-8", newline="") as f:
        if not ends_with_newline:
            f.write("\r\n")
        w = csv.DictWriter(f, fieldnames=header, lineterminator="\r\n", extrasaction="ignore")
        for name, wscid, key, v, n_eds in sorted(new, key=lambda x: (-x[3]["rows"], x[0])):
            wy = years.get(wscid)
            w.writerow({
                "scraped_name": name, "wscid": wscid, "wsdc_name": display.get(wscid, ""), "decision": "",
                "note": "added by the pipeline %s: %s's own evidence (id printed, or WSDC's record) carries this name "
                        "at %d event%s; %s, on %d rows at %d events, is never in the same round ([236])"
                        % (today, wscid, n_eds, "" if n_eds == 1 else "s", key, v["rows"], len(v["events"])),
                "n_events": len(v["events"]), "rows": v["rows"],
                "scraped_name_years": "%d-%d" % (min(v["years"]), max(v["years"])) if v["years"] else "",
                "wsdc_name_years": "%d-%d" % tuple(wy) if wy else ""})
    return len(new)


ALIAS_SKIP = ("rejected: not a WSDC id", "rejected: confirmed different people")  # no dancer, or decided


def append_alias_candidates(results):
    """Adds to confirmed_name_changes.csv the near-miss aliases worth a decision
    (DECISIONS.md [168]): names dancer_identity.py's alias rule ([135]) rejected or
    that lost a tie-break -- wsdc_aliases -- on 2+ independent events, the same bar as
    append_name_candidates(), unless there's no WSDC dancer to decide about or Todd
    has decided. "Both names in one competition" is the usual reason: a surname
    change listed both ways at one event (Elena Afonasova / Yelena Fedotova, [166]
    -- or two people). Decision blank; lines already in the file are never changed.
    Returns how many lines it added."""
    import csv
    sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "crosswalks"))
    from dancer_identity import CONFIRMED_PATH, CONFIRMED_COLUMNS, norm_name
    if not catalog.exists("wsdc_aliases"):
        return 0
    have = set()
    if os.path.exists(CONFIRMED_PATH):
        with open(CONFIRMED_PATH, encoding="utf-8", newline="") as f:
            have = {(norm_name(r.get("scraped_name") or ""), (r.get("wscid") or "").strip()) for r in csv.DictReader(f)}
    rows = Counter(norm_name(r["competitor_name"] or "") for r in results if r.get("source"))
    years = {}
    for p in catalog.load("wsdc_placements"):
        y = years.setdefault(p["wscid"], [p["event_date"].year, p["event_date"].year])
        y[0], y[1] = min(y[0], p["event_date"].year), max(y[1], p["event_date"].year)
    new = [a for a in catalog.load("wsdc_aliases")
           if a["status"] != "alias" and not a["status"].startswith(ALIAS_SKIP) and (a["n_events"] or 0) >= 2
           and (a["alias"], str(a["wscid"])) not in have]
    if not new:
        return 0
    with open(CONFIRMED_PATH, encoding="utf-8", newline="") as f:
        header = next(csv.reader(f), None) or CONFIRMED_COLUMNS
    with open(CONFIRMED_PATH, "rb") as f:
        f.seek(0, 2)
        size = f.tell()
        f.seek(max(size - 1, 0))
        ends_with_newline = size == 0 or f.read(1) == b"\n"
    today = datetime.date.today().isoformat()
    with open(CONFIRMED_PATH, "a", encoding="utf-8", newline="") as f:
        if not ends_with_newline:
            f.write("\r\n")
        w = csv.DictWriter(f, fieldnames=header, lineterminator="\r\n", extrasaction="ignore")
        for a in sorted(new, key=lambda a: (-a["n_events"], a["alias"])):
            w.writerow({
                "scraped_name": a["alias"], "wscid": a["wscid"], "wsdc_name": a["wsdc_name"], "decision": "",
                "note": "added by the pipeline %s: a near-miss alias (%s) -- %d events, %d WSDC-backed, %d with the id printed"
                        % (today, a["status"], a["n_events"], a["n_wsdc_backed"] or 0, a["n_printed"] or 0),
                "n_events": a["n_events"], "rows": rows.get(a["alias"], 0),
                "scraped_name_years": "%s-%s" % (a["first_year"], a["last_year"]) if a["first_year"] else "",
                "wsdc_name_years": "%d-%d" % tuple(years[str(a["wscid"])]) if str(a["wscid"]) in years else ""})
    return len(new)


def identity_review(results):
    """The review list for identities (DECISIONS.md [136]; replaces
    dancer_aliases_name_review, contested_rows_unresolved and loose_end_review):
    every `results` row whose identity_info names another id, with how its
    identity was chosen and each alternative and why. Sorted by how many such
    rows the identity has, most first, so a fix that settles many rows is
    reviewed first."""
    out = []
    for r in results:
        info = (json.loads(r["row_info"]) if r["row_info"] else {}).get("identity", {})
        if not info.get("alternatives"):
            continue
        out.append({
            "identity": r["identity"], "competitor_name": r["competitor_name"],
            "event_edition_id": r["event_edition_id"], "event": r["event_edition_name"],
            "event_date": r["event_edition_date"], "raw_division": r["raw_division"],
            "wsdc_division": r["wsdc_division"], "round": r["round"], "role": r["role"], "place": r["scoresheet_place"] or r["wsdc_place"],
            "method": info.get("method"), "basis": info.get("basis"),
            "alternatives": " | ".join("%s: %s" % (a["wscid"], "; ".join(
                x["reason"] + (" (%s)" % x["detail"] if x.get("detail") else "") for x in a["reasons"]))
                for a in info["alternatives"]),
            "source": r["source"], "source_url": r["source_url"]})
    per_identity = Counter(r["identity"] for r in out)
    for r in out:
        r["identity_rows"] = per_identity[r["identity"]]
    return sorted(out, key=lambda r: (-r["identity_rows"], r["identity"], r["event_date"] or datetime.date.min,
                                      r["event_edition_id"], r["raw_division"] or ""))


if __name__ == "__main__":
    main()
