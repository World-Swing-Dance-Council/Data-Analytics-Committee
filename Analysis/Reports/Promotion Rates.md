# Promotion rates: what share of competitors move up each year?

> Built 2026-11-19 from [`Promotion Rates.ipynb`](../Todd's%20Scratch/Promotion%20Rates.ipynb) by `Analysis/build_reports.py`: the notebook's text and outputs, without its code. Rerun the notebook, then the script, to refresh it.

_Findings written 2026-11-08, updated 2026-11-11 (competitor counts moved to the `competitor_counts` dataset), 2026-11-14 (its methods 2 and 3, DECISIONS.md [212]/[214], which put fewer competitors in 2018–2023) 2026-11-18 (section 5, what caused the drop before 2022) and 2026-11-19 (the summary for the board). From WSDC data and our scrapes to Oct 2026. Rerunning updates the numbers below them, not this text._

## Summary for the WSDC board

**Fewer Novices move up each year: about 7% now, against about 9.5% before the pandemic.** Two things explain it: each Novice earns fewer points, and the division is growing so fast that each year's promotions trail behind its points.

**1. Each Novice earns fewer points: about 12% fewer than in 2019.**
- **In 2022, events came back more slowly than dancers.** Novices had fewer events to enter, so fewer chances to earn points.
- **Since then, events have caught up, but divisions have grown.** The points table pays less per entrant in big divisions (Tiers 4–6) than in mid-sized ones. As Novice fields grew, the points paid per entry fell.

**2. Each year's promotions look small against each year's points, because the division is growing fast.** In 2025, 38 points were awarded for each Novice who moved up, against 32 in 2019.
- **Most of this is timing, not waste.** Dancers take a median of 15–16 months from their first point to moving up, about as long as before the pandemic. So each year's promotions come mostly from the smaller years before it. With Novice points growing 25–30% a year, promotions trail behind; the points still turn into promotions, a year or so later.
- **The points are used as well as before.** Followed forward two years, 65% of each year's Novice points end up with dancers who reach the 16-point mark: in 2018, and in 2022, 2023 and 2024.
- **A small part is points beyond the 16 needed.** Winners of big divisions often earn more than they need, and the extra does nothing for promotion: 24% of Novice points in 2024, against 21% in 2018.
- **Dropout is a steady background loss, not a cause.** Some dancers stop before reaching 16, but our data can't fully see who stops (only who we stop seeing). At most about 5% of recent Novice points went to dancers not seen again, and there's no sign that share has grown.

| Novice | 2019 | 2022 | 2025 |
|---|---|---|---|
| Share of Novices moving up in the year | 9.4% | 7.5% | 7.1% |
| Events entered per Novice | 2.6 | 2.3 | 2.7 |
| Points paid per entry | 1.15 | 1.13 | 0.99 |
| Points earned per Novice | 3.0 | 2.6 | 2.7 |
| Points awarded for each Novice moving up | 32 | 35 | 38 |
| Share of points that count toward the 16-point mark | 79% | 78% | 75% |

**Intermediate shows the same timing effect.** Its points per competitor are back near 2019's, and 70% of its points now end up with dancers who reach the mark, up from 61% in 2018. But it took 60 points awarded for each dancer moving up in 2025, against 48 in 2019, and its yearly rate fell from 10.3% to 8.0%.

**For scoring proposals.** Changing how big divisions pay helps only a little on its own: had Tiers 4–6 paid like Tier 3 since 2022, the promotion rate would have been at most 0.8 points higher (section 4). The bigger lever is how many points are paid overall, relative to the mark (the Promotion Levers notebook).

**What this means.** A falling yearly promotion rate in a fast-growing division doesn't mean dancers are moving up more slowly. A growing division always holds many dancers who haven't had time to finish yet. The real per-dancer change is the first one: each Novice earns about 12% fewer points than in 2019.

**How sure we are.** Promotions and points come from WSDC's own records. The number of competitors is an estimate, roughest for 2018–19. Dropout can only be bounded: a dancer we stop seeing may be dancing at events we didn't scrape, or taking a break.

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
2. **The drop before 2022 came from the pandemic, and the slide since from bigger fields, not from the rules** (section 5). Promotions follow the number of divisions run: 1.4–1.7 per Novice division every year since 2012. So the rate falls when more competitors share each division.
   - **2019 → 2022:** Novice divisions run fell 40%, but competitors only 27%. So competitors per division rose 22%, while promotions per division held (1.45 → 1.40). Dancers near the mark stalled: 16% of Novices half-way or more moved up in 2022, against 27–32% in 2016–19. They recovered in 2023.
   - **Since 2022:** divisions run recovered, but Novice fields kept growing (44 → 64 entrants), so competitors per division reached 1.5 times 2019's.
   - **In points:** Novice points per competitor fell about 13% before 2022 (3.0 → 2.6), then held. Since then each year's promotions per point fell (3.2 → 2.7 per 100 points), mostly because promotions lag points by a year or so in a division growing 25–30% a year. Followed forward, 65% of each year's Novice points end up with dancers who reach the mark, in 2018 and in 2022–24 alike. A small part is surplus at the top of big finals (79% → 75% count toward the mark).
   - **Not the rules or the estimates:** nothing changed for Novice or Intermediate between 2018 and mid-2023. The 2018–19 competitor estimates would need to be 26–31% low to erase the drop.
3. **The share of Novices earning at least 1 point is falling: 39–41% in 2018–19, 37% in 2022, and 29% in 2025 and 2026 so far.** It's about steady elsewhere since 2022: Intermediate 47–51%, Advanced 54–58%, All-Stars 57–63%. So fewer Novices score, and a smaller share of them move up.
4. **The table's bias against divisions outside Tier 3 explains about two-thirds of the falling share of Novices with a point, but not the promotion rate** (section 4).
   - Tier 3 pays 1.24 points per entry to 35% of entrants; Tiers 4–6 pay 21%, 15% and 10% of entrants. Novice finals in Tiers 4–6 went from 53% in 2022 to 80% in 2026.
   - If Tiers 4–6 paid 35% of entrants, the share of Novices with a point would have gone from 45% in 2022 to 43% in 2026, against an actual fall from 37% to 29%: about two-thirds of the fall is the bias.
   - Removing either bias adds at most 0.8 points to the share promoted at any level, with no change in trend.
5. **2018–19 rest on the roughest competitor counts, but they now pass a test built for them.** Method 2 of `competitor_counts` measures how much of each year we scraped from WSDC's own entry counts, and checks the estimate against 2025–26 cut down to the events scraped in 2018–19 (section 1). The test showed the raw 2018–2022 counts running a few percent low, so each is corrected by its own test error (method 3, [214]). The corrected 2018–19 counts are still 7–14% below the old ones at Novice and Intermediate, so the rates rose by about 1–1.5 points.
6. **The competitor counts come from the `competitor_counts` dataset, and each year shown passed both its tests** (section 1). With events hidden at random, every run came within 10% from 2019 on, and 93–100% of runs in 2018; with 2025–26 cut to each older year's events, both runs came within 10%. Advanced 2018 (leaders 73%) failed, so that line starts in 2019. All-Stars now has 2018–19.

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

## 5. What caused the drop before 2022?

The Novice rate fell from 9.4% in 2019 to 7.5% in 2022, and Intermediate's from 10.3% to 7.9%. The rate splits into two parts:

**% promoted = promotions per division run ÷ competitors per division run**

Divisions run count each role separately, as in section 4. Competitors per division splits again: the average field ÷ the entries each competitor makes in the year.

- **Promotions per division** come from WSDC's records alone, so they're complete back to 2012.
- **Competitors per division** use the estimated competitor counts (section 1), so 2018–19 carry the same warning.

| division | rank | measure | 2018 | 2019 | 2022 | 2023 | 2024 | 2025 | 2026 |
|---|---|---|---|---|---|---|---|---|---|
| Novice | 1 | 1. divisions run | 292 | 306 | 184 | 240 | 278 | 344 | 332 |
| Novice | 1 | 2. promotions | 450 | 444 | 258 | 407 | 454 | 556 | 558 |
| Novice | 1 | 3. promotions per division | 1.54 | 1.45 | 1.40 | 1.70 | 1.63 | 1.62 | 1.68 |
| Novice | 1 | 4. competitors | 4686 | 4714 | 3453 | 4942 | 6201 | 7854 | 7994 |
| Novice | 1 | 5. competitors per division | 16.0 | 15.4 | 18.8 | 20.6 | 22.3 | 22.8 | 24.1 |
| Novice | 1 | 6. average field | 41.1 | 40.6 | 43.6 | 50.4 | 56.5 | 61.7 | 63.8 |
| Novice | 1 | 7. entries per competitor | 2.56 | 2.63 | 2.32 | 2.45 | 2.53 | 2.70 | 2.65 |
| Novice | 1 | 8. % promoted | 9.6% | 9.4% | 7.5% | 8.2% | 7.3% | 7.1% | 7.0% |
| Intermediate | 2 | 1. divisions run | 292 | 306 | 184 | 240 | 276 | 344 | 332 |
| Intermediate | 2 | 2. promotions | 193 | 209 | 129 | 198 | 207 | 226 | 246 |
| Intermediate | 2 | 3. promotions per division | 0.66 | 0.68 | 0.70 | 0.82 | 0.75 | 0.66 | 0.74 |
| Intermediate | 2 | 4. competitors | 1945 | 2021 | 1628 | 2117 | 2370 | 2826 | 2949 |
| Intermediate | 2 | 5. competitors per division | 6.7 | 6.6 | 8.8 | 8.8 | 8.6 | 8.2 | 8.9 |
| Intermediate | 2 | 6. average field | 27.1 | 27.5 | 31.0 | 34.3 | 35.5 | 34.8 | 35.8 |
| Intermediate | 2 | 7. entries per competitor | 4.06 | 4.16 | 3.51 | 3.89 | 4.13 | 4.24 | 4.04 |
| Intermediate | 2 | 8. % promoted | 9.9% | 10.3% | 7.9% | 9.4% | 8.7% | 8.0% | 8.3% |

**Each part as an index (2019 = 100).** Promotions per division (dotted) have stayed in a narrow band since 2012: 1.40–1.70 for Novice, 0.59–0.83 for Intermediate. Competitors per division (dashed) jumped in 2022, and the % promoted (solid) fell by about as much. Points are hollow where a measure uses the 2018–19 competitor estimate, and for 2026 (a part-year).

![Figure 6](images/Promotion%20Rates/fig-06.png)

**Division growth, drawn as a slide down a curve.** Each point is a year: how many competitors shared each division run, and the share promoted. The grey curve is the rate a year would have if every division made its usual number of promotions (the median since 2012), so it falls as 1 ÷ competitors per division. The years sit close to it: Novice slid from about 15 competitors per division in 2018–19 to 24 in 2026, and its rate from about 9.5% to 7%. Intermediate jumped once, in 2022, and has stayed there. Hollow points are 2018–19 (the roughest competitor estimates) and 2026 (a part-year).

Further along the curve: at 30 Novices per division, the usual promotions would give about 5% a year.

![Figure 7](images/Promotion%20Rates/fig-07.png)

**Points awarded against competitors, for each division.** The same question in points, the measure the Promotion Levers notebook uses: the year's WSDC points at the division ÷ its estimated competitors, and how many promotions each 100 points made. A point counts toward the mark if the dancer held fewer points than the allowed mark in force before it; anything beyond is surplus. The marks: Novice 16 (15 in 2015–17), Intermediate 30, Advanced 45 until Jul 2023 and 60 since (its 36-month window before then is ignored here), All-Stars 150 from 2020 (no mark before, so no share).

Promotions per 100 points come from WSDC's records alone, so they run back to 2012. The other two use the competitor estimate, which starts in 2019 for Advanced. Points are hollow where a measure uses the 2018–19 estimate, and for 2026 (a part-year). Each panel's axis is set to its own range, so small changes look larger than they are.

<details><summary>Table: 36 rows (click to show)</summary>

| division | rank | measure | 2018 | 2019 | 2022 | 2023 | 2024 | 2025 | 2026 |
|---|---|---|---|---|---|---|---|---|---|
| Novice | 1 | 1. points awarded | 13567 | 14335 | 9038 | 12861 | 16089 | 20948 | 20417 |
| Novice | 1 | 2. entries per competitor | 2.56 | 2.63 | 2.32 | 2.45 | 2.53 | 2.70 | 2.65 |
| Novice | 1 | 3. points per entry | 1.13 | 1.15 | 1.13 | 1.06 | 1.02 | 0.99 | 0.96 |
| Novice | 1 | 4. points per competitor | 2.90 | 3.04 | 2.62 | 2.60 | 2.59 | 2.67 | 2.55 |
| Novice | 1 | 5. share counting toward the mark | 79% | 79% | 78% | 78% | 76% | 75% | 75% |
| Novice | 1 | 6. promotions | 450 | 444 | 258 | 407 | 454 | 556 | 558 |
| Novice | 1 | 7. promotions per 100 points | 3.32 | 3.10 | 2.85 | 3.16 | 2.82 | 2.65 | 2.73 |
| Novice | 1 | 8. promotions per 100 points toward the mark | 4.21 | 3.92 | 3.68 | 4.07 | 3.72 | 3.56 | 3.65 |
| Novice | 1 | 9. % promoted | 9.6% | 9.4% | 7.5% | 8.2% | 7.3% | 7.1% | 7.0% |
| Intermediate | 2 | 1. points awarded | 9415 | 10073 | 6749 | 9641 | 11107 | 13564 | 13371 |
| Intermediate | 2 | 2. entries per competitor | 4.06 | 4.16 | 3.51 | 3.89 | 4.13 | 4.24 | 4.04 |
| Intermediate | 2 | 3. points per entry | 1.19 | 1.20 | 1.18 | 1.17 | 1.13 | 1.13 | 1.12 |
| Intermediate | 2 | 4. points per competitor | 4.84 | 4.98 | 4.15 | 4.55 | 4.69 | 4.80 | 4.53 |
| Intermediate | 2 | 5. share counting toward the mark | 89% | 90% | 88% | 88% | 87% | 88% | 87% |
| Intermediate | 2 | 6. promotions | 193 | 209 | 129 | 198 | 207 | 226 | 246 |
| Intermediate | 2 | 7. promotions per 100 points | 2.05 | 2.07 | 1.91 | 2.05 | 1.86 | 1.67 | 1.84 |
| Intermediate | 2 | 8. promotions per 100 points toward the mark | 2.31 | 2.30 | 2.18 | 2.33 | 2.15 | 1.90 | 2.11 |
| Intermediate | 2 | 9. % promoted | 9.9% | 10.3% | 7.9% | 9.4% | 8.7% | 8.0% | 8.3% |
| Advanced | 3 | 1. points awarded | 5776 | 6205 | 4206 | 6103 | 7800 | 9202 | 9458 |
| Advanced | 3 | 2. entries per competitor |  | 5.03 | 4.05 | 5.10 | 5.40 | 5.70 | 5.41 |
| Advanced | 3 | 3. points per entry | 1.19 | 1.15 | 1.20 | 1.14 | 1.16 | 1.14 | 1.20 |
| Advanced | 3 | 4. points per competitor |  | 5.79 | 4.86 | 5.80 | 6.27 | 6.47 | 6.47 |
| Advanced | 3 | 5. share counting toward the mark | 87% | 88% | 87% | 92% | 94% | 92% | 92% |
| Advanced | 3 | 6. promotions | 74 | 78 | 40 | 69 | 50 | 82 | 88 |
| Advanced | 3 | 7. promotions per 100 points | 1.28 | 1.26 | 0.95 | 1.13 | 0.64 | 0.89 | 0.93 |
| Advanced | 3 | 8. promotions per 100 points toward the mark | 1.48 | 1.43 | 1.09 | 1.23 | 0.68 | 0.96 | 1.01 |
| Advanced | 3 | 9. % promoted |  | 7.3% | 4.6% | 6.6% | 4.0% | 5.8% | 6.0% |
| All-Stars | 4 | 1. points awarded | 3589 | 4109 | 2484 | 3915 | 4392 | 5658 | 5531 |
| All-Stars | 4 | 2. entries per competitor | 6.07 | 6.36 | 4.69 | 6.05 | 6.19 | 7.08 | 6.57 |
| All-Stars | 4 | 3. points per entry | 1.17 | 1.15 | 1.15 | 1.16 | 1.12 | 1.17 | 1.17 |
| All-Stars | 4 | 4. points per competitor | 7.09 | 7.32 | 5.40 | 7.02 | 6.92 | 8.28 | 7.71 |
| All-Stars | 4 | 5. share counting toward the mark |  |  | 89% | 86% | 87% | 78% | 84% |
| All-Stars | 4 | 6. promotions | 6 | 6 | 2 | 9 | 12 | 8 | 19 |
| All-Stars | 4 | 7. promotions per 100 points | 0.17 | 0.15 | 0.08 | 0.23 | 0.27 | 0.14 | 0.34 |
| All-Stars | 4 | 8. promotions per 100 points toward the mark |  |  | 0.09 | 0.27 | 0.32 | 0.18 | 0.41 |
| All-Stars | 4 | 9. % promoted | 1.2% | 1.1% | 0.4% | 1.6% | 1.9% | 1.2% | 2.6% |

</details>

![Figure 8](images/Promotion%20Rates/fig-08.png)

![Figure 9](images/Promotion%20Rates/fig-09.png)

![Figure 10](images/Promotion%20Rates/fig-10.png)

![Figure 11](images/Promotion%20Rates/fig-11.png)

**What it shows.**
- **Novice: before 2022, fewer points per competitor.** Points per competitor fell from about 3.0 in 2018–19 to 2.6 in 2022, about 13%, roughly half of the fall in the rate. The rest is the stalled pipeline: each 100 points made 2.9 promotions in 2022, against 3.1–3.3.
- **Novice: since 2022, the points held, but each year's promotions per point fell.** Points per competitor stayed at about 2.6, because bigger divisions move into higher tiers, which pay more points in all. But promotions per 100 points fell from 3.2 in 2023 to 2.7. Most of that is timing in a growing division, not wasted points (below). A small part is surplus: the share of points counting toward the mark fell from 79% to 75%, as big-tier winners earn more than they need.
- **Novice: the slide in promotions per point is older than the pandemic:** 3.7 per 100 points in 2015, 3.3 in 2018, 3.1 in 2019. Novice fields were already growing then (Tiers 4–6 rose from 44% of finals in 2018).
- **Intermediate shows it more plainly.** Its points per competitor are back near 2019's (4.8 in 2025, against 5.0), but promotions per 100 points fell from 2.1 to 1.7, and its rate from 10.3% to 8.0%. Here too it's timing (below). It held at about 2.0–2.2 per 100 points until 2019.
- **Advanced is the rule change, not growth.** Points per competitor rose (5.8 in 2019 → 6.5 in 2025–26), but promotions per 100 points fell (1.26 → about 0.9) because the mark rose from 45 to 60 in Jul 2023. Dancers who qualified under the old mark could move until Dec 2023, which shows as the 2023 peak and the 2024 dip.
- **All-Stars rests on 2–19 promotions a year,** too few to read a trend. Its promotions per 100 points fell from 0.64 in 2012 to 0.15 in 2019 and have risen since (0.34 in 2026), alongside the Champions rules (150 points from 2020, 225 required from Jul 2024).

Since the yearly promotions per point mixes two things, how the points are used and how fast the division is growing, the next table follows each year's points forward instead.

**Where each year's points end up.** The yearly ratio above compares a year's promotions with the same year's points. But dancers take a median of 15–17 months from their first point to moving up, so most of a year's promotions come from points earned the year or two before. Here each year's points are followed forward 22 active months instead, and split by what became of the dancer who earned them:

- **Surplus:** points beyond the allowed mark (16 Novice, 30 Intermediate).
- **Reached the mark:** the dancer reached it within the 22 months.
- **Not reached, still competing:** the dancer was seen in the last 12 of those months, in our scrapes (any division) or in WSDC's records.
- **Not reached, not seen:** no sign of them in that year.

2019 is left out: its 22 months run through the pandemic.

**"Not seen" isn't the same as "stopped".** A dancer counts as not seen if they only danced at events we didn't scrape (about 10% of entries recently, 70–80% in 2018–19). They also count if they appear in a scrape only under a name match, or took a year off. All of these push the share up, and more so in 2018. So this is an upper bound on dropout, not a count of it. Dancers who stopped without ever scoring don't appear here at all.

| division | points earned in | points | surplus | reached the mark | not reached, still competing | not reached, not seen |
|---|---|---|---|---|---|---|
| Novice | 2018 | 13567 | 21% | 65% | 7% | 7% |
| Novice | 2022 | 9038 | 22% | 65% | 7% | 5% |
| Novice | 2023 | 12861 | 22% | 65% | 7% | 5% |
| Novice | 2024 | 16089 | 24% | 65% | 6% | 5% |
| Intermediate | 2018 | 9415 | 11% | 61% | 20% | 7% |
| Intermediate | 2022 | 6749 | 12% | 70% | 13% | 4% |
| Intermediate | 2023 | 9641 | 12% | 70% | 14% | 4% |
| Intermediate | 2024 | 11107 | 13% | 70% | 12% | 5% |

| division | rank | 2016 | 2017 | 2018 | 2019 | 2020 | 2021 | 2022 | 2023 | 2024 | 2025 | 2026 |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| Novice | 1 | 17.0 | 17.0 | 16.0 | 17.0 | 23.5 | 34.0 | 35.0 | 21.0 | 16.0 | 15.0 | 15.0 |
| Intermediate | 2 | 20.0 | 21.0 | 21.0 | 22.0 | 20.0 | 35.0 | 42.0 | 41.0 | 22.0 | 18.0 | 19.0 |

**What it shows.**
- **The share of points that ends up with dancers who reach the mark hasn't fallen.** Novice: 65% of the points earned in 2018, 2022, 2023 and 2024. Intermediate: 61% in 2018, then 70% in 2022–24.
- **Dropout looks steady.** Points held by dancers not seen again are about 5% since 2022. 2018's higher figure is what lower scrape coverage would produce.
- **Points held by dancers still competing without reaching the mark are steady too:** about 7% at Novice. These are the dancers scoring too rarely to finish, the falling chance of a point (section 3), rather than dropout. At Intermediate this share fell (20% in 2018, 12–14% since).
- **Dancers aren't taking longer to move up**, once the pandemic years are past: a median of 15–16 months at Novice in 2024–26, against 16–17 in 2018–19. 2022–23 are long because the pause counts.

**So the falling promotions per 100 points is mostly timing.** In a division growing 25–30% a year, each year's promotions come from smaller, earlier years of points, so they look few against this year's points. Those points still turn into promotions, a year or so later. The rest is a small rise in surplus (21% → 24% of Novice points). This changes what section 5's yearly figures meant: the points aren't wasted, but a growing division always holds many dancers who haven't had time to finish, so its yearly rate is lower even if each dancer moves as fast as before.

**The dancers already near the mark stalled in 2022.** Dancers who started each year at least half-way to the allowed mark (8 Novice points, 15 Intermediate), hadn't moved up, and had a point in the last 24 active months (the pandemic pause, Apr 2020 – Jun 2021, doesn't count). From WSDC's records, so complete.

