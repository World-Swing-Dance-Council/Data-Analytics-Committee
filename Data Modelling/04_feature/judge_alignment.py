"""04_feature: judge_alignment -- how closely each judge's marks in a round agree with the rest of
the panel's (DECISIONS.md [210]). One row per judge per panel: a round's competitors judged together.

Head-to-head agreement, leave one out. For every pair of competitors in the panel, did the judge put
them in the same order as the OTHER judges' consensus (the mean of their marks)? The judge's own
marks are left out of the consensus, so a judge on a small panel isn't graded partly against
themselves.

  alignment   agreed / pairs: the share of pairs ordered the same way. 0.5 is a coin toss, 1.0
              complete agreement (Kendall's tau, rescaled to 0-1). A pair the judge marked equal
              (two N's, a tie) or the consensus has level is left out -- there's no order to agree on.
  relative    alignment minus the mean alignment of the panel's other judges: above 0, closer to
              the consensus than colleagues in the same round. Some rounds are hard to call and
              everyone disagrees; relative takes that out.

Agreement with the panel, not correctness: a judge who sees what the others missed scores lower.

Marks, made "higher is better":
  callbacks   Y 10, A1 4.5, A2 4.3, A3 4.2, A4/Alt4 4.1, N 0 (worlddanceregistry's own points);
  numbers     ranks (finals; eepro's "7-SV-1" relative-placement codes read as 7) or scores
              (danceconvention prelims; finals out of 100): turned round where the panel's marks
              rank the competitors the opposite way to the actual placings, so 1st and 99 points
              both count as best. A panel whose marks don't line up with the placings either way is
              left out;
  ignored     medal letters in showcase finals (G, S, H, GP...), the "Chiefjudge Adjustment"
              column (CJA), anything else.

The panel: a role's competitors in a Jack & Jill round; a couple where both partners' rows carry the
same marks (finals, Strictly) -- counted once, not once per partner. Scored only where at least 3
judges each have usable marks on at least 4 competitors.

Every judge is scored, matched to a WSDC id or not, so each consensus is complete; judge_wsdc_id is
blank where results.judge_wsdc_ids has no match.

Usage: py judge_alignment.py
"""
import json
import os
import re
import sys
from collections import defaultdict

import duckdb
import numpy as np

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))  # catalog.py
import catalog  # noqa: E402

METHOD_VERSION = "1"
CALLBACK = {"Y": 10.0, "A1": 4.5, "A2": 4.3, "A3": 4.2, "A4": 4.1, "ALT1": 4.5, "ALT2": 4.3, "ALT3": 4.2,
            "ALT4": 4.1, "N": 0.0}
NUMBER = re.compile(r"^\s*(\d+(?:\.\d+)?)")
MIN_JUDGES = 3
MIN_COMPETITORS = 4


def parse(mark):
    """("callback" | "number", value) or None for a mark that isn't usable."""
    m = (mark or "").strip().upper()
    if m in CALLBACK:
        return "callback", CALLBACK[m]
    hit = NUMBER.match(m)
    return ("number", float(hit.group(1))) if hit else None


def place_number(place):
    hit = NUMBER.match(place or "")
    return float(hit.group(1)) if hit else None


def panels(con):
    """{(edition, source, division, wsdc_division, round, panel): [(unit, marks dict, ids dict, place)]}."""
    rows = con.execute("""
        WITH
            marked AS (
                SELECT
                    event_edition_id,
                    source,
                    raw_division AS division,
                    wsdc_division,
                    round,
                    COALESCE(role, '') AS role,
                    NULLIF(couple_key, '') AS couple_key,
                    identity,
                    judge_marks,
                    judge_wsdc_ids,
                    scoresheet_place,
                    row_number() OVER () AS rn
                FROM results
                WHERE judge_marks IS NOT NULL
                    AND judge_marks NOT IN ('', '{}')
                    AND source IS NOT NULL
            ),
            shared AS (
                SELECT
                    *,
                    couple_key IS NOT NULL
                        AND count(*) OVER couple = 2
                        AND count(DISTINCT judge_marks) OVER couple = 1 AS couple_marked
                FROM marked
                WINDOW couple AS (PARTITION BY event_edition_id, source, division, round, couple_key)
            )
        SELECT
            event_edition_id,
            source,
            division,
            wsdc_division,
            round,
            CASE WHEN couple_marked THEN 'couple' ELSE role END AS panel,
            CASE WHEN couple_marked THEN couple_key ELSE rn::VARCHAR END AS unit,
            any_value(judge_marks) AS judge_marks,
            any_value(judge_wsdc_ids) AS judge_wsdc_ids,
            any_value(scoresheet_place) AS scoresheet_place
        FROM shared
        GROUP BY ALL
    """).fetchall()
    out = defaultdict(list)
    for ed, src, div, wdiv, rnd, panel, unit, marks, ids, place in rows:
        try:
            marks = json.loads(marks)
            ids = json.loads(ids) if ids else {}
        except ValueError:
            continue
        out[(ed, src, div, wdiv, rnd, panel)].append((unit, marks, ids, place_number(place)))
    return out


