"""Match judges' names to WSDC dancer ids (DECISIONS.md [207]).

Judges are named in two places: each edition's WSDC results form (event_editions.judges, chief_judge;
2023 on, full names) and the scraped scoresheets (results.judge_marks keys: full names, first names
only -- eepro, scoring.dance, worlddanceregistry -- or initials -- danceconvention). No separate judges
dataset: event_editions and results gain the ids beside the names.

## Full names, on their own (careful)

A judge's full name gets a WSDC id when it is, in order:
  1. a name Todd confirmed for that dancer (Manual Inputs/confirmed_name_changes.csv, "same person";
     "different people" rules a dancer out);
  2. exactly one WSDC dancer's registered name (accents, case, spacing and punctuation ignored;
     Cyrillic transliterated: "Павел Катунин" -> "pavel katunin");
  3. a name results show the dancer going by (wsdc_aliases, status "alias", where it resembles the
     registered name -- not "nothing alike" pairs);
  4. the same with first and last name swapped;
  5. one dancer with that surname whose first name is a spelling or nickname of it ("Chuck Brown" ->
     Charles Brown; dancer_identity._first_alike);
  6. a near spelling (difflib >= 0.9) of exactly one Advanced-or-above dancer's name.
Where several dancers fit, the one at Advanced or above is taken if only one is; otherwise none --
judges are nearly always high-level dancers, and a blank is better than a wrong id.

## Short names, against the edition's known judges (relaxed -- Todd's idea)

Each edition's known judges are its results-form panel (matched as above), plus the full-name
scoresheet judges matched in that edition. A scoresheet key that's a first name only, initials, or a
full name that didn't match on its own takes the id of the one known judge it fits:
  - first name: the known judge's first name, or a nickname / spelling of it ("Sharole");
  - initials: the known judge's initials ("CB" -> Chuck Brown), only when no other known judge has them;
  - full name: name_relation() "same" with exactly one known judge.
Without known judges, short names stay unmatched.

Writes 03_primary/crosswalks/judge_identity (one row per name per edition, with its id and how it was
settled) and Data Quality Checks/03_primary_crosswalks_judge_identity_review.csv (the names left
without an id, most marks first). event_editions.py and calculated_fields.py read judge_identity.

Usage: py judge_identity.py   (after merge_wsdc.py, before event_editions.py)
"""
import difflib
import json
import os
import re
import sys
from collections import Counter, defaultdict

import duckdb

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "..", ".."))  # the repo root: config.py
sys.path.insert(0, os.path.join(HERE, "..", ".."))        # Data Modelling: catalog.py
sys.path.insert(0, HERE)
import catalog  # noqa: E402
import dancer_identity as DI  # noqa: E402

LEVEL_RANK = {"Newcomer": 1, "Novice": 2, "Intermediate": 3, "Advance": 4, "Advanced": 4, "All Star": 5,
              "All-Star": 5, "Champions": 6, "Champion": 6}
HIGH_LEVEL = 4      # Advanced or above
FUZZY = 0.9

CYRILLIC = dict(zip("абвгдеёжзийклмнопрстуфхцчшщъыьэюяіїєґ",
                    ["a", "b", "v", "g", "d", "e", "e", "zh", "z", "i", "y", "k", "l", "m", "n", "o", "p", "r",
                     "s", "t", "u", "f", "kh", "ts", "ch", "sh", "shch", "", "y", "", "e", "yu", "ya", "i", "yi",
                     "ye", "g"]))


# letters NFKD doesn't decompose, so norm_name() would drop them ("Orzeł" -> "orze") ([207])
SPECIAL = {"ł": "l", "Ł": "L", "ø": "o", "Ø": "O", "ß": "ss", "æ": "ae", "Æ": "AE", "œ": "oe", "Œ": "OE",
           "đ": "d", "Đ": "D", "þ": "th", "Þ": "Th", "ı": "i"}