| division | yr | dancers half-way or more | moved up in the year | % moved up | % scored again within 24 active months |
|---|---|---|---|---|---|
| Novice | 2016 | 807 | 257 | 32% | 62% |
| Novice | 2017 | 907 | 286 | 32% | 59% |
| Novice | 2018 | 1039 | 301 | 29% | 59% |
| Novice | 2019 | 1059 | 287 | 27% | 56% |
| Novice | 2022 | 1029 | 163 | 16% | 46% |
| Novice | 2023 | 871 | 241 | 28% | 57% |
| Novice | 2024 | 926 | 258 | 28% | 63% |
| Novice | 2025 | 1140 | 325 | 29% | 60% |
| Intermediate | 2016 | 333 | 138 | 41% | 80% |
| Intermediate | 2017 | 377 | 133 | 35% | 79% |
| Intermediate | 2018 | 454 | 146 | 32% | 76% |
| Intermediate | 2019 | 472 | 144 | 31% | 65% |
| Intermediate | 2022 | 468 | 87 | 19% | 59% |
| Intermediate | 2023 | 432 | 141 | 33% | 72% |
| Intermediate | 2024 | 438 | 133 | 30% | 77% |
| Intermediate | 2025 | 550 | 149 | 27% | 68% |

**What it shows.**

