"""Match each scraped event instance to its WSDC registry edition.

Reads the five "event editions" tables already sitting in
"02_intermediate/" -- eepro, danceconvention (dc), scoringdance (sd),
worlddanceregistry (wdr), and wsdc_registry -- and writes:

  event_crosswalk.csv            one row per scraped instance that found a
                                 confident WSDC match
  event_crosswalk_unmatched.csv  one row per scraped instance that didn't,
                                 with a reason

## Method (rewritten; supersedes the name-matching approach in
## DECISIONS.md [8]-[22])

Every version of this script has scored candidates by ROSTER RECALL: of the
dancers the WSDC registry places at a candidate edition, what fraction also
show up in the scraped field? A true match explains most of the roster; a
coincidence explains a sliver. That part was always right.

What changed is how CANDIDATES get generated in the first place. The
original approach tried to narrow candidates by matching event NAMES first
(a "franchise key" collapsed from the event name) and only then scoring by
recall -- which meant every naming quirk two platforms disagreed on (a
parenthetical alias, an abbreviation, a typo, a mid-name word insertion, a
franchise renamed mid-history, sometimes TWO simultaneous WSDC names for one
franchise) needed its own hand-verified fix before that event could even be
considered a candidate. Fifteen DECISIONS.md entries and ~25 hand-curated
aliases later, Todd's read of the situation was correct: **the name was
never the thing being verified -- roster recall was, every time.** The name
matching was only ever a performance optimization to avoid comparing every
scraped instance to all 2,666 WSDC editions, and it was silently rejecting
correct matches whenever the optimization's assumption (similar event names
-> same event) broke down, which turned out to be often.

So candidate generation is now: every WSDC edition within the scraped
instance's year +/-1, full stop -- no name comparison anywhere in this file.
Roster recall (or, where available, WSDC-id overlap) alone decides. This
trades more compute (roughly 220 comparisons per scraped instance instead
of a handful) for eliminating an entire class of maintenance: no alias table
to grow, no franchise-key edge cases, and no future new event can silently
fail to generate a candidate just because its name doesn't resemble WSDC's
own spelling of it.

Verified before being trusted, not assumed: re-running against the full
scraped dataset recovered every match the old alias table found (nothing
regressed) plus the entire remaining backlog of naming-only misses in one
pass, and the known false-positive checks from the old approach (regional
"Westie Fest" franchises must never cross-match each other; "NZ Open" must
never match "US Open") still resolve correctly -- roster recall was always
what prevented those, not the name filter.

Steps:
  1. Build the WSDC roster per (event_id, event_date) edition from
     wsdc_placements.csv + wsdc_dancers.csv.
  2. For each scraped instance, take every WSDC edition within year +/-1 of
     the scraped instance's own year as a candidate. Where the source gives
     a full date (danceconvention, scoring.dance, eepro's listing pages),
     only editions WSDC dates in that month or the next are candidates
     (DECISIONS.md [195]): without it, a scraped event whose WSDC results
     aren't published yet matched the previous year's edition on its
     returning field. worlddanceregistry gives only a year, so it keeps the
     year window.
     KNOWN LIMITATION: a franchise that ran two editions in the same
     calendar year (wcs_elo found this happens for New Year events) could
     be ambiguous here; not handled in this version.
  3. Score EVERY candidate, never stopping at the first one that looks good:
     for scoring.dance rows that already carry a WSDC id (wsdc_ids_seen),
     the id-overlap fraction against that candidate's own roster wscids is
     computed and preferred whenever nonzero (a stronger, more direct
     signal than name comparison); otherwise roster recall on normalized
     competitor names is used. The candidate with the single highest score
     wins -- a returning competitor's wscid, or a recurring event's
     regulars, can overlap with SEVERAL nearby years' editions of the same
     franchise, not just the true one, so "any overlap" was never enough;
     only the strongest one is trusted.
  4. Keep the best-scoring candidate if it clears RECALL_FLOOR (0.5, the
     same value wcs_elo settled on) AND is ELIGIBLE; otherwise the instance
     is unmatched. Eligibility exists because removing name-based candidate
     narrowing has a real cost, found empirically rather than assumed: a
     small, geographically concentrated dance scene can have MASSIVE roster
     overlap between two genuinely DIFFERENT local events, because the same
     ~30-50 people attend everything nearby. "Shakedown Swing" (Christchurch,
     NZ) scored 0.675 recall against "New Zealand Open Swing Dance
     Championships" -- a completely different event -- which OUTSCORED the
     true match ("Shakedown Swing" itself, a real WSDC edition one year off,
     recall 0.562). Fix: below HIGH_CONFIDENCE_RECALL (0.75), a candidate
     also needs to share at least one real, non-generic word with the
     candidate's own name (see significant_words/GENERIC_WORDS) -- "shakedown"
     is shared with "Shakedown Swing", nothing meaningful is shared with
     "New Zealand Open...". Above 0.75, or for any id-based match, the
     recall is trusted on its own regardless of naming -- see DECISIONS.md
     [23]. (Todd separately proposed restricting rosters to the Newcomer/
     Novice division, reasoning that WSDC rules force a Newcomer winner to
     move up so they rarely repeat across events -- tested directly against
     this exact case and it made the problem WORSE, not better: NZ's whole
     WCS scene is small enough that even Novice dancers repeat across
     events within a country/region. The idea is sound in general, it just
     doesn't rescue small-market cases, which is why the word-overlap guard
     below is the one actually implemented.)
  5. One-to-one per source (one_to_one(), DECISIONS.md [74]): when two
     instances from the SAME source land on the same WSDC edition, only the
     higher-recall one keeps it; the other is unmatched. This is what
     ultimately decides the Shakedown Swing case above -- once the real
     2018 instance was scraped (recall 0.906 against the August 2018
     edition), the 2017 instance's 0.562 "one year off" match turned out to
     be a WSDC edition that already belonged to a different year.

Couple rows ("Name1 and Name2") are split into individual names before
comparison, since the WSDC roster is per-individual.

Usage: py event_crosswalk.py
"""
import os
import re
import sys
import unicodedata
from collections import defaultdict

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", ".."))  # the repo root: config.py
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".."))  # Data Modelling: catalog.py
import config  # noqa: E402
import catalog  # noqa: E402