UMLAUT_DE = {"ä": "ae", "ö": "oe", "ü": "ue", "Ä": "Ae", "Ö": "Oe", "Ü": "Ue"}


def fold(name, german=False):
    """A judge's name for comparing: notes dropped ("👑", "(38 rounds)", " - CJ for ..."), Cyrillic
    transliterated, special letters spelled out, accents and case folded, punctuation to spaces.
    german=True spells umlauts the German way ("Kölbener" -> "koelbener") instead of dropping them."""
    s = re.sub(r"\(.*?\)", " ", str(name or ""))
    s = "".join(SPECIAL.get(ch, ch) for ch in s)
    if german:
        s = "".join(UMLAUT_DE.get(ch, ch) for ch in s)
    s = re.sub(r"\s+-\s+.*$", "", s)
    s = "".join(CYRILLIC.get(ch, CYRILLIC.get(ch.lower(), ch)) for ch in s)
    s = DI.norm_name(s)
    return " ".join(re.sub(r"[^a-z0-9' ]+", " ", s).replace("'", "").split())


# nicknames that cross the first letter, trusted for judges: the curated Slavic/Polish list plus a few
# English ones ([207]). Otherwise the nickname list's pairs must share a first letter -- it links
# names that aren't one person ("Ivan" / "Jonathan", "Amy" / "Emily", "Robin" / "Robert").
CROSS_LETTER = {frozenset((full, short)) for full, shorts in DI.EXTRA_NICKNAMES.items() for short in shorts.split()}
CROSS_LETTER |= {frozenset(p) for p in (("elizabeth", "liz"), ("elizabeth", "lizzie"), ("elizabeth", "beth"),
                                         ("elizabeth", "betty"), ("william", "bill"), ("william", "billy"),
                                         ("robert", "bob"), ("robert", "bobby"), ("richard", "dick"),
                                         ("margaret", "peggy"), ("edward", "ted"), ("charles", "chuck"))}


def nickname(a, b):
    """Whether two first names are one person's by the nickname list, for judges: listed together, and
    sharing a first letter or among the trusted cross-letter pairs."""
    if not (DI._nick_group(a) & DI._nick_group(b)):
        return False
    return a[:1] == b[:1] or frozenset((a, b)) in CROSS_LETTER


def first_alike(a, b):
    """dancer_identity._first_alike for judges' full names: spelling, initials, a short form inside the
    long one -- and nicknames only by nickname() above."""
    a, b = a.replace(".", ""), b.replace(".", "")
    if not a or not b:
        return False
    if len(a) <= 2 or len(b) <= 2:
        return a[0] == b[0]
    if a[:3] == b[:3] or difflib.SequenceMatcher(None, a, b).ratio() >= 0.8 or \
            difflib.SequenceMatcher(None, DI._translit_fold(a), DI._translit_fold(b)).ratio() >= 0.8:
        return True
    short, long_ = sorted((a, b), key=len)
    if len(short) <= 5 and len(long_) >= len(short) + 3 and short[:3] in long_:
        return True
    return nickname(a, b)


def same_first(a, f):
    """A first name alone against a first name a known judge goes by: the same, a spelling of it, or a
    3-4 letter short form at the start of it ("Kris" / "Kristopher") -- same first letter; no nickname
    list ([207])."""
    if a == f:
        return True
    if len(a) < 3 or len(f) < 3 or a[0] != f[0]:
        return False
    short, long_ = sorted((a, f), key=len)
    # a short form of 3-4 letters at the start of the long one ("Kris" / "Kristopher", "Abi" / "Abigail");
    # longer ones are often a different name ("Flore" / "Florent", "Chris" / "Christine")
    return (len(short) <= 4 and long_.startswith(short)) or difflib.SequenceMatcher(None, a, f).ratio() >= 0.85


def initials(name):
    return "".join(t[0] for t in fold(name).split())


