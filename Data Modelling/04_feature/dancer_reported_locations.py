"""Where dancers say they live: danceconvention's reported hometowns, matched to dancers and placed
(DECISIONS.md [229]).

danceconvention's results pages give each dancer's home city and country as they registered it
(02_intermediate/dc_clean.py -> dc_dancer_locations, [228]). This keeps every report, dated, one row
per dancer, edition and place, so a dancer's moves stay visible -- and from it, one row per dancer
(dancer_reported_homes) that model_input.py joins onto dancers (05):

  reported_home_city / _state / _country   the place of the dancer's latest spell (below);
  reported_locations   JSON: every spell, oldest first -- a spell is a run of consecutive editions
                       reporting the same place -- with the place's point, its first and last
                       edition dates, the spellings the dancer typed, and each edition's entries
                       (own and as a partner). Where one edition gives two places, the one the dancer
                       entered more themselves (then more in all) is that edition's place; the other
                       is kept on the edition as `also_reported`.

Names to dancers: each name is matched to the identity the results give that name at the same event
(same results page): `page` (one identity), `page_id` (one WSDC id, the rest only `n:` rows of the
same name: the same person, some of whose rows weren't linked), or `page_close` (no exact name; one
results name at the event very close to it, in either script: "Мarina" typed with a Cyrillic М).
Several WSDC ids, or an `ambiguous:` identity, for one name at one event can't be split by name:
listed for review, not guessed. A name not in the event's results (only in contests outside them)
is listed too.

Places: each reported city is matched to GeoNames' populated places (01_raw/fetch_geonames.py),
by any of its names in any script ("Moskva", "Москва", "Moscow"), in the country given:
  region         the place in the state/province the text also gives ("Richmond, VA");
  largest        else the most populous place of that name in the country ("Austin, US": Texas);
  region_only    only a state/province is given ("Texas", "NSW"): state, no city or point;
  close          else a town of 20,000+ in the country spelt very nearly the same ("San Fracisco");
  country_fixed  the country is Afghanistan (a country list's first entry, left unchosen) or no
                 valid code, and the text is exactly the name of a city of 100,000+ elsewhere
                 ("Wellington, AF": New Zealand). Any other country a dancer gave is kept: "Riga"
                 under nine countries is dancers at the Riga event typing its city, not their home;
  unplaced       none of these: the text is kept, with no point, and listed for review.
Placeholders ("-", "-unspecified-", "NA", digits) are no location. Cyrillic letters typed inside
Latin text read as the Latin letters they look like ("Mіnsk"). Text is tidied before matching:
brackets and slashes split ("Brisbane (QLD)", "Saratov/Moskva": the first), prefixes and suffixes
that aren't part of the name dropped ("g. Sankt-Peterburg", "Taipei City", "Yongin-si"), a
trailing state taken as the state ("Tracy CA").

Personal data: city level, never filled in for a dancer who hid their name; keep it out of shared
outputs until Todd decides.

Writes dancer_reported_locations, dancer_reported_homes and dancer_reported_locations_review.
Usage: py dancer_reported_locations.py   (after calculated_fields.py; needs dc_dancer_locations and
the GeoNames files)
"""
import csv
import difflib
import json
import os
import re
import sys
import unicodedata
from collections import defaultdict

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", ".."))  # the repo root: config.py
sys.path.insert(0, os.path.join(HERE, ".."))        # Data Modelling: catalog.py
sys.path.insert(0, os.path.join(HERE, "..", "03_primary", "crosswalks"))
sys.path.insert(0, os.path.join(HERE, "..", "02_intermediate"))
import catalog  # noqa: E402
import config  # noqa: E402
from dancer_identity import norm_name  # noqa: E402
from dc_clean import _name_sim, _parts_alike  # noqa: E402

GEONAMES = os.path.join(config.data_root(), "01_raw", "reference", "geonames")
PLACEHOLDER = re.compile(r"^(?:-+|-?unspecified-?|n/?a|none|null|unknown|\d+|\W*)$", re.I)
PREFIX = re.compile(r"^(?:g\.|gorod|poselok|pos\.|selo|derevnya|city of)\s+", re.I)
SUFFIX = re.compile(r"(?:\s+(?:city|town|region|district|area|urban area|central city|metro|metropolitan area)"
                    r"|-(?:si|gu|shi|ku|gun))$", re.I)
