"""Build event_editions: one row per time an event ran, or is scheduled to (DECISIONS.md [194]).

Every `results` row's event_edition_id has a row here, and calculated_fields.py takes each
edition's name and start date from it. Runs after merge_wsdc.py, before calculated_fields.py.

## Which editions

1. Every WSDC registry edition (wsdc_event_editions): `wsdc:<event_id>:<Month YYYY>`.
2. Every scraped edition the crosswalk never matched to WSDC: `<source>:<native id>`, as in results.
3. Every edition in WSDC's MySQL backup (`competitionevents`) with no registry results yet --
   future, cancelled, on hiatus, or simply without results. Its id uses the month WSDC's registry
   would give it: the month the event ENDS (every one of the 254 matched editions that crosses a
   month boundary is dated by its end month in the registry).

## Matching the registry to the backup

By shared dancers first: a backup edition of the same WSDC event matches a registry edition when
its placements hold >= 80% of the registry edition's dancers, or >= 80% of its own, and the
registry month is within one month of its start or end month (the window lets a mistyped start
or end year through, which the dancers then confirm). The dancers settle it where dates can't:
WSDC's backup has start dates a year off (SwingVester 2023-24 stored as 27 Dec 2024 - 2 Jan 2024)
and one edition split across two rows (the 1990s duplicates). Anything still unmatched falls back
to dates: the registry month equals the backup's start or end month.

## Where each field comes from (highest first)

- dates: the backup's start/end (checked: start <= end, within 14 days, or corrected by a year
  shift the registry month confirms) > the earliest scraped start date > the 1st of WSDC's month.
  Backup rows before ~2014 carry only the 1st of the month (start = end = the 1st): month precision.
- name: WSDC's name for that edition (the registry's, else the backup's), status notes like
  "(Unconfirmed)" removed > the name most scraped rows carry.
- location: the backup's city/state/country/coordinates (2018 on; a row with a country but no
  city, or only a postcode for a city, is ignored -- the backup's 2018 rows default the country to
  "United States") > the nearest edition of the same series and name that the backup locates >
  the registry's location text, which is the event's CURRENT location.
- coordinates: the backup's, kept only when within 50 km of a city of that name and country in the
  backup's own `geonames_cities` table (WSDC's geocoding put Christchurch in Houston, Nimes in
  Michigan, Kuala Lumpur in Chile); otherwise -- and wherever there are none -- that city's
  geonames point: the only one of the name, or of several, the one nearest the event's other
  located editions.
- series: Manual Inputs/event_series.csv maps legacy/duplicate WSDC ids onto one series id.

Writes 03_primary/editions/event_editions and Data Quality Checks/03_primary_editions_event_editions_review.csv.

Usage: py event_editions.py
"""
import csv
import datetime
import difflib
import json
import os
import math
import re
import sys
import unicodedata
from collections import Counter, OrderedDict, defaultdict

import duckdb

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "..", ".."))  # the repo root: config.py
sys.path.insert(0, os.path.join(HERE, "..", ".."))        # Data Modelling: catalog.py
import config  # noqa: E402
import catalog  # noqa: E402

sys.path.insert(0, os.path.join(HERE, "..", "crosswalks"))
from event_crosswalk import significant_words  # noqa: E402

MANUAL = os.path.join(HERE, "..", "..", "Manual Inputs")
BACKUP_DB = os.path.join(config.dest_dir("02_intermediate", "wsdc_mysql_backup"), "wsdc_clone_backup.duckdb")
TODAY = datetime.date.today()

ROSTER_SHARE = 0.8   # share of dancers a backup edition must hold to match by roster
MAX_DAYS = 14        # longest believable event, start to end
COORD_KM = 50        # a backup point this close to a same-name city in geonames is believed
SERIES_KM = 300      # of several same-name cities, take one this close to the event's other editions

# US states' bounding boxes (lat min, lat max, lon min, lon max), padded 0.1 degrees when used: geonames
# has no state column, so this tells Houston, TX from the other Houstons ([199])
US_STATE_BOXES = {
    "AL": (30.1, 35.1, -88.5, -84.9), "AK": (51.2, 71.5, -180.0, -129.9), "AZ": (31.3, 37.1, -114.9, -109.0),
    "AR": (33.0, 36.5, -94.7, -89.6), "CA": (32.5, 42.1, -124.5, -114.1), "CO": (36.9, 41.1, -109.1, -102.0),
    "CT": (40.9, 42.1, -73.8, -71.7), "DE": (38.4, 39.9, -75.8, -75.0), "DC": (38.79, 39.0, -77.12, -76.9),
    "FL": (24.4, 31.1, -87.7, -79.9), "GA": (30.3, 35.0, -85.7, -80.8), "HI": (18.9, 22.3, -160.3, -154.7),
    "ID": (41.9, 49.1, -117.3, -111.0), "IL": (36.9, 42.6, -91.6, -87.0), "IN": (37.7, 41.8, -88.1, -84.7),
    "IA": (40.3, 43.6, -96.7, -90.1), "KS": (36.9, 40.1, -102.1, -94.5), "KY": (36.4, 39.2, -89.6, -81.9),
    "LA": (28.9, 33.1, -94.1, -88.8), "ME": (42.9, 47.5, -71.1, -66.9), "MD": (37.9, 39.8, -79.5, -75.0),
    "MA": (41.2, 42.9, -73.6, -69.9), "MI": (41.6, 48.4, -90.5, -82.1), "MN": (43.4, 49.4, -97.3, -89.4),
    "MS": (30.1, 35.0, -91.7, -88.0), "MO": (35.9, 40.7, -95.8, -89.0), "MT": (44.3, 49.1, -116.1, -104.0),
    "NE": (39.9, 43.1, -104.1, -95.3), "NV": (35.0, 42.1, -120.1, -114.0), "NH": (42.6, 45.4, -72.6, -70.6),
    "NJ": (38.9, 41.4, -75.6, -73.8), "NM": (31.3, 37.1, -109.1, -103.0), "NY": (40.4, 45.1, -79.8, -71.8),
    "NC": (33.8, 36.6, -84.4, -75.4), "ND": (45.9, 49.1, -104.1, -96.5), "OH": (38.4, 42.0, -84.9, -80.5),
    "OK": (33.6, 37.1, -103.1, -94.4), "OR": (41.9, 46.3, -124.6, -116.4), "PA": (39.7, 42.3, -80.6, -74.6),
    "RI": (41.1, 42.1, -71.9, -71.1), "SC": (32.0, 35.3, -83.4, -78.5), "SD": (42.4, 46.0, -104.1, -96.4),
    "TN": (34.9, 36.7, -90.4, -81.6), "TX": (25.8, 36.6, -106.7, -93.5), "UT": (36.9, 42.1, -114.1, -109.0),
    "VT": (42.7, 45.1, -73.5, -71.4), "VA": (36.5, 39.5, -83.7, -75.2), "WA": (45.5, 49.1, -124.8, -116.9),
    "WV": (37.2, 40.7, -82.7, -77.7), "WI": (42.4, 47.1, -92.9, -86.2), "WY": (40.9, 45.1, -111.1, -104.0)}


# Canadian provinces, the same way ("Richmond, BC" is the Vancouver one, not Ontario's or Quebec's)
CA_PROVINCE_BOXES = {
    "BC": (48.2, 60.1, -139.1, -114.0), "AB": (49.0, 60.1, -120.1, -110.0), "SK": (49.0, 60.1, -110.0, -101.3),
    "MB": (49.0, 60.1, -102.1, -88.9), "ON": (41.6, 56.9, -95.2, -74.3), "QC": (44.9, 62.6, -79.8, -57.1),
    "NB": (44.5, 48.1, -69.1, -63.7), "NS": (43.4, 47.1, -66.4, -59.6), "PE": (45.9, 47.1, -64.5, -61.9),
    "NL": (46.6, 60.4, -67.8, -52.6)}
CA_PROVINCES = {
    "british columbia": "BC", "alberta": "AB", "saskatchewan": "SK", "manitoba": "MB", "ontario": "ON",
    "quebec": "QC", "québec": "QC", "new brunswick": "NB", "nova scotia": "NS", "prince edward island": "PE",
    "newfoundland and labrador": "NL", "newfoundland": "NL"}
