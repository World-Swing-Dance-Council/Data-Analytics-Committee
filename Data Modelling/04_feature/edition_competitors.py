"""Every competitor at every edition: the results' dancers plus the results forms' competitor lists
(DECISIONS.md [225]).

The results only hold the dancers a scoresheet or WSDC's points record shows; for an edition with no
scraped scoresheets that is only its finalists. The WSDC results form's "Competitors List" names every
dancer who entered a WSDC Jack & Jill (02_intermediate/extract_competitor_lists.py) -- many list every
competitor at the event, Strictly and routines included ([233]) -- so for 2023-26 it fills in the rest of
the field.

Each name on a form is matched to the identity the results use, first rule that applies:

  1. id_given        the WSDC id the form prints beside the name, when that dancer's registry name
                     agrees with it (the ids are typed in by the event, and some are wrong);
  2. edition         a dancer in the edition's own results with the same name (accents, case,
                     bracketed nicknames and word order ignored);
  3. edition_close   else one in the edition's results whose name is very close (difflib >= 0.9,
                     and clearly closer than any other);
  4. alias           else the name's WSDC id from dancer_identity.py's aliases (the scraped name
                     resolved from placements, printed ids, spelling variants);
  5. registry_name   else exactly one WSDC registration with that name;
  6. results_name    else the identity 90%+ of the results' rows with that name carry;
  7. nearby_name     else exactly one dancer competing within a year of the edition (at other events)
                     whose name is names_alike() (dancer_identity.py): the same surname and a first
                     name that is the same, a short form ("Max" / Maximilian), a listed nickname or a
                     spelling variant, middle names ignored ("Luis Carreira" / Luis Tinoco Carreira);
                     or the same first name and a one-letter surname variant (Mowrey / Mowery). Never
                     a dancer already at the edition.
  8. unmatched       else `n:<name>`, as the results name a dancer without a WSDC id -- the same
                     key, so the same person lines up across the forms and the results.

Forms that give initials ("S Troy", the surcharge reports) skip 2-6 for: edition_initial (exactly one
dancer in the edition's results with that initial and surname) only -- matching "S Ganz" against the
whole registry was too often wrong. Forms that give first names only match by a printed id or not at all, and their
unmatched names stay tied to the edition (`n:<name>@<edition>`): every "Alex" isn't one person.

Forms that give initials also try series_initial: exactly one dancer with that initial and surname
at the event's other years (the edition's own results having none), then nearby_initial: exactly one
dancer with that initial and surname competing anywhere within a year of the edition (not at it).
Tested by hiding each edition's own results from the matching ([233]): of form names the edition's
results identify, nearby_name named 4,854 rightly and 17 otherwise (most of those the same dancer
under two identities in the results), nearby_initial 450 rightly and 1 otherwise. Then, within each edition, a form
name still unmatched and a results competitor the form doesn't list are paired when their names fit
each other and nobody else (pair_leftovers(): nicknames, hyphens, initials) -- edition_pair. A form's
printed id against a different results id is listed for review (edition_competitors_review), not merged.

Writes edition_competitors, one row per edition and competitor: event_edition_id, identity,
competitor_name, in_results (any result there), in_jj_results (a WSDC Jack & Jill result: what the
form lists), in_form_list, form_match (the rule above), form_name, wsdc_id_given; and
edition_competitor_lists, one row per edition: how many competitors each source has, and its
results_coverage (the share of WSDC's own entrant counts the results hold) and attendance_grade (A the
results hold the field, else the form makes it whole: B full names, C initials, D first names; E
neither).

Usage: py edition_competitors.py   (after dancers.py; needs results_form_competitors)
"""
import difflib
import json
import os
import re
import sys
import unicodedata
from collections import Counter, defaultdict

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", ".."))  # the repo root: config.py
sys.path.insert(0, os.path.join(HERE, ".."))        # Data Modelling: catalog.py
sys.path.insert(0, os.path.join(HERE, "..", "03_primary", "crosswalks"))
import catalog  # noqa: E402
import dancer_identity  # noqa: E402
from dancer_identity import names_alike, norm_name  # noqa: E402

JJ_BUCKETS = {"wsdc_pointed_leveled", "wsdc_pointed_other"}  # WSDC Jack & Jill divisions: what the form lists


SQUARE_TAG_RE = re.compile(r"\[[^\]]*\]")
NOT_A_PERSON_RE = re.compile(r"^all-|\b(team|crew|troupe|company|swing club)\b")
NOT_A_NAME_RE = re.compile(r"\((leader|follower)\)|\bwith\s*$|:|\bjn?j\b|\bj&j\b|\bstrictly\b", re.I)


