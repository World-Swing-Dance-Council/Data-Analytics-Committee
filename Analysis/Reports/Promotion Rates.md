# Promotion rates: what share of competitors move up each year?

> Built 2026-11-14 from [`Promotion Rates.ipynb`](../Todd's%20Scratch/Promotion%20Rates.ipynb) by `Analysis/build_reports.py`: the notebook's text and outputs, without its code. Rerun the notebook, then the script, to refresh it.

_Findings written 2026-11-08, updated 2026-11-11 (competitor counts moved to the `competitor_counts` dataset) and 2026-11-14 (its methods 2 and 3, DECISIONS.md [212]/[214], which put fewer competitors in 2018–2023). From WSDC data and our scrapes to Oct 2026. Rerunning updates the numbers below them, not this text._

## Findings

1. **About 7% of Novices move up each year now, down from about 9.5% in 2018–19 and 8% in 2022–23.**

   | % promoted | 2018 | 2019 | 2022 | 2023 | 2024 | 2025 | 2026 (to Oct) |
   |---|---|---|---|---|---|---|---|
   | Novice | 9.6 | 9.4 | 7.5 | 8.2 | 7.3 | 7.1 | 7.0 |
   | Intermediate | 9.9 | 10.3 | 7.9 | 9.4 | 8.7 | 8.0 | 8.3 |
   | Advanced | – | 7.3 | 4.6 | 6.5 | 4.0 | 5.8 | 6.0 |
   | All-Stars | 1.2 | 1.1 | 0.4 | 1.6 | 1.9 | 1.2 | 2.6 |

   - More dancers move up than before (Novice: 444 in 2019, 556 in 2025), but the division grew faster (about 4,720 competitors to about 7,860), so the share is lower.
   - Intermediate fell too, from about 10% to about 8%. Advanced's swings follow the rule change: dancers who qualified under the old rules could move up until Dec 2023, then the line rose to 60 points.
   - All-Stars rests on 2–19 dancers a year.
2. **The share of Novices earning at least 1 point is falling: 39–41% in 2018–19, 37% in 2022, and 29% in 2025 and 2026 so far.** It's about steady elsewhere since 2022: Intermediate 47–51%, Advanced 54–58%, All-Stars 57–63%. So fewer Novices score, and a smaller share of them move up.
3. **The table's bias against divisions outside Tier 3 explains about two-thirds of the falling share of Novices with a point, but not the promotion rate** (section 4).
   - Tier 3 pays 1.24 points per entry to 35% of entrants; Tiers 4–6 pay 21%, 15% and 10% of entrants. Novice finals in Tiers 4–6 went from 53% in 2022 to 80% in 2026.
   - If Tiers 4–6 paid 35% of entrants, the share of Novices with a point would have gone from 45% in 2022 to 43% in 2026, against an actual fall from 37% to 29%: about two-thirds of the fall is the bias.
   - Removing either bias adds at most 0.8 points to the share promoted at any level, with no change in trend.
4. **2018–19 rest on the roughest competitor counts, but they now pass a test built for them.** Method 2 of `competitor_counts` measures how much of each year we scraped from WSDC's own entry counts, and checks the estimate against 2025–26 cut down to the events scraped in 2018–19 (section 1). The test showed the raw 2018–2022 counts running a few percent low, so each is corrected by its own test error (method 3, [214]). The corrected 2018–19 counts are still 7–14% below the old ones at Novice and Intermediate, so the rates rose by about 1–1.5 points.
5. **The competitor counts come from the `competitor_counts` dataset, and each year shown passed both its tests** (section 1). With events hidden at random, every run came within 10% from 2019 on, and 93–100% of runs in 2018; with 2025–26 cut to each older year's events, both runs came within 10%. Advanced 2018 (leaders 73%) failed, so that line starts in 2019. All-Stars now has 2018–19.

**Limits**
- **Dancer habits may have changed.** The tests use 2025–26 dancers. The selection test reproduces which events were scraped in 2018–19, but not how often 2018–19 dancers entered (about 3.6 entries each, against 3.8 in 2025), so the 2018–19 estimates may be further out than section 1 shows.
- **A move only counts once it's on WSDC's record**, as a dancer's first record at a higher division, so some land a year late.
- **Name keys can split one person in two**, as in the No-Point Rates notebook. That would inflate competitors slightly.
- **Each role counts separately**, and 2020–21 are left out (the pandemic). 2026 runs to October.

## 1. Competitor counts

**% promoted = dancers who moved up in the year ÷ all dancers competing at the division in the year.**

The top number comes from WSDC's records and is complete. The bottom one isn't: WSDC lists only dancers who earned points, so dancers without a point appear only in events we scraped. It's estimated in the `competitor_counts` dataset (`Data Modelling/04_feature/competitor_counts.py`, DECISIONS [193], method 3 since [212]/[214]), which this notebook reads:

- **Dancers with a point** are known exactly, from WSDC.
- **Dancers seen without one** are scaled up by the share of them our scrapes miss. That share is read off 2025 and 2026 (their events randomly thinned, then extended to full coverage) at the share of WSDC's recorded entries the scrapes saw that year.
- **A slice-year gets a row only if the estimate passed both tests.** With recent events hidden at random to mimic that year, at least 90% of 40 runs came within 10% of the real count; and with 2025–26 cut to the events scraped that year, both runs did.
- **2018–2024 are corrected for that second test's bias:** older years' scraped events come out a few percent low, and each slice-year's own error is taken out.

Each role counts separately here, as promotions do, so a division's competitors are its leaders' estimate plus its followers'. A division-year appears only when both roles passed the tests. That leaves out Advanced in 2018. The range is the two roles' ranges added together, and the quality is the weaker role's.

<details><summary>Table: 27 rows (click to show)</summary>

| division | yr | with a point | seen in our scrapes | WSDC entries seen | events scraped | estimated competitors | range | quality | test runs within 10% |
|---|---|---|---|---|---|---|---|---|---|
| Novice | 2018 | 1833.0 | 1552.0 | 19% | 20% | 4686.0 | 4517–4893 | low | 100% |
| Novice | 2019 | 1953.0 | 2406.0 | 32% | 31% | 4714.0 | 4574–4862 | low | 100% |
| Novice | 2022 | 1292.0 | 2481.0 | 56% | 55% | 3453.0 | 3386–3512 | medium | 100% |
| Novice | 2023 | 1677.0 | 3997.0 | 65% | 63% | 4942.0 | 4877–5010 | medium | 100% |
| Novice | 2024 | 2001.0 | 5597.0 | 80% | 76% | 6201.0 | 6157–6258 | high | 100% |
| Novice | 2025 | 2290.0 | 7491.0 | 91% | 90% | 7854.0 | 7835–7881 | high | 100% |
| Novice | 2026 | 2297.0 | 7659.0 | 92% | 91% | 7994.0 | 7974–7994 | high | 100% |
| Intermediate | 2018 | 1133.0 | 832.0 | 18% | 20% | 1945.0 | 1855–2035 | low | 100% |
| Intermediate | 2019 | 1165.0 | 1249.0 | 33% | 31% | 2021.0 | 1950–2075 | low | 100% |
| Intermediate | 2022 | 789.0 | 1295.0 | 57% | 55% | 1628.0 | 1599–1652 | medium | 100% |
| Intermediate | 2023 | 1078.0 | 1843.0 | 66% | 63% | 2117.0 | 2093–2142 | medium | 100% |
| Intermediate | 2024 | 1192.0 | 2251.0 | 81% | 75% | 2370.0 | 2354–2385 | high | 100% |
| Intermediate | 2025 | 1358.0 | 2749.0 | 92% | 90% | 2826.0 | 2823–2832 | high | 100% |
| Intermediate | 2026 | 1387.0 | 2863.0 | 92% | 90% | 2949.0 | 2945–2949 | high | 100% |
| Advanced | 2019 | 679.0 | 699.0 | 32% | 27% | 1072.0 | 1030–1114 | low | 100% |
| Advanced | 2022 | 505.0 | 705.0 | 54% | 51% | 865.0 | 843–887 | medium | 100% |
| Advanced | 2023 | 611.0 | 932.0 | 64% | 58% | 1053.0 | 1038–1067 | medium | 100% |
| Advanced | 2024 | 705.0 | 1185.0 | 81% | 72% | 1245.0 | 1236–1252 | high | 100% |
| Advanced | 2025 | 764.0 | 1363.0 | 90% | 85% | 1422.0 | 1420–1424 | high | 100% |
| Advanced | 2026 | 809.0 | 1425.0 | 91% | 90% | 1462.0 | 1460–1462 | high | 100% |
| All-Stars | 2018 | 356.0 | 242.0 | 14% | 17% | 506.0 | 473–539 | low | 93% |
| All-Stars | 2019 | 377.0 | 386.0 | 32% | 31% | 561.0 | 539–578 | low | 100% |
| All-Stars | 2022 | 271.0 | 381.0 | 57% | 55% | 460.0 | 449–469 | medium | 100% |
| All-Stars | 2023 | 346.0 | 500.0 | 65% | 62% | 558.0 | 547–570 | medium | 100% |
| All-Stars | 2024 | 362.0 | 593.0 | 82% | 76% | 635.0 | 626–645 | high | 100% |
| All-Stars | 2025 | 422.0 | 663.0 | 93% | 90% | 683.0 | 682–683 | high | 100% |
| All-Stars | 2026 | 449.0 | 694.0 | 92% | 90% | 717.0 | 716–718 | high | 100% |

</details>

**How the estimate did in its test, by role.** The share of the 40 runs that came within 10% of the real count. The pass mark is 90%, so the blanks are the slice-years that failed and have no row.

| division | rank | role | 2018 | 2019 | 2022 | 2023 | 2024 | 2025 | 2026 |
|---|---|---|---|---|---|---|---|---|---|
| Novice | 1 | leader | 100% | 100% | 100% | 100% | 100% | 100% | 100% |
| Novice | 1 | follower | 100% | 100% | 100% | 100% | 100% | 100% | 100% |
| Intermediate | 2 | leader | 100% | 100% | 100% | 100% | 100% | 100% | 100% |
| Intermediate | 2 | follower | 100% | 100% | 100% | 100% | 100% | 100% | 100% |
| Advanced | 3 | leader | 75% | 100% | 100% | 100% | 100% | 100% | 100% |
| Advanced | 3 | follower | 100% | 100% | 100% | 100% | 100% | 100% | 100% |
| All-Stars | 4 | leader | 98% | 100% | 100% | 100% | 100% | 100% | 100% |
| All-Stars | 4 | follower | 93% | 100% | 100% | 100% | 100% | 100% | 100% |

## 2. Estimated competitors

Estimated dancers competing at each division each year, leaders and followers counted separately. 2020–21 are left out (the pandemic), and 2026 runs to October.

**A warning for 2018–19.** The estimates are read at the share of WSDC's entries the scrapes saw, and tested on 2025–26 cut down to the events scraped in each year (section 1). That reproduces which events were scraped, not how often 2018–19 dancers entered, so the 2018–19 estimates could be further out than the tests show. The estimates are corrected for the bias the selection test measures (method 3, [214]).

| yr | Novice | Intermediate | Advanced | All-Stars |
|---|---|---|---|---|
| 2018 | 4686.0 | 1945.0 | NaN | 506.0 |
| 2019 | 4714.0 | 2021.0 | 1072.0 | 561.0 |
| 2022 | 3453.0 | 1628.0 | 865.0 | 460.0 |
| 2023 | 4942.0 | 2117.0 | 1053.0 | 558.0 |
| 2024 | 6201.0 | 2370.0 | 1245.0 | 635.0 |
| 2025 | 7854.0 | 2826.0 | 1422.0 | 683.0 |
| 2026 | 7994.0 | 2949.0 | 1462.0 | 717.0 |

**A rough independent check.** Total entries (WSDC's count of divisions × the average scraped field size) divided by estimated competitors gives entries per dancer. It should move smoothly from year to year:

| yr | Novice | Intermediate | Advanced | All-Stars |
|---|---|---|---|---|
| 2018 | 2.56 | 4.06 | NaN | 6.07 |
| 2019 | 2.63 | 4.16 | 5.03 | 6.36 |
| 2022 | 2.32 | 3.51 | 4.05 | 4.69 |
| 2023 | 2.45 | 3.89 | 5.10 | 6.05 |
| 2024 | 2.53 | 4.13 | 5.40 | 6.19 |
| 2025 | 2.70 | 4.24 | 5.70 | 7.08 |
| 2026 | 2.65 | 4.04 | 5.41 | 6.57 |

## 3. The share of competitors promoted each year

**Moved up** is a dancer's first WSDC record at any higher division (`level_spells`), in the year it happened. Dancers who came back down from a higher level are left out. It's from WSDC's records only, so scrape coverage doesn't touch it, but a move only counts once the dancer appears in a WSDC record at the next division. Each role counts separately.

- **2022–25** are drawn as normal points, with 2022–23 carrying a little more uncertainty in the competitor estimate.
- **2018–19** are hollow, with the competitor estimate's range drawn as error bars. Advanced starts in 2019 and All-Stars in 2022, because their earlier estimates failed the test (section 1).
- **2026** is hollow too: it runs to October, so it's a part-year.

![Figure 1](images/Promotion%20Rates/fig-01.png)

<details><summary>Table: 27 rows (click to show)</summary>

| yr | division | moved_up | estimated competitors | % promoted | % with at least 1 point | % promoted, range |
|---|---|---|---|---|---|---|
| 2018 | Novice | 450 | 4686.0 | 9.6 | 39.1 | 9.2–10.0 |
| 2019 | Novice | 444 | 4714.0 | 9.4 | 41.4 | 9.1–9.7 |
| 2022 | Novice | 258 | 3453.0 | 7.5 | 37.4 | 7.3–7.6 |
| 2023 | Novice | 407 | 4942.0 | 8.2 | 33.9 | 8.1–8.3 |
| 2024 | Novice | 454 | 6201.0 | 7.3 | 32.3 | 7.3–7.4 |
| 2025 | Novice | 556 | 7854.0 | 7.1 | 29.2 | 7.1–7.1 |
| 2026 | Novice | 558 | 7994.0 | 7.0 | 28.7 | 7.0–7.0 |
| 2018 | Intermediate | 193 | 1945.0 | 9.9 | 58.3 | 9.5–10.4 |
| 2019 | Intermediate | 209 | 2021.0 | 10.3 | 57.6 | 10.1–10.7 |
| 2022 | Intermediate | 129 | 1628.0 | 7.9 | 48.5 | 7.8–8.1 |
| 2023 | Intermediate | 198 | 2117.0 | 9.4 | 50.9 | 9.2–9.5 |
| 2024 | Intermediate | 207 | 2370.0 | 8.7 | 50.3 | 8.7–8.8 |
| 2025 | Intermediate | 226 | 2826.0 | 8.0 | 48.1 | 8.0–8.0 |
| 2026 | Intermediate | 246 | 2949.0 | 8.3 | 47.0 | 8.3–8.4 |
| 2019 | Advanced | 78 | 1072.0 | 7.3 | 63.3 | 7.0–7.6 |
| 2022 | Advanced | 40 | 865.0 | 4.6 | 58.4 | 4.5–4.7 |
| 2023 | Advanced | 69 | 1053.0 | 6.6 | 58.0 | 6.5–6.6 |
| 2024 | Advanced | 50 | 1245.0 | 4.0 | 56.6 | 4.0–4.0 |
| 2025 | Advanced | 82 | 1422.0 | 5.8 | 53.7 | 5.8–5.8 |
| 2026 | Advanced | 88 | 1462.0 | 6.0 | 55.3 | 6.0–6.0 |
| 2018 | All-Stars | 6 | 506.0 | 1.2 | 70.4 | 1.1–1.3 |
| 2019 | All-Stars | 6 | 561.0 | 1.1 | 67.2 | 1.0–1.1 |
| 2022 | All-Stars | 2 | 460.0 | 0.4 | 58.9 | 0.4–0.4 |
| 2023 | All-Stars | 9 | 558.0 | 1.6 | 62.0 | 1.6–1.6 |
| 2024 | All-Stars | 12 | 635.0 | 1.9 | 57.0 | 1.9–1.9 |
| 2025 | All-Stars | 8 | 683.0 | 1.2 | 61.8 | 1.2–1.2 |
| 2026 | All-Stars | 19 | 717.0 | 2.6 | 62.6 | 2.6–2.7 |

</details>

**Competitors with at least 1 point, and those promoted.** The bars show the share of each division's estimated competitors who earned at least 1 point at that level during the year, and the rest. The line is the share promoted in the year, on the same scale. It's drawn over the bars, not stacked inside them, because a dancer can move up in a year without having earned a point at the level that same year. 2018–19 are faded (the roughest estimates), Advanced starts in 2019, All-Stars starts in 2022, and 2026 runs to October.

![Figure 2](images/Promotion%20Rates/fig-02.png)

![Figure 3](images/Promotion%20Rates/fig-03.png)

## 4. The role of the scoring system

The points table isn't even across division sizes. Tier 3 pays the most: 1.24 points per entry, to 35% of entrants. Every other tier pays less per entry, and Tiers 4–6 also pay far fewer of their entrants: 21%, 15% and 10%. Divisions moving out of Tier 3 therefore get a worse deal. This section asks whether that bias is behind the trends in section 3.

It covers Novice, Intermediate and Advanced. All-Stars didn't get harder per entry.

**How much of each division sits outside Tier 3.** Each final's tier is read from the winner's points, so this is complete:

| yr | division | finals in Tier 3 | finals in Tiers 4–6 | % of entrants paid, by tier mix | points per entry, by tier mix |
|---|---|---|---|---|---|
| 2018 | Novice | 43% | 44% | 29% | 1.11 |
| 2019 | Novice | 45% | 46% | 28% | 1.11 |
| 2022 | Novice | 38% | 53% | 27% | 1.10 |
| 2023 | Novice | 35% | 61% | 26% | 1.08 |
| 2024 | Novice | 26% | 70% | 24% | 1.05 |
| 2025 | Novice | 19% | 78% | 23% | 1.03 |
| 2026 | Novice | 19% | 80% | 22% | 1.03 |
| 2018 | Intermediate | 44% | 17% | 33% | 1.13 |
| 2019 | Intermediate | 49% | 17% | 33% | 1.13 |
| 2022 | Intermediate | 41% | 28% | 32% | 1.11 |
| 2023 | Intermediate | 44% | 34% | 30% | 1.12 |
| 2024 | Intermediate | 40% | 36% | 30% | 1.11 |
| 2025 | Intermediate | 39% | 37% | 30% | 1.11 |
| 2026 | Intermediate | 51% | 33% | 30% | 1.13 |
| 2018 | Advanced | 23% | 7% | 36% | 1.04 |
| 2019 | Advanced | 28% | 6% | 36% | 1.05 |
| 2022 | Advanced | 32% | 10% | 35% | 1.07 |
| 2023 | Advanced | 35% | 12% | 35% | 1.08 |
| 2024 | Advanced | 41% | 15% | 34% | 1.09 |
| 2025 | Advanced | 35% | 15% | 34% | 1.08 |
| 2026 | Advanced | 41% | 15% | 34% | 1.11 |

| yr | division | divisions | paid places per division | estimated dancers per division | paid places per 100 dancers | paid places per scorer | % with at least 1 point |
|---|---|---|---|---|---|---|---|
| 2018 | Novice | 292 | 11.8 | 16.0 | 73.5 | 1.88 | 39.1 |
| 2019 | Novice | 306 | 12.1 | 15.4 | 78.5 | 1.90 | 41.4 |
| 2022 | Novice | 184 | 12.5 | 18.8 | 66.6 | 1.78 | 37.4 |
| 2023 | Novice | 240 | 12.7 | 20.6 | 61.8 | 1.82 | 33.9 |
| 2024 | Novice | 278 | 13.1 | 22.3 | 58.9 | 1.83 | 32.3 |
| 2025 | Novice | 344 | 12.2 | 22.8 | 53.3 | 1.83 | 29.2 |
| 2026 | Novice | 332 | 12.2 | 24.1 | 50.7 | 1.77 | 28.7 |
| 2018 | Intermediate | 292 | 9.1 | 6.7 | 137.1 | 2.35 | 58.3 |
| 2019 | Intermediate | 306 | 9.5 | 6.6 | 144.3 | 2.50 | 57.6 |
| 2022 | Intermediate | 184 | 10.3 | 8.8 | 115.9 | 2.39 | 48.5 |
| 2023 | Intermediate | 240 | 10.5 | 8.8 | 118.7 | 2.33 | 50.9 |
| 2024 | Intermediate | 276 | 10.5 | 8.6 | 122.0 | 2.43 | 50.3 |
| 2025 | Intermediate | 344 | 9.5 | 8.2 | 116.2 | 2.42 | 48.1 |
| 2026 | Intermediate | 332 | 9.9 | 8.9 | 111.0 | 2.36 | 47.0 |
| 2019 | Advanced | 292 | 6.7 | 3.7 | 181.5 | 2.87 | 63.3 |
| 2022 | Advanced | 172 | 7.5 | 5.0 | 149.6 | 2.56 | 58.4 |
| 2023 | Advanced | 236 | 7.5 | 4.5 | 167.7 | 2.89 | 58.0 |
| 2024 | Advanced | 272 | 8.1 | 4.6 | 176.4 | 3.11 | 56.6 |
| 2025 | Advanced | 336 | 7.4 | 4.2 | 175.9 | 3.27 | 53.7 |
| 2026 | Advanced | 327 | 7.8 | 4.5 | 174.5 | 3.15 | 55.3 |

**Removing the bias.** Real results from 2022 on are rescored as if the other tiers paid on Tier 3's terms, and both trends are recalculated. Tier 3 divisions are unchanged.

- **Fewer competitors paid, removed:** in Tiers 4–6, the next-ranked entrants each earn 1 point until 35% of entrants are paid. Tier 2 already pays 34%, and Tier 1 pays 42%.
- **Fewer points paid, removed:** every award outside Tier 3 is multiplied up to Tier 3's 1.24 points per entry (Tier 1 × 1.47, Tier 2 × 1.13, Tier 4 × 1.22, Tier 5 × 1.38, Tier 6 × 1.70). Nobody new scores, so this only affects promotions.
- **Both removed:** the extra dancers are paid, and awards are scaled so that the total reaches Tier 3's 1.24.

Entrants are ranked as in the Points System Proposals notebook. Extra points can only be given where the scrape holds the whole field (`division_fields.scraped_complete`), so their effect is scaled up by the share of each year's divisions that are. A rescored dancer counts as promoted at the rate dancers really move up after reaching the line. Dancers' behaviour is otherwise held fixed.

| scenario | level | extra_awards |
|---|---|---|
| both removed | ADV | 962 |
| both removed | INT | 2629 |
| both removed | NOV | 8886 |
| fewer competitors paid, removed | ADV | 962 |
| fewer competitors paid, removed | INT | 2629 |
| fewer competitors paid, removed | NOV | 8886 |

![Figure 4](images/Promotion%20Rates/fig-04.png)

| division | rank | yr | actual | fewer competitors paid, removed |
|---|---|---|---|---|
| Novice | 1 | 2022 | 37.4 | 45.4 |
| Novice | 1 | 2023 | 33.9 | 43.1 |
| Novice | 1 | 2024 | 32.3 | 43.8 |
| Novice | 1 | 2025 | 29.2 | 43.5 |
| Novice | 1 | 2026 | 28.7 | 42.6 |
| Intermediate | 2 | 2022 | 48.5 | 53.0 |
| Intermediate | 2 | 2023 | 50.9 | 55.7 |
| Intermediate | 2 | 2024 | 50.3 | 53.8 |
| Intermediate | 2 | 2025 | 48.1 | 55.4 |
| Intermediate | 2 | 2026 | 47.0 | 53.8 |
| Advanced | 3 | 2022 | 58.4 | 59.3 |
| Advanced | 3 | 2023 | 58.0 | 60.0 |
| Advanced | 3 | 2024 | 56.6 | 58.9 |
| Advanced | 3 | 2025 | 53.7 | 57.8 |
| Advanced | 3 | 2026 | 55.3 | 57.6 |

![Figure 5](images/Promotion%20Rates/fig-05.png)

| division | rank | yr | actual | fewer competitors paid, removed | fewer points paid, removed | both removed |
|---|---|---|---|---|---|---|
| Novice | 1 | 2022 | 7.5 | 7.9 | 7.9 | 7.7 |
| Novice | 1 | 2023 | 8.2 | 8.5 | 8.8 | 8.6 |
| Novice | 1 | 2024 | 7.3 | 7.7 | 7.6 | 7.9 |
| Novice | 1 | 2025 | 7.1 | 7.6 | 7.6 | 7.6 |
| Novice | 1 | 2026 | 7.0 | 7.4 | 7.2 | 7.5 |
| Intermediate | 2 | 2022 | 7.9 | 8.5 | 8.7 | 8.1 |
| Intermediate | 2 | 2023 | 9.4 | 9.5 | 9.8 | 9.5 |
| Intermediate | 2 | 2024 | 8.7 | 8.9 | 9.0 | 8.9 |
| Intermediate | 2 | 2025 | 8.0 | 8.3 | 8.1 | 8.3 |
| Intermediate | 2 | 2026 | 8.3 | 8.7 | 8.8 | 8.8 |
| Advanced | 3 | 2022 | 4.6 | 4.8 | 5.0 | 4.8 |
| Advanced | 3 | 2023 | 6.6 | 6.4 | 7.1 | 7.0 |
| Advanced | 3 | 2024 | 4.0 | 4.1 | 4.3 | 4.3 |
| Advanced | 3 | 2025 | 5.8 | 5.9 | 5.9 | 5.9 |
| Advanced | 3 | 2026 | 6.0 | 6.4 | 6.9 | 6.9 |

**What it shows.**

- **Most of the falling share of Novices with a point is the bias.** Novice finals in Tiers 4–6 rose from 53% in 2022 to 80% in 2026. Actual: 37% in 2022 → 29% in 2026. With Tiers 4–6 paying Tier 3's 35%: 45%, 43%, 44%, 43%, 43%, a fall of 3 points instead of 9. Intermediate and Advanced were roughly flat already, and removing the bias raises their level without changing their trend.
- **The promotion rate barely depends on it.** Removing either bias adds at most 0.8 points to the share promoted at any level, and doesn't change any division's trend.

**Limits.** Scores change only from 2022, so dancers' earlier points are as they were, and the effect on promotions may build further over more years. Dancers' behaviour is held fixed: someone given a first point might have stayed longer. The rescored shares use the estimated competitor counts, so they carry the competitor estimate's uncertainty (section 1).
