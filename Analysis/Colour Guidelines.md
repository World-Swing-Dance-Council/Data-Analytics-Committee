# Colour guidelines for charts

These are the colours and chart conventions for the committee's analysis notebooks. Using them keeps a division or a tier the same colour on every chart, so readers don't have to relearn each one. They match the charts in the committee's "Problems" with the scoring system document.

## Divisions

Each division keeps the same colour on every chart. These are matplotlib's default colours, in ladder order:

| Division | Colour | Hex |
|---|---|---|
| Newcomer | brown | `#8c564b` |
| Novice | blue | `#1f77b4` |
| Intermediate | orange | `#ff7f0e` |
| Advanced | green | `#2ca02c` |
| All-Stars | red | `#d62728` |
| Champions | purple | `#9467bd` |

- **A division's colour never changes.** A chart that leaves a division out leaves its colour out too. It doesn't move the remaining colours up.
- **Intermediate and Advanced look alike to red-green colour-blind readers.** Orange and green look nearly the same to about 1 in 12 men. Where both are on one chart, label the lines directly or give each division its own marker shape (below).
- **Newcomer** isn't in the document, so it takes matplotlib's next unused colour.

Marker shapes, for charts that need more than colour:

| Division | Newcomer | Novice | Intermediate | Advanced | All-Stars | Champions |
|---|---|---|---|---|---|---|
| Marker | `P` (plus) | `o` (circle) | `s` (square) | `^` (triangle) | `D` (diamond) | `v` (down triangle) |

## Tiers

Tiers run from yellow (Tier 1, smallest) to deep red (Tier 6, largest), getting darker with each step, so bigger tiers read as heavier:

| Tier | Colour | Hex |
|---|---|---|
| 1 | yellow | `#c9b425` |
| 2 | green | `#32b36e` |
| 3 | teal | `#029791` |
| 4 | blue | `#0d76ad` |
| 5 | violet | `#693cab` |
| 6 | deep red | `#8a0314` |

- **Stack tiers in order,** Tier 1 at the bottom, and list the legend top-down from Tier 6 so it matches the stack.
- **Keep tiers and divisions on separate charts.** Some tier colours are close to division colours (Tier 3's teal is near Advanced's green, and Tier 4's blue is near Novice's blue). They're never meant to appear together.
- **The palette passes the colour-blindness checks.** Neighbouring tiers stay distinguishable to red-green colour-blind readers, and the lightest step is visible against white. The steps were tuned to do this, so don't change one without checking again.
- **Every tier chart uses this palette,** Division Progression included (it used an earlier one: light blue, dark blue, green, orange, red-orange, purple, until 2026-11-14).
- **The shared datasets' example notebooks follow these guidelines too,** for divisions, tiers and roles. Their other colours (data sources, edition status, countries) aren't covered here.

## Leaders and followers

Where role is the only thing a chart splits by, leaders and followers take the lookup app's colours:

| Role | Colour | Hex |
|---|---|---|
| Leaders | teal | `#0f8f86` |
| Followers | coral | `#e0705a` |
| Both roles together | dark grey | `#333333` |

- **Always pair the colour with a line style:** solid for leaders, dashed for followers. Teal and coral are clear to most readers but only borderline for red-green colour-blind readers, so the colour shouldn't carry the role alone. Direct labels at the line ends help too.
- **When a chart is also split by division,** the division colour wins: use the division's colour, with a solid line for leaders and a dashed line for followers.
- **Keep role colours off division and tier charts.** Teal sits close to Tier 3, and coral close to Intermediate's orange.

## Other conventions

These are already used across the notebooks:
- **Rougher or partial values:** hollow markers for estimated years (such as 2018–19 competitor counts) and for the current part-year. Filled markers are full, well-measured years. Say in the caption which years are hollow and why.
- **Estimated ranges:** error bars or a light band in the series' own colour.
- **The pandemic:** a light grey band over 2020–21, labelled "pandemic", where those years aren't counted.
- **Line charts: label the last point of every line with its value,** just right of the point. Where two labels would overlap, nudge them apart, with a thin grey connector if one moves far from its line. On single charts with many lines, put the series name in the label too ("Novice leaders 343").
- **Text:** titles, labels and values in black or grey, never in a series' colour. The coloured mark beside a label carries the identity.

## In a notebook

Copy these into the setup cell:

```python
# divisions: matplotlib's default colours, in ladder order (Colour Guidelines.md)
DIV_COLORS = {"NEW": "#8c564b", "NOV": "#1f77b4", "INT": "#ff7f0e", "ADV": "#2ca02c", "ALS": "#d62728", "CHMP": "#9467bd"}
DIV_MARKERS = {"NEW": "P", "NOV": "o", "INT": "s", "ADV": "^", "ALS": "D", "CHMP": "v"}

# roles: the lookup app's colours; pair with solid (leaders) / dashed (followers) lines (Colour Guidelines.md)
ROLE_COLORS = {"both": "#333333", "leader": "#0f8f86", "follower": "#e0705a"}
ROLE_STYLES = {"leader": "-", "follower": "--"}

# tiers: yellow (small) to deep red (large), getting darker with each tier (Colour Guidelines.md)
TIER_COLORS = {1: "#c9b425", 2: "#32b36e", 3: "#029791", 4: "#0d76ad", 5: "#693cab", 6: "#8a0314"}
```