def tidy(raw):
    """A form's name to show for someone it alone names: country tags off, ALL CAPS in title case."""
    s = re.sub(r"\s+", " ", re.sub(r"\s*[\[(][A-Za-z]{2,3}[\])]", "", (raw or "").replace("?", ""))).strip(" -.")
    return s.title() if s.isupper() else s


def slugify(name):  # as normalize_sources.slugify: the results' n:<name> key
    ascii_only = unicodedata.normalize("NFKD", str(name)).encode("ascii", "ignore").decode("ascii")
    return re.sub(r"[^a-z0-9]+", "_", ascii_only.lower()).strip("_") or "unknown"


def sorted_key(name):
    """Word order ignored: "Smith John" and "John Smith" are one key."""
    return " ".join(sorted(name.split()))


def agrees(form_name, registry_name):
    """The form's name and the registry's (for the WSDC id the form prints) could be one person:
    close overall; the same surname and first initial; two words in common; or the same first name
    (a married name: Sloane Davidson / Sloane Keay) or a surname inside a hyphenated one
    (Melissa McRobbie-Toll / Melissa Toll). Only used with a printed id, which is evidence itself."""
    a, b = form_name.split(), registry_name.split()
    if not a or not b:
        return False
    if difflib.SequenceMatcher(None, sorted_key(form_name), sorted_key(registry_name)).ratio() >= 0.8:
        return True
    if a[-1] == b[-1] and a[0][0] == b[0][0]:
        return True
    if len(a) >= 2 and len(b) >= 2 and a[0] == b[0]:
        return True
    parts = lambda w: set(re.split(r"[- ]", " ".join(w)))  # noqa: E731
    return len(parts(a) & parts(b)) >= 2


def initial_key(name):
    """"s troy" -> "s troy"; "sam troy" -> "s troy": first initial and surname, for the forms that
    give only initials."""
    w = name.split()
    return "%s %s" % (w[0][0], w[-1]) if len(w) >= 2 else None


def fits(a, b):
    """Two names at one edition that could be one dancer: close; the same surname and first initial
    ("A Roach" / Abigail Roach); the same first name and a surname inside the other
    (Francois Constantin / Constantin-D'Amour); or a short first name (Brad / Bradley)."""
    a, b = norm_name(a or ""), norm_name(b or "")
    wa, wb = a.split(), b.split()
    if len(wa) < 2 or len(wb) < 2:
        return False
    if difflib.SequenceMatcher(None, sorted_key(a), sorted_key(b)).ratio() >= 0.85:
        return True
    la, lb = wa[-1].replace("-", " ").split(), wb[-1].replace("-", " ").split()
    same_last = wa[-1] == wb[-1] or set(la) & set(lb)  # whole surname parts: "C Lo" isn't Charlotte Ridgway
    if not same_last:
        return False
    fa, fb = wa[0].rstrip("."), wb[0].rstrip(".")
    return fa[0] == fb[0] and (len(fa) == 1 or len(fb) == 1 or fa == fb or
                               (min(len(fa), len(fb)) >= 3 and (fa.startswith(fb) or fb.startswith(fa))))


