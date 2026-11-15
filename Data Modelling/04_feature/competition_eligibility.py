"""04_feature: competition_eligibility -- one row per competition per role: who was in the field, on the
point ladder (DECISIONS.md [219]). 05's `competitions` joins it on.

From dancer_entries, for the entrants with a WSDC id at a ladder level below Champions (Newcomer to
All-Stars: the levels with move-up marks), as they went into the competition:

  ladder_entrants              those entrants (blank for a competition with none: Champions, Strictly,
                               Pro-Am, ...; name-only dancers aren't counted, having no WSDC points)
  entrants_allowed_to_move     of them, allowed to move up (dancer_entries.allowed_to_move)
  entrants_required_to_move    of them, required to move up
  winner_identity              1st in the final (dancer_entries.final_place = 1); blank if no one, or a tie
  winner_allowed_to_move / winner_required_to_move / winner_points_at_level_before /
  winner_points_counted        the winner's, going in (blank for a winner off the ladder or without an id)

Usage: py competition_eligibility.py   (after dancer_entries.py)
"""
import os
import sys

import duckdb

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", ".."))  # the repo root: config.py
sys.path.insert(0, os.path.join(HERE, ".."))        # Data Modelling: catalog.py
import catalog  # noqa: E402


def build(con):
    con.execute("CREATE VIEW dancer_entries AS SELECT * FROM read_parquet('%s')"
                % catalog.path("dancer_entries").replace("'", "''"))
    return con.execute("""
        WITH
            ladder AS (
                SELECT
                    competition_id,
                    role,
                    count(*) AS ladder_entrants,
                    count(*) FILTER (WHERE allowed_to_move) AS entrants_allowed_to_move,
                    count(*) FILTER (WHERE required_to_move) AS entrants_required_to_move
                FROM dancer_entries
                WHERE allowed_to_move IS NOT NULL
                GROUP BY competition_id, role
            ),

            winners AS (
                SELECT
                    competition_id,
                    role,
                    CASE WHEN count(*) = 1 THEN any_value(identity) END AS winner_identity
                FROM dancer_entries
                WHERE final_place = 1
                GROUP BY competition_id, role
            ),

            fields AS (
                SELECT DISTINCT
                    competition_id,
                    role
                FROM dancer_entries
            )

        SELECT
            f.competition_id,
            f.role,
            l.ladder_entrants,
            l.entrants_allowed_to_move,
            l.entrants_required_to_move,
            w.winner_identity,
            e.allowed_to_move AS winner_allowed_to_move,
            e.required_to_move AS winner_required_to_move,
            e.points_at_level_before AS winner_points_at_level_before,
            e.points_counted AS winner_points_counted
        FROM fields AS f
        LEFT JOIN ladder AS l USING (competition_id, role)
        LEFT JOIN winners AS w USING (competition_id, role)
        LEFT JOIN dancer_entries AS e
            ON e.competition_id = f.competition_id AND e.role = f.role AND e.identity = w.winner_identity
        ORDER BY f.competition_id, f.role
    """)


def main():
    con = duckdb.connect()
    res = build(con)
    rows = res.to_arrow_table().to_pylist()
    path = catalog.save("competition_eligibility", rows)
    con.register("ce", catalog.to_table("competition_eligibility", rows))
    print(con.execute("""
        SELECT
            count(*) AS competition_roles,
            count(ladder_entrants) AS on_the_ladder,
            count(winner_identity) AS with_one_winner,
            count(winner_allowed_to_move) AS winners_on_the_ladder,
            round(avg(winner_allowed_to_move::INT), 3) AS winners_allowed_to_move,
            round(sum(entrants_allowed_to_move) / sum(ladder_entrants), 3) AS entrants_allowed_to_move
        FROM ce
    """).df().to_string(index=False))
    print("wrote %s" % path)


if __name__ == "__main__":
    main()