OUT = catalog.path("event_crosswalk")
UNMATCHED_OUT = catalog.path("event_crosswalk_unmatched")

RECALL_FLOOR = 0.5
# Above this, roster recall alone is trusted -- the overlap is strong
# enough that a coincidence is implausible regardless of naming. Below it
# (but still >= RECALL_FLOOR), a match additionally needs at least one
# shared SIGNIFICANT word with its candidate's name (see significant_words)
# -- found necessary, not assumed: a genuinely regional coincidence (two
# unrelated events sharing most of a small local dance community's roster)
# scored HIGHER (0.675) than the true match (0.562, "Shakedown Swing" vs
# "Shakedown Swing", a real WSDC edition one year off) for the same scraped
# instance -- see DECISIONS.md [23].
HIGH_CONFIDENCE_RECALL = 0.75
# Generic WCS-vocabulary words, on top of the usual stop words -- these
# appear in a huge fraction of event names ("Swing", "Open", "WCS", ...) so
# treating them as "shared" would defeat the point of the significant-word
# check entirely (every event shares "swing" with every other event).
GENERIC_WORDS = {"the", "a", "and", "of", "at", "in", "swing", "dance",
                 "open", "wcs", "west", "coast", "championship",
                 "championships", "classic", "festival", "fest",
                 "convention", "weekend", "jack", "jill", "world", "worlds"}