LIST_DEFAULT = "AF"  # Afghanistan: the first entry of a country list, picked by not choosing
# Cyrillic letters typed inside Latin text ("Mіnsk", "Kiїv") read as the Latin letters they look like
LOOKALIKE = str.maketrans("аеорсухіїјАВЕКМНОРСТХІ", "aeopcyxiijABEKMHOPCTXI")


def fold(s):
    """Matching form of a place name: accents folded, case and punctuation ignored, St/Mt/Ft spelt out."""
    s = str(s)
    if re.search(r"[A-Za-z]", s):
        s = s.translate(LOOKALIKE)
    s = unicodedata.normalize("NFKD", s).lower()
    s = "".join(c for c in s if not unicodedata.combining(c))
    s = re.sub(r"[-‐‑‒–—_]", " ", s)
    s = re.sub(r"['’`.]", "", s)
    s = re.sub(r"\bst\b", "saint", s)
    s = re.sub(r"\bste\b", "sainte", s)
    s = re.sub(r"\bmt\b", "mount", s)
    s = re.sub(r"\bft\b", "fort", s)
    return re.sub(r"\s+", " ", s).strip()


class Gazetteer:
    def __init__(self):
        csv.field_size_limit(10 ** 9)
        self.admin1 = {}  # (country, code) -> name
        self.admin1_by_name = defaultdict(list)  # (country, folded name or code) -> code
        for row in csv.reader(open(os.path.join(GEONAMES, "admin1CodesASCII.txt"), encoding="utf-8"),
                              delimiter="\t"):
            cc, code = row[0].split(".")
            self.admin1[(cc, code)] = row[2] or row[1]
            for k in {fold(row[1]), fold(row[2]), fold(code)}:
                if k:
                    self.admin1_by_name[(cc, k)].append(code)
        self._towns = {}
        self.by_name = defaultdict(list)   # folded name (any) -> places
        self.by_main = defaultdict(list)   # folded main/ASCII name -> places
        for r in csv.reader(open(os.path.join(GEONAMES, "cities500.txt"), encoding="utf-8"),
                            delimiter="\t", quoting=csv.QUOTE_NONE):
            place = {"geonames_id": r[0], "name": r[1], "country": r[8], "admin1": r[10],
                     "latitude": float(r[4]), "longitude": float(r[5]), "population": int(r[14] or 0)}
            mains = {fold(r[1]), fold(r[2])}
            for k in mains:
                self.by_main[k].append(place)
            for k in mains | {fold(a) for a in r[3].split(",") if a}:
                if k:
                    self.by_name[k].append(place)
        # ASCII state abbreviations GeoNames doesn't list as names (AU uses numbers as codes)
        for cc, abbr, name in (("AU", "nsw", "New South Wales"), ("AU", "vic", "Victoria"),
                               ("AU", "qld", "Queensland"), ("AU", "sa", "South Australia"),
                               ("AU", "wa", "Western Australia"), ("AU", "tas", "Tasmania"),
                               ("AU", "act", "Australian Capital Territory"), ("AU", "nt", "Northern Territory")):
            self.admin1_by_name[(cc, abbr)] += self.admin1_by_name.get((cc, fold(name)), [])

    def state(self, country, text):
        codes = self.admin1_by_name.get((country, fold(text))) if text else None
        return codes[0] if codes and len(set(codes)) == 1 else None

    def places(self, key, country):
        return [p for p in self.by_name.get(key, []) if p["country"] == country]

    def close_place(self, key, country):
        """A misspelt town of 20,000+ in the country: its name very close (0.88+) to the text and
        clearly closer than any other ("San Fracisco", "Sankt-Petreburg")."""
        if country not in self._towns:
            self._towns[country] = defaultdict(list)
            for k, ps in self.by_name.items():
                for p in ps:
                    if p["country"] == country and p["population"] >= 20000:
                        self._towns[country][k].append(p)
        scored = sorted(((difflib.SequenceMatcher(None, key, k).ratio(), k)
                         for k in self._towns[country] if abs(len(k) - len(key)) <= 3), reverse=True)[:2]
        if scored and scored[0][0] >= 0.88 and (len(scored) < 2 or scored[1][0] < scored[0][0] - 0.03):
            return max(self._towns[country][scored[0][1]], key=lambda p: p["population"])
        return None


