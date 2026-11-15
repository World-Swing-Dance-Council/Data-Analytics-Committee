"""03_primary: dancers -- one row per person: who they are and what WSDC's registry says about them
(DECISIONS.md [218]).

Who's in it: every identity in `results` (a WSDC id, a name-only `n:<name>`, or an `ambiguous:<name>`
several WSDC dancers could be), plus every WSDC id in the registry (`wsdc_dancers`), WSDC's placements
or `judge_identity` that results doesn't show. Hidden names ("redacted") aren't people and are left out.

  name           WSDC's registered name, else the name the person's results rows use most
  other_names    other names they appear under: the aliases wsdc_aliases accepts, then other
                 spellings in their results rows (by how often they're used)
  identity_type  wsdc_id / name_only / ambiguous; row_info.identity_methods counts the results
                 rows by how their identity was settled
  registry: dominant_role, leader_level, follower_level (the highest level WSDC lists in each role),
                 required_level, allowed_level (the dominant role's), is_pro -- WSDC's registry as of
                 the latest data, so a snapshot, not a history. Blank for name-only dancers, and
                 for anyone when the registry isn't available.
  first_wsdc_date / last_wsdc_date   their first and last WSDC placement (West Coast Swing)
  first_seen_date / last_seen_date   their first and last appearance anywhere: WSDC's placements or
                 any scraped round, prelims included
  roles          roles they competed in (results): leader / follower / switch
  events         event editions they competed at (results)
  events_judged  event editions judge_identity matched them as a judge at

Points, levels and eligibility over time are 04_feature's (level_spells, dancer_entries). This table is
the person; join it on `identity` (results, dancer_entries) or `wscid` (level_spells, WSDC's tables).

Without the WSDC registry (scrape-only) the registry columns are blank and WSDC dancers take the
name their rows use most.

Writes dancers, and dancers_review (Data Quality Checks): one WSDC id with two registered names, and
name-only identities whose name matches a registered dancer's exactly.

Usage: py dancers.py
"""
import json
import os
import sys

import duckdb

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", ".."))  # Data Modelling: catalog.py
import catalog  # noqa: E402

LEVEL_NAMES = {"NEW": "Newcomer", "NOV": "Novice", "INT": "Intermediate", "ADV": "Advanced",
               "ALS": "All-Stars", "CHMP": "Champions"}
# the registry's own spellings of a level
REGISTRY_LEVELS = {"Advance": "Advanced", "All Star": "All-Stars", "All Stars": "All-Stars", "Champion": "Champions"}


def _view(con, name, empty_cols, dataset=None):
    """A view `name` over a catalog dataset (`dataset`, else `name`), or an empty table with
    `empty_cols` when it isn't built."""
    dataset = dataset or name
    if catalog.exists(dataset):
        p = catalog.path(dataset).replace("'", "''")
        reader = "read_parquet('%s')" % p if p.endswith(".parquet") else "read_csv('%s', all_varchar=true)" % p
        con.execute("CREATE VIEW %s AS SELECT * FROM %s" % (name, reader))
        return True
    con.execute("CREATE TABLE %s (%s)" % (name, ", ".join("%s VARCHAR" % c for c in empty_cols)))
    return False


def _title(name):
    """A scraped name as it reads best: all-lower or all-upper names title-cased, others kept."""
    if not name:
        return name
    return name.title() if name == name.lower() or name == name.upper() else name


