# Proposal: tiers set by rounds

_Draft for the board, 2026-11-18. A variant of the round-points proposal (`Round Points Proposal.md`), tested on every fully scraped ladder Jack & Jill from 2022 to October 2026. The analysis is in `Round Points Proposal.ipynb`, section 10._

## At a glance

**The rules**
1. **Callback points:** 1 point for each round you are called back out of (prelim, quarter or semi), if that round cut at least 40% of your role.
2. **Placement points:** the top half of the final also earns placement points, more for a higher place.
3. **A dancer's points for an event** are their callback points plus any placement points.

A role's tier is the number of rounds it needs. The division runs the rounds of its bigger role's tier; if the smaller role is in a lower tier, it dances its first round with nobody cut.

| Tier | Entrants | Rounds | Final |
|---|---|---|---|
| 1 | 5–9 | Final only | Everyone |
| 2 | 10–27 | Prelim, final | About 45% of the field |
| 3 | 28–93 | Prelim, semi, final | About a third of the field, up to 15 |
| 4 | 94+ | Prelim, quarter, semi, final | 15 |

The top half of the final shares 0.9 points per entrant, and callback points are paid on top. Points grow steadily with the size of the field.

**The points, at the smallest and largest field of each tier**

| Entrants | Tier | Dancers per round | Made the quarter | Made the semi | Made the final | 1st | 2nd | 3rd | 4th | 5th | Today's 1st |
|---|---|---|---|---|---|---|---|---|---|---|---|
| 5 | 1 | 5 | – | – | – | 2 | 2 | 1 | | | 3 |
| 9 | 1 | 9 | – | – | – | 2 | 2 | 1 | 1 | 1 | 3 |
| 10 | 2 | 10 → 5 | – | – | 1 | 5 | 4 | 3 | | | 3 |
| 27 | 2 | 27 → 12 | – | – | 1 | 8 | 6 | 5 | 4 | 4 | 10 |
| 28 | 3 | 28 → 16 → 9 | – | 1 | 2 | 10 | 7 | 6 | 6 | 5 | 10 |
| 93 | 3 | 93 → 37 → 15 | – | 1 | 2 | 21 | 16 | 13 | 12 | 11 | 20 |
| 94 | 4 | 94 → 51 → 28 → 15 | 1 | 2 | 3 | 22 | 17 | 14 | 13 | 12 | 20 |
| 190 | 4 | 190 → 82 → 35 → 15 | 1 | 2 | 3 | 42 | 31 | 26 | 23 | 20 | 25 |

## Summary

Today's six tiers are set by entrant count alone, and each tier has its own fixed points table. This variant makes a tier mean **how many rounds a role needs**. Four tiers replace six, and points grow smoothly with the size of the field instead of jumping at each tier boundary.

Tested on real results, it:
- tracks today's winners' points closely through the middle of the range;
- pays 43–53% of entrants, against 10–39% today;
- asks for the rounds most divisions already run.

## The tiers

Each role has its own tier, set by its own entrants, as today:

| Tier | Entrants in the role | Rounds | Suggested final |
|---|---|---|---|
| 1 | 5–9 | final only | everyone |
| 2 | 10–27 | prelim → final | about 45% of the field |
| 3 | 28–93 | prelim → semi → final | about a third of the field, up to 15 |
| 4 | 94+ | prelim → quarter → semi → final | 15 |

- **The division runs the rounds of its bigger role's tier.** Where the smaller role is a tier lower, it dances the first round with no one cut, so it earns no callback point there. Its first real cut comes in the next round.
- **The boundaries are where one more round becomes possible** with every cut taking 40–60% of the role. With the suggested finals, every cut falls between 43% and 60%.

## The points

1. **Callback points.** Every dancer called back out of a prelim, quarter or semi earns **1 point**, if that round cut at least 40% of their role.
2. **Final points.** The top half of the final shares **0.9 points per entrant**, each place earning a little less than the one above (weight 1 ÷ √place). Points are rounded, and each placed dancer gets at least 1.
3. **Callback points come on top of the final's points.** A finalist from a three-round division arrives at the final with 2 points.

This is a single rate for every tier. It's the rate that keeps winners closest to today's.

## What it pays

