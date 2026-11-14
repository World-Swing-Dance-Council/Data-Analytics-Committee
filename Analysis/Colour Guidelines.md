# Colour guidelines for charts

These are the colours and chart conventions for the committee's analysis notebooks. Using them keeps a division or a tier the same colour on every chart, so readers don't have to relearn each one. Division colours follow the lookup app (since 2026-11-14), so the app and the reports read the same.

## Divisions

Each division keeps the same colour on every chart. These are the lookup app's colours, in ladder order (adopted 2026-11-14), with Newcomer changed from the app's coral to terracotta so it can be told apart from Novice:

| Division | Colour | Hex |
|---|---|---|
| Newcomer | terracotta | `#c0623a` |
| Novice | pink | `#e86fa3` |
| Intermediate | violet | `#9a7bf2` |
| Advanced | green | `#3fb96b` |
| All-Stars | blue | `#3d8bfd` |
| Champions | gold | `#e0a526` |

WSDC's other divisions, where a chart needs them (the lookup app's pills): Masters teal `#0e9f9a`, Sophisticated bronze `#b07d3a`, Juniors blue `#5b8def`, Invitational rose `#c2577a`, Professional and Teacher slate `#6b7a90`.

- **A division's colour never changes.** A chart that leaves a division out leaves its colour out too. It doesn't move the remaining colours up.
- **The palette passes the colour-blindness checks** for neighbouring divisions on a light background (checked 2026-11-14): every pair of adjacent levels stays distinguishable to red-green and blue-yellow colour-blind readers, and with normal vision. The app's own Newcomer (coral `#f0616d`) failed against Novice even with normal vision, which is why it changed. Don't change a colour without checking again.
- **Label lines directly or give each division its marker** (below). Novice's pink, Advanced's green and Champions' gold are light against white (under 3:1 contrast), so the colour alone shouldn't carry the identity. Non-adjacent pairs are less distinct, too: All-Stars' blue and Intermediate's violet can look alike to red-green colour-blind readers.
- **The previous palette** (matplotlib's defaults: brown, blue, orange, green, red, purple) was used until 2026-11-14. Charts exported before then use it.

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
- **Keep tiers and divisions on separate charts.** Some tier colours are close to division colours (Tier 1's yellow is near Champions' gold, Tier 2's green near Advanced's, Tier 4's blue near All-Stars', Tier 5's violet near Intermediate's). They're never meant to appear together. In the lookup app, tiers show as small pills next to a count, never as a division's colour.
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
- **Keep role colours off division and tier charts.** Teal sits close to Tier 3 and Masters, and coral close to Newcomer's terracotta.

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
# divisions: the lookup app's colours, Newcomer terracotta, in ladder order (Colour Guidelines.md)
DIV_COLORS = {"NEW": "#c0623a", "NOV": "#e86fa3", "INT": "#9a7bf2", "ADV": "#3fb96b", "ALS": "#3d8bfd", "CHMP": "#e0a526"}
DIV_MARKERS = {"NEW": "P", "NOV": "o", "INT": "s", "ADV": "^", "ALS": "D", "CHMP": "v"}

# roles: the lookup app's colours; pair with solid (leaders) / dashed (followers) lines (Colour Guidelines.md)
ROLE_COLORS = {"both": "#333333", "leader": "#0f8f86", "follower": "#e0705a"}
ROLE_STYLES = {"leader": "-", "follower": "--"}

# tiers: yellow (small) to deep red (large), getting darker with each tier (Colour Guidelines.md)
TIER_COLORS = {1: "#c9b425", 2: "#32b36e", 3: "#029791", 4: "#0d76ad", 5: "#693cab", 6: "#8a0314"}
```