def build():
    con = duckdb.connect()
    _view(con, "results", ["identity", "competitor_name", "role", "event_edition_id", "event_edition_date",
                           "row_info"], dataset="primary_results")
    has_registry = _view(con, "wsdc_dancers", ["wscid", "first_name", "last_name", "dominate_role",
                                               "non_dominate_role", "dominate_required", "dominate_allowed",
                                               "dominate_role_highest_level", "non_dominate_role_highest_level",
                                               "is_pro"])
    _view(con, "wsdc_placements", ["wscid", "dance_style", "event_date"])
    _view(con, "judge_identity", ["event_edition_id", "wscid"])
    _view(con, "wsdc_aliases", ["wscid", "alias", "status", "n_events"])

    con.execute("""
        CREATE TABLE r AS
        SELECT
            identity,
            competitor_name,
            role,
            event_edition_id,
            event_edition_date,
            coalesce(json_extract_string(row_info, '$.identity.method'), '') AS method
        FROM results
        WHERE coalesce(identity, '') NOT IN ('', 'redacted')
    """)
    # the registry: one row per id (it has one duplicate id: the first row is kept)
    con.execute("""
        CREATE TABLE reg AS
        SELECT
            wscid::VARCHAR AS wscid,
            trim(concat_ws(' ', nullif(trim(first_name), ''), nullif(trim(last_name), ''))) AS name,
            CASE WHEN dominate_role ILIKE '%leader%' THEN 'leader'
                 WHEN dominate_role ILIKE '%follower%' THEN 'follower' END AS dominant_role,
            nullif(dominate_required, 'N/A') AS required_abbr,
            nullif(dominate_allowed, 'N/A') AS allowed_abbr,
            nullif(dominate_role_highest_level, 'N/A') AS dominant_highest,
            nullif(non_dominate_role_highest_level, 'N/A') AS other_highest,
            is_pro::BOOLEAN AS is_pro
        FROM wsdc_dancers
        QUALIFY row_number() OVER (PARTITION BY wscid::VARCHAR ORDER BY 1) = 1
    """)
    review = [dict(check="one WSDC id, two registered names", identity=w, name=n, detail=d)
              for w, n, d in con.execute("""
                  SELECT wscid::VARCHAR, string_agg(DISTINCT trim(first_name || ' ' || last_name), ' / '),
                         count(*) || ' registry rows'
                  FROM wsdc_dancers GROUP BY 1
                  HAVING count(DISTINCT trim(first_name || ' ' || last_name)) > 1""").fetchall()]

    rows = con.execute("""
        WITH
            wsdc AS (
                SELECT
                    wscid::VARCHAR AS identity,
                    min(event_date) AS first_wsdc_date,
                    max(event_date) AS last_wsdc_date
                FROM wsdc_placements
                WHERE dance_style = 'West Coast Swing'
                GROUP BY 1
            ),

            judged AS (
                SELECT
                    wscid::VARCHAR AS identity,
                    count(DISTINCT event_edition_id) AS events_judged
                FROM judge_identity
                WHERE coalesce(wscid, '') <> ''
                GROUP BY 1
            ),

            seen AS (
                SELECT
                    identity,
                    min(event_edition_date) AS first_scraped,
                    max(event_edition_date) AS last_scraped,
                    list(DISTINCT role ORDER BY role) FILTER (WHERE role IS NOT NULL) AS roles,
                    count(DISTINCT event_edition_id) AS events
                FROM r
                GROUP BY 1
            ),

            names AS (
                SELECT
                    identity,
                    competitor_name,
                    count(*) AS n
                FROM r
                WHERE coalesce(competitor_name, '') <> ''
                GROUP BY 1, 2
            ),

            name_list AS (
                SELECT
                    identity,
                    list(competitor_name ORDER BY n DESC, competitor_name) AS names
                FROM names
                GROUP BY 1
            ),

            methods AS (
                SELECT
                    identity,
                    map_from_entries(list((method, n) ORDER BY n DESC)) AS identity_methods,
                    bool_or(method = 'confirmed') AS any_confirmed
                FROM (SELECT identity, method, count(*) AS n FROM r WHERE method <> '' GROUP BY 1, 2)
                GROUP BY 1
            ),

            aliases AS (
                SELECT
                    wscid::VARCHAR AS identity,
                    list(alias ORDER BY n_events::INT DESC, alias) AS aliases
                FROM wsdc_aliases
                WHERE status = 'alias'
                GROUP BY 1
            ),

            people AS (
                SELECT identity FROM seen
                UNION SELECT wscid FROM reg
                UNION SELECT identity FROM wsdc
                UNION SELECT identity FROM judged
            )

        SELECT
            p.identity,
            CASE WHEN regexp_full_match(p.identity, '[0-9]+') THEN p.identity END AS wscid,
            reg.name AS registry_name,
            nl.names,
            al.aliases,
            m.identity_methods,
            coalesce(m.any_confirmed, false) AS any_confirmed,
            reg.dominant_role,
            reg.dominant_highest,
            reg.other_highest,
            reg.required_abbr,
            reg.allowed_abbr,
            reg.is_pro,
            w.first_wsdc_date,
            w.last_wsdc_date,
            least(w.first_wsdc_date, s.first_scraped) AS first_seen_date,
            greatest(w.last_wsdc_date, s.last_scraped) AS last_seen_date,
            s.roles,
            coalesce(s.events, 0) AS events,
            coalesce(j.events_judged, 0) AS events_judged
        FROM people AS p
        LEFT JOIN reg ON reg.wscid = p.identity
        LEFT JOIN wsdc AS w USING (identity)
        LEFT JOIN seen AS s USING (identity)
        LEFT JOIN judged AS j USING (identity)
        LEFT JOIN name_list AS nl USING (identity)
        LEFT JOIN methods AS m USING (identity)
        LEFT JOIN aliases AS al USING (identity)
        ORDER BY regexp_full_match(p.identity, '[0-9]+') DESC, TRY_CAST(p.identity AS INT), p.identity
    """)
    cols = [d[0] for d in rows.description]
    out = []
    for r in rows.fetchall():
        d = dict(zip(cols, r))
        ident = d["identity"]
        names = [n for n in (d["names"] or []) if n]
        name = d["registry_name"] or None
        name = name or _title(names[0] if names else None)
        if not name and ident.startswith(("n:", "ambiguous:")):
            name = _title(ident.split(":", 1)[1].replace("_", " "))
        seen_lower = {(name or "").lower()}
        other = []
        for n in list(d["aliases"] or []) + [_title(n) for n in names]:
            if n and n.lower() not in seen_lower:
                seen_lower.add(n.lower())
                other.append(n)
        if d["wscid"]:
            identity_type = "wsdc_id"
        elif ident.startswith("ambiguous:"):
            identity_type = "ambiguous"
        else:
            identity_type = "name_only"
        dom = d["dominant_role"]
        highest = {}
        if dom:
            highest[dom] = REGISTRY_LEVELS.get(d["dominant_highest"], d["dominant_highest"])
            highest["follower" if dom == "leader" else "leader"] = REGISTRY_LEVELS.get(d["other_highest"],
                                                                                       d["other_highest"])
        info = {"name": {"source": "wsdc_registry" if d["registry_name"] else
                         ("results" if names else "identity key")}}
        if d["identity_methods"]:
            info["identity_methods"] = dict(d["identity_methods"])
        if d["any_confirmed"]:
            info["confirmed_by_hand"] = True
        out.append({
            "identity": ident,
            "wscid": d["wscid"],
            "name": name,
            "other_names": other,
            "identity_type": identity_type,
            "dominant_role": dom,
            "leader_level": highest.get("leader"),
            "follower_level": highest.get("follower"),
            "required_level": LEVEL_NAMES.get(d["required_abbr"], d["required_abbr"]),
            "allowed_level": LEVEL_NAMES.get(d["allowed_abbr"], d["allowed_abbr"]),
            "is_pro": d["is_pro"],
            "first_wsdc_date": d["first_wsdc_date"],
            "last_wsdc_date": d["last_wsdc_date"],
            "first_seen_date": d["first_seen_date"],
            "last_seen_date": d["last_seen_date"],
            "roles": list(d["roles"] or []),
            "events": d["events"],
            "events_judged": d["events_judged"],
            "row_info": json.dumps(info, sort_keys=True),
        })

    # name-only identities whose name is exactly a registered dancer's: worth a look
    registered = {}
    for o in out:
        if o["identity_type"] == "wsdc_id" and o["name"]:
            registered.setdefault(o["name"].lower(), []).append(o["identity"])
    for o in out:
        if o["identity_type"] == "name_only" and (o["name"] or "").lower() in registered:
            ids = registered[o["name"].lower()]
            review.append(dict(check="name-only identity with a registered dancer's name", identity=o["identity"],
                               name=o["name"], detail="registered as %s; %d events" % (", ".join(ids), o["events"])))
    return out, review, has_registry


def main():
    print("dancers: building from results, wsdc_dancers, wsdc_placements and judge_identity ...", flush=True)
    rows, review, has_registry = build()
    path = catalog.save("primary_dancers", rows)
    catalog.save("dancers_review", review)
    by_type = {}
    for r in rows:
        by_type[r["identity_type"]] = by_type.get(r["identity_type"], 0) + 1
    print("  %d people (%s)%s; %d for review -> %s"
          % (len(rows), ", ".join("%d %s" % (n, t) for t, n in sorted(by_type.items())),
             "" if has_registry else " -- no WSDC registry: registry columns blank", len(review), path), flush=True)


if __name__ == "__main__":
    main()