class Matcher:
    def __init__(self):
        self.dancers = {}                       # wscid -> (first, last), folded
        self.level = {}                         # wscid -> highest level rank in either role
        self.by_name = defaultdict(set)
        self.by_last = defaultdict(set)
        for d in catalog.load("wsdc_dancers"):
            w = str(d["wscid"])
            first, last = fold(d["first_name"]), fold(d["last_name"])
            if not (first or last):
                continue
            self.dancers[w] = (first, last)
            self.level[w] = max(LEVEL_RANK.get(d["dominate_role_highest_level"] or "", 0),
                                LEVEL_RANK.get(d["non_dominate_role_highest_level"] or "", 0))
            self.by_name[("%s %s" % (first, last)).strip()].add(w)
            de = ("%s %s" % (fold(d["first_name"], german=True), fold(d["last_name"], german=True))).strip()
            self.by_name[de].add(w)
            # dotted initials as one word: "B.J. Woolston" is "BJ Woolston"
            if "." in (d["first_name"] or ""):
                self.by_name[("%s %s" % (fold(d["first_name"].replace(".", "")), last)).strip()].add(w)
            if last:
                self.by_last[last.split()[-1]].add(w)
        self.aliases = defaultdict(set)
        for a in catalog.load("wsdc_aliases"):
            if a["status"] == "alias" and a["relation"] != "nothing alike":
                self.aliases[fold(a["alias"])].add(str(a["wscid"]))
        self.confirmed = defaultdict(dict)      # folded name -> {wscid: decision}
        for (name, w), decision in DI.load_confirmed().items():
            self.confirmed[fold(name)][str(w)] = decision
        self.high_names = {("%s %s" % fl).strip(): w for w, fl in self.dancers.items()
                           if self.level.get(w, 0) >= HIGH_LEVEL}
        self._cache = {}

    def _pick(self, cands, name):
        """One id from candidates: the only one, or the only Advanced-or-above one; None otherwise."""
        cands = {w for w in cands if self.confirmed.get(name, {}).get(w) != "different people"}
        if len(cands) == 1:
            return next(iter(cands)), ""
        high = {w for w in cands if self.level.get(w, 0) >= HIGH_LEVEL}
        if len(high) == 1:
            return next(iter(high)), ", the only one at Advanced or above"
        return None, ""

    def full(self, raw):
        """(wscid, method, candidates) for a full name on its own."""
        name = fold(raw)
        if name in self._cache:
            return self._cache[name]
        out = (None, None, [])
        if TWO_PEOPLE.search(str(raw or "")):  # "Dawn Garrish/Doug Rousar": two judges, not one
            self._cache[name] = (None, "two names in one", [])
            return self._cache[name]
        toks = name.split()
        same = [w for w, d in self.confirmed.get(name, {}).items() if d == "same person"]
        if len(toks) >= 2:
            if len(same) == 1:
                out = (same[0], "confirmed by Todd", same)
            else:
                swapped = " ".join(toks[1:] + toks[:1])
                # the whole registered name inside a longer one: an added married surname
                # ("Sharole Lashe Negrete" -> Sharole Lashe), a middle name
                inside = {w for t in toks[1:] for w in self.by_last.get(t, ())
                          if self.dancers[w][0] and set(" ".join(self.dancers[w]).split()) <= set(toks)
                          and len(" ".join(self.dancers[w]).split()) >= 2}
                nick = {w for w in self.by_last.get(toks[-1], ())
                        if first_alike(toks[0], self.dancers[w][0].split()[0] if self.dancers[w][0] else "")}
                if len(toks[0]) <= 2:  # an initial and a longer surname holding the registered one
                    nick |= {w for t in toks[1:] for w in self.by_last.get(t, ())   # ("S Lashe Negrete")
                             if self.dancers[w][0][:1] == toks[0][:1]
                             and set(self.dancers[w][1].split()) <= set(toks[1:])}
                exact = self.by_name.get(name, set()) | self.by_name.get(fold(raw, german=True), set())
                for cands, method in ((exact, "registered name"),
                                      (self.aliases.get(name, set()), "a name results show the dancer using"),
                                      (self.by_name.get(swapped, set()), "registered name, first and last swapped"),
                                      (inside, "registered name inside a longer one"),
                                      (nick, "surname and first initial" if len(toks[0]) <= 2 else
                                       "surname, first name a spelling or nickname of it")):
                    if cands:
                        w, why = self._pick(cands, name)
                        if w:
                            out = (w, method + why, sorted(cands))
                            break
                        out = (None, "ambiguous: " + method, sorted(cands))
                        break
                if out[0] is None and not out[1]:
                    # a near spelling of the whole name, but the surname near-identical and the first
                    # name alike too -- "Dawn Garrish" is not Dean Garrish
                    close = [c for c in difflib.get_close_matches(name, self.high_names, n=3, cutoff=FUZZY)
                             if difflib.SequenceMatcher(None, toks[-1], c.split()[-1]).ratio() >= 0.85
                             and difflib.SequenceMatcher(None, toks[0], c.split()[0]).ratio() >= 0.8]
                    if len(close) == 1:
                        out = (self.high_names[close[0]], "near spelling of an Advanced-or-above dancer",
                               [self.high_names[close[0]]])
        self._cache[name] = out
        return out