def pair_leftovers(rows, how):
    """Within each edition, a form name no rule matched and a Jack & Jill competitor in the results the
    form doesn't list are one dancer when they fit each other and nobody else (fits()): "Bradley
    Blashko" / Brad Blashko, "A Roach" / Abigail Roach. They become one row, the results' identity
    (form_match edition_pair) -- or the form's WSDC id where the results have only `n:<name>`. A form id
    and a different results id that fit are listed for review instead: maybe one dancer registered twice
    (Lauren Nelson 9982 / 21028). An unmatched form name that fits several such results competitors, and
only it fits them, is one of them, already counted: its row goes (edition_covered, counted only in
the run's summary). Returns the review rows."""
    review = []
    by_edition = defaultdict(list)
    for r in rows.values():
        by_edition[r["event_edition_id"]].append(r)
    for eid, rs in by_edition.items():
        forms = [r for r in rs if r["in_form_list"] and not r["in_results"]]
        results = [r for r in rs if r["in_jj_results"] and not r["in_form_list"]]
        if not forms or not results:
            continue
        cand = {id(f): [x for x in results if fits(f["form_name"], x["competitor_name"])] for f in forms}
        back = Counter(id(x) for xs in cand.values() for x in xs)
        for f in forms:
            if len(cand[id(f)]) > 1 and f["form_match"] == "unmatched" and all(back[id(x)] == 1 for x in cand[id(f)]):
                # "R Bourdon" fits Renee and Rachel Bourdon, both in the results and neither on the form:
                # whichever it is, they're counted already -- the form's row goes, the name unresolved
                how[f["form_match"]] -= 1
                how["edition_covered"] += 1
                del rows[(eid, f["identity"])]
                continue
            if len(cand[id(f)]) != 1 or back[id(cand[id(f)][0])] != 1:
                continue
            x = cand[id(f)][0]
            f_id, x_id = not f["identity"].startswith("n:"), not x["identity"].startswith("n:")
            if f["form_match"] == "id_given" and x_id:
                review.append({"event_edition_id": eid, "form_name": f["form_name"], "form_wscid": f["identity"],
                               "results_name": x["competitor_name"], "results_wscid": x["identity"],
                               "detail": "the form prints one WSDC id, the results have another, the names fit"})
                continue
            keep, drop = (f, x) if f_id and not x_id else (x, f)
            keep.update({"in_results": True, "in_jj_results": True, "in_form_list": True,
                         "form_match": "edition_pair", "form_name": f["form_name"],
                         "wsdc_id_given": f["wsdc_id_given"]})
            how[f["form_match"]] -= 1
            how["edition_pair"] += 1
            del rows[(eid, drop["identity"])]
    return review


def results_coverage(division_people):
    """edition -> the share of WSDC's entrants (its own counts, per WSDC Jack & Jill division and role)
    the results hold: each division-role's distinct competitors, capped at its count, over the counts.
    Missing where WSDC gives no counts (events outside WSDC, divisions before 2011)."""
    comp_of = {(d["event_edition_id"], d["source"], d["raw_division"], d["wsdc_division"]): d["competition_id"]
               for d in catalog.load("competition_divisions")}
    found = defaultdict(set)
    for (eid, source, raw, wsdc, role), people in division_people.items():
        cid = comp_of.get((eid, source, raw, wsdc))
        if cid:
            found[(cid, role)] |= people
    have, want = Counter(), Counter()
    for c in catalog.load("primary_competitions"):
        if c["wsdc_pointed"] and c["entrants"]:
            want[c["event_edition_id"]] += c["entrants"]
            have[c["event_edition_id"]] += min(len(found.get((c["competition_id"], c["role"]), ())), c["entrants"])
    return {eid: round(have[eid] / want[eid], 3) for eid in want}


def grade(has_scraped, coverage, style):
    """How complete the edition's competitor list is: A the results hold the field (90%+ of WSDC's
    entrants; or scraped, for an event WSDC gives no counts for), with rounds; else the form's list
    makes it whole -- B full names, C initials (identities only where matched), D first names
    (counts only); else E: the results' part of the field alone (leave out of attendance)."""
    if (coverage is not None and coverage >= 0.9) or (coverage is None and has_scraped):
        return "A"
    return {"full names": "B", "initials": "C", "first names only": "D"}.get(style, "E")


def wsdc_edition_id(event_id, month):  # as event_editions.wsdc_edition_id
    return "wsdc:%s:%s" % (event_id, month.strftime("%B %Y"))