# A scraped instance with a full date may only match a WSDC edition dated its own month or the next
# (WSDC dates an event by the month it ENDS). Found necessary, not assumed: scoring.dance's Mountain
# Magic 2026 page (5 Nov 2026) matched WSDC's November 2025 edition at id recall 0.53, because WSDC
# had no 2026 results yet -- a returning field clears the floor against last year. Every other match
# with a full date sits in that window (DECISIONS.md [195]).
DATE_WINDOW_MONTHS = (0, 1)


def date_window_ok(scraped_date, wsdc_month):
    """True when a scraped full date allows this WSDC edition month, or there's no full date to check
    (worlddanceregistry gives only a year)."""
    if scraped_date is None or not hasattr(scraped_date, "month"):
        return True
    months = (wsdc_month.year - scraped_date.year) * 12 + wsdc_month.month - scraped_date.month
    return DATE_WINDOW_MONTHS[0] <= months <= DATE_WINDOW_MONTHS[1]


# source -> its catalog dataset of event editions
PLATFORMS = {
    "eepro": "eepro_event_editions",
    "danceconvention": "dc_event_editions",
    "scoringdance": "sd_event_editions",
    "worlddanceregistry": "wdr_event_editions",
}


def norm_name(name):
    """Diacritic-folded, lowercased, whitespace-collapsed name for comparison."""
    norm = unicodedata.normalize("NFKD", str(name))
    ascii_only = norm.encode("ascii", "ignore").decode("ascii")
    return re.sub(r"\s+", " ", ascii_only.lower()).strip()


def split_names(competitors_field):
    """'Name1 and Name2' -> ['Name1', 'Name2']; a single name -> [name]."""
    return [norm_name(n) for n in re.split(r"\s+and\s+", competitors_field, flags=re.I)
            if n.strip()]


def significant_words(name):
    """Words in an event name that actually distinguish it from other WCS
    events -- years and generic WCS vocabulary stripped, same idea as the
    old franchise_key() but deliberately NOT used to generate or filter
    candidates, only as a plausibility check on an already-scored match
    (see HIGH_CONFIDENCE_RECALL)."""
    n = re.sub(r"\b(19|20)\d\d\b", " ", str(name).lower())
    n = re.sub(r"[^a-z ]", " ", n)
    return {t for t in n.split() if t and t not in GENERIC_WORDS}


def extract_year(row, date_field, year_field):
    """The event's year: from its date where the source has one, else its year field."""
    if date_field and row.get(date_field):
        return row[date_field].year
    return row.get(year_field) if year_field else None


def build_wsdc_rosters():
    """(event_id, event_date) -> {"names": set(norm names), "wscids": set(wscid)}"""
    dancers = {r["wscid"]: norm_name("%s %s" % (r["first_name"], r["last_name"]))
               for r in catalog.load("wsdc_dancers")}
    rosters = defaultdict(lambda: {"names": set(), "wscids": set()})
    for r in catalog.load("wsdc_placements"):
        key = (r["event_id"], r["event_date"])
        name = dancers.get(r["wscid"])
        if name:
            rosters[key]["names"].add(name)
        rosters[key]["wscids"].add(r["wscid"])
    return rosters


def build_wsdc_editions():
    """Every WSDC edition as (event_id, event_date, event_name, year) -- no
    name-based keying at all; match_instance() filters this flat list by
    year alone and lets roster recall do the real work."""
    editions = []
    for r in catalog.load("wsdc_event_editions"):
        year = extract_year(r, "event_date", None)
        editions.append((r["event_id"], r["event_date"], r["event_name"], year))
    return editions