INITIAL_ONLY = "surname and first initial"
FREQUENT_EVENTS = 5     # a frequent judge: matched confidently as a judge at this many events or more
FREQUENT_YEARS = 2      # ... and judging within this many years of the event


def edition_year(eid):
    """The year in a WSDC edition id ("wsdc:142:March 2026"), else None."""
    m = re.search(r"(\d{4})$", eid or "")
    return int(m.group(1)) if m and eid.startswith("wsdc:") else None


def frequent_judges(rows, m, firsts):
    """first name -> {wscid: years judged}, for dancers matched confidently as judges at FREQUENT_EVENTS
    events or more -- by their own name, not through another rule's guess ([209])."""
    events, years = defaultdict(set), defaultdict(set)
    for r in rows:
        if r["wscid"] and r["method"] and "only known judge" not in r["method"] \
                and "only frequent judge" not in r["method"]:
            events[r["wscid"]].add(r["event_edition_id"])
            if edition_year(r["event_edition_id"]):
                years[r["wscid"]].add(edition_year(r["event_edition_id"]))
    out = defaultdict(dict)
    for w, eids in events.items():
        if len(eids) < FREQUENT_EVENTS or w not in m.dancers:
            continue
        names = set(firsts.get(w, set()))
        reg = m.dancers[w][0].split()
        if reg:
            names.add(reg[0])
        for f in names:
            if len(f) >= 3:
                out[f][w] = years[w]
    return out
TWO_PEOPLE = re.compile(r"/|&|\band\b|\+", re.I)


def gate_initials(m, rows):
    """A "surname and first initial" match stands only when the same dancer is matched confidently --
    by any other method -- as a judge somewhere ([207]): "KP Rutland" -> Ken Rutland, who judges
    as Ken Rutland; not "D Garrish" -> Dean Garrish (Dawn Garrish, a judge, isn't registered) or
    "L Schwimmer" -> Lacey Schwimmer (Laurie Schwimmer judges). Returns the ids that are confident."""
    return {r["wscid"] for r in rows if r["wscid"] and r["method"] and not r["method"].startswith(INITIAL_ONLY)
            and "only known judge" not in r["method"]}


def judge_firsts(j, m, firsts):
    """The first names a known judge (name, wscid) goes by: the one written, if written out (not an
    initial -- "D Canziani" says nothing about "Dawn"), and, for a matched judge, the WSDC dancer's
    registered first name and the first names of every full name they're matched under as a judge
    ("B Anderson" -> bryn; Ken Rutland -> ken, kenneth, kp) ([207])."""
    toks = fold(j[0]).split()
    out = {toks[0]} if len(toks) >= 2 and len(toks[0]) >= 3 else set()
    if j[1]:
        reg = (m.dancers.get(j[1]) or ("", ""))[0].split()
        out |= ({reg[0]} if reg else set()) | firsts.get(j[1], set())
    return out