**Most of the drop before 2022 is more competitors per division: dancers came back faster than events did.**
- **Novice, 2019 → 2022:** the rate fell 20%. Promotions per division barely moved (1.45 → 1.40). Competitors per division rose 22% (15.4 → 18.8).
- **Events lagged dancers:** Novice divisions run fell 40% (306 → 184), but competitors only 27% (4,714 → 3,453). Each competitor entered fewer events (2.63 → 2.32), and fields were a little bigger (41 → 44 entrants).
- **Intermediate is the same, a little stronger:** the rate fell 23%, promotions per division rose 3%, and competitors per division rose 33% (6.6 → 8.8).

**Dancers near the mark lost a year.** Of Novices who began 2022 at least half-way to 16 points, 16% moved up that year, against 27–32% in 2016–19. Only 46% scored anywhere again within 24 active months, against 56–62%. Intermediate: 19% moved up, against 31–41%. Both were back to normal in 2023. With fewer events, dancers had fewer chances to finish, and some didn't come back. Promotions fell in step with the divisions run (Novice 444 → 258, −42%; divisions −40%).

**Why the rate didn't recover after 2022.** Divisions run were back above 2019's level by 2025 (344), and Novice promotions per division settled 12–17% above 2019's. But Novice fields kept growing (44 → 64 entrants), so competitors per division reached 1.5 times 2019's, and the rate stayed around 7%. Intermediate's competitors per division stayed near 2022's (8–9), and so did its rate (8–9%).

