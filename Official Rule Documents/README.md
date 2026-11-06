# Official Rule Documents

WSDC's published rule documents from 2002 to 2026. They are the source for
`Data Modelling/wsdc_rules.py`, which cites each one by the year at the start of its file
name (`DOCS` there).

The PDFs were downloaded on 2026-11-06 from the WSDC Analytics "Rules evolution" page,
https://wsdc-analytics.github.io/rules_evolution_2025_en.html. Each file is named
`<year> - <title> (<version, effective date, what changed>).pdf`.

| File | What it covers |
|---|---|
| 2002 - Points Registry | The first registry. 10/6/4/3/2 for 1st–5th in every division, and 1 point for each other finalist. Divisions named by points: Newcomer 1–10, Novice 1–19, Advanced 30+. |
| 2004 - Points Registry (effective 2004-01-04) | Finalist points only through 10th place, and none in finals-only contests. Dancers "should stay" in a division until 20 points. |
| 2007 - Points Registry Document (effective 2007-01-01, tiers introduced) | Three tiers by division size, counted in couples: 5–15, 16–39, 40+. Recommended stays are 20 Novice and 25 Intermediate points; 40 Advanced points is suggested as an All-Stars qualification. |
| 2009 - Points Registry Document (effective 2009-01-01) | The 5/4/3/2/1, 10/8/6/4/2, 15/12/10/8/6 tables. Novice and Intermediate dancers "must stay" until 20 and 25 points. |
| 2011 - Points Registry Document (effective 2011-01-01, tiers per role) | Tiers are now set separately for leaders and followers. |
| 2015 - Registry Event Rules (effective 2015-02-01, clarified 2015-07-01) | The first caps: Novice is under 15 points and Intermediate under 30. All-Stars are allowed with 45 Advanced points earned within 3 years. Tier 3 now pays unplaced finalists only to 15th. |
| 2018 - Registry Event Rules v2018.1B (effective 2018-01-03, six tiers) | Six tiers (5–10 … 130+), and the first allowed/required chart: Novice 16/30, Intermediate 30/45, Advanced 45/60 within 36 months, plus All-Star maintenance. Tier 3 pays 1 point to 12th. |
| 2019 - Registry Event Rules (2019-02-15) | A revision of 2018; the set rounds per tier become mandatory from July 2019. |
| 2020 - Registry Event Rules v2020.1A (effective 2020-01-01) | Events must let All-Stars with 150 All-Star points (no time limit) into a WSDC Champions contest. All-Stars must earn 3 All-Star points in 36 months to stay in All-Stars. |
| 2021 - May Addendum (pandemic window freeze, both roles) | Continues the pandemic freeze of the Advanced/All-Star 3-year window, and covers dancing both roles. The source site files it under 2020, but the content is dated May 2021. |
| 2023 - Registry Event Rules v2023.1C (effective 2023-07-05) | Newcomer: allowed at the dancer's discretion, required with 1 point. Advanced is allowed 60 / required 90 with no time limit; dancers who qualified under the old rules could dance All-Stars until Dec 31 2023. "Or 1 point at the next level" also forces a move. Tier 3 now pays to 10th. All-Star maintenance is dropped. |
| 2024 - Registry Event Rules v2024.2B (effective 2024-07-01) | All-Stars are allowed into Champions with 150 points and required with 225 (no time limit), where the event offers WSDC Champions. Champions are allowed with 1 Champion point and required with 10. |
| 2025 - Registry Event Rules v2025.1A (effective 2025-01-01) | Tier 4 now pays unplaced finalists only to 12th. |
| 2026 - Registry Event Rules v2026.1B (2026-01-17) | The current rules, unchanged on advancement and points. |

Notes:
- Two numbers can't be read from the PDFs: the All-Star maintenance figure in the 2018 chart, and the date the 2021 freeze began. `wsdc_rules.py` takes the first from the 2020 chart.
- Where the placement records confirm a rule (or show its real start date), `wsdc_rules.py` says so in that rule's `note`.