def variants(part):
    """The ways one part of the text may name a place: as given, then with a prefix or suffix dropped."""
    out = [part]
    s = PREFIX.sub("", part)
    s2 = SUFFIX.sub("", s)
    for v in (s, s2):
        if v and v not in out:
            out.append(v)
    return out


def split_text(text):
    """'Brisbane (QLD)' -> ['Brisbane', 'QLD']; 'Saratov/Moskva' -> ['Saratov', 'Moskva']."""
    text = re.sub(r"\(([^)]*)\)", r", \1", text)
    return [p.strip() for p in re.split(r"[,/;]", text) if p.strip()]


def place_of(gaz, text, country):
    """(place dict or None, state code or None, country, method) for one reported city and country."""
    text = (text or "").strip()
    country = (country or "").strip().upper()
    valid_country = bool(re.fullmatch(r"[A-Z]{2}", country))
    parts = [p for p in split_text(text) if not PLACEHOLDER.match(p)]
    if not parts:
        return None, None, country or None, "none"
    if valid_country:
        # a trailing state written without a comma: "Tracy CA", "San Antonio Texas"
        words = parts[0].split()
        for n in (2, 1):
            if len(parts) == 1 and len(words) > n:
                head, tail = " ".join(words[:-n]), " ".join(words[-n:])
                if gaz.state(country, tail) and gaz.places(fold(head), country):
                    parts = [head, tail]
                    break
        for i, part in enumerate(parts[:2]):
            for v in variants(part):
                cands = gaz.places(fold(v), country)
                if not cands:
                    continue
                region = gaz.state(country, parts[1]) if i == 0 and len(parts) > 1 else None
                inreg = [p for p in cands if region and p["admin1"] == region]
                best = max(inreg or cands, key=lambda p: p["population"])
                return best, best["admin1"], country, "region" if inreg else "largest"
        for part in parts:
            code = gaz.state(country, part)
            if code:
                return None, code, country, "region_only"
        if country != LIST_DEFAULT:
            for v in variants(parts[0]):
                best = gaz.close_place(fold(v), country)
                if best:
                    return best, best["admin1"], country, "close"
            return None, None, country, "unplaced"
    # no usable code, or the list's first entry: exactly the name of a sizeable city elsewhere
    for v in variants(parts[0]):
        cands = [p for p in gaz.by_main.get(fold(v), []) if p["population"] >= 100000]
        if cands:
            best = max(cands, key=lambda p: p["population"])
            return best, best["admin1"], best["country"], "country_fixed"
    return None, None, country if valid_country else None, "unplaced"


def homes(reports):
    """One row per dancer: their latest place, and every spell as JSON (see the module docstring)."""
    by_dancer = defaultdict(lambda: defaultdict(list))  # identity -> (edition, date) -> reports
    for r in reports:
        by_dancer[r["identity"]][(r["event_date"], r["event_edition_id"])].append(r)

    def place_key(r):
        return r["geonames_id"] or (r["city"], r["state"], r["country"])

    def place(r):
        return {"city": r["city"], "state": r["state"], "country": r["country"],
                "latitude": r["latitude"], "longitude": r["longitude"]}

    out = []
    for identity, editions in by_dancer.items():
        spells = []
        for (date, edition_id), rs in sorted(editions.items(), key=lambda kv: (str(kv[0][0]), str(kv[0][1]))):
            rs = sorted(rs, key=lambda r: (-r["n_own_entries"], -(r["n_own_entries"] + r["n_partner_entries"])))
            main, others = rs[0], rs[1:]
            event = {"event_edition_id": edition_id, "date": str(date),
                     "own_entries": main["n_own_entries"], "partner_entries": main["n_partner_entries"]}
            if others:
                event["also_reported"] = [dict(place(o), reported_as=o["reported_city_state"],
                                               own_entries=o["n_own_entries"],
                                               partner_entries=o["n_partner_entries"]) for o in others]
            if spells and spells[-1]["_key"] == place_key(main):
                spell = spells[-1]
            else:
                spell = dict(place(main), first_seen=str(date), reported_as=[], events=[], _key=place_key(main))
                spells.append(spell)
            spell["last_seen"] = str(date)
            if main["reported_city_state"] and main["reported_city_state"] not in spell["reported_as"]:
                spell["reported_as"].append(main["reported_city_state"])
            spell["events"].append(event)
        order = ["city", "state", "country", "latitude", "longitude", "first_seen", "last_seen",
                 "reported_as", "events"]
        history = [{k: s[k] for k in order} for s in spells]
        latest = history[-1]
        out.append({"identity": identity, "reported_home_city": latest["city"],
                    "reported_home_state": latest["state"], "reported_home_country": latest["country"],
                    "reported_locations": json.dumps(history, ensure_ascii=False)})
    return out