For one role, with the rounds above. Places 1–5 include callback points:

| Entrants | Tier | Dancers per round | 1st / 2nd / 3rd / 4th / 5th | Today's 1st |
|---|---|---|---|---|
| 7 | 1 | 7 | 2 / 2 / 1 / 1 | 3 |
| 15 | 2 | 15 → 7 | 6 / 5 / 4 / 4 | 6 |
| 27 | 2 | 27 → 12 | 8 / 6 / 5 / 4 / 4 | 10 |
| 28 | 3 | 28 → 16 → 9 | 10 / 7 / 6 / 6 / 5 | 10 |
| 40 | 3 | 40 → 23 → 13 | 11 / 8 / 7 / 6 / 6 | 15 |
| 60 | 3 | 60 → 30 → 15 | 14 / 11 / 9 / 8 / 8 | 15 |
| 93 | 3 | 93 → 37 → 15 | 21 / 16 / 13 / 12 / 11 | 20 |
| 94 | 4 | 94 → 51 → 28 → 15 | 22 / 17 / 14 / 13 / 12 | 20 |
| 120 | 4 | 120 → 60 → 30 → 15 | 28 / 20 / 17 / 15 / 14 | 20 |
| 150 | 4 | 150 → 70 → 32 → 15 | 34 / 25 / 21 / 18 / 17 | 25 |

On real 2022–26 fields, the median winner by today's tier would be:

| Today's tier | 1 | 2 | 3 | 4 | 5 | 6 |
|---|---|---|---|---|---|---|
| Today | 3 | 6 | 10 | 15 | 20 | 25 |
| Round tiers | 3 | 6 | 8 | 14 | 21 | 32.5 |

- **Winners rise steadily with the field.** Today they jump: a role growing from 39 to 40 entrants sees its winner go from 10 to 15 points. Under this proposal, one more entrant changes the winner by a fraction of a point.
- **Final-only divisions pay their winner 2**, where today's table pays 3.
- **The biggest fields (130+) would pay their winners more:** about 34–42 points, against 25.

## How it compares with today

| Round tier | Points per entrant | Share paid | Median winner | Today's median winner |
|---|---|---|---|---|
| 1 | 0.96 | 53% | 2 | 3 |
| 2 | 1.30 | 45% | 6 | 6 |
| 3 | 1.45 | 43% | 12 | 15 |
| 4 | 1.54 | 43% | 25 | 20 |

**Promotion.** As with the round-points proposal, more dancers collect points, so dancers move up sooner. Novice promotion would rise from about 7% to about 10.5% a year, and Intermediate from about 8.3% to about 12.1%. If the board wants promotion to stay near today's rate, the allowed marks would need to rise alongside the new table.

## What organisers would need to change

| Tier | Already run these rounds | Run fewer | Run more |
|---|---|---|---|
| 1 (5–9) | 79% | – | 21% have a prelim |
| 2 (10–27) | 94% | 6% | – |
| 3 (28–93) | 60% | 35% have no semi | 5% |
| 4 (94+) | 46% | 54% have no quarter | – |

Counted by the bigger role's entrants, over every scraped competition.

- **Tier 3:** the main change is a semi for divisions of 28–39, which today mostly go straight from prelim to final. A final of 10 from 30 dancers cuts 67%.
- **Tier 4:** divisions of 94 and up would add a quarter, about half of them for the first time.
- **The other recommendations of the round-points proposal still apply.** Size finals at 40–60% of the round before, and let roles take different callback numbers outside the final so natural breaks stay usable.

## Questions for the board

1. **Smallest divisions:** should final-only divisions keep a 3-point win (a minimum for 1st), or accept 2?
2. **Biggest fields:** should the winner's points be capped (for example at 25–30), or grow with the field?
3. **Promotion speed:** is a faster promotion rate acceptable, or should the allowed marks rise with the new table?
4. **Rounds:** are organisers willing to add a semi from 28 entrants, and a quarter from 94?

## Caveats

- **Real fields are scored with the rounds organisers actually ran.** Under the proposal, some would run an extra round, which pays a little more in callback points.
- **The promotion estimates hold dancers' behaviour fixed.** They're estimates of direction and size, not forecasts.
