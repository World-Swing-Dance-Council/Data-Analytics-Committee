# Competitor counts: time series of every slice

> Built 2026-11-14 from [`Competitor Counts.ipynb`](../Todd's%20Scratch/Competitor%20Counts.ipynb) by `Analysis/build_reports.py`: the notebook's text and outputs, without its code. Rerun the notebook, then the script, to refresh it.

Scratch view of the `competitor_counts` dataset (`Data Modelling/04_feature/competitor_counts.py`, DECISIONS [193]; method 3 since 2026-11-14, [212]/[214]: coverage measured as the share of WSDC's recorded entries the scrapes saw, and 2018–2024 corrected for the selection test's bias, `selection_adjustment_pct`): estimated unique ladder competitors per calendar year, overall, by role, by division, and by division and role.

- **Rows exist only where the estimate passed both tests:** the holdout (≥90% of 40 runs within 10%) and the selection test (2025 and 2026 cut to the events scraped in that year: both runs within 10%), so some lines start in 2019 or 2022. 2020–21 aren't estimated (the pandemic).
- **Shaded bands are the dataset's low–high range.** Filled points are `high` quality; hollow points are `medium` or `low`.
- **2026 is a part-year**, to the date in `data_to`.
- A dancer counts once per slice, so roles and divisions add up to more than the overall figure.

## 1. Overall

Unique competitors in any ladder division, any role.

![Figure 1](images/Competitor%20Counts/fig-01.png)

**Known and estimated.** Dancers with a WSDC point in the year are known exactly; dancers without one are what the estimate adds (seen in our scrapes, plus the unseen share it scales up for).

![Figure 2](images/Competitor%20Counts/fig-02.png)

## 2. By role

Leaders and followers, against the overall figure. Their sum minus the overall figure approximates the dancers who competed in both roles that year. It's the difference of three estimates, so it's rough: in 2018–19 it comes out at about 220–260, far below the 660–1,800 of later years, which is noise rather than a real difference.

![Figure 3](images/Competitor%20Counts/fig-03.png)

| year | leaders | followers | overall | both roles (approx.) | share of overall | leaders per follower |
|---|---|---|---|---|---|---|
| 2018 | 3999 | 5113 | 8850 | 262 | 3.0% | 0.78 |
| 2019 | 4065 | 5289 | 9131 | 223 | 2.4% | 0.77 |
| 2022 | 3295 | 4069 | 6706 | 658 | 9.8% | 0.81 |
| 2023 | 4520 | 5774 | 9249 | 1045 | 11.3% | 0.78 |
| 2024 | 5681 | 7237 | 11593 | 1325 | 11.4% | 0.78 |
| 2025 | 7009 | 8799 | 14027 | 1781 | 12.7% | 0.80 |
| 2026 | 7133 | 9046 | 14360 | 1819 | 12.7% | 0.79 |

## 3. Dancers in both roles

A dancer who competed as a leader and as a follower in the same year. There's no direct estimate of this in `competitor_counts`, so it's worked out as **leaders + followers − overall**. That's a difference of three estimates, each a few percent out, so it's only shown where all three passed the tests and the result is plausible: **2022 on**. (2018–19 come out at about 220–260, implausibly few beside later years.)

![Figure 4](images/Competitor%20Counts/fig-04.png)

**Checked against the dancers our scrapes saw.** Among dancers seen at scraped events, how many entered both roles. It's a lower bound (a dancer's other role may be at an event we didn't scrape), but coverage is about 90% from 2025, so it should sit just under the estimate there.

| year | dancers seen | seen in both roles | share seen | estimated in both roles | share estimated |
|---|---|---|---|---|---|
| 2022 | 5487 | 469 | 8.5% | 658.0 | 9.8% |
| 2023 | 7976 | 820 | 10.3% | 1045.0 | 11.3% |
| 2024 | 10689 | 1147 | 10.7% | 1325.0 | 11.4% |
| 2025 | 13603 | 1706 | 12.5% | 1781.0 | 12.7% |
| 2026 | 13929 | 1732 | 12.4% | 1819.0 | 12.7% |

**Where they dance each role.** For each dancer seen in both roles, the gap between the top division they reached as a leader and as a follower that year. Few dance both roles at the same level; most are one division apart.

![Figure 5](images/Competitor%20Counts/fig-05.png)

| year | higher as a follower | higher as a leader | same division |
|---|---|---|---|
| 2022 | 53.9 | 40.3 | 5.8 |
| 2023 | 55.6 | 38.8 | 5.6 |
| 2024 | 53.4 | 39.0 | 7.7 |
| 2025 | 54.2 | 39.3 | 6.6 |
| 2026 | 53.5 | 40.2 | 6.3 |

**By division.** Of the dancers seen in each division, the share who also entered the other role that year, in any division. Seen dancers only.

![Figure 6](images/Competitor%20Counts/fig-06.png)

## 4. By division

Each division with both roles together: a dancer who leads and follows in Novice counts once. Each panel has its own scale.

![Figure 7](images/Competitor%20Counts/fig-07.png)

**All divisions on one chart.** The same figures on a shared scale. They're lines, not a stack: a dancer who competed in two divisions that year is in both, so the divisions add up to more than the overall figure.

![Figure 8](images/Competitor%20Counts/fig-08.png)

**Growth on one scale.** Each division indexed to its 2022 figure (= 100). 2022 is the first year every division has a row.

![Figure 9](images/Competitor%20Counts/fig-09.png)

## 5. By division and role

Leaders solid, followers dashed. Each panel has its own scale.

![Figure 10](images/Competitor%20Counts/fig-10.png)

**Leaders per follower**, by division. Below 1 means more followers than leaders.

![Figure 11](images/Competitor%20Counts/fig-11.png)

## 6. Share with at least one point

WSDC points in the year at that division ÷ estimated competitors. The known part of each estimate, so it's also how much of each figure rests on the estimate.

![Figure 12](images/Competitor%20Counts/fig-12.png)

## 7. What the estimates rest on

**Entry capture** is the share of WSDC's recorded entries (one dancer in one division and role at one event) our scrapes saw: the coverage the estimate is read at. **Event coverage** is the share of WSDC events we scraped. Both by division, roles together.

![Figure 13](images/Competitor%20Counts/fig-13.png)

**The holdout test, every slice-year.** The share of 40 runs within 10% of the real count. Below 90% failed and has no row in `competitor_counts`.

| division | role | 2018 | 2019 | 2022 | 2023 | 2024 | 2025 | 2026 |
|---|---|---|---|---|---|---|---|---|
| All divisions | both | 100% | 100% | 100% | 100% | 100% | 100% | 100% |
| All divisions | leader | 100% | 100% | 100% | 100% | 100% | 100% | 100% |
| All divisions | follower | 100% | 100% | 100% | 100% | 100% | 100% | 100% |
| Newcomer | both | 100% | 100% | 100% | 100% | 100% | 100% | 100% |
| Newcomer | leader | 98% | 100% | 100% | 100% | 100% | 100% | 100% |
| Newcomer | follower | 100% | 100% | 100% | 100% | 100% | 100% | 100% |
| Novice | both | 100% | 100% | 100% | 100% | 100% | 100% | 100% |
| Novice | leader | 100% | 100% | 100% | 100% | 100% | 100% | 100% |
| Novice | follower | 100% | 100% | 100% | 100% | 100% | 100% | 100% |
| Intermediate | both | 100% | 100% | 100% | 100% | 100% | 100% | 100% |
| Intermediate | leader | 100% | 100% | 100% | 100% | 100% | 100% | 100% |
| Intermediate | follower | 100% | 100% | 100% | 100% | 100% | 100% | 100% |
| Advanced | both | 100% | 100% | 100% | 100% | 100% | 100% | 100% |
| Advanced | leader | 73% ✗ | 100% | 100% | 100% | 100% | 100% | 100% |
| Advanced | follower | 100% | 100% | 100% | 100% | 100% | 100% | 100% |
| All-Stars | both | 100% | 100% | 100% | 100% | 100% | 100% | 100% |
| All-Stars | leader | 98% | 100% | 100% | 100% | 100% | 100% | 100% |
| All-Stars | follower | 93% | 100% | 100% | 100% | 100% | 100% | 100% |
| Champions | both | 67% ✗ | 70% ✗ | 98% | 98% | 100% | 100% | 100% |
| Champions | leader | 42% ✗ | 70% ✗ | 100% | 98% | 100% | 100% | 100% |
| Champions | follower | 61% ✗ | 65% ✗ | 93% | 88% ✗ | 100% | 100% | 100% |

**The selection test, every slice-year.** 2025 and 2026 each cut to the editions of the event series scraped in that year, and estimated from the other year's curve: the worst of the two runs' errors. Over 10% (✗) failed and has no row. Years before 2018 aren't estimated: most of their slices fail.

| division | role | 2018 | 2019 | 2022 | 2023 | 2024 |
|---|---|---|---|---|---|---|
| All divisions | both | -3.2% | -4.0% | -4.4% | -1.9% | -1.4% |
| All divisions | leader | -5.9% | -4.8% | -4.2% | -2.3% | -1.3% |
| All divisions | follower | -6.0% | -5.7% | -6.3% | -2.8% | -2.2% |
| Newcomer | both | +1.0% | +1.2% | -2.3% | -1.9% | +1.5% |
| Newcomer | leader | -2.9% | -0.3% | -2.2% | -2.3% | +2.4% |
| Newcomer | follower | +0.7% | +2.0% | -2.7% | -2.3% | +1.2% |
| Novice | both | -7.4% | -4.5% | -3.1% | +1.1% | +0.6% |
| Novice | leader | -7.9% | -4.0% | -3.3% | -1.3% | +0.8% |
| Novice | follower | -7.7% | -5.5% | -3.1% | +1.6% | +0.7% |
| Intermediate | both | -4.0% | -4.7% | -2.4% | +1.3% | +1.9% |
| Intermediate | leader | -7.6% | -4.8% | -2.0% | +3.3% | +2.7% |
| Intermediate | follower | +2.8% | -4.4% | -3.8% | -0.9% | +1.1% |
| Advanced | both | -6.1% | -4.7% | -2.9% | -0.2% | +0.7% |
| Advanced | leader | +7.9% | -8.1% | -2.2% | +1.2% | +1.6% |
| Advanced | follower | -4.5% | -2.0% | -5.7% | -1.5% | +0.3% |
| All-Stars | both | -3.1% | -0.6% | -1.6% | -1.3% | -0.3% |
| All-Stars | leader | -8.6% | -3.5% | -3.5% | +2.8% | -1.5% |
| All-Stars | follower | -6.4% | +3.5% | -3.6% | -1.4% | +2.1% |
| Champions | both | +12.4% ✗ | +5.4% | +9.5% | +3.5% | -2.4% |
| Champions | leader | +11.8% ✗ | +3.2% | +8.1% | +1.6% | -2.8% |
| Champions | follower | +18.0% ✗ | +8.5% | +11.4% ✗ | +5.5% | +3.1% |

## 8. Every row

| year | breakdown | division | role | pointed | seen | estimate | range | quality | capture | coverage | test | partial_year |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| 2018 | overall | All divisions | both | 4281 | 3181 | 8850 | 8647–9110 | low | 44% | 20% | 100% | False |
| 2019 | overall | All divisions | both | 4566 | 5025 | 9131 | 8915–9285 | low | 65% | 31% | 100% | False |
| 2022 | overall | All divisions | both | 3049 | 4916 | 6706 | 6611–6793 | medium | 82% | 55% | 100% | False |
| 2023 | overall | All divisions | both | 4168 | 7509 | 9249 | 9157–9326 | medium | 89% | 62% | 100% | False |
| 2024 | overall | All divisions | both | 5048 | 10474 | 11593 | 11515–11664 | high | 95% | 76% | 100% | False |
| ... | ... | ... | ... | ... | ... | ... | ... | ... | ... | ... | ... | ... |
| 2025 | division_role | Champions | leader | 38 | 70 | 72 | 70–74 | high | 100% | 91% | 100% | False |
| 2026 | division_role | Champions | leader | 53 | 81 | 84 | 83–84 | high | 96% | 93% | 100% | True |
| 2024 | division_role | Champions | follower | 34 | 65 | 67 | 65–68 | high | 100% | 84% | 100% | False |
| 2025 | division_role | Champions | follower | 41 | 65 | 66 | 65–67 | high | 100% | 91% | 100% | False |
| 2026 | division_role | Champions | follower | 52 | 76 | 76 | 76–76 | high | 100% | 93% | 100% | True |
