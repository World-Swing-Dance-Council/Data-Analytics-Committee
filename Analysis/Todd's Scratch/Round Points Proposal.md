# Proposal: points for the rounds you reach

_Draft for the board, 2026-11-18. Tested on every fully scraped ladder Jack & Jill from 2022 to October 2026. The analysis is in `Round Points Proposal.ipynb`._

## At a glance

**The rules**
1. **Callback points:** 1 point for each round you are called back out of (prelim, quarter or semi), if that round cut at least 40% of your role.
2. **Placement points:** the top half of the final also earns placement points, more for a higher place.
3. **A dancer's points for an event** are their callback points plus any placement points.

Tiers and their entrant ranges stay as they are. Each division shares a set number of points per entrant, set so winners earn what they do today on average.

**The points, for each tier's typical division**

| Tier | Entrants | Typical division (dancers per round) | Points per entrant | Made the quarter | Made the semi | Made the final | 1st | 2nd | 3rd | 4th | 5th | Today's 1st |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| 1 | 5–10 | 7 | 0.95 | – | – | – | 3 | 2 | 1 | 1 | | 3 |
| 2 | 11–19 | 15 → 7 | 1.30 | – | – | 1 | 6 | 4 | 4 | 3 | | 6 |
| 3 | 20–39 | 27 → 10 | 1.50 | – | – | 1 | 11 | 8 | 7 | 6 | 5 | 10 |
| 4 | 40–79 | 54 → 27 → 13 | 1.60 | – | 1 | 2 | 13 | 10 | 9 | 8 | 7 | 15 |
| 5 | 80–129 | 89 → 40 → 15 | 1.50 | – | 1 | 2 | 20 | 15 | 12 | 11 | 10 | 20 |
| 6 | 130–180 | 144 → 66 → 34 → 15 | 1.30 | 1 | 2 | 3 | 19 | 15 | 13 | 11 | 10 | 25 |

- **Callback points come out of the division's total.**
- **Winners shown are for one typical division.** Across real divisions, the typical winner earns today's points (next sections).

## Summary

Today only finalists earn points. Most dancers, at most events, leave with nothing, even when they got through one or two cuts. This proposal awards a point for each round a dancer is called back out of, as long as that round was a real cut. Finalists still earn points for their place, and **winners keep today's points at every tier.**

Tested on real results, the proposal:
- pays 40–52% of entrants, against 10–39% today;
- keeps 1st place at today's points, and 2nd–5th within a point or two;
- would raise the Novice promotion rate from about 7% to about 11% a year, because more dancers collect points.

It needs nothing new from organisers: just who was called back in each round and the final's places.

## The rules

For each division, leaders and followers scored separately:

1. **Callback points.** Every dancer called back out of a prelim, quarter or semi earns **1 point**. This only applies if that round cut **at least 40%** of their role. A finalist from a prelim → semi → final division arrives at the final with 2 points.
2. **Placement points.** The **top half of the final** shares the rest of the division's points, each place earning a little less than the one above (weight 1 ÷ √place). Points are rounded, and each placed dancer gets at least 1.
3. **The division's total** is a set number of points per entrant for its tier. These were set so that, across real divisions, the typical winner earns exactly what they earn today:

   | Tier (entrants per role) | 1 (5–10) | 2 (11–19) | 3 (20–39) | 4 (40–79) | 5 (80–129) | 6 (130+) |
   |---|---|---|---|---|---|---|
   | Points per entrant | 0.95 | 1.30 | 1.50 | 1.60 | 1.50 | 1.30 |

4. **A round that cut under 40% earns no callback points.** A final-only division pays placement points only.

## What the top of the final earns

Medians over 2022–26 divisions. Placed dancers' points include their callback points.

| Tier | Proposed 1st / 2nd / 3rd / 4th / 5th | Today |
|---|---|---|
| 1 | 3 / 2 / 2 / 1 / 1 | 3 / 2 / 1 |
| 2 | 6 / 4 / 4 / 3 / 3 | 6 / 4 / 3 / 2 / 1 |
| 3 | 10 / 7 / 6 / 5 / 5 | 10 / 8 / 6 / 4 / 2 |
| 4 | 15 / 11 / 9 / 8 / 8 | 15 / 12 / 10 / 8 / 6 |
| 5 | 20 / 15 / 13 / 11 / 10 | 20 / 16 / 14 / 12 / 10 |
| 6 | 25–26 / 19–20 / 16 / 14–15 / 13 | 25 / 22 / 18 / 15 / 12 |

- **Places 2–3** come out a point or two below today's, and **places 4–5** a point or two above. That's the closest fit a single, simple weighting gives across all six tiers.
- **Below the top five,** points taper gently through the top half of the final. Everyone else who made a cut keeps 1 point for each callback.