def against_known(key, known, m=None, firsts=None):
    """The one known judge (name, wscid) a short or unmatched scoresheet key fits, with how."""
    k = fold(key)
    toks = k.split()
    firsts = firsts or {}
    if not toks:
        return None, None
    one = lambda hits: list({j[1] or j[0]: j for j in hits}.values())  # one judge written two ways is one
    if len(toks) == 1 and re.fullmatch(r"[A-Za-z]{2,3}", key.replace(".", "").strip()) and key.replace(".", "").isupper():
        hits = one([j for j in known if initials(j[0]) == k])
        if len(hits) == 1:
            return hits[0], "initials, the only known judge with them"
        if hits:
            return None, None
        # not anyone's initials: maybe a first name a judge goes by ("KP" -- Ken Rutland judges as KP Rutland)
        hits = one([j for j in known if j[1] and k in judge_firsts(j, m, firsts)]) if m else []
        return (hits[0], "first name the judge goes by, the only known judge it fits") if len(hits) == 1 else (None, None)
    if len(toks) == 1:
        # the same name, a listed nickname or a near spelling of a first name the known judge goes by --
        # not _first_alike()'s looser same-first-three-letters test ("Malia" is not Mia)
        first = toks[0]
        named = [(j, judge_firsts(j, m, firsts) if m else ({fold(j[0]).split()[0]} if len(fold(j[0]).split()) >= 2
                                                             and len(fold(j[0]).split()[0]) >= 3 else set()))
                 for j in known]
        hits = one([j for j, fs in named if first in fs])
        if not hits and len(first) >= 3:
            hits = one([j for j, fs in named for f in fs if same_first(first, f)])  # not Ryan/Bryan, Robin/Robert
        if len(hits) != 1:
            return None, None
        # another known judge with no WSDC id could be this first name too -- one written with the
        # same initial ("Dawn": D Blorstad, but also an unregistered "D Garrish"), or with the same
        # or an alike first name -- then it's not settled
        for j in known:
            if j[1] or j is hits[0]:
                continue
            jt = fold(j[0]).split()
            if not jt:
                continue
            f = jt[0]
            if (len(f) <= 2 and len(jt) >= 2 and f[0] == first[0]) or same_first(first, f):
                return None, None
        return hits[0], "first name, the only known judge it fits"
    hits = [j for j in known if j[1] and DI.name_relation(k, *self_parts(j))[:4] == "same"]
    return (hits[0], "full name, the only known judge it fits") if len(hits) == 1 else (None, None)


_PARTS = {}


def by_frequent(key, eid, known, frequent):
    """A lone first name the event's judges don't settle: the only frequent judge going by it who judged
    within FREQUENT_YEARS of the event ("Chantelle", Chicago Classic 2026 -> Chantelle Pianetta) --
    not when a known judge without an id at the event could have it ([209])."""
    k = fold(key)
    if len(k.split()) != 1 or len(k) < 3 or (key.replace(".", "").isupper() and len(k) <= 3):
        return None, None
    year = edition_year(eid)
    # the exact first name the judge goes by -- a guess with no evidence from the event takes no
    # spellings or short forms ("Marcus" isn't Marc Heldt, "Matthew" isn't Matt Auclair)
    fits = {w for w, yrs in frequent.get(k, {}).items()
            if year is None or any(abs(y - year) <= FREQUENT_YEARS for y in yrs)}
    if len(fits) != 1:
        return None, None
    for j in known:  # an unmatched judge here who could be this name
        jt = fold(j[0]).split()
        if not j[1] and jt and ((len(jt[0]) <= 2 and len(jt) >= 2 and jt[0][0] == k[0]) or same_first(k, jt[0])):
            return None, None
    return next(iter(fits)), "first name of the only frequent judge with it (judging within %d years)" % FREQUENT_YEARS