So the drop has two parts:
1. **2019 → 2022, the pandemic:** fewer events for the dancers who returned, and a stalled pipeline. Promotions per division held.
2. **2022 → 2026, Novice only:** fields grew faster than the points paid. Promotions follow the points each division pays (about 1.6 per Novice division), not its number of entrants (the Promotion Levers notebook).

**Ruled out.**
- **The rules:** Novice's and Intermediate's marks (16/30 and 30/45) and the points table didn't change between Jan 2018 and Jul 2023 (`wsdc_rules.py`).
- **The scoring table's bias against Tiers 4–6:** removing it adds at most 0.8 points to the rate (section 4).
- **Rough 2018–19 estimates:** for 2019's Novice rate to equal 2022's 7.5%, 2019 would need about 5,920 Novices: 26% more than the estimate and far outside its range (4,574–4,862). Intermediate would need about 2,650: 31% more (range 1,950–2,075). The bigger fields also show in WSDC's own records: Novice finals in Tiers 4–6 rose from 46% in 2019 to 53% in 2022 (section 4).
- **Dancers waiting longer to move:** the 2022 dip among near-mark dancers was gone in 2023 (28% Novice, 33% Intermediate).

**Limits.** Promotions per division is a pattern, not a rule: it has held since 2012 because the points each division pays change slowly. Splitting competitors per division into field size and entries rests on scraped field sizes, from 20–31% of 2018–19 events.