def match_instance(row, rosters, wsdc_editions):
    date_field = "event_date" if "event_date" in row else None
    year = extract_year(row, date_field, "event_year")
    candidates = ([e for e in wsdc_editions if e[3] is None or abs(e[3] - year) <= 1]
                  if year is not None else wsdc_editions)
    if date_field and row.get(date_field):  # a full date: its own month or the next only ([195])
        candidates = [e for e in candidates if date_window_ok(row[date_field], e[1])]

    scraped_names = set()
    for comp in row.get("competitor_names") or []:
        if comp:
            scraped_names.update(split_names(comp))

    scraped_ids = set(w for w in (row.get("wsdc_ids_seen") or []) if w)
    scraped_words = significant_words(row["event"])

    # Evaluate EVERY candidate uniformly and keep the single best ELIGIBLE
    # one -- a returning competitor's wscid, or a recurring event's
    # regulars, can overlap with several nearby years' editions of the same
    # franchise, not just the true one; "any overlap" is not enough, only
    # the STRONGEST overlap (by fraction of the candidate's own roster)
    # wins. id-based recall is preferred over name-based recall when both
    # are available on the same candidate, since it isn't vulnerable to
    # spelling/normalization noise.
    #
    # ELIGIBILITY is the [23] guard: recall alone is enough only above
    # HIGH_CONFIDENCE_RECALL, or when it's an id match (a real wscid
    # overlap is strong evidence on its own, no naming check needed either
    # way). Below that, at least one real (non-generic) shared word with
    # the candidate's own name is also required -- filtering by eligibility
    # BEFORE picking the best, not after, matters: rejecting only the
    # single highest-recall candidate post-hoc would have thrown away the
    # whole match instead of falling through to the true (lower-recall,
    # word-sharing) one sitting right below it in the same candidate list.
    best = None  # (recall, method, event_id, event_date, event_name, n_roster)
    for eid, edate, ename, _ in candidates:
        roster = rosters.get((eid, edate))
        if not roster or not roster["names"]:
            continue
        id_recall = (len(scraped_ids & roster["wscids"]) / float(len(roster["wscids"]))
                     if scraped_ids and roster["wscids"] else 0.0)
        name_recall = len(scraped_names & roster["names"]) / float(len(roster["names"]))
        # Take whichever signal is stronger for THIS candidate, never
        # "id whenever nonzero" -- found necessary, not assumed: a
        # recurring event's regular competitors keep the same wscid year
        # over year, so id-overlap between adjacent editions can be a
        # near-tie (0.733 vs 0.713) even when the name-based signal is
        # decisive (0.689 vs 0.860) -- scoring.dance's own "My Swing 2026"
        # (dated 2026-07-09 on its own page) was mismatched to WSDC's July
        # 2025 edition on exactly this basis, purely because id_recall was
        # trusted unconditionally over a far clearer name_recall. See
        # DECISIONS.md [27].
        if id_recall >= name_recall:
            recall, method = id_recall, "wsdc_id"
        else:
            recall, method = name_recall, "roster_recall"
        if recall < RECALL_FLOOR:
            continue
        eligible = (method == "wsdc_id" or recall >= HIGH_CONFIDENCE_RECALL
                    or bool(scraped_words & significant_words(ename)))
        if not eligible:
            continue
        if best is None or recall > best[0]:
            best = (recall, method, eid, edate, ename, len(roster["names"]))

    if best and best[0] >= RECALL_FLOOR:
        recall, method, eid, edate, ename, n_roster = best
        return {
            "match_method": method, "recall": round(recall, 3),
            "matched_event_id": eid, "matched_event_date": edate,
            "matched_event_name": ename, "n_wsdc_roster": n_roster,
        }
    return None