STATE_BOXES = {**US_STATE_BOXES, **CA_PROVINCE_BOXES}


def ca_province(text):
    """A Canadian province's 2-letter code from a code or name ("BC", "Ontario"), else None."""
    t = (text or "").strip().strip(".,").strip()
    return t.upper() if t.upper() in CA_PROVINCE_BOXES else CA_PROVINCES.get(t.lower())


def in_state(point, state):
    box = STATE_BOXES.get(state)
    return box is None or (box[0] - 0.1 <= point[0] <= box[1] + 0.1 and box[2] - 0.1 <= point[1] <= box[3] + 0.1)


def lookup_names(city):
    """The folded name to look a city up by, then variants: "(near Reno)" dropped, "Ft."/"St."/"Mt."
    spelled out, "Washington Dc" -> "washington", "Anaheim/Garden Grove" -> each part."""
    base = fold(re.sub(r"\(.*?\)", " ", city or ""))
    names = [fold(city), base]
    for part in re.split(r"\s*(?:/|&|,| - )\s*", base):
        p = part.strip(" .")
        if not p:
            continue
        names.append(p)
        names.append(re.sub(r"^ft\.? ", "fort ", re.sub(r"^mt\.? ", "mount ", p)))
        names.append(re.sub(r"^st\.?\s*", "saint ", p))
        names.append(re.sub(r"^st\.?\s*", "st. ", p))
        names.append(re.sub(r"\s+d\.?c\.?$", "", p))
        names.append(p + " city")  # "New York" is geonames' "New York City"
    out = []
    for n in names:
        if n and n not in out:
            out.append(n)
    return out


# our country names -> the names geonames_cities uses, where they differ
GEONAMES_COUNTRY = {"Russia": "Russian Federation", "South Korea": "Korea, Republic of"}

# Scraped sources' own event lists that carry a start date (worlddanceregistry has none).
DATED_EDITIONS = {"eepro": "eepro_event_editions", "danceconvention": "dc_event_editions",
                  "scoringdance": "sd_event_editions"}

# A status note in WSDC's event name: "(Cancelled due to Covid-19)", "(On Hiatus)", "(Unconfirmed)", ...
STATUS_NOTE = re.compile(r"\s*\((?=[^)]*(cancel|cancl|postpon|hiatus|unconf|unconirm|trial|rescheduled|virtual))[^)]*\)",
                         re.I)

COUNTRIES = {"usa": "United States", "us": "United States", "u.s.a.": "United States",
             "united states of america": "United States", "england": "United Kingdom",
             "scotland": "United Kingdom", "wales": "United Kingdom", "uk": "United Kingdom",
             "czechia": "Czech Republic", "korea": "South Korea", "republic of korea": "South Korea"}

US_STATES = {
    "alabama": "AL", "alaska": "AK", "arizona": "AZ", "arkansas": "AR", "california": "CA", "colorado": "CO",
    "connecticut": "CT", "delaware": "DE", "district of columbia": "DC", "florida": "FL", "georgia": "GA",
    "hawaii": "HI", "idaho": "ID", "illinois": "IL", "indiana": "IN", "iowa": "IA", "kansas": "KS",
    "kentucky": "KY", "louisiana": "LA", "maine": "ME", "maryland": "MD", "massachusetts": "MA",
    "michigan": "MI", "minnesota": "MN", "mississippi": "MS", "missouri": "MO", "montana": "MT",
    "nebraska": "NE", "nevada": "NV", "new hampshire": "NH", "new jersey": "NJ", "new mexico": "NM",
    "new york": "NY", "north carolina": "NC", "north dakota": "ND", "ohio": "OH", "oklahoma": "OK",
    "oregon": "OR", "pennsylvania": "PA", "rhode island": "RI", "south carolina": "SC", "south dakota": "SD",
    "tennessee": "TN", "texas": "TX", "utah": "UT", "vermont": "VT", "virginia": "VA", "washington": "WA",
    "west virginia": "WV", "wisconsin": "WI", "wyoming": "WY", "mass": "MA", "mass.": "MA"}
US_CODES = set(US_STATES.values())


# ------------------------------------------------------------------ small helpers
def month_of(d):
    return d.replace(day=1) if d else None


def month_label(d):
    return d.strftime("%B %Y")


def wsdc_edition_id(event_id, month):
    return "wsdc:%s:%s" % (event_id, month_label(month))


def clean_name(name):
    """(name without status notes or stray spaces, [the notes removed])."""
    if not name:
        return None, []
    notes = [m.group(0).strip(" ()") for m in STATUS_NOTE.finditer(name)]
    return re.sub(r"\s+", " ", STATUS_NOTE.sub("", name)).strip(" -") or None, notes


def clean_country(c):
    c = (c or "").strip().strip(",")
    return COUNTRIES.get(c.lower(), c) or None


def clean_region(region, country, city):
    r = (region or "").strip().strip(",").strip()
    if not r or r.lower() in ("not applicable", "n/a") or r.lower() in ((city or "").strip().lower(),
                                                                         (country or "").lower()):
        return None
    if country == "United States":
        key = r.lower().split("/")[0].split(",")[-1].strip()
        if key.upper() in US_CODES:
            return key.upper()
        if key in US_STATES:
            return US_STATES[key]
        close = difflib.get_close_matches(key, list(US_STATES), n=1, cutoff=0.8)  # "Missopuri", "Tennesse"
        if close:
            return US_STATES[close[0]]
    return r


def us_state(text):
    """A US state's 2-letter code from a code or name ("TX.", "Michigan"), else None."""
    t = (text or "").strip().strip(".,").strip()
    return t.upper() if t.upper() in US_CODES else US_STATES.get(t.lower())


def parse_location_text(text, known_countries):
    """The registry's free text ("Burbank, California, California, USA", "Detroit, Michigan") ->
    (city, region, country). A last part that's neither a known country nor a US state leaves the
    country blank ("Grasmyr, Umes")."""
    parts = [p.strip() for p in (text or "").split(",") if p.strip()]
    if not parts:
        return None, None, None
    if len(parts) == 1:
        return parts[0], None, None
    last = clean_country(parts[-1])
    if us_state(parts[-1]):
        return parts[0], us_state(parts[-1]), "United States"
    if ca_province(parts[-1]):  # "Richmond, BC", "Edmonton, ON"
        return parts[0], parts[-1].strip(), "Canada"
    country = last if last in known_countries else None
    region = clean_region(parts[-2], country, parts[0]) if len(parts) > 2 else None
    return parts[0], region, country


def check_dates(start, end, anchor):
    """Backup dates -> (start, end, precision, note). anchor: the registry month, if known.
    Returns start None when the dates can't be used."""
    if start is None:
        return None, None, None, "no start date"
    if end is None:
        end = start
    if start == end and start.day == 1:
        return start, None, "month", None  # WSDC's pre-2014 rows: only the month is known

    def ok(s, e):
        return 0 <= (e - s).days <= MAX_DAYS and (anchor is None or anchor in (month_of(s), month_of(e)))

    if ok(start, end):
        return start, end, "day", None
    for s, e, what in ((start.replace(year=start.year - 1), end, "start year -1"),
                       (start, end.replace(year=end.year + 1), "end year +1"),
                       (start.replace(year=start.year + 1), end, "start year +1"),
                       (start, end.replace(year=end.year - 1), "end year -1")):
        try:
            if ok(s, e):
                return s, e, "day", "corrected (%s): backup had %s .. %s" % (what, start, end)
        except ValueError:  # 29 February
            continue
    return None, None, None, "unusable: backup had %s .. %s" % (start, end)


def km(a, b):
    """Great-circle distance between two (lat, lon) points."""
    la1, lo1, la2, lo2 = map(math.radians, (a[0], a[1], b[0], b[1]))
    h = math.sin((la2 - la1) / 2) ** 2 + math.cos(la1) * math.cos(la2) * math.sin((lo2 - lo1) / 2) ** 2
    return 2 * 6371 * math.asin(math.sqrt(min(1.0, h)))