def self_parts(judge):
    """(first, last) for a known judge's name, folded."""
    toks = fold(judge[0]).split()
    return (toks[0], " ".join(toks[1:])) if len(toks) > 1 else (toks[0] if toks else "", "")


def match_all(m, confident=None, firsts=None, frequent=None):
    """(rows, review, review_info) -- every judge's name at every edition. With `confident` (ids matched
    confidently as a judge somewhere, from a first pass), a surname-and-first-initial match whose
    dancer isn't among them is left blank (gate_initials), before short names are matched against
    the edition's known judges -- so a rejected "D Garrish" can't lend its id to "Dawn"."""
    def full(name, edition_firsts=()):
        w, method, cands = m.full(name)
        if not w and method == "ambiguous: " + INITIAL_ONLY and edition_firsts:
            # an initial several dancers fit, settled by a first name among the event's judges
            # ("K Rudd": Keerigan or Keaton -- the scoresheets name "Keerigan") ([207])
            fit = [c for c in cands if (m.dancers[c][0].split() or [""])[0] in edition_firsts]
            if len(fit) == 1:
                w, method = fit[0], INITIAL_ONLY + ", the first name among the event's judges"
        if confident is not None and w and method.startswith(INITIAL_ONLY) and w not in confident:
            return None, "surname and first initial only, and that dancer isn't matched confidently as a judge", [w]
        return w, method, cands

    rows, review = [], Counter()
    review_info = {}
    # the scoresheets' judge names, per edition (read first: the forms use their first names)
    con = duckdb.connect()
    marks = defaultdict(Counter)        # edition id -> {key: rows}
    for eid, jm in con.execute("SELECT event_edition_id, judge_marks FROM read_parquet(?) "
                               "WHERE judge_marks IS NOT NULL AND judge_marks <> ''",
                               [catalog.path("merged_results")]).fetchall():
        try:
            for k in json.loads(jm):
                marks[eid][k] += 1
        except ValueError:
            continue

    def edition_firsts(eid):
        """First names among the edition's scoresheet judges ("Keerigan", or "Keerigan Rudd")."""
        return {fold(k).split()[0] for k in marks.get(eid, ()) if fold(k) and len(fold(k).split()[0]) >= 3}

    # 1. the results forms' panels: full names, careful rules
    panels = defaultdict(list)          # edition id -> [(name, wscid)]
    forms = catalog.load("results_form_officials")
    for o in forms:
        eid = "wsdc:%s:%s" % (o["wsdc_event_id"], o["wsdc_event_date"].strftime("%B %Y"))
        names = list(o["judges"] or []) + ([o["chief_judge"]] if o["chief_judge"] else [])
        ef = edition_firsts(eid)
        for name in dict.fromkeys(names):
            w, method, cands = full(name, ef)
            rows.append({"event_edition_id": eid, "judge_name": name, "where_named": "results form",
                         "wscid": w, "method": method if w else None, "n_marks": None})
            if name in (o["judges"] or []):
                panels[eid].append((name, w))
            if not w:
                review[(name, method or "no WSDC dancer by that name")] += 1
                review_info.setdefault((name, method or "no WSDC dancer by that name"), cands)

    # 2. the scoresheets' judges, edition by edition
    for eid, keys in sorted(marks.items()):
        settled = {}
        ef = edition_firsts(eid)
        for k in keys:  # full names on their own first
            if len(fold(k).split()) >= 2:
                w, method, cands = full(k, ef)
                if w:
                    settled[k] = (w, method)
        known = list(panels.get(eid, [])) + [(k, w) for k, (w, _) in settled.items()]
        known = list({(fold(n), w): (n, w) for n, w in known}.values())
        for k, n in keys.items():
            if k in settled:
                w, method = settled[k]
            else:
                hit, how = against_known(k, known, m, firsts) if known else (None, None)
                w = hit[1] if hit else None
                method = ("%s (%s)" % (how, hit[0])) if hit and w else None
                if not w and not hit and frequent:
                    w, method = by_frequent(k, eid, known, frequent)
                if not w:
                    why = ("known judge %s is not a WSDC dancer" % hit[0] if hit else
                           "too short to match without known judges" if len(fold(k).split()) < 2 and not known else
                           "short name fits none or several known judges" if len(fold(k).split()) < 2 else
                           full(k)[1] or "no WSDC dancer by that name")
                    review[(k, why)] += n
                    review_info.setdefault((k, why), full(k)[2] if len(fold(k).split()) >= 2 else [])
            rows.append({"event_edition_id": eid, "judge_name": k, "where_named": "scoresheet",
                         "wscid": w, "method": method, "n_marks": n})

    return rows, review, review_info


