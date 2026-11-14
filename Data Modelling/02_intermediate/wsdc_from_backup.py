"""WSDC's points registry from its MySQL backup, instead of the public lookup (DECISIONS.md [206]).

build() gives the same datasets as the scrape's -- wsdc_dancers, wsdc_placements, wsdc_event_editions and
wsdc_rejections, same columns, same values -- from 02_intermediate/wsdc_mysql_backup's
wsdc_clone_backup.duckdb (load_wsdc_clone_backup.py). wsdc_clean.py combines the two: the backup
where it has an edition, the scrape for editions it doesn't have yet, either alone when the other is
missing. compare_wsdc_sources.py checks the two against each other.

Matching the public registry (checked against the scrape, 2026-11-13: every scraped placement before
October 2026 but 11 is here, and points, result, event name and dance style agree on all 201,014
rows unique on both sides):
  - placements: one row per dancer and role (`placements` holds a couple: leader_id/leader_points,
    follower_id/follower_points), joined to competitions -> competitionevents -> events, divisions,
    dancetypes and dancers (for the wscid);
  - event_date: the 1st of the month the edition ENDS (competitionevents.end_date, else start_date) --
    the registry's month on every matched row, including events over New Year and the rows whose
    start date has a mistyped year;
  - hidden dancers left out, as the registry hides them (Todd's call): 4 "Non Scoring Id"
    placeholder accounts (2,551 placements, 1996-2017), 2 hidden named dancers (12) and 20 merged
    duplicate registrations (24, which the registry doesn't show under the surviving dancer either).
    They're counted in wsdc_rejections;
  - event_location / event_url: the event's (events.location, events.url), as the registry shows --
    the backup's text can be newer than the scrape's ("Ca" -> "CA");
  - dancers: names from `dancers`; roles, required/allowed levels, highest levels and recent_year
    from `wsdc_alloweds` (the lookup's own cache; latest row per dancer), roles relabelled as the
    lookup returns them ("Follower" -> "Primary Role Follower" / "Secondary Role Follower").
    wsdc_alloweds is refreshed when a dancer is looked up, so these levels can lag; points and
    placements come from `placements` and don't. is_pro isn't in the backup: False, as the lookup
    has given for every dancer.

Usage: py wsdc_from_backup.py  (a summary only; wsdc_clean.py writes the combined datasets)
"""
import os
import sys

import duckdb

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".."))  # the repo root: config.py
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))  # Data Modelling: catalog.py
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))  # wsdc_clean.py
import config  # noqa: E402
import catalog  # noqa: E402

BACKUP_DB = os.path.join(config.dest_dir("02_intermediate", "wsdc_mysql_backup"), "wsdc_clone_backup.duckdb")
LOOKUP_URL = "https://points.worldsdc.com/lookup2020/"