def main():
    # ---- inputs
    wsdc_name = {}
    by_registry_name = defaultdict(set)
    for d in catalog.load("wsdc_dancers"):
        n = norm_name("%s %s" % (d["first_name"] or "", d["last_name"] or ""))
        if n:
            wsdc_name[d["wscid"]] = n
            by_registry_name[sorted_key(n)].add(d["wscid"])
    aliases = {}
    for a in catalog.load("dancer_aliases"):
        aliases.setdefault(sorted_key(norm_name(a["scraped_name"])), a["wscid"])

    if not dancer_identity.NICKNAMES:
        dancer_identity.NICKNAMES.update(dancer_identity.load_nicknames())
    editions, renamed, series_of, scraped, ed_year, ed_date = set(), {}, {}, set(), {}, {}
    for e in catalog.load("primary_event_editions"):
        editions.add(e["event_edition_id"])
        series_of[e["event_edition_id"]] = e["event_series_id"]
        if e["start_date"]:
            ed_year[e["event_edition_id"]] = int(str(e["start_date"])[:4])
            ed_date[e["event_edition_id"]] = e["start_date"]
        if e["scraped_sources"]:
            scraped.add(e["event_edition_id"])
        for old in (json.loads(e["row_info"]) if e["row_info"] else {}).get("id_history", []):
            renamed[old] = e["event_edition_id"]

    at_edition = defaultdict(dict)       # edition -> identity -> {name, jj}
    edition_names = defaultdict(lambda: defaultdict(Counter))  # edition -> name key -> identities
    edition_initials = defaultdict(lambda: defaultdict(set))   # edition -> "s troy" -> identities
    results_names = defaultdict(Counter)  # name key -> identities, everywhere
    ident_years = defaultdict(lambda: defaultdict(set))  # identity -> year -> editions
    ident_names = defaultdict(set)                        # identity -> its names
    amb_jj = {}                           # (edition, ambiguous:<name>) -> a Jack & Jill result there
    ambiguous_keys = set()                # the results' ambiguous:<name> identities (registered names with middle names too)
    division_people = defaultdict(set)    # (edition, source, raw division, WSDC division, role) -> people
    for r in catalog.load("primary_results"):
        ident = r["identity"]
        if ident:  # redacted rows still fill a division, for its coverage
            division_people[(r["event_edition_id"], r["source"], r["raw_division"], r["wsdc_division"],
                             r["role"])].add(ident if ident != "redacted" else id(r))
        if ident and ident.startswith("ambiguous:"):  # a list's ambiguous name is in the results here ([235])
            ambiguous_keys.add(ident)
            amb_jj[(r["event_edition_id"], ident)] = amb_jj.get((r["event_edition_id"], ident), False) \
                or r["competition_bucket"] in JJ_BUCKETS
        if not ident or ident == "redacted" or ident.startswith("ambiguous:"):
            continue
        eid = r["event_edition_id"]
        seen = at_edition[eid].setdefault(ident, {"name": None, "jj": False})
        seen["jj"] = seen["jj"] or r["competition_bucket"] in JJ_BUCKETS
        names = {norm_name(r["competitor_name"] or "")} | ({wsdc_name[ident]} if ident in wsdc_name else set())
        if eid in ed_year:
            ident_years[ident][ed_year[eid]].add(eid)
        ident_names[ident] |= names - {""}
        for n in names - {""}:
            seen["name"] = seen["name"] or n
            edition_names[eid][sorted_key(n)][ident] += 1
            results_names[sorted_key(n)][ident] += 1
            if initial_key(n):
                edition_initials[eid][initial_key(n)].add(ident)
    series_initials = defaultdict(lambda: defaultdict(set))  # series -> "s troy" -> identities, any year
    for eid, by_key in edition_initials.items():
        for ik, idents in by_key.items():
            series_initials[series_of.get(eid, eid)][ik] |= idents

    by_surname, by_initial = defaultdict(set), defaultdict(set)
    for ident, ns in ident_names.items():
        for n in ns:
            w = n.split()
            if len(w) >= 2:
                by_surname[w[-1][:4]].add(ident)
                by_initial[initial_key(n)].add(ident)

    def nearby(name, eid):
        """The one dancer competing within a year of the edition, not at it, whose name fits: by
        initial and surname for an initials name, else names_alike()."""
        y, w = ed_year.get(eid), name.split()
        if y is None or len(w) < 2:
            return None
        here = at_edition.get(eid, {})
        active = lambda i: i not in here and any(ident_years[i].get(yy) for yy in (y - 1, y, y + 1))  # noqa: E731
        if len(w[0]) == 1:
            found = {i for i in by_initial.get(initial_key(name), ()) if active(i)}
        else:
            found = {i for i in by_surname.get(w[-1][:4], ()) if active(i) and
                     any(len(n.split()) >= 2 and names_alike(w, n.split()) for n in ident_names[i])}
        return next(iter(found)) if len(found) == 1 else None

    series_people = defaultdict(set)  # series -> identities with a result at any of its editions
    for e_id, people in at_edition.items():
        series_people[series_of.get(e_id, e_id)] |= set(people)

    def series_name(name, eid):
        """The one dancer at the event's other editions, not this one, whose name fits (names_alike):
        a full name's series_initial, for a dancer outside nearby()'s year ([235])."""
        w = name.split()
        if len(w) < 2:
            return None
        here = at_edition.get(eid, {})
        found = {i for i in series_people.get(series_of.get(eid, eid), ()) if i not in here and
                 any(len(n.split()) >= 2 and names_alike(w, n.split()) for n in ident_names[i])}
        return next(iter(found)) if len(found) == 1 else None

    # ---- match each form name
    rows, unplaced, how, styles = {}, Counter(), Counter(), {}
    forms = []
    for c in catalog.load("results_form_competitors"):
        # a couple on one line ("Sepp & Heidi", a routine's entry) is two names ([235]); "Lisowska&Kecik",
        # no spaces, is a double surname
        parts = re.split(r"\s+&\s+", c["raw_name"] or "") if re.search(r"\s&\s", c["raw_name"] or "") else [c["raw_name"]]
        forms += [dict(c, raw_name=p) for p in parts]
    for c in forms:
        eid = wsdc_edition_id(c["wsdc_event_id"], c["wsdc_event_date"])
        eid = renamed.get(eid, eid)
        if eid not in editions:
            unplaced[c["filename"]] += 1
            continue
        styles[eid] = c["name_style"]
        # a country tag in square brackets ("Tunde Horvath [HU]") goes before matching; round ones
        # ("(FRA)") norm_name drops ([235])
        name = norm_name(SQUARE_TAG_RE.sub(" ", (c["raw_name"] or "").replace("?", " "))).strip(" -.")
        if not name:
            continue
        # a team or routine entry ("All-European Avalanche"), or a division's label caught in the list
        # ("Country Swing (Leader)", "Jackpot&Jill with")
        if NOT_A_PERSON_RE.search(name) or NOT_A_NAME_RE.search(c["raw_name"] or ""):
            how["not_a_person"] += 1
            continue
        key = sorted_key(name)
        given = c["wsdc_id_given"]
        here = edition_names.get(eid, {})
        ident, method = None, None
        style = c["name_style"]
        if given in wsdc_name and agrees(name, wsdc_name[given]):
            ident, method = given, "id_given"
        elif style == "first names only":
            pass  # "Alex": nothing to match on but a printed id
        elif style == "initials":
            ik = initial_key(name)
            in_series = series_initials.get(series_of.get(eid, eid), {}).get(ik, ())
            if ik and len(edition_initials.get(eid, {}).get(ik, ())) == 1:
                ident, method = next(iter(edition_initials[eid][ik])), "edition_initial"
            elif ik and not edition_initials.get(eid, {}).get(ik) and len(in_series) == 1:
                ident, method = next(iter(in_series)), "series_initial"  # the one A. Roach at this event's other years
            elif ik and not edition_initials.get(eid, {}).get(ik) and nearby(name, eid):
                ident, method = nearby(name, eid), "nearby_initial"  # the one A. Roach competing that year
            # not the registry: a name the edition's results lack, matched on "S Ganz" alone, was wrong
            # often enough (where scraped lists are complete, 536 such matches weren't in the results) ([225])
        elif key in here:
            ident, method = here[key].most_common(1)[0][0], "edition"
        else:
            close = sorted(((difflib.SequenceMatcher(None, key, k).ratio(), k) for k in here), reverse=True)[:2]
            if close and close[0][0] >= 0.9 and (len(close) == 1 or close[0][0] - close[1][0] >= 0.05):
                ident, method = here[close[0][1]].most_common(1)[0][0], "edition_close"
            elif key in aliases:
                ident, method = aliases[key], "alias"
            elif len(by_registry_name.get(key, ())) == 1:
                ident, method = next(iter(by_registry_name[key])), "registry_name"
            elif results_names.get(key):
                top, n = results_names[key].most_common(1)[0]
                if n >= 0.9 * sum(results_names[key].values()):
                    ident, method = top, "results_name"
            if ident is None and nearby(name, eid):
                ident, method = nearby(name, eid), "nearby_name"
            if ident is None and series_name(name, eid):
                ident, method = series_name(name, eid), "series_name"  # the one Ambre (Hireche) Nogueira at its other years
        if ident is None and style == "full names" and (len(by_registry_name.get(key, ())) >= 2
                                                         or "ambiguous:%s" % slugify(name) in ambiguous_keys):
            # a name 2+ registered dancers share (or one the results already hold as ambiguous), nothing
            # here settling which: the results' ambiguous identity, not a new person ([235]; [159])
            ident, method = "ambiguous:%s" % slugify(name), "registry_ambiguous"
        elif ident is None and (style in ("first names only", "initials") or len(name.split()) < 2):
            # kept to this edition: every "Alex", or "A Davis", isn't one person ([235])
            ident, method = "n:%s@%s" % (slugify(name), eid), "unmatched"
        elif ident is None:
            ident, method = "n:%s" % slugify(name), "unmatched"
        how[method] += 1
        row = rows.get((eid, ident))
        if row is None:
            rows[(eid, ident)] = {"event_edition_id": eid, "identity": ident,
                                  "competitor_name": wsdc_name.get(ident, name).title() if ident in wsdc_name
                                  else tidy(c["raw_name"]),
                                  "in_results": ident in at_edition.get(eid, {}) or (eid, ident) in amb_jj,
                                  "in_jj_results": at_edition.get(eid, {}).get(ident, {}).get("jj", False)
                                  or amb_jj.get((eid, ident), False),
                                  "in_form_list": True, "form_match": method, "form_name": c["raw_name"],
                                  "wsdc_id_given": given}
    # ---- the results' competitors the forms don't list
    for eid, people in at_edition.items():
        for ident, seen in people.items():
            if (eid, ident) not in rows:
                rows[(eid, ident)] = {"event_edition_id": eid, "identity": ident,
                                      "competitor_name": (wsdc_name.get(ident) or seen["name"] or "").title() or None,
                                      "in_results": True, "in_jj_results": seen["jj"], "in_form_list": False,
                                      "form_match": None, "form_name": None, "wsdc_id_given": None}
    review = pair_leftovers(rows, how)
    out = sorted(rows.values(), key=lambda r: (r["event_edition_id"], r["identity"]))
    catalog.save("edition_competitors", out)
    catalog.save("edition_competitors_review", review)

    # ---- per person: the editions only the lists place them at ([235]): 05's dancers counts them in
    # events and first/last seen, and adds the people with no result anywhere. First-name-only keys
    # (n:<name>@<edition>) are kept to their edition, so they aren't people to count.
    listed = defaultdict(list)
    for r in out:
        if r["in_form_list"] and not r["in_results"] and "@" not in r["identity"] \
                and not r["identity"].startswith(("redacted", "ambiguous:")):
            listed[r["identity"]].append(r)
    list_events = []
    for ident, rs in sorted(listed.items()):
        dates = [ed_date[r["event_edition_id"]] for r in rs if ed_date.get(r["event_edition_id"])]
        list_events.append({"identity": ident,
                            "name": Counter(r["competitor_name"] for r in rs if r["competitor_name"]).most_common(1)[0][0]
                            if any(r["competitor_name"] for r in rs) else None,
                            "list_events": len({r["event_edition_id"] for r in rs}),
                            "first_list_date": min(dates) if dates else None,
                            "last_list_date": max(dates) if dates else None})
    catalog.save("dancer_list_events", list_events)
    print("list-only events: %d people, %d events" % (len(list_events), sum(x["list_events"] for x in list_events)))

    # ---- per edition: what each source holds
    per = defaultdict(Counter)
    for r in out:
        p = per[r["event_edition_id"]]
        p["competitors"] += 1
        p["in_results"] += r["in_results"]
        p["in_jj_results"] += r["in_jj_results"]
        p["in_form_list"] += r["in_form_list"]
        p["form_only"] += r["in_form_list"] and not r["in_results"]
        p["jj_results_not_on_form"] += r["in_jj_results"] and not r["in_form_list"]
        p["form_unmatched"] += r["form_match"] == "unmatched"
    coverage = results_coverage(division_people)
    lists = [{"event_edition_id": eid, "form_name_style": styles.get(eid),
              "results_coverage": coverage.get(eid),
              "attendance_grade": grade(eid in scraped, coverage.get(eid), styles.get(eid)), **{k: p[k] for k in (
        "competitors", "in_results", "in_jj_results", "in_form_list", "form_only", "jj_results_not_on_form",
        "form_unmatched")}} for eid, p in sorted(per.items())]
    catalog.save("edition_competitor_lists", lists)

    forms = [l for l in lists if l["in_form_list"]]
    print("form names: " + ", ".join("%s %d" % kv for kv in how.most_common()), flush=True)
    if unplaced:
        print("  forms whose edition isn't in event_editions: %d (%d names)" % (len(unplaced), sum(unplaced.values())))
    print("editions: %d, %d with a form list; form lists add %d competitors the results don't have" % (
        len(lists), len(forms), sum(l["form_only"] for l in forms)), flush=True)
    print("grades: " + ", ".join("%s %d" % kv for kv in sorted(Counter(l["attendance_grade"] for l in lists).items())))
    print("review: %d possible two-id dancers -> %s" % (len(review), catalog.path("edition_competitors_review")))
    print("wrote %s" % catalog.path("edition_competitors"))


if __name__ == "__main__":
    main()