def score_panel(units):
    """[(judge, wscid, competitors, pairs, agreed, mark_type)] for one panel, or [] if it can't be scored."""
    judges = []
    for _, marks, _, _ in units:
        for j in marks:
            if j not in judges:
                judges.append(j)
    kinds = defaultdict(int)
    vals = np.full((len(judges), len(units)), np.nan)
    for u, (_, marks, _, _) in enumerate(units):
        for i, j in enumerate(judges):
            p = parse(str(marks.get(j, "")))
            if p:
                kinds[p[0]] += 1
                vals[i, u] = p[1]
    if not kinds:
        return []
    kind = max(kinds, key=kinds.get)
    if kind == "callback":
        for u, (_, marks, _, _) in enumerate(units):  # a number in a callback round isn't comparable
            for i, j in enumerate(judges):
                p = parse(str(marks.get(j, "")))
                if p and p[0] != "callback":
                    vals[i, u] = np.nan
    else:
        for u, (_, marks, _, _) in enumerate(units):
            for i, j in enumerate(judges):
                p = parse(str(marks.get(j, "")))
                if p and p[0] != "number":
                    vals[i, u] = np.nan
    usable = np.sum(~np.isnan(vals), axis=1) >= MIN_COMPETITORS
    vals, judges = vals[usable], [j for j, k in zip(judges, usable) if k]
    if len(judges) < MIN_JUDGES or len(units) < MIN_COMPETITORS:
        return []
    if kind == "number":
        # ranks or scores? whichever way round lines the panel's mean mark up with the actual placings
        places = np.array([u[3] if u[3] is not None else np.nan for u in units])
        mean = np.nanmean(vals, axis=0)
        ok = ~np.isnan(places) & ~np.isnan(mean)
        if ok.sum() < MIN_COMPETITORS or np.std(places[ok]) == 0 or np.std(mean[ok]) == 0:
            return []
        r = np.corrcoef(mean[ok], places[ok])[0, 1]
        if not abs(r) >= 0.3:
            return []
        kind = "rank" if r > 0 else "score"
        if r > 0:
            vals = -vals  # a lower rank is better
    present = ~np.isnan(vals)
    total = np.nansum(vals, axis=0)
    count = present.sum(axis=0)
    ids = {}
    for _, _, i, _ in units:
        ids.update({k: v for k, v in i.items() if v})
    out = []
    for i, j in enumerate(judges):
        own = vals[i]
        others_n = count - present[i]
        with np.errstate(invalid="ignore", divide="ignore"):
            cons = np.where(others_n > 0, (total - np.nan_to_num(own)) / others_n, np.nan)
        keep = present[i] & ~np.isnan(cons)
        a, c = own[keep], cons[keep]
        if len(a) < 2:
            continue
        da = np.sign(a[:, None] - a[None, :])
        dc = np.sign(c[:, None] - c[None, :])
        upper = np.triu(np.ones_like(da, dtype=bool), 1)
        both = upper & (da != 0) & (dc != 0)
        pairs = int(both.sum())
        if pairs == 0:
            continue
        agreed = int((both & (da == dc)).sum())
        out.append((j, ids.get(j), int(keep.sum()), pairs, agreed, kind))
    return out


def build(con):
    rows = []
    for (ed, src, div, wdiv, rnd, panel), units in panels(con).items():
        scored = score_panel(units)
        if len(scored) < MIN_JUDGES:
            continue
        rates = [agreed / pairs for _, _, _, pairs, agreed, _ in scored]
        for k, (j, w, n, pairs, agreed, kind) in enumerate(scored):
            others = rates[:k] + rates[k + 1:]
            panel_mean = sum(others) / len(others)
            rows.append({"event_edition_id": ed, "source": src, "division": div, "wsdc_division": wdiv,
                         "round": rnd, "panel": panel, "judge_name": j, "judge_wsdc_id": w,
                         "mark_type": kind, "judges": len(scored), "competitors": n, "pairs": pairs,
                         "agreed": agreed, "alignment": round(rates[k], 4),
                         "panel_alignment": round(panel_mean, 4),
                         "relative": round(rates[k] - panel_mean, 4), "method_version": METHOD_VERSION})
    return rows


def main():
    con = duckdb.connect()
    con.execute("CREATE VIEW results AS SELECT * FROM read_parquet('%s')" % catalog.path("primary_results").replace("'", "''"))
    rows = build(con)
    catalog.save("judge_alignment", rows)
    t = catalog.to_table("judge_alignment", rows)
    con.register("a", t)
    print(con.execute("""
        SELECT
            mark_type,
            count(DISTINCT (event_edition_id, source, division, round, panel)) AS panels,
            count(*) AS judge_rows,
            round(sum(agreed) / sum(pairs), 3) AS alignment,
            round(avg(relative), 3) AS mean_relative,
            round(avg((judge_wsdc_id IS NOT NULL)::INT), 3) AS share_matched
        FROM a
        GROUP BY ALL
        ORDER BY panels DESC
    """).df().to_string(index=False))
    print("wrote %s" % catalog.path("judge_alignment"))


if __name__ == "__main__":
    main()