def build():
    """{dataset name: rows} for wsdc_dancers, wsdc_placements, wsdc_event_editions, wsdc_rejections."""
    if not os.path.exists(BACKUP_DB):
        raise SystemExit("no WSDC backup at %s -- run 01_raw/fetch_wsdc_mysql_backup.py and "
                         "02_intermediate/load_wsdc_clone_backup.py first" % BACKUP_DB)
    con = duckdb.connect(BACKUP_DB, read_only=True)
    print("reading WSDC's MySQL backup %s" % BACKUP_DB, flush=True)

    con.execute("""
        CREATE TEMP TABLE dancer_placements AS
            WITH
                by_role AS (
                    SELECT
                        competition_id,
                        'leader' AS role,
                        leader_id AS dancer_pk,
                        leader_points AS points,
                        result
                    FROM placements
                    WHERE leader_id IS NOT NULL
                    UNION ALL
                    SELECT
                        competition_id,
                        'follower',
                        follower_id,
                        follower_points,
                        result
                    FROM placements
                    WHERE follower_id IS NOT NULL
                )
            SELECT
                d.wscid::VARCHAR AS wscid,
                d.is_hidden = 1 AS hidden,
                d.merged_id IS NOT NULL AS merged,
                trim(d.first_name) = 'Non Scoring Id' AS placeholder,
                b.role,
                dt.name AS dance_style,
                dv.abbreviation AS division_abbr,
                dv.name AS division_name,
                ce.event_id::VARCHAR AS event_id,
                ce.event_name,
                ev.location AS event_location,
                date_trunc('month', coalesce(ce.end_date, ce.start_date))::DATE AS event_date,
                b.points,
                b.result,
                ev.url AS event_url
            FROM by_role b
                JOIN competitions c ON c.id = b.competition_id
                JOIN competitionevents ce ON ce.id = c.competitionevent_id
                JOIN events ev ON ev.id = ce.event_id
                JOIN divisions dv ON dv.id = c.division_id
                JOIN dancetypes dt ON dt.id = c.dancetype_id
                JOIN dancers d ON d.id = b.dancer_pk
    """)
    cols = ["wscid", "role", "dance_style", "division_abbr", "division_name", "event_id", "event_name",
            "event_location", "event_date", "points", "result", "event_url"]
    placements = [dict(zip(cols, r)) for r in con.execute("""
        SELECT %s
        FROM dancer_placements
        WHERE NOT hidden
            AND event_date IS NOT NULL
        ORDER BY wscid::INTEGER, role, event_date, event_id, division_abbr
    """ % ", ".join(cols)).fetchall()]
    rejections = [{"wscid": w, "dance_style": style, "reason": reason, "source_url": LOOKUP_URL, "count": n}
                  for w, style, reason, n in con.execute("""
        SELECT
            wscid,
            dance_style,
            CASE
                WHEN placeholder THEN 'hidden in the registry: "Non Scoring Id" placeholder account'
                WHEN merged THEN 'hidden in the registry: merged duplicate registration'
                WHEN hidden THEN 'hidden in the registry'
                ELSE 'no event date'
            END AS reason,
            count(*) AS n
        FROM dancer_placements
        WHERE hidden
            OR event_date IS NULL
        GROUP BY ALL
        ORDER BY ALL
    """).fetchall()]

    dancer_cols = ["wscid", "first_name", "last_name", "dominate_role", "non_dominate_role", "dominate_required",
                   "dominate_allowed", "dominate_role_highest_level", "non_dominate_role_highest_level", "is_pro",
                   "recent_year"]
    dancers = [dict(zip(dancer_cols, r)) for r in con.execute("""
        WITH
            latest AS (
                SELECT
                    *
                FROM wsdc_alloweds
                QUALIFY row_number() OVER (PARTITION BY wsdc_id ORDER BY updated_at DESC, id DESC) = 1
            )
        SELECT
            d.wscid::VARCHAR AS wscid,
            trim(d.first_name) AS first_name,
            trim(d.last_name) AS last_name,
            CASE WHEN a.dominate_role IN ('Leader', 'Follower') THEN 'Primary Role ' || a.dominate_role END,
            CASE WHEN a.non_dominate_role IN ('Leader', 'Follower') THEN 'Secondary Role ' || a.non_dominate_role END,
            a.dominate_required,
            a.dominate_allowed,
            a.dominate_role_highest_level,
            a.non_dominate_role_highest_level,
            FALSE AS is_pro,
            a.recent_year
        FROM dancers d
            LEFT JOIN latest a ON a.wsdc_id = d.wscid
        WHERE d.is_hidden = 0
            AND d.wscid IS NOT NULL
        ORDER BY d.wscid
    """).fetchall()]

    hidden_wscids = {str(w) for (w,) in con.execute(
        "SELECT wscid FROM dancers WHERE is_hidden = 1 AND wscid IS NOT NULL").fetchall()}
    from wsdc_clean import editions_from  # the same edition rows, whichever source
    editions_out = editions_from(placements)

    return {"wsdc_dancers": dancers, "wsdc_placements": placements, "wsdc_event_editions": editions_out,
            "wsdc_rejections": rejections, "hidden_wscids": hidden_wscids}


def main():
    """Summarize what the backup holds; wsdc_clean.py writes the combined datasets ([206])."""
    data = build()
    print("dancers: %d, placements: %d (hidden left out: %d), event editions: %d -- from the WSDC backup "
          "(not saved: run wsdc_clean.py, which combines it with the scrape)"
          % (len(data["wsdc_dancers"]), len(data["wsdc_placements"]),
             sum(r["count"] for r in data["wsdc_rejections"]), len(data["wsdc_event_editions"])), flush=True)


if __name__ == "__main__":
    main()