def main():
    DI.NICKNAMES.update(DI.load_nicknames())  # first-name nicknames ("chuck" / "charles"), as dancer_identity uses
    m = Matcher()
    print("matching judges to %d WSDC dancers..." % len(m.dancers), flush=True)
    # pass 1 learns who is matched confidently as a judge, and the first names each goes by; pass 2
    # applies the initials gate and those first names; pass 3 again, with what pass 2 added
    rows, _, _ = match_all(m)
    for _ in range(2):
        confident = gate_initials(m, rows)
        firsts = defaultdict(set)
        for r in rows:
            toks = fold(r["judge_name"]).split()
            # not a name matched surname-first, nor a word that is the dancer's surname ("Martin Maxence":
            # "martin" is Maxence Martin's surname, not a first name he goes by)
            if r["wscid"] and r["method"] and "only known judge" not in r["method"] and len(toks) >= 2 \
                    and "swapped" not in r["method"] and "only frequent judge" not in r["method"] \
                    and (not r["method"].startswith(INITIAL_ONLY) or r["wscid"] in confident) and len(toks[0]) >= 2 \
                    and toks[0] not in (m.dancers.get(r["wscid"]) or ("", ""))[1].split():
                firsts[r["wscid"]].add(toks[0])
        rows, review, review_info = match_all(m, confident, firsts, frequent_judges(rows, m, firsts))
    print("  surname-and-first-initial matches left blank by the gate: %d names" % sum(
        1 for (name, why) in review if why.startswith(INITIAL_ONLY)), flush=True)

    catalog.save("judge_identity", rows)
    names = {str(w): " ".join(p for p in fl if p) for w, fl in m.dancers.items()}
    catalog.save("judge_identity_review", [
        {"judge_name": name, "reason": why, "n": n,
         "candidates": ["%s %s" % (w, names.get(w, "")) for w in review_info.get((name, why), [])][:5]}
        for (name, why), n in review.most_common()])

    # coverage
    for where in ("results form", "scoresheet"):
        rs = [r for r in rows if r["where_named"] == where]
        weight = (lambda r: r["n_marks"] or 1)
        print("  %-12s names %5d, matched %5d (%.0f%%); weighted by %s: %.0f%%" % (
            where, len(rs), sum(1 for r in rs if r["wscid"]), 100.0 * sum(1 for r in rs if r["wscid"]) / max(1, len(rs)),
            "marks" if where == "scoresheet" else "editions",
            100.0 * sum(weight(r) for r in rs if r["wscid"]) / max(1, sum(weight(r) for r in rs))), flush=True)
    print("  methods: " + ", ".join("%s %d" % kv for kv in Counter(
        re.sub(r" \(.*\)$", "", r["method"]) for r in rows if r["method"]).most_common()), flush=True)
    print("wrote %s" % catalog.path("judge_identity"))


if __name__ == "__main__":
    main()