def fold(text):
    """Accent-free, lowercased name for looking a city up ("Zürich" -> "zurich")."""
    t = unicodedata.normalize("NFKD", text or "").encode("ascii", "ignore").decode("ascii")
    return re.sub(r"\s+", " ", t.lower()).strip()


def load_geonames(con):
    """(folded city name, country) -> [(lat, lon), ...] from the backup's geonames_cities."""
    out = defaultdict(list)
    for name, ascii_name, country, lat, lon in con.sql(
            "SELECT name, ascii_name, country_name, latitude::DOUBLE, longitude::DOUBLE FROM bk.geonames_cities "
            "WHERE latitude IS NOT NULL").fetchall():
        for n in {fold(name), fold(ascii_name)}:
            out[(n, country)].append((lat, lon))
    return out


def clean_text(t):
    """Trimmed, single-spaced text without trailing commas; placeholders ("TBD", "N/A") are blank."""
    t = re.sub(r"\s+", " ", (t or "")).strip(" ,;")
    return None if not t or t.lower() in ("tbd", "tba", "tbc", "n/a", "na", "none", "-", "?", "same") else t


def panel(official, judge_ids, edition_id):
    """{judges, judge_rounds, judge_wsdc_ids} for an edition's results-form panel, one entry per judge:
    the scoring software sometimes lists one judge under several spellings ("Melodie Paletta 9",
    "Melodie paletta 5", "Mélodie Paletta 1"), each with part of their rounds -- merged when they share
    a WSDC id or the same name ignoring case and accents, rounds added, the spelling with the most
    rounds kept ([207])."""
    merged = OrderedDict()
    names = official.get("judges") or []
    rounds = official.get("judge_rounds") or []
    for i, name in enumerate(names):
        w = judge_ids.get((edition_id, name))
        key = ("id", w) if w else ("name", fold(name))
        rd = int(rounds[i]) if i < len(rounds) and rounds[i] and str(rounds[i]).isdigit() else None
        m = merged.setdefault(key, {"names": Counter(), "rounds": None, "wscid": w})
        m["names"][name] += rd or 0
        if rd is not None:
            m["rounds"] = (m["rounds"] or 0) + rd
    out = list(merged.values())
    out.sort(key=lambda m: -(m["rounds"] or 0))  # stable: forms without counts keep their order
    return {"judges": [max(m["names"], key=lambda n: (m["names"][n], n)) for m in out],
            "judge_rounds": [None if m["rounds"] is None else str(m["rounds"]) for m in out],
            "judge_wsdc_ids": [m["wscid"] for m in out]}


def read_manual(name):
    path = os.path.join(MANUAL, name)
    return list(csv.DictReader(open(path, encoding="utf-8"))) if os.path.exists(path) else []


# ------------------------------------------------------------------ inputs
def load_inputs(con):
    if os.path.exists(BACKUP_DB):
        con.execute("ATTACH '%s' AS bk (READ_ONLY)" % BACKUP_DB.replace("'", "''"))
    else:
        # no WSDC backup (no dump on the shared Drive yet, or dumps stopped): run on the fallbacks --
        # the registry's names and months, scraped start dates, the registry's location text -- with
        # empty stand-ins for the backup's tables ([206])
        print("  NOTE: no WSDC backup at %s -- building without it: no backup dates, venues, coordinates "
              "or scheduled/cancelled editions" % BACKUP_DB, flush=True)
        con.execute("ATTACH ':memory:' AS bk")
        for ddl in (
                "placements (leader_id INTEGER, follower_id INTEGER, competition_id INTEGER)",
                "competitions (id INTEGER, competitionevent_id INTEGER)",
                "dancers (id INTEGER, wscid INTEGER, is_hidden INTEGER)",
                "geonames_cities (name VARCHAR, ascii_name VARCHAR, country_name VARCHAR, latitude DOUBLE, "
                "longitude DOUBLE)",
                "competitionevents (id INTEGER, event_id INTEGER, start_date DATE, end_date DATE, event_name VARCHAR, "
                "location VARCHAR, city VARCHAR, state VARCHAR, country VARCHAR, latitude DOUBLE, longitude DOUBLE, "
                "url VARCHAR, hotel VARCHAR, address VARCHAR, hotel_url VARCHAR, hotel_type VARCHAR, "
                "sleeping_hotel_name VARCHAR, event_type VARCHAR, event_status VARCHAR, cancelled_covid INTEGER, "
                "updated_at TIMESTAMP)",
                "events (id INTEGER, created_at TIMESTAMP)"):
            con.execute("CREATE TABLE bk." + ddl)
    for name in ("wsdc_placements", "wsdc_event_editions", "merged_results"):
        con.execute("CREATE VIEW %s AS SELECT * FROM read_parquet('%s')" % (name, catalog.path(name).replace("'", "''")))

    # Each registry edition's dancers, and each backup edition's (leaders and followers).
    con.execute("""
        CREATE TABLE reg_roster AS
            SELECT DISTINCT
                event_id,
                event_date,
                wscid
            FROM wsdc_placements
    """)
    con.execute("""
        CREATE TABLE bk_roster AS
            WITH
                people AS (
                    SELECT
                        c.competitionevent_id,
                        p.leader_id AS dancer_pk
                    FROM bk.placements p
                        JOIN bk.competitions c ON c.id = p.competition_id
                    UNION
                    SELECT
                        c.competitionevent_id,
                        p.follower_id
                    FROM bk.placements p
                        JOIN bk.competitions c ON c.id = p.competition_id
                )
            SELECT DISTINCT
                people.competitionevent_id,
                d.wscid::VARCHAR AS wscid
            FROM people
                JOIN bk.dancers d ON d.id = people.dancer_pk
    """)
    # Same event, shared dancers, and the registry month within a month of the backup's start or end.
    con.execute("""
        CREATE TABLE roster_pairs AS
            WITH
                reg_size AS (
                    SELECT
                        event_id,
                        event_date,
                        count(*) AS n_reg
                    FROM reg_roster
                    GROUP BY ALL
                ),
                bk_size AS (
                    SELECT
                        competitionevent_id,
                        count(*) AS n_bk
                    FROM bk_roster
                    GROUP BY ALL
                ),
                shared AS (
                    SELECT
                        r.event_id,
                        r.event_date,
                        b.competitionevent_id,
                        count(*) AS n_shared
                    FROM reg_roster r
                        JOIN bk_roster b USING (wscid)
                        JOIN bk.competitionevents ce
                            ON ce.id = b.competitionevent_id
                            AND ce.event_id::VARCHAR = r.event_id
                    WHERE least(
                            abs(datediff('month', date_trunc('month', ce.start_date), r.event_date)),
                            abs(datediff('month', date_trunc('month', coalesce(ce.end_date, ce.start_date)), r.event_date))
                        ) <= 1
                    GROUP BY ALL
                )
            SELECT
                shared.*,
                reg_size.n_reg,
                bk_size.n_bk
            FROM shared
                JOIN reg_size USING (event_id, event_date)
                JOIN bk_size USING (competitionevent_id)
            WHERE shared.n_shared >= {share} * reg_size.n_reg
                OR shared.n_shared >= {share} * bk_size.n_bk
    """.format(share=ROSTER_SHARE))

    backup = {r["id"]: r for r in con.sql("""
        SELECT
            id,
            event_id::VARCHAR AS event_id,
            start_date,
            end_date,
            event_name,
            location,
            city,
            state,
            country,
            nullif(latitude, 0)::DOUBLE AS latitude,
            nullif(longitude, 0)::DOUBLE AS longitude,
            url,
            hotel,
            address,
            hotel_url,
            hotel_type,
            sleeping_hotel_name,
            event_type,
            event_status,
            cancelled_covid,
            updated_at
        FROM bk.competitionevents
    """).df().to_dict("records")}
    for b in backup.values():  # pandas -> plain Python values
        for k in ("start_date", "end_date"):
            b[k] = b[k].date() if hasattr(b[k], "date") and b[k] == b[k] else None
        for k in ("latitude", "longitude"):
            b[k] = None if b[k] != b[k] else b[k]
        b["n_dancers"] = 0
    for cid, n in con.sql("SELECT competitionevent_id, count(*) FROM bk_roster GROUP BY ALL").fetchall():
        if cid in backup:
            backup[cid]["n_dancers"] = n
    for b in backup.values():
        b["n_placements"] = 0
    for cid, n in con.sql("""
            SELECT
                c.competitionevent_id,
                count(*) AS n   -- dancers' placements the registry shows: hidden dancers (the "Non
                                -- Scoring Id" placeholders, merged duplicates) left out, as [206]
            FROM (
                SELECT competition_id, leader_id AS dancer_pk FROM bk.placements WHERE leader_id IS NOT NULL
                UNION ALL
                SELECT competition_id, follower_id FROM bk.placements WHERE follower_id IS NOT NULL
            ) p
                JOIN bk.competitions c ON c.id = p.competition_id
                JOIN bk.dancers d ON d.id = p.dancer_pk
            WHERE coalesce(d.is_hidden, 0) = 0
            GROUP BY ALL
            """).fetchall():
        if cid in backup:
            backup[cid]["n_placements"] = n
    return backup