def main():
    if not os.path.exists(os.path.join(GEONAMES, "cities500.txt")):
        raise SystemExit("no GeoNames files -- run 01_raw/fetch_geonames.py first")
    gaz = Gazetteer()
    results_names = defaultdict(lambda: defaultdict(set))  # source_url -> name key -> identities
    edition_of, shown_name = {}, {}
    for r in catalog.load("primary_results"):
        if r["source"] != "danceconvention" or not r["identity"]:
            continue
        key = norm_name(r["competitor_name"] or "")
        results_names[r["source_url"]][key].add(r["identity"])
        shown_name[(r["source_url"], key)] = r["competitor_name"]
        edition_of[r["source_url"]] = (r["event_edition_id"], r["event_edition_date"])

    places, out, review = {}, [], []
    for loc in catalog.load("dc_dancer_locations"):
        url, name = loc["source_url"], loc["name"]
        at_event = results_names.get(url, {})
        ids = at_event.get(norm_name(name), set())
        match = None
        if len(ids) == 1:
            identity, match = next(iter(ids)), "page"
        elif ids:
            numeric = [i for i in ids if i.isdigit()]
            if len(numeric) == 1 and all(i.isdigit() or i.startswith("n:") for i in ids):
                identity, match = numeric[0], "page_id"
        else:
            scored = sorted(((_name_sim(name, shown_name[(url, k)]), k) for k in at_event), reverse=True)[:2]
            if scored and scored[0][0] >= 0.9 and _parts_alike(name, shown_name[(url, scored[0][1])]) and \
                    (len(scored) < 2 or scored[1][0] < scored[0][0] - 0.05):
                k_ids = at_event[scored[0][1]]
                if len(k_ids) == 1:
                    identity, match = next(iter(k_ids)), "page_close"
        if match is None:
            review.append({"issue": "name: several dancers" if ids else "name: not in the event's results",
                           "event": loc["event"], "event_date": loc["event_date"], "name": name,
                           "city_state": loc["city_state"], "country": loc["country"],
                           "candidates": sorted(ids)})
            continue

        pk = (loc["city_state"], loc["country"])
        if pk not in places:
            places[pk] = place_of(gaz, *pk)
        place, state, country, how = places[pk]
        if how == "none":
            continue
        edition_id, edition_date = edition_of.get(url, (None, loc["event_date"]))
        out.append({
            "identity": identity, "event_edition_id": edition_id, "event_date": edition_date or loc["event_date"],
            "city": place["name"] if place else (None if how == "region_only" else loc["city_state"]),
            "state": gaz.admin1.get((country, state)) if state else None,
            "country": country,
            "latitude": place["latitude"] if place else None, "longitude": place["longitude"] if place else None,
            "geonames_id": place["geonames_id"] if place else None,
            "place_method": how, "name_match": match,
            "reported_city_state": loc["city_state"], "reported_country": loc["country"],
            "n_own_entries": loc["n_own_entries"], "n_partner_entries": loc["n_partner_entries"]})

    for (text, cc), (place, state, country, how) in sorted(places.items(), key=lambda kv: str(kv[0])):
        if how in ("unplaced", "country_fixed"):
            review.append({"issue": "place: " + ("not found" if how == "unplaced" else
                                                 "country changed to %s" % country),
                           "event": None, "event_date": None, "name": None,
                           "city_state": text, "country": cc, "candidates": []})
    catalog.save("dancer_reported_locations", out)
    home_rows = homes(out)
    catalog.save("dancer_reported_homes", home_rows)
    moved = sum(len(json.loads(h["reported_locations"])) > 1 for h in home_rows)
    print("homes: %d dancers, %d with more than one spell" % (len(home_rows), moved))
    catalog.save("dancer_reported_locations_review", review)
    counts = defaultdict(int)
    for r in out:
        counts[r["place_method"]] += 1
    print("reports: %d, dancers: %d, places: %s" % (len(out), len({r["identity"] for r in out}), dict(counts)))
    issues = defaultdict(int)
    for r in review:
        issues[r["issue"].split(" to ")[0]] += 1
    print("review: %s" % dict(issues))


if __name__ == "__main__":
    main()