## How it compares with today

Medians over 2022–26 divisions:

| Tier | Points per entrant, today | Points per entrant, proposed | Share paid, today | Share paid, proposed | Points from callbacks |
|---|---|---|---|---|---|
| 1 | 0.79 | 1.02 | 39% | 52% | 13% |
| 2 | 1.09 | 1.31 | 34% | 44% | 26% |
| 3 | 1.24 | 1.51 | 36% | 40% | 26% |
| 4 | 1.08 | 1.60 | 24% | 45% | 38% |
| 5 | 0.96 | 1.50 | 16% | 44% | 42% |
| 6 | 0.74 | 1.30 | 10% | 43% | 49% |

**More points means faster promotion.** Keeping winners' points while also paying callbacks adds points overall, and dancers move up as soon as they reach the allowed mark. Re-scored on real results:

| Division | Promotion rate today | Proposed (likely) | Range |
|---|---|---|---|
| Novice | 7.0% | 10.8% | 9.4–11.6% |
| Intermediate | 8.3% | 12.9% | 11.6–14.1% |

If the board wants promotion to stay near today's rate, the allowed marks would need to rise alongside the new table. The committee can size that change.

## What organisers would need to do

**1. Aim each role's cut at 40–60%.** Most rounds already do: 52–78% of each role's cuts at Tiers 2–4, and most at Tiers 5–6.
- The 40% minimum mainly affects **Tier 1 prelims**, 56% of which cut less. Those divisions would pay placement points only, or run without a prelim.
- The 60% cap mainly affects **Tier 2–3 prelim → final cuts**, 20% and 37% of which cut more today. For example, a final of 10 from 27 cuts 63%.

**2. Size the final at 40–60% of the round before it, rather than a fixed number.** A fixed final size leaves gaps. A final of 10 can't be reached from 26 or 27 dancers with every cut inside 40–60%: one cut is too deep, and two cuts are each too shallow. Suggested structures:

| Tier | Entrants | Rounds | Final |
|---|---|---|---|
| 1 | 5–10 | final only | everyone |
| 2 | 11–19 | prelim → final | about half the field (5–10) |
| 3 | 20–39 | prelim → final up to about 27; with a semi from about 28 | about half the field (8–14); or 10–12 |
| 4 | 40–79 | prelim → semi → final | 12–15 |
| 5 | 80–129 | prelim → semi → final; a quarter above about 93 | 15 |
| 6 | 130+ | prelim → quarter → semi → final | 15 |

**3. Let leaders and followers take different callback numbers outside the final.** Followers usually outnumber leaders: in the median prelim, the smaller role is about 80% of the bigger.
- **With equal callbacks, both roles can be cut 40–60% only when the smaller role is at least two-thirds of the bigger.** That holds in 73–92% of prelims.
- **Otherwise the smaller role is cut less and misses its callback point.** Today it earns one in only 20% of Tier 1 rounds, 58% of Tier 2 and 45% of Tier 4 prelims to a semi.
- **More semis and quarters would be uneven as a result.** 21–39% of them already are today.
- **Into the final, couples must be even.** The smaller role's callback there may not earn a point, which happens in 19–27% of prelim → final cuts.

**4. Natural breaks stay available.**
- **For each role on its own:** 97% of cuts have a drop in callback score somewhere between 40% and 60%, and 85–88% have a drop of at least 4.2 (an alternate's worth from one judge).
- **Forcing one callback number on both roles is what costs breaks.** A number with a break in both roles exists in only 66% of prelims, and a clear one in about a quarter. That's a second reason to allow different callback numbers per role.

## Questions for the board

1. **Promotion speed:** is a faster promotion rate acceptable, or should the allowed marks rise with the new table?
2. **Tier 1:** should a prelim that cuts under 40% pay placement points only (as proposed), or should small divisions skip the prelim?
3. **Alternates:** a dancer who replaces a no-show dances the next round. Should they earn the callback point?
4. **Ties at the line:** organisers often draw the line inside a tie. Should tied dancers who miss out get anything?

## Alternatives considered

- **1 point per entrant at every tier.** Simpler, but callbacks would take over 60% of the points at Tiers 4–6, cutting winners there to about half of today's (8, 12 and 20 points).
- **Points per entrant rising with the tier (1.0 to 1.5).** It restores big-tier winners and goes further: Tier 6 winners would get about 40 points.

## Caveats

- **Organisers' past callbacks are used as they were.** Under the proposal, some rounds would be run differently.
- **The promotion estimates hold dancers' behaviour fixed** and use the committee's promotion model. They're estimates of direction and size, not forecasts.
- **Places in the final come from the published scoresheets.**