def scraped_start_dates():
    """(source, native id) -> the scraped page's start date."""
    out = {}
    for source, dataset in DATED_EDITIONS.items():
        for e in catalog.load(dataset):
            if e["event_date"]:
                out[(source, e["native_event_id"])] = e["event_date"]
    return out


# ------------------------------------------------------------------ build
def main():
    con = duckdb.connect()
    print("loading the registry, the backup and the merged results...", flush=True)
    backup = load_inputs(con)
    registry = {(e["event_id"], e["event_date"]): e for e in catalog.load("wsdc_event_editions")}
    review = []

    # ---- 1. match registry editions to backup rows: by dancers, then by date
    matched = defaultdict(list)   # registry key -> [(backup id, how)]
    used = set()
    pairs = con.sql("SELECT event_id, event_date, competitionevent_id, n_shared FROM roster_pairs "
                    "ORDER BY competitionevent_id, n_shared DESC").fetchall()
    for event_id, event_date, cid, n_shared in pairs:
        if cid in used:
            continue  # a backup row goes to the registry edition it shares the most dancers with
        used.add(cid)
        matched[(event_id, event_date)].append((cid, "dancers"))
    by_event_month = defaultdict(list)  # (event id, month) -> backup ids, on its start or end month
    for cid, b in backup.items():
        for d in {month_of(b["start_date"]), month_of(b["end_date"])} - {None}:
            by_event_month[(b["event_id"], d)].append(cid)
    for key in registry:
        if key in matched:
            continue
        for cid in sorted(by_event_month.get(key, [])):
            if cid not in used:
                used.add(cid)
                matched[key].append((cid, "date"))
    # backup rows left over that sit on a matched edition's month are duplicate rows of it
    for cid in sorted(set(backup) - used):
        b = backup[cid]
        for d in (month_of(b["end_date"]), month_of(b["start_date"])):
            if d and (b["event_id"], d) in matched:
                used.add(cid)
                matched[(b["event_id"], d)].append((cid, "duplicate row"))
                break
    n_roster = sum(1 for v in matched.values() if any(h == "dancers" for _, h in v))
    n_date = sum(1 for v in matched.values() if not any(h == "dancers" for _, h in v))
    print("  registry editions: %d; matched to the backup by dancers %d, by date %d, unmatched %d"
          % (len(registry), n_roster, n_date, len(registry) - len(matched)), flush=True)

    # ---- 2. backup-only editions: grouped by event and the month the registry would use
    bk_only = defaultdict(list)
    for cid in sorted(set(backup) - used):
        b = backup[cid]
        s, e, _, _ = check_dates(b["start_date"], b["end_date"], None)
        month = month_of(e or s or b["start_date"])
        if month is None:
            review.append({"check": "backup_row_without_date", "event_edition_id": None,
                           "event_edition_name": b["event_name"], "start_date": None,
                           "detail": "competitionevents.id %s has no start date; left out" % cid})
            continue
        bk_only[(b["event_id"], month)].append(cid)

    # ---- 3. scraped editions, the crosswalk, and what results already holds
    crosswalk = defaultdict(list)   # wsdc edition id -> ["<source>:<native id>"]
    for m in catalog.load("event_crosswalk") + catalog.load("event_crosswalk_rescued"):
        crosswalk[wsdc_edition_id(m["matched_wsdc_event_id"], m["matched_wsdc_event_date"])].append(
            "%s:%s" % (m["source"], m["native_event_id"]))
    scraped_dates = scraped_start_dates()
    results_editions = {}   # event_edition_id -> {"sources": Counter, "names": Counter (scraped rows), "wsdc_name"}
    for eid, source, event, n in con.sql("""
            SELECT
                event_edition_id,
                source,
                event,
                count(*) AS n
            FROM merged_results
            GROUP BY ALL
            """).fetchall():
        r = results_editions.setdefault(eid, {"sources": Counter(), "names": Counter(), "wsdc_name": None})
        if source:
            r["sources"][source] += n
            if event:
                r["names"][event] += n
        elif event:
            r["wsdc_name"] = event
    software = {(s["wsdc_event_id"], s["wsdc_event_date"]): s["scoring_software"]
                for s in catalog.load("scoring_software")}
    officials = {(o["wsdc_event_id"], o["wsdc_event_date"]): o for o in catalog.load("results_form_officials")}
    judge_ids = {(j["event_edition_id"], j["judge_name"]): j["wscid"]   # judge_identity.py ([207])
                 for j in catalog.load("judge_identity") if j["where_named"] == "results form"}

    # ---- 4. manual inputs
    series_of = {r["wsdc_event_id"]: r["event_series_id"] for r in read_manual("event_series.csv")}
    known_countries = {clean_country(b["country"]) for b in backup.values() if (b["city"] or "").strip()} - {None}

    previous = {}  # backup id -> the edition id it had last run ([194]: an id change is recorded, not hidden)
    previous_history = {}
    if catalog.exists("primary_event_editions"):
        for r in catalog.load("primary_event_editions"):
            info = json.loads(r["row_info"]) if r["row_info"] else {}
            previous_history[r["event_edition_id"]] = info.get("id_history", [])
            for cid in r["wsdc_competitionevent_ids"] or []:
                previous[int(cid)] = r["event_edition_id"]

    # ---- 5. one row per edition
    rows = []

    def build_wsdc(event_id, month, reg, cids):
        info = {}
        bks = [backup[c] for c, _ in cids]
        how = {c: h for c, h in cids}
        # primary backup row: the most dancers, then a city, then the latest edit
        primary = max(bks, key=lambda b: (b["n_dancers"], bool((b["city"] or "").strip()), str(b["updated_at"]))) \
            if bks else None
        if bks:
            info["backup"] = {"rows": [b["id"] for b in bks], "matched_by": sorted({how[b["id"]] for b in bks})}
            if len(bks) > 1:
                info["backup"]["primary_row"] = primary["id"]
                review.append({"check": "backup_duplicate_rows", "event_edition_id": wsdc_edition_id(event_id, month),
                               "event_edition_name": primary["event_name"], "start_date": primary["start_date"],
                               "detail": "competitionevents ids %s (%s); used %s" % (
                                   ", ".join(str(b["id"]) for b in bks),
                                   ", ".join(how[b["id"]] for b in bks), primary["id"])})
        edition_id = wsdc_edition_id(event_id, month)
        series_id = series_of.get(event_id, event_id)
        res = results_editions.get(edition_id, {"sources": Counter(), "names": Counter(), "wsdc_name": None})
        sources = sorted(res["sources"])
        source_ids = sorted(set(crosswalk.get(edition_id, [])))

        # a registry edition holding far fewer placements than WSDC's own backup: our registry scrape
        # is behind for its dancers ([205]; the late-October 2026 events had 10-20%)
        bk_placements = sum(b["n_placements"] for b in bks)
        if reg and bk_placements and reg["n_placements"] < 0.9 * bk_placements:
            info["wsdc_results_incomplete"] = "registry %d placements, WSDC backup %d" % (
                reg["n_placements"], bk_placements)
            review.append({"check": "wsdc_results_incomplete", "event_edition_id": wsdc_edition_id(event_id, month),
                           "event_edition_name": reg["event_name"], "start_date": month,
                           "detail": info["wsdc_results_incomplete"] + " -- refresh the WSDC registry scrape"})

        # dates
        start = end = precision = date_source = None
        if primary:
            s, e, p, note = check_dates(primary["start_date"], primary["end_date"], month if reg else None)
            if note:
                info.setdefault("dates", {})["backup"] = note
                review.append({"check": "backup_dates_" + note.split(" ")[0].strip(":"), "event_edition_id": edition_id,
                               "event_edition_name": primary["event_name"], "start_date": s, "detail": note})
            if s and p == "day":
                start, end, precision, date_source = s, e, "day", "wsdc_backup"
        scraped = sorted(scraped_dates[tuple(x.split(":", 1))] for x in source_ids if tuple(x.split(":", 1)) in scraped_dates)
        if scraped and start:
            if not (start - datetime.timedelta(days=3) <= scraped[0] <= (end or start) + datetime.timedelta(days=3)):
                info.setdefault("dates", {})["scraped_start"] = scraped[0].isoformat()
                review.append({"check": "scraped_date_differs", "event_edition_id": edition_id,
                               "event_edition_name": primary["event_name"], "start_date": start,
                               "detail": "backup %s .. %s; scraped page starts %s" % (start, end, scraped[0])})
        elif scraped:
            start, precision, date_source = scraped[0], "day", "scraped_page"
        if start is None:
            start, precision, date_source = month, "month", "wsdc_month"

        # names
        raw_name = (reg or {}).get("event_name") or (primary or {}).get("event_name") or res["wsdc_name"]
        name, notes = clean_name(raw_name)
        for b in bks:
            notes += clean_name(b["event_name"])[1]
        notes = sorted(set(notes))
        if notes:
            info["name"] = {"status_notes": notes}

        # location
        location_raw = (reg or {}).get("event_location") or (primary or {}).get("location") or None
        city = region = country = lat = lon = None
        location_source = None
        bk_city = re.sub(r"^\d{4,6}\s*", "", ((primary or {}).get("city") or "").strip()).strip(" ,")  # "91495 Gräsmyr", "34280"
        if "?" in bk_city and location_raw:
            # a letter lost to the backup's encoding ("Mos?ow"): the registry's city, if it fits
            reg_city = parse_location_text(location_raw, known_countries)[0] or ""
            if re.fullmatch("".join("." if ch == "?" else re.escape(ch) for ch in fold(bk_city)), fold(reg_city)):
                info["location"] = {"city": "backup had %r" % bk_city}
                bk_city = reg_city
                if "?" in (primary["state"] or ""):
                    primary = dict(primary, state=None)  # garbled the same way: unusable
        if bk_city:
            city = bk_city
            country = clean_country(primary["country"])
            region = clean_region(primary["state"], country, city)
            if country == "United States" and region not in US_CODES:
                # the backup defaults the country to "United States" on some rows abroad (Budapest,
                # Gold Coast, Avignon): take the country its own location text, or the registry's, names
                for text in (primary["location"], location_raw):
                    other = parse_location_text(text, known_countries)[2]
                    if other and other != "United States":
                        info.setdefault("location", {})["country"] = ("backup said United States; %r says %s" % (text, other))
                        country = other
                        break
            if country == "United States" and not region and location_raw:
                # no state in the backup: the edition's own location text's, when it names the same city
                # (MADjam and Swing Fling 2023, "Washington" with no state, carried a point near Weirton, WV) ([227])
                t_city, t_region, _ = parse_location_text(location_raw, known_countries)
                if fold(city) in ("washington", "washington dc") and re.search(r"\bDC\b", location_raw):
                    t_region = "DC"
                if t_region in US_CODES and t_city and difflib.SequenceMatcher(
                        None, fold(t_city), fold(city)).ratio() >= 0.8:
                    info.setdefault("location", {})["state"] = "from the location text %r" % location_raw
                    region = t_region
            lat, lon = primary["latitude"], primary["longitude"]
            location_source = "wsdc_backup"
        elif location_raw:
            city, region, country = parse_location_text(location_raw, known_countries)
            location_source = "event_current"

        # status
        has_results = reg is not None
        occurred = has_results or bool(sources)
        text = " ".join(notes).lower()
        cancelled = any(b["cancelled_covid"] for b in bks) or bool(re.search(r"cancel|cancl|postpon", text))
        if occurred:
            status = "occurred"
        elif cancelled:
            status = "cancelled"
        elif "hiatus" in text or any(b["event_status"] == "Hiatus" for b in bks):
            status = "hiatus"
        elif month >= month_of(TODAY):
            unconf = re.search(r"unconf|unconirm", text) or any(b["event_status"] == "Unconfirmed" for b in bks)
            status = "unconfirmed" if unconf else "scheduled"
        else:
            status = "no_results"
        types = {(b["event_type"] or "").strip() for b in bks} - {""}
        kind = (primary or {}).get("event_type") or (sorted(types)[0] if types else "")
        registry_status = {"Registry Event": "registry", "Trial Event": "trial", "Non-Registry": "non_registry",
                           "Member Activity": "member_activity"}.get(kind.strip())
        if registry_status is None and "trial" in text:
            registry_status = "trial"

        # id history: a backup row that had another edition id last run
        history = []
        for b in bks:
            old = previous.get(b["id"])
            if old and old != edition_id:
                history += previous_history.get(old, []) + [old]
        history = sorted(set(history) - {edition_id})
        if history:
            info["id_history"] = history
            review.append({"check": "id_changed", "event_edition_id": edition_id, "event_edition_name": name,
                           "start_date": start, "detail": "previously " + ", ".join(history)})

        url = ((primary or {}).get("url") or "").strip() or (reg or {}).get("event_url") or None
        return {
            "event_edition_id": edition_id, "wsdc_event_id": event_id, "event_series_id": series_id,
            "wsdc_competitionevent_ids": [str(b["id"]) for b in bks], "source_event_ids": source_ids,
            "event_edition_name": name, "event_series_name": None, "wsdc_event_name": raw_name,
            "start_date": start, "end_date": end if precision == "day" else None,
            "date_source": date_source, "date_precision": precision,
            "city": city, "state_province": region, "country": country, "latitude": lat, "longitude": lon,
            "coordinates_source": "wsdc_backup" if lat is not None else None,
            "location_raw": location_raw, "location_source": location_source, "metro": None,
            # the venue, from the edition's own backup row only (never copied from another year)
            "venue_name": clean_text((primary or {}).get("hotel")),
            "venue_address": clean_text((primary or {}).get("address")),
            "venue_type": clean_text((primary or {}).get("hotel_type")),
            "venue_url": clean_text((primary or {}).get("hotel_url")),
            "accommodation_hotel": clean_text((primary or {}).get("sleeping_hotel_name")),
            "edition_status": status, "registry_status": registry_status,
            "cancelled_covid": any(bool(b["cancelled_covid"]) for b in bks),
            "has_wsdc_results": has_results, "scraped_sources": sources,
            "scoring_software": software.get((event_id, month)), "url": url,
            # from the edition's WSDC results form (2023 on, [200])
            "chief_judge": officials.get((event_id, month), {}).get("chief_judge"),
            "scoreperson": officials.get((event_id, month), {}).get("scoreperson"),
            **panel(officials.get((event_id, month), {}), judge_ids, wsdc_edition_id(event_id, month)),
            "chief_judge_wsdc_id": judge_ids.get((wsdc_edition_id(event_id, month),
                                                  officials.get((event_id, month), {}).get("chief_judge"))),
            "row_info": json.dumps(info, sort_keys=True) if info else None}

    for (event_id, month), reg in sorted(registry.items()):
        if (event_id, month) not in matched and os.path.exists(BACKUP_DB):  # no backup: nothing to match
            review.append({"check": "registry_edition_unmatched", "event_edition_id": wsdc_edition_id(event_id, month),
                           "event_edition_name": reg["event_name"], "start_date": month,
                           "detail": "no edition of WSDC event %s in the backup in or next to that month" % event_id})
        rows.append(build_wsdc(event_id, month, reg, matched.get((event_id, month), [])))
    for (event_id, month), cids in sorted(bk_only.items()):
        if (event_id, month) in registry:
            continue  # can't happen: those rows were attached as duplicates above
        rows.append(build_wsdc(event_id, month, None, [(c, "backup only") for c in cids]))

    # scraped editions never matched to WSDC
    for eid, res in sorted(results_editions.items()):
        if eid.startswith("wsdc:"):
            continue
        source, native = eid.split(":", 1)
        name = min(res["names"], key=lambda n: (-res["names"][n], n)) if res["names"] else None
        start = scraped_dates.get((source, native))
        rows.append({
            "event_edition_id": eid, "wsdc_event_id": None, "event_series_id": eid,
            "wsdc_competitionevent_ids": [], "source_event_ids": [eid],
            "event_edition_name": name, "event_series_name": None, "wsdc_event_name": None,
            "start_date": start, "end_date": None,
            "date_source": "scraped_page" if start else None, "date_precision": "day" if start else None,
            "city": None, "state_province": None, "country": None, "latitude": None, "longitude": None,
            "coordinates_source": None, "location_raw": None, "location_source": None, "metro": None,
            "venue_name": None, "venue_address": None, "venue_type": None, "venue_url": None,
            "accommodation_hotel": None,
            "edition_status": "occurred", "registry_status": "not_wsdc", "cancelled_covid": None,
            "has_wsdc_results": False, "scraped_sources": sorted(res["sources"]),
            "scoring_software": None, "url": None, "chief_judge": None, "scoreperson": None,
            "judges": [], "judge_rounds": [], "judge_wsdc_ids": [], "chief_judge_wsdc_id": None,
            "row_info": None})

    # a scraped edition the crosswalk can't match (WSDC has no results for it) that is a backup-only
    # edition is one edition: an event whose results WSDC hasn't published yet (Mountain Magic 2026:
    # scoringdance:463 and wsdc:31:November 2026), or a trial event WSDC never pointed. One edition: the scraped id stays (results uses it), the backup row's WSDC fields move onto it,
    # and the backup row goes. Same event: the scraped start within 3 days of the backup's dates (or,
    # for a month-only backup row, in its month or the one before) and a shared distinctive name word.
    # When WSDC publishes, the crosswalk matches it and id_history records the scraped id ([201]).
    bk_only_rows = [r for r in rows if r["wsdc_event_id"] and not r["has_wsdc_results"] and not r["source_event_ids"]]
    absorbed = set()
    for r in rows:
        if r["wsdc_event_id"] or not r["start_date"] or r["date_precision"] != "day":
            continue
        words = significant_words(r["event_edition_name"] or "")
        cands = []
        for b in bk_only_rows:
            if id(b) in absorbed:
                continue
            if b["date_precision"] == "day":
                same_time = (b["start_date"] - datetime.timedelta(days=3) <= r["start_date"]
                             <= (b["end_date"] or b["start_date"]) + datetime.timedelta(days=3))
            else:
                same_time = 0 <= (b["start_date"].year - r["start_date"].year) * 12 + b["start_date"].month \
                    - r["start_date"].month <= 1
            if same_time and words & significant_words(" ".join(filter(None, (b["event_edition_name"],
                                                                                 b["event_series_name"],
                                                                                 b["wsdc_event_name"])))):
                cands.append(b)
        if len(cands) != 1:
            continue
        b = cands[0]
        absorbed.add(id(b))
        info = json.loads(b["row_info"]) if b["row_info"] else {}
        info["wsdc_edition"] = b["event_edition_id"]
        # the backup row's id history was worked out before the join: an edition never "was" itself
        history = [h for h in info.get("id_history", []) if h != r["event_edition_id"]]
        if history:
            info["id_history"] = history
        else:
            info.pop("id_history", None)
        review[:] = [v for v in review if not (v["check"] == "id_changed" and v["event_edition_id"] == b["event_edition_id"]
                                               and v["detail"] == "previously " + r["event_edition_id"])]
        keep = {k: r[k] for k in ("event_edition_id", "source_event_ids", "scraped_sources")}
        r.update(b)
        r.update(keep)
        if r["date_source"] == "wsdc_month":  # the scraped page has the day
            r["start_date"], r["date_source"], r["date_precision"] = scraped_dates[
                tuple(r["event_edition_id"].split(":", 1))], "scraped_page", "day"
        r["edition_status"], r["row_info"] = "occurred", json.dumps(info, sort_keys=True)
        review.append({"check": "scraped_without_wsdc_results", "event_edition_id": r["event_edition_id"],
                       "event_edition_name": r["event_edition_name"], "start_date": r["start_date"],
                       "detail": "WSDC's edition %s (%s), no WSDC results yet" % (
                           b["event_edition_id"], b["registry_status"] or "status unknown")})
    rows = [r for r in rows if id(r) not in absorbed]
    print("  scraped editions joined to their WSDC backup edition (no WSDC results): %d" % len(absorbed),
          flush=True)

    # every results edition must be here
    have = {r["event_edition_id"] for r in rows}
    for eid in sorted(set(results_editions) - have):
        review.append({"check": "results_edition_missing", "event_edition_id": eid, "event_edition_name": None,
                       "start_date": None, "detail": "in merged_results but not built here"})

    # check the backup's coordinates against geonames: keep a point near a same-name city, else drop it
    geonames = load_geonames(con)

    COUNTRY_NAMES = {fold(c) for c in known_countries}  # a country given as the city ("Sweden")
    us_names = defaultdict(list)  # state -> [(folded name, point)] for misspelling lookups
    for (n, c), pts in geonames.items():
        if c == "United States":
            for pt in pts:
                for st in US_STATE_BOXES:
                    if in_state(pt, st):
                        us_names[st].append((n, pt))

    def candidates(r, state_only=False):
        """Same-name cities in the edition's country, trying lookup_names() variants in turn; with
        state_only, a US edition's are kept only inside its state, and a misspelled name there is
        matched to the closest city name in that state ("San Bernadino")."""
        if not r["city"] or not r["country"]:
            return []
        c = fold(r["city"])
        if (r["state_province"] and US_STATES.get(c) == r["state_province"] and c not in ("new york", "washington")) or (
                c in COUNTRY_NAMES and c != fold(r["country"])):
            return []  # "Michigan, MI" names a state, "Sweden" a country -- not a city to place
        country = GEONAMES_COUNTRY.get(r["country"], r["country"])
        state = (r["state_province"] if r["country"] == "United States" and r["state_province"] in US_STATE_BOXES
                 else ca_province(r["state_province"]) if r["country"] == "Canada" else None)
        for n in lookup_names(r["city"]):
            cands = geonames.get((n, country), [])
            if state_only and state:
                inside = [c for c in cands if in_state(c, state)]
                if not inside and r["country"] == "Canada" and cands and all(km(cands[0], c) <= COORD_KM for c in cands):
                    # Canada's only place of that name: the province is mislabelled ("Edmonton, ON"). Not
                    # for the US, where geonames often lacks the town in the named state (West Chester, OH)
                    inside = cands
                cands = inside
            if cands:
                return cands
        if state_only and state:
            names = {n for n, _ in us_names[state]}
            close = difflib.get_close_matches(fold(re.sub(r"\(.*?\)", " ", r["city"])), names, n=1, cutoff=0.88)
            if close:
                return [pt for n, pt in us_names[state] if n == close[0]]
        if state in US_STATE_BOXES:
            # a name geonames only has inside a longer one in the state ("Lake Tahoe": South Lake Tahoe)
            base = fold(re.sub(r"\(.*?\)", " ", r["city"])).strip()
            if len(base) >= 6:
                inner = [pt for n, pt in us_names[state] if re.search(r"(^| )%s( |$)" % re.escape(base), n) and n != base]
                if inner and all(km(inner[0], c) <= COORD_KM for c in inner):
                    return inner
        return []

    def other_places(r, fill=True):
        """Other places the edition names, for a city geonames lacks (Sinchon, Volna, West Chester, OH):
        the venue address's parts without numbers ("Taman"); and, to fill a gap only (fill), the region
        when it isn't a US state or Canadian province ("Seoul") and the registry's city for the event
        when it's in the same state or region ("Cincinnati, Ohio" for West Chester, OH) -- the registry
        gives the event's current place, so only when it's nearby."""
        out = []
        for part in (r["venue_address"] or "").split(","):
            part = part.strip()
            if part and not re.search(r"\d", part):
                out.append(dict(r, city=part))
        if fill and r["state_province"] and not (r["country"] == "United States" and r["state_province"] in US_CODES) \
                and not (r["country"] == "Canada" and ca_province(r["state_province"])):
            out.append(dict(r, city=r["state_province"], state_province=None))
        if r["location_raw"]:
            c, reg, ctry = parse_location_text(r["location_raw"], known_countries)
            same_region = reg and r["state_province"] and (
                reg == r["state_province"] or ca_province(reg) and ca_province(reg) == ca_province(r["state_province"]))
            if fill and c and ctry == r["country"] and same_region and fold(c) != fold(r["city"]):
                out.append(dict(r, city=c))
        return [o for o in out if candidates(o, state_only=True)]

    # a point is believed when it's near a same-name city, or near another believed edition of the same
    # event (a neighbourhood geonames lacks or files elsewhere: Auburndale, MA; "Oakbrook")
    # a US or Canadian edition with a state or province is checked against same-name places there only:
    # "Washington" anywhere in the US let a point near Weirton, WV through for Washington, DC ([227])
    near_city, series_ok = set(), defaultdict(list)
    for i, r in enumerate(rows):
        if r["latitude"] is None:
            continue
        cands = candidates(r, state_only=True)
        if cands and min(km((r["latitude"], r["longitude"]), c) for c in cands) <= COORD_KM:
            near_city.add(i)
            series_ok[r["event_series_id"]].append((r["latitude"], r["longitude"]))
    n_dropped = 0
    backup_pt = {id(r): (r["latitude"], r["longitude"]) for r in rows}  # before any are dropped
    for i, r in enumerate(rows):
        if r["latitude"] is None or i in near_city:
            continue
        pt = (r["latitude"], r["longitude"])
        others = series_ok.get(r["event_series_id"], [])
        if others and min(km(pt, o) for o in others) <= COORD_KM:
            continue  # the event's usual venue
        why = None
        if candidates(r, state_only=True):
            why = "not near any %s, %s" % (r["city"], r["country"])
        else:
            # can't check the city: check it against the other places the edition names (Mountain Magic
            # 2024's "Lake Tahoe" point sat 70 km from South Lake Tahoe, near Fernley)
            # only the venue address tests a point: a region can share its capital's name (Salzburg), and
            # the registry's city is the event's current one
            alts = other_places(r, fill=False)
            alt_pts = [c for o in alts for c in candidates(o, state_only=True)]
            same_pt = [o for o in rows if o is not r and o["event_series_id"] == r["event_series_id"]
                       and backup_pt[id(o)] == pt
                       and difflib.SequenceMatcher(None, fold(o["city"]), fold(r["city"])).ratio() < 0.8]
            if alt_pts:
                if min(km(pt, c) for c in alt_pts) <= COORD_KM:
                    continue
                why = "%d km from %s (city not in geonames)" % (min(km(pt, c) for c in alt_pts),
                                                              " / ".join(o["city"] for o in alts))
            elif same_pt:
                # WSDC copied one point onto editions in different places (Sea Dance Fest 2023
                # Vityazevo and 2024 Volna, both near Nalchik): it can't be both
                why = "the same point as %s, in %s (city not in geonames)" % (
                    same_pt[0]["event_edition_id"], same_pt[0]["city"])
            elif not others or min(km(pt, o) for o in others) <= SERIES_KM:
                # wrong only when far from the event's other believed editions (all 5 such points
                # were: San Francisco for Moscow, Texas for DC)
                continue
            else:
                why = "%d km from the event's other editions (city not in geonames)" % min(km(pt, o) for o in others)
        info = json.loads(r["row_info"]) if r["row_info"] else {}
        info.setdefault("location", {})["backup_coordinates"] = "%.4f, %.4f: %s" % (pt[0], pt[1], why)
        review.append({"check": "backup_coordinates_wrong", "event_edition_id": r["event_edition_id"],
                       "event_edition_name": r["event_edition_name"], "start_date": r["start_date"],
                       "detail": info["location"]["backup_coordinates"]})
        r["row_info"] = json.dumps(info, sort_keys=True)
        r["latitude"] = r["longitude"] = r["coordinates_source"] = None
        n_dropped += 1
    print("  backup coordinates not near their city (dropped, refilled below if possible): %d" % n_dropped,
          flush=True)

    # an edition with only the event's current location takes the location of the nearest edition of
    # the same series and name that the backup locates (River City Swing 2015-17: Ponte Vedra Beach,
    # its 2018 row, not Jacksonville, where Jax Westie Fest is now)
    located = defaultdict(list)
    for r in rows:
        if r["location_source"] == "wsdc_backup" and r["event_edition_name"]:
            located[(r["event_series_id"], r["event_edition_name"].lower())].append(r)
    n_nearest = 0
    for r in rows:
        if r["location_source"] != "event_current" or not r["event_edition_name"] or not r["start_date"]:
            continue
        near = located.get((r["event_series_id"], r["event_edition_name"].lower()))
        if not near:
            continue
        n = min(near, key=lambda x: (abs((x["start_date"] - r["start_date"]).days), x["start_date"]))
        info = json.loads(r["row_info"]) if r["row_info"] else {}
        info.setdefault("location", {})["nearest_edition"] = n["event_edition_id"]
        if (r["city"] or "") != (n["city"] or ""):
            info["location"]["event_current"] = ", ".join(x for x in (r["city"], r["state_province"], r["country"]) if x)
        for k in ("city", "state_province", "country", "latitude", "longitude", "coordinates_source"):
            r[k] = n[k]
        r["location_source"] = "nearest_edition"
        r["row_info"] = json.dumps(info, sort_keys=True)
        n_nearest += 1
    print("  locations from the nearest same-name edition: %d" % n_nearest, flush=True)

    # an edition with a city but no country takes the region and country its event's other editions
    # give that city ("Atlanta" with neither)
    places = defaultdict(Counter)
    for r in rows:
        if r["city"] and r["country"]:
            places[(r["event_series_id"], fold(r["city"]))][(r["state_province"], r["country"])] += 1
    for r in rows:
        if r["city"] and not r["country"] and places.get((r["event_series_id"], fold(r["city"]))):
            r["state_province"], r["country"] = places[(r["event_series_id"], fold(r["city"]))].most_common(1)[0][0]
            info = json.loads(r["row_info"]) if r["row_info"] else {}
            info.setdefault("location", {})["country"] = "none given; %s, as the event's other %s editions" % (
                r["country"], r["city"])
            r["row_info"] = json.dumps(info, sort_keys=True)

    # fill missing coordinates from geonames: the city in its state (US); one place when every
    # candidate is within COORD_KM of the first (Kansas City, MO and KS), else of several, the one
    # nearest the series' other located editions (within SERIES_KM)
    series_points = defaultdict(list)
    for r in rows:
        if r["coordinates_source"] == "wsdc_backup":
            series_points[r["event_series_id"]].append((r["latitude"], r["longitude"]))
    filled = Counter()
    for r in rows:
        if r["latitude"] is not None:
            continue
        cands = candidates(r, state_only=True)
        pick = None
        if cands and all(km(cands[0], c) <= COORD_KM for c in cands):
            pick = cands[0]
        elif cands and series_points.get(r["event_series_id"]):
            best = min(cands, key=lambda c: min(km(c, p) for p in series_points[r["event_series_id"]]))
            if min(km(best, p) for p in series_points[r["event_series_id"]]) <= SERIES_KM:
                pick = best
        if pick:
            r["latitude"], r["longitude"], r["coordinates_source"] = pick[0], pick[1], "geonames"
            filled["one place" if all(km(cands[0], c) <= COORD_KM for c in cands) else "nearest the series"] += 1
        elif cands:
            filled["several cities, none chosen"] += 1
        elif r["city"]:
            filled["city not in geonames"] += 1
    # a city geonames lacks: another edition of the event in the same city that has a point (Americano
    # Dance Camp 2021 in "Togliatty", as 2017-19), else the other places the edition names, through
    # geonames (Sinchon -> Seoul; West Chester, OH -> Cincinnati)
    for r in rows:
        if r["latitude"] is not None or not r["city"] or candidates(r, state_only=True):
            continue
        same = [o for o in rows if o["event_series_id"] == r["event_series_id"] and o["latitude"] is not None
                and fold(o["city"]) == fold(r["city"]) and o["start_date"] and r["start_date"]]
        info = json.loads(r["row_info"]) if r["row_info"] else {}
        if same:
            o = min(same, key=lambda o: (abs((o["start_date"] - r["start_date"]).days), o["start_date"]))
            r["latitude"], r["longitude"], r["coordinates_source"] = o["latitude"], o["longitude"], "other_edition"
            info.setdefault("location", {})["coordinates_from"] = o["event_edition_id"]
            filled["another edition in that city"] += 1
        else:
            for alt in other_places(r):
                cands = candidates(alt, state_only=True)
                pick = cands[0] if all(km(cands[0], c) <= COORD_KM for c in cands) else None
                if pick is None and series_points.get(r["event_series_id"]):
                    best = min(cands, key=lambda c: min(km(c, p) for p in series_points[r["event_series_id"]]))
                    if min(km(best, p) for p in series_points[r["event_series_id"]]) <= SERIES_KM:
                        pick = best
                if pick:
                    r["latitude"], r["longitude"], r["coordinates_source"] = pick[0], pick[1], "geonames"
                    info.setdefault("location", {})["coordinates_from"] = "geonames: %s" % alt["city"]
                    filled["another place the edition names"] += 1
                    break
        if r["latitude"] is not None:
            r["row_info"] = json.dumps(info, sort_keys=True)
    print("  coordinates from geonames: " + ", ".join("%s %d" % kv for kv in filled.most_common()), flush=True)

    # venue-level points: the edition's own backup row, geocoded by WSDC from its venue address (The
    # Open's Burbank editions sit on the Marriott, not Burbank's centre). Everything else is a city's
    # point: geonames, another year's edition, or a backup row with no venue recorded ([198]).
    for r in rows:
        if r["latitude"] is None:
            r["coordinates_precision"] = None
        elif (r["coordinates_source"] == "wsdc_backup" and r["location_source"] == "wsdc_backup"
              and (r["venue_address"] or r["venue_name"])):
            r["coordinates_precision"] = "venue"
        else:
            r["coordinates_precision"] = "city"
    print("  coordinates: " + ", ".join("%s %d" % kv for kv in
          Counter(r["coordinates_precision"] for r in rows if r["latitude"] is not None).most_common()), flush=True)

    # metro: the edition's city grouped with its neighbours, for "events per city" counts ([202]). Each
    # city (with its region and country) is a point -- the mean of its editions' points. Cities with the
    # most editions come first; each becomes a metro centre unless within METRO_KM of a centre already
    # made in the same country, which it then joins (Lombard, Schaumburg, Oak Brook -> Chicago). The
    # metro is named after the city its editions' registry text names most, else its centre.
    METRO_KM = 40
    groups = defaultdict(list)
    for r in rows:
        if r["city"]:
            groups[(fold(r["city"]), r["state_province"], r["country"])].append(r)
    points = {}
    for key, rs in groups.items():
        pts = [(r["latitude"], r["longitude"]) for r in rs if r["latitude"] is not None]
        if pts:
            points[key] = (sum(p[0] for p in pts) / len(pts), sum(p[1] for p in pts) / len(pts))
    spelled = {key: Counter(r["city"] for r in rs).most_common(1)[0][0] for key, rs in groups.items()}
    centres, metro_of = [], {}
    for key in sorted(groups, key=lambda k: (-len(groups[k]), k[0], str(k[1]), str(k[2]))):
        if key not in points:
            metro_of[key] = key
            continue
        near = [c for c in centres if c[2] == key[2] and km(points[c], points[key]) <= METRO_KM]
        if near:
            metro_of[key] = min(near, key=lambda c: km(points[c], points[key]))
        else:
            centres.append(key)
            metro_of[key] = key
    # name: the city the metro's editions' registry text names most (events describe themselves by the
    # main city: "Boston, MA" for editions held in Newton or Waltham), when that city is in the metro;
    # else the centre city
    members = defaultdict(list)
    for key in groups:
        members[metro_of[key]].append(key)
    name_of = {}
    for centre, keys in members.items():
        said = Counter()
        for k in keys:
            for r in groups[k]:
                c = parse_location_text(r["location_raw"], known_countries)[0] if r["location_raw"] else None
                if c:
                    said[fold(c)] += 1
        in_metro = {k[0]: k for k in keys}
        best = next((n for n, _ in said.most_common() if n in in_metro), None) or centre[0]
        # spelled as most of the metro's editions write that city, preferring mixed case ("Paris" over
        # "paris"/"PARIS"), the first of "A/B" names, and "DC" kept upper case
        spellings = Counter(r["city"] for k in keys for r in groups[k] if fold(r["city"]) == best)
        name = max(spellings, key=lambda n: (n != n.lower() and n != n.upper(), spellings[n], n))
        name = re.split(r"\s*/\s*", name)[0].strip(" ,")
        name_of[centre] = re.sub(r"\bD\.?c\.?$", "DC", name.title() if name in (name.lower(), name.upper()) else name)
    for r in rows:
        r["metro"] = name_of[metro_of[(fold(r["city"]), r["state_province"], r["country"])]] if r["city"] else None
    print("  metros: %d cities -> %d metros" % (len(groups), len({metro_of[k] for k in groups})), flush=True)

    # series name: the name at the series' latest edition that ran (else its latest at all)
    latest = {}
    for r in sorted(rows, key=lambda r: (r["edition_status"] == "occurred", r["start_date"] or datetime.date.min)):
        if r["event_edition_name"]:
            latest[r["event_series_id"]] = r["event_edition_name"]
    for r in rows:
        r["event_series_name"] = latest.get(r["event_series_id"], r["event_edition_name"])

    # series created: the day WSDC first entered the series -- the earliest events.created_at across
    # its WSDC ids (event_series.csv folds renames and duplicate ids into one series). A new event's
    # record is made once its organiser sends the details, months after WSDC approves it; the 162 series
    # dated 2010-11-24 were loaded when the database was built. Blank without the backup ([223]).
    created = {}
    for event_id, day in con.execute("SELECT id::VARCHAR, created_at::DATE FROM bk.events "
                                     "WHERE created_at IS NOT NULL").fetchall():
        series_id = series_of.get(event_id, event_id)
        created[series_id] = min(day, created.get(series_id, day))
    for r in rows:
        r["series_created_at"] = created.get(r["event_series_id"]) if r["wsdc_event_id"] else None

    rows.sort(key=lambda r: (r["start_date"] or datetime.date.max, r["event_edition_id"]))
    catalog.save("primary_event_editions", rows)
    catalog.save("event_editions_review", review)

    print("  editions: %d -- %s" % (len(rows), ", ".join(
        "%s %d" % kv for kv in Counter(r["edition_status"] for r in rows).most_common())), flush=True)
    print("  dates: " + ", ".join("%s %d" % kv for kv in Counter(r["date_source"] for r in rows).most_common()))
    print("  locations: " + ", ".join("%s %d" % kv for kv in Counter(r["location_source"] for r in rows).most_common()))
    print("  review: " + ", ".join("%s %d" % kv for kv in Counter(r["check"] for r in review).most_common()))
    print("wrote %s" % catalog.path("primary_event_editions"))


if __name__ == "__main__":
    main()