def one_to_one(matched):
    """Keep at most ONE scraped instance per (source, WSDC edition) -- the
    highest-recall one -- and return (kept, displaced). match_instance()
    scores each instance on its own against every WSDC edition within
    year+/-1, so when WSDC has no edition for a scraped year, that
    instance's regulars can still clear the floor against the NEXT year's
    edition (e.g. Shakedown Swing 2017, recall 0.562, landed on WSDC's
    August 2018 edition alongside Shakedown Swing 2018 itself, recall
    0.906). Both instances then join the same WSDC placements downstream,
    and dancer_identity.py triangulates the wrong year's names onto real
    wscids. A displaced instance is left unmatched rather than retried
    against its next-best candidate: the true edition for its year is
    exactly what's missing from WSDC. Across sources, sharing an edition is
    expected (two platforms covering the same event) and left alone.
    DECISIONS.md [74]."""
    best = {}
    for m in matched:
        key = (m["source"], m["matched_wsdc_event_id"], m["matched_wsdc_event_date"])
        if key not in best or m["recall"] > best[key]["recall"]:
            best[key] = m
    kept, displaced = [], []
    for m in matched:
        key = (m["source"], m["matched_wsdc_event_id"], m["matched_wsdc_event_date"])
        winner = best[key]
        if m is winner:
            kept.append(m)
            continue
        displaced.append({
            "source": m["source"], "native_event_id": m["native_event_id"],
            "scraped_event_name": m["scraped_event_name"], "scraped_date": m["scraped_date"],
            "n_scraped_competitors": m["n_scraped_competitors"], "source_url": m["source_url"],
            "reason": "best match WSDC %s (%s, recall %.3f) already taken by %s (recall %.3f)"
                      % (m["matched_wsdc_event_id"], m["matched_wsdc_event_date"].strftime("%B %Y"), m["recall"],
                         winner["scraped_event_name"], winner["recall"]),
        })
    return kept, displaced


def confidence_tier(method, recall):
    if method == "wsdc_id":
        return "id"
    if recall >= 0.8:
        return "high"
    return "medium"


def main():
    print("building WSDC rosters + edition list...", flush=True)
    rosters = build_wsdc_rosters()
    wsdc_editions = build_wsdc_editions()
    print("  %d WSDC editions with a roster, %d editions total"
          % (len(rosters), len(wsdc_editions)), flush=True)

    matched, unmatched = [], []
    for source, dataset in PLATFORMS.items():
        rows = catalog.load(dataset)
        print("%s: %d event instances" % (source, len(rows)), flush=True)
        for row in rows:
            date_field = "event_date" if "event_date" in row else "event_year"
            m = match_instance(row, rosters, wsdc_editions)
            base = {
                "source": source,
                "native_event_id": row["native_event_id"],
                "scraped_event_name": row["event"],
                "scraped_date": str(row[date_field]) if row.get(date_field) else None,  # a date or just a year
                "n_scraped_competitors": row.get("n_competitors"),
                "source_url": row.get("source_url", ""),
            }
            if m:
                matched.append(dict(base,
                    matched_wsdc_event_id=m["matched_event_id"],
                    matched_wsdc_event_name=m["matched_event_name"],
                    matched_wsdc_event_date=m["matched_event_date"],
                    match_method=m["match_method"],
                    recall=m["recall"],
                    confidence=confidence_tier(m["match_method"], m["recall"]),
                    n_wsdc_roster=m["n_wsdc_roster"]))
            else:
                unmatched.append(dict(base,
                    reason=("no WSDC edition in the scraped month or the next cleared recall >= %.2f"
                            if row.get("event_date") else
                            "no WSDC edition within year+/-1 cleared recall >= %.2f") % RECALL_FLOOR))

    matched, displaced = one_to_one(matched)
    unmatched.extend(displaced)
    if displaced:
        print("one-to-one: %d instance(s) lost a shared WSDC edition to a "
              "higher-recall instance from the same source" % len(displaced), flush=True)
        for d in displaced:
            print("  %s %s -> %s" % (d["source"], d["scraped_event_name"], d["reason"]), flush=True)

    catalog.save("event_crosswalk", matched)
    catalog.save("event_crosswalk_unmatched", unmatched)

    total = len(matched) + len(unmatched)
    print("matched: %d/%d (%.1f%%)" % (
        len(matched), total, 100.0 * len(matched) / total if total else 0))
    print("wrote %s and %s" % (OUT, UNMATCHED_OUT))


if __name__ == "__main__":
    main()
