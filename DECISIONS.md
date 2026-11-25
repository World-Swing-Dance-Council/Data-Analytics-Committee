# Decisions

Breadcrumbs left for the bots.

Append-only log of choices made in this repo and why. Entries are never
renumbered or deleted; superseding an old decision means writing a new
entry that names the one it replaces.

---

**[1]** 2026-09-13 — **Scraped data destination is configurable, not hardcoded.**
`config.json`'s `data_root` (currently `~/Desktop/Data`) is the one place
that changes where every scraper writes output; each script asks
`config.dest_dir(*parts)` for its own subfolder rather than hardcoding a
path. Why: keeps repo code separate from the (large, personal-machine-only)
data it produces, and lets the destination move without touching scripts.

**[2]** 2026-09-13 — **danceconvention.net judge/marks scores are NOT scraped
(scope decision, source repo wcs_elo carries the full version if this is
ever revisited).** `dc_clean.py` ships every row with `judge_marks` empty,
even though eepro's equivalent field is populated. Why: unlike eepro,
danceconvention.net's results page never contains judge marks at all —
only round-by-round rankings. The marks exist solely as a separate
per-round PDF scoresheet (`/eventdirector/en/roundscores/<id>.pdf`, linked
from each round), which is a materially different and heavier extraction
problem than anything else in this repo so far:
  - it needs a new dependency (`pdfplumber`) not otherwise used here;
  - the PDFs have no structured text layer — columns have to be
    reconstructed by binning words to the nearest x-coordinate of the
    header row, because a couple's data is split across 3 physical text
    lines (leader name / bib+marks / follower name) and stray tokens
    routinely land on the wrong line;
  - two different table layouts (couples in finals vs. individuals in
    prelims/semis) have to be told apart structurally, never by trusting
    the round's title text, because that title is localized
    (English/Italian/French/Russian all appear in the source project's
    cache);
  - a meaningful minority of PDFs (~1.7% in the source project, all
    pre-2015) are permanently unreachable (403), which is a normal outcome
    to expect, not a bug to chase;
  - the HTML rankings and the PDF marks can genuinely disagree (a redacted
    name in the HTML is sometimes a real name in the PDF).

  wcs_elo (`tools/dc_scores_scrape.py` + `tools/dc_scores_parse.py`, ~1,200
  lines combined) already solved this and treats the result as a
  **research-only sidecar** — explicitly not consumed by its own main
  pipeline. Given this repo's goal is a simplified scrape/clean/model
  pipeline (ELO-adjacent complexity intentionally excluded), porting an
  828-line positional PDF parser for a side dataset wasn't worth it up
  front. **How to apply:** if a future task genuinely needs per-judge marks
  for danceconvention.net events, port `dc_scores_scrape.py` +
  `dc_scores_parse.py` from wcs_elo rather than re-deriving the PDF layout
  rules from scratch — they were hard-won (see wcs_elo's own `DECISIONS.md`
  entries [37] and [43]).

**[3]** 2026-09-14 — **`sd_clean.py` parses every `<table>` block on a
scoring.dance contest page, not just the first — a real correctness fix
over the source project, not a simplification.** Before writing the
scraper, a live prelim page (event 102, contest 1242) was fetched to check
a claim buried in wcs_elo's own `tools/sd_scores_extract.py` docstring: a
Jack & Jill prelim round can render as **two separate `<table>` blocks on
one page**, one per role, with the second `<table>` starting immediately
where the first ends and no heading or label between them anywhere in the
markup. Confirmed live: 2 `<thead>`/`<tbody>` pairs on a prelim page vs. 1
on a finals page. wcs_elo's own shipped normalizer, `tools/sd_normalize.py`,
finds its table with `re.search(r"<thead.*?</thead>")` / `re.search(r"<tbody.*?</tbody>")`
— both return only the **first** match in the document — so the version
that actually feeds their pipeline silently drops the second table's rows
(half the field) on every scoring.dance J&J prelim. This is not documented
as a known issue in wcs_elo's `DECISIONS.md`. `sd_clean.py` here walks every
`<table>` block via `re.findall` and tags rows with `table_index` (0, 1, ...)
rather than fabricating a "leaders"/"followers" label the HTML doesn't
actually provide — DECISIONS [42]'s key-first principle: don't invent an
identity the source data never asserted. **How to apply:** if wcs_elo's own
`raw_scoringdance.csv` is ever pulled in for comparison, expect it to be
missing roughly half of every prelim round's rows; that is a known gap in
the source, not a discrepancy in this repo's version.

**[4]** 2026-09-14 — **worlddanceregistry.com discovery is 3 automated
channels (Wayback CDX + Common Crawl + local-cache grep) unioned with a
manual escape hatch, not wcs_elo's hand-curated candidate files.** The site
has no sitemap, directory listing or search — the bucket root and /events
both 403 — so wcs_elo's own discovery (`tools/wdr_discover.py`) reads
`data/wdr/_candidates/<channel>.txt` files that earlier missions populated
by hand (search engines, promoter-site link-grepping); nothing in that repo
actually generates those files programmatically. Before committing to a
channel list, each candidate was tested live rather than assumed:
  - **Wayback Machine CDX API** — public, free, one query covers all
    archived time. Confirmed live: it already holds real event UUIDs for
    this domain (verified against the site's own v1-UUID signature).
  - **Common Crawl index API** — same idea in principle, but MEASURED to
    add ~nothing here: queried across 6 snapshots spanning 2022–2026, it
    found this domain's `robots.txt` and never a single event UUID.
    Diagnosis: Common Crawl discovers pages by following links between
    crawled sites, and nothing public links to these UUID-addressed S3
    pages, so a link-following crawler has no path in. Kept in
    `wdr_discover.py` anyway (cheap, harmless, and finding 0 costs nothing)
    but do not expect it to move coverage.
  - **Local-cache grep** — zero network cost: greps the HTML this repo has
    already harvested from eepro/danceconvention/scoringdance for stray
    `scores.worlddanceregistry.com` links, since organizers sometimes
    cross-post results across platforms.
  - **`known_uuids.txt`** (in the worlddanceregistry folder) — a plain
    manual paste-in file, functionally equivalent to wcs_elo's
    hand-curated channels but as one file instead of several, since this
    repo has no standing "research mission" process to name them by.

  **How to apply:** discovery here will find *some* but not *all* WDR
  events — completeness depends on what each channel happens to know
  about. This is a measured limitation of the platform, not a bug to chase;
  if broader coverage is ever needed, wcs_elo's own measured ceiling
  (`reports/wdr_coverage.md`, DECISIONS [19]/[54] in that repo) is 65–95%
  against the WSDC registry's known-events list depending on iteration, so
  full coverage was never achieved there either.

**[5]** 2026-09-14 — **`wdr_clean.py` keeps a `callback` column that
wcs_elo's own `wdr_normalize.py` deliberately drops.** WDR's payload
carries an explicit Callback (Y/N) cell per prelim row — direct advancement
signal, not inferred from rank — at zero extra parsing cost, since it's
already sitting in the same JSON this repo fetches for placements and
marks. wcs_elo's own docstring records leaving it out only because wiring a
15th column into *its* specific downstream schema was out of scope for
that mission ("the cache is immutable and local, so the column can be
recovered at any time"), not because the data isn't useful. Since this
repo's stated goal includes basic modeling, and advancement prediction is
an obvious candidate use, there's no reason to reproduce that omission.

**[6]** 2026-09-14 — **WSDC registry (points.worldsdc.com) is the fifth
source, scraped by brute-force WSCID sweep rather than wcs_elo's
name-seeded lookup.** wcs_elo's own `tools/wsdc_scraper.py` only ever
found a name-search / id-lookup endpoint (`points.worldsdc.com/lookup/find`)
with no bulk listing, so it has to be seeded by competitor names already
scraped from other sources. A separate local project,
`~/Documents/GitHub/WSDC Modelling`, already solved this better: it hits a
different, newer endpoint (`points.worldsdc.com/lookup2020/find`, needs a
CSRF token pulled from the lookup page's HTML first) and simply iterates
WSCID 1 upward, POSTing each id directly — true bulk discovery, no seed
names required, no dependency on the other four scrapers. Verified live
before building on it (tested against wscid 8870, got a real record back).
That project already had **27,088 records cached (ids 1–28,828)**, but
~3 months stale — Wingo's call was a **fresh sweep from scratch** through
this repo's own scraper rather than seeding from or refreshing that cache,
so `wsdc_scrape.py`/`wsdc_clean.py` here are a clean-room port of the
proven method, not a copy of that project's data or code.

**How to apply / known deviations from this repo's other four scrapers:**
(a) **New dependency**: `requests` (for session + CSRF handling) — every
other scraper here is stdlib-only (`urllib`). (b) **Caching is per-wscid**
files under `raw/`, not the single 139MB combined JSON the WSDC Modelling
project uses — consistent with how this repo caches the other four
sources, and safer against a corrupted write on an interrupted run.
(c) The sweep's stop condition (50 consecutive empty responses) is
inherited, unverified independently, but it's exactly what the
already-completed 27k-record run used successfully, so it's trusted rather
than re-derived. (d) `wsdc_clean.py` outputs two tables, not one —
`wsdc_dancers.csv` (profile) and `wsdc_placements.csv` (one row per
result) — because a dancer record bundles a profile summary with a
variable-length placement history, and collapsing them into one table
would mean repeating the profile columns on every placement row for no
reason.

**[7]** 2026-09-14 — **[6]c's inherited 50-consecutive-miss stop condition
was wrong, caught on the very first run (corrects [6]c).** The first fresh
sweep stopped at wscid 5,939 with only 5,602 records cached — a fifth of
the ~27k the reference project found. Checked against that reference data
directly: ids 5,880–5,889 are present, then a genuine gap of **at least 100
consecutive unassigned ids** before 5,990 resumes — so a threshold of 50
was guaranteed to misfire the moment the sweep reached the first real gap
wider than it, regardless of any bug. [6]c trusted the inherited threshold
because "the already-completed 27k run used it successfully" — but the
existence of that 27k dataset only proves someone eventually got past this
point, not that the unattended stop-after-50 logic did; it's equally
consistent with a manual restart past the gap. Separately, and independent
of the threshold question: the scraper was also logging every expected
404 ("no such dancer" — the registry's own normal answer, confirmed live
against ids 11/23/44) as a `WARNING`, which is misleading noise, not a
defect, but worth fixing alongside since it made a real gap
indistinguishable from real errors in the log. Fixed:
`NULL_STREAK` 50 → 500 (well above the observed 100-gap) plus a hard
`MAX_WSCID` ceiling as a backstop; a 404 is now handled as the expected
miss it is; and genuine request failures (timeout, 5xx, connection error)
are now a distinct `TransientError` that retries with backoff and **halts
the run loudly** rather than ever being counted toward the miss streak —
conflating "no such dancer" with "the request itself failed" was the
latent risk in the original design, this run just happened to surface it
via the threshold being too low first. **How to apply:** if a future sweep
ever stops earlier than expected again, verify against the site directly
before trusting the stop point or nudging the threshold — don't assume
either "it must be a real ceiling" or "just raise the number" without
checking.

**[8]** 2026-09-14 — **Event crosswalk exists (`Crosswalks/event_crosswalk.py`),
matching scraped event instances to WSDC editions by roster recall (wcs_elo's
method); a real early bug in the WSDC-id shortcut was caught before this was
called done.** Design: each of the four platforms' `_clean.py` scripts now
also emits `<source>_event_editions.csv` (same idea as `wsdc_event_editions.csv`,
one level up — one row per distinct event instance, native-id-keyed, carrying
a deduped `competitor_names` list), so the crosswalk script itself is a pure
matching step over five already-built editions tables, never re-parsing raw
results. Candidates are narrowed to the same franchise (year-stripped,
punctuation-stripped event name) within the scraped instance's year ±1, then
scored by roster recall against `wsdc_placements.csv` + `wsdc_dancers.csv`;
scoring.dance rows that already carry a WSDC id (`data-wsdc`, captured back
in [entry 3]) get an id-overlap score instead of name comparison. **The bug:**
the first version RETURNED on the first candidate with any id overlap at all,
rather than comparing every candidate — caught because "Augsburg Westie
Station 2023" matched WSDC's "October 2024" edition, a year off. Root cause:
a franchise's regular competitors keep the same wscid year over year, so a
real id can overlap with *several* nearby editions of a recurring event, not
just the true one — "any overlap" was never a sufficient signal, only the
*strongest* overlap is. Fixed by scoring every candidate (id-overlap fraction
where available, else name recall) and keeping the single best; re-run after
the fix correctly left "Augsburg Westie Station 2023" **unmatched** (no 2023
WSDC edition actually exists — only 2024 and 2025 do), rather than forcing a
wrong match. **Result on the full scraped dataset**: 417/664 event instances
matched (62.8%) — eepro 59%, danceconvention 61%, scoring.dance 66%, WDR 86%;
174 at "id" confidence, 174 at "high" (recall ≥ 0.8), 69 at "medium". The
~37% unmatched rate is expected, not a defect to chase: many scraped events
are genuinely non-WSDC-sanctioned or outside the registry's franchise-year
window, and `event_crosswalk_unmatched.csv` lists every one with a reason
rather than silently dropping it. **Known limitation, not yet handled:** a
franchise running two editions in one calendar year (wcs_elo found this
happens for New Year events) could still be ambiguous, since candidates are
narrowed by year only, never by month.

**[9]** 2026-09-14 — **`franchise_key` silently dropped every event whose
WSDC name carries a parenthetical alias, and the fix recovered real
matches, not coverage-gap noise (found from Todd's own counter-example,
not a guess).** After [8], the ~37% unmatched rate was provisionally
accepted as the honest ceiling (measured: 454 of 455 unmatched instances
with any nearby-year candidate had no SAME-YEAR candidate at all — a real
WSDC coverage gap, not a bug). Todd pushed back with a concrete case:
MADjam should match, since eepro has 2019–2026 results AND WSDC has "MADjam
(Mid Atlantic Dance Jam)" — checked, and he was right. `franchise_key`
concatenates a parenthetical's contents straight into the key, so
"MADjam - 2019" -> `"madjam"` while "MADjam (Mid Atlantic Dance Jam)" ->
`"madjammidatlanticdancejam"` — never equal, so the two were never even
compared, regardless of how good the roster recall would have been. 21 of
542 distinct WSDC event names (measured) carry this pattern
("By-Town Open (BTO)", "Canadian Swing Championships (CSC)", ...). Fixed
by `franchise_keys()` (plural): a WSDC edition is now indexed under EVERY
key it could be found by -- the name with the parenthetical stripped, the
parenthetical's own contents, and the single concatenated key as a
fallback -- and a scraped instance is looked up the same way, union of
candidates across all of its own keys. Verified against the occasioning
case: MADjam 2019/2020/2023/2024/2026 now match at 0.86-0.93 recall
("high"); 2022 alone stays unmatched, and checking it directly confirms
WSDC has no 2022 MADjam edition at all -- an honest gap, not a miss.
**Result: 417 -> 432 matched (62.8% -> 65.1%)**, eepro's own rate alone
59% -> 65%. **How to apply:** [8]'s "measure before assuming a miss is
just a coverage gap" lesson survives, refined -- the measurement in [8]
was real and correctly ruled out dilution as the cause of the *year*
mismatches, but it didn't rule out every other cause, and a single
concrete counter-example from a domain expert found a second, real,
separately-fixable bug undetected by that measurement. Don't treat one
measurement clearing one hypothesis as clearing the field.

**[10]** 2026-09-14 — **A systematic sweep for [9]-class misses found three
more real fixes and two confirmed-FALSE fuzzy matches that were correctly
rejected rather than added (matched dataset: 432 -> 470, 65.1% -> 70.8%).**
Method: fuzzy-matched every scraped event name with zero franchise-key
candidates against the 481 WSDC franchise keys (difflib, cutoff 0.75), then
verified each plausible hit against real roster recall before trusting it
-- a close string match is a hypothesis, not evidence (established by [9]).
Landed:
  (a) **HTML entities were never unescaped.** `dc_clean.py` reads event
      names straight from the JSON API's `name` field, which is itself
      HTML-entity-escaped even though it isn't markup ("Swing &amp; Snow");
      `eepro_clean.py`'s and `sd_clean.py`'s `strip_tags`/cell-text helpers
      stripped tags but never called `html.unescape`, so apostrophe'd
      competitor names read as literal `Gerald Broussard&#39;`. Fixed at
      the source in all three cleaners (`html.unescape` after tag-stripping
      for the HTML sources, applied directly to the JSON field for dc) --
      this is a real data-quality fix independent of the crosswalk, it
      just happened to surface here. 7,721 `&amp;`/`&#` occurrences in
      `dc_results.csv` alone, now 0.
  (b) **"and" vs "&" as the J&J-style connector.** Added "and" to the
      franchise-key STOP set (alongside "the"/"a") so "Jack and Jill
      O'Rama" and "Jack & Jill O'Rama" key identically -- "&" already
      stripped to nothing as punctuation, "and" didn't, so the two
      spellings of the same connector disagreed.
  (c) **Roman-numeral edition suffixes** ("Swingvasion II/III/IV") are now
      stripped from franchise keys via a bounded whitelist (ii..xv), NOT a
      general roman-numeral regex, which would also eat real short words
      that happen to parse as valid numerals. Verified against Swingvasion
      first (recall 0.83-0.95 across all three editions) before trusting
      it as a general rule. **Known accepted risk, not silently ignored**:
      "Asia WCS Open XI" has only ONE WSDC edition ever recorded (April
      2024) rather than one per year, so this same mechanism would also
      match a wrong adjacent year (2025) at recall 0.55 -- "medium"
      confidence, which is exactly what that tier is for; not blocked,
      because the general fix's benefit (Swingvasion) outweighs one
      correctly-lower-confidence borderline case, but worth remembering
      before trusting a "medium" match on a roman-numeral-named franchise
      at face value.
  (d) **`FRANCHISE_ALIASES`** (10 entries, e.g. `capitalswing` ->
      `capitalswingconvention`, `theopenswingdancechampionships` ->
      `usopenswingdancechampionships`), each checked against real recall
      (0.43-0.99 across every verified instance) before being added --
      same discipline wcs_elo used for its own alias table.
  **Correctly REJECTED, not added, despite a plausible-looking fuzzy
  match**: "Westie Fest" -> "Jax Westie Fest" (recall ~0.0-0.12 for every
  regional variant checked -- Midwest/Montreal/Paris/Norway/Moscow/Lisbon
  Westie Fest are genuinely different, unrelated franchises that happen to
  share two words) and "NZ Open" -> "US Open Swing Dance Championships"
  (recall ~0.01 everywhere -- a different event on a different continent).
  Verified post-fix: every "Westie Fest" instance in `event_crosswalk.csv`
  now matches its OWN correctly-named WSDC franchise (Midwest matches
  Midwest, Moscow matches Moscow, ...), never "Jax Westie Fest". **How to
  apply**: the sweep-then-verify method here is reusable for any future
  unmatched-rate investigation -- fuzzy-match to generate candidates,
  roster recall to decide, never the reverse.

**[11]** 2026-09-14 — **"Arizona Dance Classic - 2026" (eepro) correctly
stays unmatched against WSDC's same-name, same-month edition — the low
recall (0.24) is real, not a bug, because eepro's page for this event
publishes a different DIVISION than WSDC's roster covers.** Every division
eepro scraped for this event is Country Swing / 2-Step / "Strictly AZ
2Step" — there is no West Coast Swing / plain Jack & Jill division on the
page at all. WSDC's 54-person roster is the WCS division's point-earners
for the same physical weekend; the 13-person overlap found is just
dancers who compete in both styles, not two views of the same contest.
This is a known, pre-existing gap: wcs_elo's own `tools/ee_scrape.py`
carries a comment on this exact event ("adc2026 publishes only two-step /
country-swing / strictly pages -- no J&J... it is NOT proof that Arizona
Dance Classic's J&J results are on eepro") that this repo's own
`eepro_scrape.py` never carried forward, since this repo dropped wcs_elo's
hardcoded SLUGS floor entirely in favor of pure index-driven discovery
(`/results/<year>/`) -- adc2026 still gets discovered and scraped that way,
just without the accompanying warning living anywhere. Recorded here
instead, since a future investigation of this same "miss" would otherwise
have to re-derive it from scratch. **How to apply:** if actual WCS results
for this event exist online anywhere, they aren't on eepro -- check
danceconvention.net / scoring.dance before assuming they're unrecoverable;
not yet checked as of this entry.

**[12]** 2026-09-14 — **Three more Todd-spotted misses landed (471 -> 473
matched), and one of them changed `FRANCHISE_ALIASES`'s shape from
one-to-one to one-to-many.** All found by Todd inspecting
`event_crosswalk_unmatched.csv`/the editions tables directly, not by a
sweep — the [10] fuzzy-match method only surfaces candidates that are
textually CLOSE; these were textually distant enough to score below its
0.75 cutoff and were invisible to it.
  - **`asc2019`** ("Altanta Swing Classic" -- eepro's own typo, every other
    year spells it correctly): recall 0.93 against Atlanta Swing Classic.
  - **`btp2019`** ("BTP - 2019" -- eepro's bare abbreviation, no expansion
    at all on either side for `franchise_keys()`'s parenthetical logic to
    find; 2024-2026 spell it out fully on eepro and already matched):
    recall 0.90 against The Boston Tea Party.
  - **`capitalswing2019`**: LOOKED like it should already be covered by
    [10]'s `capitalswing` -> `capitalswingconvention` alias, but recall
    against that WSDC name was 0 candidates in range -- WSDC itself
    renamed the franchise over time, "Capital Swing **Dance** Convention"
    in 2019 vs "Capital Swing Convention" from 2024 on, and the [10] alias
    only pointed at the newer name. `FRANCHISE_ALIASES` values are now
    tuples (`"capitalswing": ("capitalswingconvention",
    "capitalswingdanceconvention")`) so one scraped-side key can legally
    expand to several WSDC keys -- every existing entry converted to a
    1-tuple for consistency, `franchise_keys()` updated to union across
    all targets. Verified: 2019 recall 0.81 against the Dance-Convention
    name, 2024/2025/2026 unchanged at 0.58-0.95 against the shorter one.
  **How to apply:** [10]'s fuzzy-sweep method finds textually-close misses;
  it does NOT find every miss, particularly abbreviations with no
  expansion anywhere (`btp`) or a WSDC rename mid-franchise-history
  (`capitalswing`). A domain expert scanning `event_crosswalk_unmatched.csv`
  by eye remains a live, complementary channel for exactly the cases the
  automated sweep structurally cannot see -- worth revisiting periodically,
  not a one-time pass.

**[13]** 2026-09-14 — **9 of [10]'s 11 hand-curated aliases turned out to be
ONE general, reusable pattern, not nine separate facts to memorize — found
by asking "what do these fixes have in common" instead of continuing to
hand-add them one at a time (Todd's prompt: "are there general updates ...
to reduce the miss rate?"). Generalizing it moved the match rate far more
than any single alias had (549 -> 570 after a false start at 554; overall
417 -> 570, 62.8% -> 85.8% since [8]).** The pattern: a scraped name and its
WSDC counterpart very often relate as SUBSTRING/PREFIX CONTAINMENT --
"frenchopen" is a prefix of "frenchopenwcs", "capitalswing" a prefix of
"capitalswingconvention" -- one side just omits a qualifier word the other
carries. `substring_candidates()` checks every WSDC franchise key for this
relationship against a scraped key (either direction, min length 8 to
avoid short-key noise) and adds those as EXTRA candidates alongside the
existing exact-key lookup -- gated by the same recall floor as everything
else, so a coincidental short shared fragment between two unrelated events
still can't win without real roster overlap. First pass (containment only)
went 473 -> 554 instantly. Pruning [10]'s now-redundant aliases dropped 5
matches back to 549 -- diffed exactly rather than shrugged off, which
surfaced a SECOND pattern the first one couldn't reach: "Philly Swing
Classic" (scraped) vs WSDC's "Philly Swing **Dance** Classic" -- neither
contains the other, because the extra word sits in the MIDDLE, not at
either end. Their shared PREFIX ("phillyswing") is what actually proves
the connection. Added as a second check in the same function (shared
prefix >= 8 chars); recovered all 5 losses plus more (549 -> 570). Also
self-corrected [10]'s own claim in passing: "Asia WCS Open" was recorded
there as having only ONE WSDC edition ever (a real, accepted risk for the
roman-numeral fix); the broader candidate net proved that wrong -- WSDC
actually has "10th Anniversary" (2023), "XI" (2024) and "XIII" (2026) as
genuinely separate per-edition entries, just under names too different for
the earlier, narrower manual check to have found. Verified no new false
positives: every "Westie Fest" instance still resolves to its OWN regional
franchise (one, Moscow, even gained a legitimate new catch --
"Moscow Westie **Dance** Fest" -- via the same prefix mechanism), "NZ Open"
stays correctly unmatched, and the 15 lowest-recall matches in the full
570-instance output are all semantically obvious correct pairs, not
coincidental fragment collisions. `FRANCHISE_ALIASES` shrank from 11
entries to 4 -- only relationships genuinely NOT reachable by containment
or shared-prefix survive as hand-curated: a true abbreviation (`btp`, no
letters in common with "bostonteaparty" beyond initials), a typo
(`altantaswingclassic`), a plural mismatch (`phillyswings` vs
"phillyswingclassic" -- the trailing "s" breaks containment), and one case
of genuinely divergent wording after a shared prefix shorter than the
8-char threshold (`globalgrandprixswingdancechampionships`). **How to
apply, the durable lesson**: when a growing hand-curated list keeps needing
new entries, stop and ask what they have in common before adding the next
one -- the general mechanism it often reduces to will keep paying off on
every future new event, where a list only ever covers what's already been
found.

**[14]** 2026-09-14 — **`madjam2022` closes the last MADjam gap, and is a
second, genuine `FRANCHISE_ALIASES` entry (5th) [13]'s general mechanism
still can't reach.** WSDC's 2022 record is bare "Mid-Atlantic Dance Jam" --
no "MADjam" parenthetical at all, unlike most other years -- and
"madjam" (6 characters) is both below `MIN_SUBSTRING_KEY_LEN` (8) and not
literally a substring of "midatlanticdancejam" in the first place (it's an
initialism, not a textual fragment), so neither the parenthetical logic nor
[13]'s containment/prefix check could reach it. Added
`"madjam": ("midatlanticdancejam",)`. Verified: recall 0.89 against WSDC's
March 2022 edition. All six MADjam years (2019/2020/2022/2023/2024/2026)
now match at 0.87-0.93 recall. 570 -> 571 matched (86.0%).

**[15]** 2026-09-14 — **`phoenix2019` (eepro "Phoenix" -> WSDC "Phoenix 4th
of July"): a genuine [13]-class substring relationship, just one character
too short for the threshold.** "phoenix" (7 chars) really IS a prefix of
"phoenixthofjuly" -- confirmed by direct string check before doing
anything else, unlike [13] and [14]'s cases -- but `MIN_SUBSTRING_KEY_LEN`
is 8, so it fell through the general mechanism by one character. Added as
a targeted alias rather than lowering the global threshold, which would
risk matching unrelated short keys elsewhere in the dataset on a
coincidental fragment. Verified: recall 0.86 against WSDC's July 2019
edition. 571 -> 572 matched (86.1%). **Recorded because it's a genuinely
different class from [14] and worth keeping distinct**: [14]'s "madjam" is
not a substring of its target under ANY threshold (it's an initialism);
this one is a real substring that a slightly wider net would have caught
on its own. If more single-character-short misses like this turn up,
that's a signal `MIN_SUBSTRING_KEY_LEN=8` itself may be one notch too
conservative and worth reconsidering as a general change rather than
continuing to patch them individually.

**[16]** 2026-09-14 — **`sass2025`: two differences compounding at once
(eepro's own typo "Spectactular" + WSDC's "SASS" acronym prefix), so
neither containment nor prefix matching from either end could reach it.**
Distinct from [15]: not a boundary case of the length threshold, a genuine
double-difference no general mechanism here is designed to bridge. Added
`"spookyalbanyswingspectactular": ("sassspookyalbanyswingspectacular",)`.
Verified: recall 0.97 against WSDC's October 2025 edition (the only one on
record for this franchise). 572 -> 573 matched (86.3%).

**[17]** 2026-09-14 — **`theopen2019`/`theopen2022` ("The Open" -> US Open
Swing Dance Championships): a deliberately risky-looking alias, checked for
collision safety before being added, not just for recall.** "The Open"
strips (via the "the" stop-word) to bare `"open"` -- 4 characters, and a
common enough word that trusting it as a substring/prefix fragment
generally would be reckless (nearly every "X Open" event on either side
contains it). Made safe here specifically because `FRANCHISE_ALIASES`
lookups are EXACT-key, not fuzzy: checked first that no OTHER scraped
event in the full dataset reduces to the bare key `"open"` (only these two
eepro instances do), so the alias cannot silently redirect anything else.
eepro's own "theopen" slug being the US Open was already independently
known (wcs_elo's own DECISIONS log records the same finding). Verified:
recall 0.81 (2019) / 0.80 (2022) against WSDC's US Open Swing Dance
Championships. 573 -> 575 matched (86.6%). **How to apply**: a short,
generic-looking key is safe to alias only after confirming it's not also
someone else's key in the current dataset -- that check, not the key's
length alone, is what makes an alias like this defensible.

**[18]** 2026-09-14 — **The US Open franchise has THREE different WSDC
names across its own history, not two: "US Open Swing Dance
Championships" and, starting with the 2024 edition, "The Open WORLD Swing
Dance Championships."** [17] connected eepro's bare "The Open" (2019/2022)
via the "US Open..." name; [13]'s containment check already independently
connected "The Open Swing Dance Championships" (2023/2024/2025 on eepro)
to the SAME "US Open..." name, since "openswingdancechampionships" is a
genuine substring of "usopenswingdancechampionships." What neither caught:
2024 and 2025 also have a SECOND WSDC name, "The Open World Swing Dance
Championships" -- "World" inserted between "open" and
"swingdancechampionships" breaks both containment (word in the middle) and
prefix matching (shared prefix is only "open," 4 chars). Added
`"openswingdancechampionships": ("openworldswingdancechampionships",)` --
purely additive, since match_instance() already picks the single best
candidate across everything in the pool, so this could only improve an
existing match, never break one. Verified, and it did: `theopen2025`
newly matched (recall 0.91), and `theopen2024` UPGRADED from medium
(0.605, matched against the wrong-fitting "US Open..." name) to high
(0.914, now correctly finding its true "World"-named WSDC record). 575 ->
576 matched (86.7%). **How to apply**: a franchise renaming once is
already established as normal here ([12]'s Capital Swing); this is the
first confirmed case of a franchise carrying TWO simultaneous names in
overlapping years (2024 has both an "US Open..." record AND a "World..."
record) rather than a clean before/after split -- don't assume a
franchise's WSDC naming converges to just one alternate name once one
rename has been found.

**[19]** 2026-09-14 — **`westieweekend2025`: a genuinely new geometry, not
generalized (one example isn't a pattern yet).** eepro wraps the real
franchise name in extra branding text -- "Westie Weekend 2025 - **Dance
Jam Productions** - 2025" -- against WSDC's "**Dance Jam** Jack & Jill
Weekend." "Dance Jam" sits in the MIDDLE of the scraped key, not as a
prefix or as a full containment match either direction against WSDC's key
-- every alias added so far ([13]-[18]) was a prefix/suffix relationship;
this is the first confirmed middle-fragment case. Added
`"westieweekenddancejamproductions": ("dancejamjackjillweekend",)` as a
targeted alias rather than attempting a general "shared substring anywhere,
not just at the ends" mechanism off a single example -- that would be a
materially riskier check (far more coincidental collisions possible when
the match position is unconstrained) and isn't justified yet on one data
point. Verified: recall 0.96 against WSDC's May 2025 edition (the only one
on record for this franchise). 576 -> 577 matched (86.9%). **How to
apply**: if more middle-fragment cases turn up, that's when a general
"any shared substring >= N chars" mechanism becomes worth the added
false-positive risk -- not before.

**[20]** 2026-09-14 — **`ucwdcworlds` -> `ucwdccountrydanceworldchampionship`
(same divergent-wording class as `globalgrandprix...`), and it composed
with [13]'s containment check for a match beyond what was manually
verified.** "UCWDC Worlds" (eepro shorthand) vs WSDC's official "UCWDC
Country Dance World Championship" share only the "ucwdc" prefix (5 chars,
below threshold) before diverging. Verified by hand: `worlds2024` ("UCWDC
Worlds - 2025") recall 0.84 against the one WSDC record checked (January
2025, singular "Championship"). Added the alias expecting `worlds2025`
("UCWDC Worlds 2025 - 2026") to stay honestly unmatched (recall 0.16
against that same singular record -- looked like a future edition with no
WSDC data yet). It did NOT stay unmatched: WSDC turns out to ALSO have a
January 2026 edition, recorded as "...Championship**s**" (plural) -- a
name this entry's manual check never looked for. [13]'s containment
mechanism found it anyway, automatically, because the alias's singular
target is itself a substring of the plural WSDC name. Recorded because
it's a genuine instance of the general and manual mechanisms compounding
usefully, not because of a mistake -- the alias only needs to be
"a string that leads somewhere in the right neighborhood," not the exact
final answer, and the general check does the rest. 577 -> 579 matched
(87.2%, two instances from one alias).

**[21]** 2026-09-14 — **"NZ Open" IS a real WSDC franchise after all --
just a different one than [10] checked ("New Zealand Open," not "US
Open"), and the biggest single alias-driven win yet: 8 instances from 3
alias entries (579 -> 587, 87.2% -> 88.4%).** [10] correctly rejected "NZ
Open" as an alias of "US Open Swing Dance Championships" (recall ~0.01 --
genuinely a different event) but never checked whether "NZ" expands to
something real on its own, which it does: "New Zealand Open." Added three
variant keys danceconvention actually produces across years --
`"nzopen"`, `"nzwcsopen"`, `"nzopenswingdancechampionships"` -- all
pointed at `"newzealandopen"`. Manual verification before adding covered 6
of the 8 instances (recall 0.5-0.95); the other 2 (2016, 2018) came free
from [13]'s containment mechanism finding a WSDC name manual-checking
missed ("New Zealand Open Swing Dance Championships," which contains
"newzealandopen" as a prefix), and a THIRD previously-unseen WSDC name
surfaced the same way for 2025 ("The New Zealand West Coast Swing Open").
Every one of the 8 landed at "high" confidence (0.83-0.98) -- this is the
same alias-plus-general-mechanism compounding [20] first showed, at
meaningfully larger scale. **How to apply**: rejecting a fuzzy candidate
as a false alias (per [10]'s method) answers "is X an alias of the
specific Y I checked?" -- it does NOT answer "does X have a real WSDC
counterpart at all?", and those are different questions. A rejected fuzzy
match is worth a second look under a DIFFERENT candidate name before being
written off as a genuine coverage gap.

**[22]** 2026-09-14 — **Same [21] pattern again: "Asia WCS Open" also has a
SECOND WSDC name, "Asia West Coast Swing Open," covering years the
roman-numeral-named entries ([10]) don't.** [10] connected the 2023-2026
"Asia WCS Open XI"/"XIII"/"10th Anniversary" WSDC records via roman-numeral
stripping; the 2016-2019 danceconvention instances stayed unmatched because
no WSDC entry under THAT name existed for those years. It turns out WSDC
separately carries "Asia West Coast Swing Open" (fully spelled out) for
2014-2019 and 2025. Added `"asiawcsopen": ("asiawestcoastswingopen",)`.
Verified: recall 0.85 (2016) / 0.83 (2017) / 0.90 (2018) / 0.90 (2019) /
0.82 (2025) -- and confirmed it does NOT falsely pull in "Australasian WCS
& Zouk Champs" (recall ~0.14-0.15 against this same WSDC name, correctly
below floor; that event turned out to have its OWN correct WSDC match
separately). 587 -> 591 matched (88.4% -> 89.0%). Two franchises in a row
now ([21], [22]) turned out to have two independent WSDC names covering
different year ranges rather than one name with gaps -- worth checking for
a second name by default whenever a franchise's WSDC coverage looks
partial, not just when a rejected fuzzy match prompts it.

**[23]** 2026-09-14 — **`event_crosswalk.py` REWRITTEN: name-based
candidate generation (franchise_key/franchise_keys/FRANCHISE_ALIASES/
substring_candidates, all of [8]-[22]) is GONE, replaced by comparing
every scraped instance against every WSDC edition within year +/-1 and
letting roster recall alone decide (Todd's proposal: "match based on
competitors... there should be no collisions and we would avoid all the
messy name matching logic").** Todd's diagnosis of the previous ~15
entries' pattern was correct: the event NAME was never the thing actually
being verified in any of them -- roster recall was, every single time; the
name-matching layer was only ever a performance optimization to avoid
scoring 2,666 WSDC editions per scraped instance, and it was silently
rejecting correct matches whenever a naming quirk broke the "similar names
-> same event" assumption it depended on, which turned out to be most of
the ~90 instances still unmatched by [22]. Rewrite result, in one pass,
with zero hand-curated aliases: **591 -> 601 matched (89.0% -> 90.5%)**,
recovering the ENTIRE remaining backlog of naming-only misses at once, in
2.7 seconds of wall clock (2,666 WSDC editions x ~220 year-windowed
candidates per scraped instance x 664 instances -- cheap enough that the
"more compute" tradeoff Todd flagged up front was never actually a
concern).

**One real defect found and fixed before trusting the rewrite, not
assumed safe:** dropping name-based narrowing has a genuine cost --
"Shakedown Swing" (Christchurch, NZ) scored 0.675 roster recall against
the completely unrelated "New Zealand Open Swing Dance Championships,"
OUTSCORING its own true WSDC match ("Shakedown Swing" itself, one year
off, recall 0.562) -- because small, geographically concentrated dance
scenes share almost their entire competitor base across DIFFERENT local
events, not because of any coincidence involving traveling elites. Todd
separately proposed restricting comparison to the Newcomer/Novice division
specifically, reasoning that WSDC's mandatory promotion rule (win Newcomer,
must compete Novice next time) makes lower divisions mostly non-repeating,
local one-timers -- tested directly against this exact case BEFORE
adopting it, and it made the problem WORSE: NZ's whole scene is small
enough that even Novice dancers repeat across different local events
within a year (15/20 = 0.75 novice-only recall for the FALSE match, 10/22
= 0.455 for the true one). A sound mechanism in principle that a real
counter-example disproved for small markets -- recorded rather than
quietly dropped, since it may still be worth a SECOND, independent signal
in a future pass even though it didn't decide this one.

**Fix actually adopted**: `HIGH_CONFIDENCE_RECALL` (0.75) -- above it,
recall is trusted alone, no naming check, since the overlap is strong
enough that coincidence is implausible regardless. Below it (but still
>= RECALL_FLOOR), a candidate must also share at least one real,
non-generic word with the scraped event name (`significant_words()`,
gated by a `GENERIC_WORDS` list bigger than the old STOP set -- "swing",
"open", "wcs", "championship(s)", "west", "coast", etc. all excluded,
because nearly every WCS event name contains at least one of them, which
would make the check meaningless). "shakedown" is shared with "Shakedown
Swing"; nothing meaningful is shared with "New Zealand Open..." -- this is
a PLAUSIBILITY check on an already-recall-scored match, never a candidate
filter, which matters structurally: eligibility is applied to EVERY
candidate before picking the best one, not only to the winner after the
fact -- rejecting just the top pick post-hoc would have discarded the
whole match instead of correctly falling through to the true, lower-recall,
word-sharing candidate sitting right below it in the same list. Any
`wsdc_id`-based match bypasses the word check too (real wscid overlap is
strong evidence on its own). Net effect of the guard: 601 -> 600 matched
(90.5% -> 90.4%, one instance lost) for one instance corrected from wrong
to honest.

**Verified, not assumed, that nothing regressed**: every match the old
alias table found is still found; the two standing false-positive guards
still hold (every "Westie Fest" instance still resolves to its own
regional franchise, never "Jax Westie Fest"; "NZ Open" still never matches
"US Open"); the 15 lowest-recall matches in the full 600-instance output
are all semantically obvious correct pairs. **How to apply**: when a
growing pile of individually-verified special cases turns out to share one
mechanism, the fix is not always "generalize the mechanism" (as [13] did)
-- sometimes the mechanism itself was solving the wrong layer of the
problem, and the real fix is removing it in favor of the signal it was
only ever a proxy for. Recognizing which situation you're in is the
actual skill; Todd's read that recall was "the real check all along" was
the correct one here.

**[24]** 2026-09-14 — **Dancer identity resolution exists
(`Crosswalks/dancer_identity.py`): 16,024 scraped competitor names resolved
to a WSDC wscid, three methods in precedence order, built on top of
`event_crosswalk.csv`.** Method 1 (7,987 names): scoring.dance's own
already-published `wsdc_ids` per row -- ground truth, no comparison.
Method 2 (3,664 names): PLACEMENT TRIANGULATION, name-blind, wcs_elo's own
key technique -- for every event instance already matched to a WSDC
edition, build two independent (division-level, role, place) -> occupant
maps (scraped rows vs WSDC's own placement records) and bind whenever
EXACTLY ONE name and EXACTLY ONE wscid occupy the identical slot; restricted
to FINALS rows, since WSDC's placement records are points-earning results,
not prelim rankings, so prelims have nothing on the WSDC side to
triangulate against. Method 3 (4,373 names, last resort): plain normalized
name match against WSDC's dancer list for whatever's left. Division strings
normalize to WSDC's own controlled vocabulary (NEW/NOV/INT/ADV/ALS/CHMP/
MSTR/SPH) by keyword search -- unlike event names, these are NOT free-form
branding, every platform draws from the same small fixed set of level
words somewhere in the string, so this needed no per-event verification
loop the way the crosswalk did.

**Real bug found and fixed before trusting the output, not assumed
clean:** danceconvention's privacy-redaction placeholder
(`"******* *******"`, kept in `dc_results.csv` on purpose -- it still
carries a real placement, per that source's own docstring) is the SAME
literal string at every redacted slot across every event. Triangulating it
directly accumulated **hundreds of spurious wscid votes for one fake
"name"** before this was caught (the first run's conflicts file showed a
single entry with 300+ distinct wscid votes). This is the exact class of
defect wcs_elo's own DECISIONS [28] documents for the same placeholder in
a different pipeline stage -- the mechanism differs, the root cause
(redaction placeholders aren't a name and must never be compared as one)
is identical. Fixed with a single `is_redacted()` check at the one choke
point (`record()`) every one of the three methods routes through, so one
fix covers all three rather than three separate patches. Conflicts dropped
452 -> 451 (the placeholder was one enormous entry, not several).

Conflicts (451 names) are never silently resolved by majority vote, even
when the imbalance is extreme (e.g. one name with 331 votes for one wscid
against 1 vote each for two others) -- same never-guess discipline as
every other step in this repo; a future pass could add a supermajority
tier, deliberately not done here. **How to apply**: `dancer_aliases.csv`'s
`method`/`n_votes`/`evidence` columns are there so any consumer can decide
its own trust bar per row (e.g. treat single-vote `name_match` rows more
skeptically than multi-vote `placement_triangulation` ones) rather than
this script imposing one uniform confidence tier the way the event
crosswalk's did.

**[25]** 2026-09-14 — **A supermajority tier was added to `dancer_identity.py`
after Todd's analysis request found 346 of 451 conflicts were a dominant
majority plus 1-2 noise votes, not genuine ambiguity -- then immediately
narrowed after Todd asked directly whether two real people sharing a
common name (e.g. two different "John Smith"s) could get silently merged
by it.** Checked rather than assumed safe: of the first 346 supermajority
resolutions, **15 had a minority-vote wscid whose OWN WSDC-registered name
was an exact match to the scraped name too** -- not noise, a second real
person (e.g. "John Santos" wscid 7448 with 11 votes vs. a completely
different wscid 20531 with 1 vote, both genuinely named "John Santos" in
WSDC's own registry). Collapsing those to one identity would have
misattributed one real person's results to the other -- worse than leaving
them as a conflict, since a conflict at least asserts nothing false. Fixed:
a candidate is excluded from supermajority resolution entirely (regardless
of how lopsided the vote count is) whenever ANY minority wscid's own
registered name equals the scraped name. Result: 346 -> 331 supermajority
resolutions, conflicts 105 -> 120 (the 15 correctly returned to the
conflicts file). Final counts: **16,355 names resolved** (7,987 scraped_id
+ 4,373 name_match + 3,664 placement_triangulation + 331 supermajority),
**120 left as genuine conflicts**. **How to apply**: a "the numbers look
lopsided, must be noise" heuristic needs an independent check for the
specific failure mode it could paper over, not just a vote-count threshold
-- here, checking whether the minority candidate ALSO carries the same
real name was the one line of code standing between "resolved" and
"silently wrong."

**[26]** 2026-09-14 — **`Modelling/merge_sources.py` exists: every source's
results attached to a stable `internal_event_id` + resolved identity,
cross-source finals disagreements settled by WSDC when possible, per
Todd's explicit rule ("the only source of truth is wsdc... otherwise let
me look at the conflicts").** `internal_event_id` is the matched WSDC
`(event_id, event_date)` where `event_crosswalk.py` found one (so two
platforms' separate scrapes of the same real event collapse onto one id),
else a per-source id -- unmatched events are kept, never dropped. Identity
per row comes from `dancer_aliases.csv`, falling back to a provisional
`n:<slug>` for anyone unresolved (an unresolved dancer still counts as a
real opponent, same convention as wcs_elo). Finals slots ((event, division
level, role, place)) are compared across sources; where WSDC has an
unambiguous placement record for that exact slot, its wscid wins outright,
no vote; where sources disagree and WSDC has nothing, the slot is written
to `merge_conflicts.csv` and excluded from the merged table.

**A real bug caught before trusting the output**: the first version
grouped by slot WITHOUT separating by source first, so a genuine TIE
within a single source's own field (two different real couples both
placed e.g. 6th in a large division) looked identical to a cross-source
disagreement -- 8,571 "conflicts," and dropping every one of them from the
merge. Checked before trusting the count: **8,516 of 8,571 (99.4%) were
single-source**, real ties being wrongly discarded, not actual
cross-source disagreement. Fixed by grouping per-source first and only
comparing IDENTITY UNIONS ACROSS sources -- a slot with multiple people
from one source is just a tie, kept as-is, never a conflict. Corrected
result: **55 genuine conflicts**, 181 rows dropped (was 28,650),
**410,657 merged rows**.

**All 55 remaining conflicts trace to ONE event** ("MY Swing," WSDC
id 362, July 2025) and are not a bug either -- checked directly rather
than assumed: danceconvention and scoring.dance's "Newcomer Jack&Jill
final" rows for this event list TWO COMPLETELY DISJOINT sets of
competitors (zero name overlap across 12-person fields on each side).
Same class of defect wcs_elo's own DECISIONS [25] documents for "Capital
Swing" -- an event running two parallel contests under one generic
division label (most likely a WSDC-pointed international division
alongside a separate domestic one), with each platform capturing a
different one of the two. WSDC has no placement record for this specific
slot to adjudicate either way, so per Todd's rule this is correctly left
unresolved rather than guessed -- the conflict list working exactly as
intended, not a defect to chase. **How to apply**: if "MY Swing" (or any
event later found to run parallel same-named divisions) needs resolving,
it needs a human decision about which contest is the WSDC-pointed one, the
same way Capital Swing's CSDC/WSDC split needed one in wcs_elo -- not a
mechanical fix.

**[27]** 2026-09-14 — **[26]'s "MY Swing" conclusion was WRONG -- it wasn't
two parallel divisions at one event, it was a real event_crosswalk.py bug
misdating scoring.dance's 2026 edition to WSDC's 2025 one -- found because
Todd checked the scraped page's own date instead of accepting my read of
the evidence.** [26] compared danceconvention's "MY Swing 2025" against
scoring.dance's "My Swing 2026" and, seeing zero name overlap between their
"Newcomer" fields, concluded they must be two genuinely different
same-named contests -- plausible, and wrong. Todd pointed out scoring.dance's
own row carries the literal date `2026-07-09` -- this is unambiguously the
2026 edition, not 2025. Checked why the crosswalk still matched it to July
2025: id-overlap between the two ADJACENT years was a near-tie (0.733 vs
0.713 -- a recurring event's regular competitors keep the same wscid year
over year, exactly [8]'s known risk), while NAME overlap was decisive
(0.689 vs 0.860) -- but `match_instance()` used id_recall UNCONDITIONALLY
whenever nonzero, never comparing it against name_recall for the same
candidate, so the weaker, near-tied id signal silently overrode the far
clearer name signal. **Fixed in `event_crosswalk.py`**: a candidate's
score is now `max(id_recall, name_recall)`, method tagged to whichever
signal actually won, not "id whenever present." Full pipeline re-run
(event_crosswalk -> dancer_identity -> merge_sources): overall match rate
unchanged (600/664) but the "id" confidence tier dropped sharply (236 -> 13
instances) -- most of what carried that label had name_recall that was
ACTUALLY higher and is now correctly tagged `roster_recall`/"high" instead,
a more honest label, not a worse match (Augsburg Westie Station, the
original [8] regression case, improved further: 0.964/1.0 recall).
**Merge conflicts dropped from 55 to ZERO** -- every one of them traced
back to this single mismatched event, not genuine cross-source ambiguity.
**How to apply**: [26]'s own "checked directly rather than assumed" claim
was itself insufficiently checked -- it verified the roster disagreement
was real (it was) but never verified the DATE the disagreement implied
was real. Two sources showing zero overlap is consistent with EITHER
"two different divisions" OR "two different events" -- ruling out the
second explanation needs checking each source's own stated date, not just
inspecting the competitor lists.

**[28]** 2026-09-14 — **WSDC's own placements (wsdc_placements.csv) are
merged into merged_results.csv as a genuine fifth source, not just a
tiebreaker -- both flagging overlap with the four scraped sources and
adding brand-new rows (140,062 of them) for placements no scraper ever
captured.** `merge_sources.py` gained `merge_wsdc_source()`, run after the
existing finals slot-conflict resolution. Joined on identity, not place --
`(wsdc_event_id, wsdc_event_date, division_abbr, role, wscid)` -- because
WSDC records a plain "finalist, no numeric rank" result as `F` while a
scraped source for the very same final often has an actual number;
joining on WHO (not what place) recognizes those as the same result
rather than a mismatch. New columns: `points` (WSDC only, no scraped
equivalent), `result_from_wsdc` / `result_from_other_source` (booleans),
`other_source` / `other_source_url` (renamed from `source`/`source_url`,
blank when WSDC is the only source, per Todd's explicit rule). Only
final-round, WSDC-pointed-division rows with a resolved REAL wscid (not a
provisional `n:<slug>` or the `redacted` placeholder) on an already
WSDC-crosswalked event are eligible to join -- an unresolved identity or
an uncrosswalked event has no WSDC anchor to join against.
wsdc_placements.csv's 1,551 Lindy rows (of 198,939) are filtered out
before the join; no scraped source in this pipeline could ever reach
them. 373 WSDC keys had more than one placement row (an apparent
double-entry in the registry itself, same result recorded twice,
sometimes 0 points vs the real value) -- resolved by keeping the row with
the higher points value.

**Place-specificity rule, and the edge case it didn't cover.** Todd's
explicit rule ("if wsdc has f and the other source has 11, keep 11") was
implemented directly: a scraped row's own numeric place is never
overwritten, WSDC's value only fills in when the scraped side has none.
Checked against live data before assuming that covered every case: of
60,441 rows where a scraped final matched a WSDC placement by identity,
27,065 were exactly the "WSDC says F, scraped has a number" case (handled
correctly) -- but 3,265 had BOTH sources give a *different* specific
number for the same person/event/division/role (e.g. eepro's Arizona
Dance Classic 2024 NOV leader "cade solberg": eepro says 9th, WSDC says
2nd -- not an off-by-one, a real disagreement, most likely eepro's raw
per-role place field not always matching the actual judged/pointed
result). This wasn't the case Todd's rule addressed, so it wasn't
guessed: asked, and Todd chose to divert these to merge_conflicts.csv
(same treatment as an identity conflict) rather than let either source
silently win -- these rows are dropped from merged_results.csv entirely.
merge_conflicts.csv now carries a `conflict_type` column ("identity" vs
"place") so both conflict shapes share one file without forcing one
schema onto both. **Final live stats**: 410,838 scraped rows -> 550,900
merged rows (140,062 WSDC-only additions), 57,176 true overlap rows,
3,265 place conflicts, 0 identity conflicts (unchanged from [27]).
**How to apply**: "the rule covers the case I described" and "the rule
covers every case" are different claims -- checking the live distribution
of an edge case before shipping surfaced 3,265 rows (5.7% of all overlap)
the stated rule was silent on, which would otherwise have been guessed
one way or the other inside the merge logic instead of surfaced to Todd.

**[29]** 2026-09-14 — **`extract_level()` conflated Jack & Jill with
Strictly/Routine/Battle/Pro-Am/non-WCS-style divisions wherever the text
contained a level keyword -- fixed by porting wcs_elo's own JNJ_MARKERS /
EXCLUSION_TERMS (wcs/config.py) into dancer_identity.py, adapted for this
project's own scope. Found because Todd spotted a single [28] place
conflict (WSDC=1, scoring.dance=10, "Chris On", event 244 "ALS") and
correctly diagnosed it: scoring.dance's "All-Stars/Champions Strictly
final" and "All-Stars Jack&Jill final" are two DIFFERENT competitions at
Rose City Swing that both normalized to division="ALS", so the merge join
(keyed on event+division+role+identity, not place) was matching a real
Jack&Jill result against an unrelated Strictly result for the same
person.** `extract_level` (shared by dancer_identity.py's placement
triangulation AND merge_sources.py's division field / finals-conflict
logic / WSDC-join eligibility) previously returned a WSDC level for ANY
division text containing a level substring, with no check on competition
FORMAT or dance STYLE. Checked the live blast radius before fixing:
25,964 of 303,772 rows then flagged `wsdc_pointed_division=True` (8.5%)
were actually non-Jack&Jill format (23,737 -- Strictly/Routine/Battle/
Switch/Spotlight/Pro-Am) or a non-WCS dance style (2,227 -- Hustle/Salsa/
Bachata/Zouk/etc., scraped from the same eepro/danceconvention event
pages).

**The fix, and why it isn't a blind copy of wcs_elo's lists.** Added
`JNJ_MARKERS` (wcs_elo's exact spelling list, already vetted against real
data there -- that repo's own DECISIONS [37] caught a hyphen/apostrophe
gap that had silently dropped 26K rows) plus one addition verified here:
`"mix & match west coast swing"` -- worlddanceregistry uses this as its
own name for the identical random-partner format at some events (171
rows, structurally identical "- Level - Prelim Round N - Leaders/
Followers" / "- Level - Final" pattern to its "Jack & Jill" rows, checked
before adding). Added `EXCLUSION_TERMS`, adapted from wcs_elo's list with
two DELIBERATE removals -- "sophisticated" and "master" stay OUT of the
exclusion set, because unlike wcs_elo (whose ELO model scopes to the main
skill ladder only), this project's own `LEVEL_KEYWORDS` already treats
Masters/Sophisticated as legitimate WSDC-pointed divisions ([existing
decision], not revisited here) -- and additions found in this project's
own live data: "zouk"/"salsa"/"bachata"/"cha cha" (e.g. "bzdc novice zouk
jack-n-jill", 130 rows -- carries a J&J marker but is the wrong dance)
and "non_wsdc"/"non-wsdc" (danceconvention's own explicit marker that a
division, while genuinely J&J format, isn't WSDC-point-eligible). A
division must now clear BOTH an exclusion-term check (Pro-Am included,
via `PRO_AM_RE` -- see below) AND (for eepro/scoringdance/worlddance
registry) an explicit JNJ_MARKERS match; danceconvention is EXEMPT from
the marker requirement because its own `dc_clean.py` already filters to
`divisionType == RANDOM_PARTNER` (Jack & Jill) upstream, before any row
reaches this file -- verified its 802 marker-less rows are all bare level
words or `wsdc <level>`/`non_wsdc <level>` prefixes, never a competing
format. Also ported wcs_elo's combo-ambiguity rule: a division matching
more than one level keyword (e.g. "Advanced/All-Star") returns None
(unratable mixture) unless it's specifically the All-Star/Champion
equivalence. Also filtered `wsdc_placements.csv` to `dance_style ==
"West Coast Swing"` in both `dancer_identity.py`'s
`build_wsdc_slot_index()` (triangulation) and `merge_sources.py`'s
`load_wsdc_finals_index()` (tiebreak) -- neither had been, so a Lindy
WSDC placement sharing a (division_abbr, role, place) slot with a WCS
scraped final was eligible to contaminate either one.

**Pro-Am regex gap, found the same way -- checking a case, not assuming
the rule was complete.** The obvious `pro[\s-]*am` pattern missed 2,028
rows: eepro phrases some divisions as `"Pro Lead/Am Follow J&J Novice"` /
`"Pro Follow/Am Lead J&J Advanced Finals"`, where "Pro" and "Am" aren't
adjacent. Added `\bpro\b.*\bam\b` alongside it -- checked against every
row it would newly exclude (16 distinct division strings, all confirmed
genuine Pro-Am, no false positives) before shipping.

**Re-ran the full downstream pipeline and verified live**: dancer_identity.py
(16,358 -> 16,512 resolved names, conflicts held flat at 120 -- more
correct matches, not fewer) then merge_sources.py. [28]'s place conflicts
(the metric this whole investigation started from) dropped **3,265 -> 190
(94% reduction)** across the two fixes (3,265 -> 214 from the JNJ_MARKERS/
EXCLUSION_TERMS fix, 214 -> 190 from the Pro-Am regex fix). The [28]
example itself confirmed fixed: "Chris On"'s Strictly final now correctly
shows `division="All-Stars/Champions Strictly final"`,
`wsdc_pointed_division=False`, `result_from_wsdc=False`, while the real
ALS Jack&Jill final matches WSDC exactly (place 1, `result_from_wsdc=True`).
**The residual 190 are a different, genuine phenomenon, not a defect**:
spot-checked several (106 danceconvention, 43 scoring.dance, 38 eepro, 3
worlddanceregistry) and found the SAME identity listed twice on one
platform's own "final" page with two different partners and two different
places (e.g. "Coleen Man," Italian Open 2015 All-Star final, danceconvention:
listed at both 4th with Stanley Seguy and 8th with Nicolas Bourgeais, WSDC
records her true placement as 4th) -- these platforms sometimes publish
Jack & Jill finals at partner-rotation/heat granularity rather than one
aggregate placement per person, so the scraped "place" genuinely isn't
unambiguous for these rows. Correctly diverted to merge_conflicts.csv
rather than guessed, same as [28]'s own design intent.
**How to apply**: a user pointing at ONE flagged row with a specific,
checkable diagnosis ("this is due to mismatching ALS with a Strictly
final") is worth tracing all the way to its shared root cause before
patching just that row -- the same `extract_level()` bug was silently
shaping dancer_identity.py's triangulation and multiple parts of
merge_sources.py, not just the one merge_conflicts.csv line it happened
to surface in. When reusing a proven list from a sibling project (wcs_elo's
JNJ_MARKERS/EXCLUSION_TERMS), check EVERY entry against this project's own
already-established decisions before copying it verbatim -- "sophisticated"
and "master" are exclusion terms THERE because of a scope decision that
does not hold HERE.

**[30]** 2026-09-15 — **`Dumps and Scrapes/` split into two folders,
`Scrapes/` (scraper+cleaner code, and each platform's cleaned output --
`*_results.csv`/`*_event_editions.csv`/etc.) and `Dumps/` (each platform's
raw cached scrape pages, previously nested as `Dumps and Scrapes/<platform>/
raw/`).** Applied identically on both sides of `config.dest_dir()`: the repo
folder (code) and the configured data root (`~/Desktop/Data`, code and data
were already structured as mirrors of each other via the same path
segments). The `raw/` nesting was dropped rather than carried over
(`Dumps/<platform>/*` directly, not `Dumps/<platform>/raw/*`) since the
parent folder name now already says what it is. Updated every
`config.dest_dir("Dumps and Scrapes", ...)` call across all four scrapers'
`*_scrape.py` (CACHE, now `dest_dir("Dumps", platform)`) and `*_clean.py`
(DEST, now `dest_dir("Scrapes", platform)`), plus `worlddanceregistry/
wdr_discover.py`'s `local_cache_candidates()`, and renamed the `DUMPS`
variable to `SCRAPES` in `merge_sources.py`/`dancer_identity.py`/
`event_crosswalk.py` (all three only ever read cleaned output through it,
so `DUMPS` was already a misleading name for that variable even before this
move). Verified live: re-ran `merge_sources.py` end to end post-move,
identical output to the pre-move run (553,803 merged rows, 190 conflicts --
no path silently fell through to a missing/empty directory).

**[31]** 2026-09-15 — **[30] was wrong, corrected same-day: `Scrapes/` and
`Dumps/` (data-root side only) are merged back into one folder,
`raw/scrapes/<platform>`, holding BOTH the raw cache and the cleaned
output together again; `raw/dumps/` is a new, currently-empty sibling
reserved for future use.** Todd's explicit correction ("Let's try that
again") after seeing [30]'s split -- confirmed via `AskUserQuestion` that
this lives directly under the existing data root (`~/Desktop/Data/raw/
scrapes/`, `~/Desktop/Data/raw/dumps/`), not inside a literal new nested
`data/` folder, and that `Crosswalks/`/`Modelling/` stay where they are as
siblings of `raw/`. **This move applies ONLY to the data root -- the
repo's own `Scrapes/` code folder (the scraper/cleaner .py scripts) is
untouched**, since [30]'s folder-name choice for the code side was never
in question, only the data-side split it produced. Every platform's
`CACHE` and `DEST` now resolve to the SAME directory
(`config.dest_dir("raw", "scrapes", platform)`) -- moved `Dumps/<platform>`
onto `raw/scrapes/<platform>` first (as one directory rename, since
`wsdc`'s 27,821 files would blow an `mv glob/*` argument list), then
merged each platform's handful of `Scrapes/<platform>` cleaned-CSV files
into it. `SCRAPES` (the variable name in `merge_sources.py`/
`dancer_identity.py`/`event_crosswalk.py`, kept from [30] since it still
accurately names what the folder holds) now points at
`os.path.join(DATA_ROOT, "raw", "scrapes")`. Verified live: per-platform
file counts after the merge matched raw-count + cleaned-count exactly
(e.g. wsdc 27,821 + 4 = 27,825) with zero loss, and `merge_sources.py`
re-run end to end produced byte-identical stats to both [30]'s run and the
original pre-[30] run (553,803 merged rows, 190 conflicts).
**How to apply**: when a reorg request names a path with ambiguous
anchoring (here, whether "data/raw/scrapes/" meant a literal new "data"
folder or just prose describing "inside the data folder"), asking ONE
concrete question with both full resulting path trees shown is cheaper
than guessing and redoing a multi-thousand-file move a third time.

**[32]** 2026-09-15 — **`eepro_clean.py` silently dropped 1,043 division
tables (151 cached pages, mostly 2019-2023 prelims/semis) because eepro
renders a second, undocumented page template whose division headers don't
match the parser's regex -- found by Todd feeding in a third-party eepro
CSV export and asking for a comprehensiveness check, then asking "is this
a pattern we missed, or are you just going to use the dump's URLs?"
before agreeing to a fix.** Traced rather than patched blind: every one of
the pages the external dump had that we didn't was ALREADY in our own raw
HTML cache (0 missing fetches) -- the gap was 100% in cleaning, not
scraping. Root cause: `parse_tables()`'s division-header regex expects
`"<division> - N competed"` (or `"Division: <division>"`); pages titled
"Event Express Pro Print Prelims Interface" / "Event Express Pro Floor
Interface" instead render `"<division> Prelims<br>When marks are tied,
lowest sum used as tiebreaker..."` -- no count, no colon -- so neither
pattern matched and the chunk hit `else: continue`, which (unlike the
`rej` Counter paths a few lines later) logs NOTHING to
eepro_rejections.csv, making the loss invisible to normal monitoring.
Fixed with one additional `elif` matching any header ending in Prelims/
Finals/Semis/Quarters, verified safe against the ENTIRE cache first (not
just the pages the dump happened to flag): 1,043 currently-dropped chunks
end in one of those four words, only 10 didn't ("... Quarters" -- already
covered by the same fix), and zero already-working standard-template
pages have a colspan chunk that would newly, wrongly match this pattern.
Re-ran the full downstream pipeline: eepro_results.csv 106,540 -> 137,056
rows (162 event editions, was 164 raw `event` field values pre-fix --
comparable), event_crosswalk.py unchanged at 600/664 (no new events, just
previously-missing rounds of already-matched ones), dancer_identity.py
16,512 -> 16,808 resolved names (conflicts flat at 120), merge_sources.py
553,803 -> 589,199 merged rows (conflicts flat at 190 -- the new rows are
almost all prelims, which never join against WSDC's finals-only
placements anyway). Comprehensiveness check against the donated dump
after the fix: 0 pages remaining only-in-dump (was 144), 72 pages only
we have (recency + a few 2018 finals the dump lacks) -- full closure, and
the dump was never actually ingested into the pipeline at all, only used
as a diagnostic to find the real bug.

**Also found and fixed while re-running clean.py post-[31]: every
`*_clean.py`'s `CACHE = os.path.join(DEST, "raw")` was still pointing at
a nested `raw/` subfolder that [31] flattened away, and eepro_clean.py's
own file-listing filter (`not f.endswith("_index.html")`, a negative-only
filter) would have started trying to parse its own output CSVs and
`.DS_Store` as scrape pages now that CACHE and DEST are the same
directory.** Neither bug had been exercised yet -- [31] never re-ran any
`*_clean.py` after the move, so this sat latent. Fixed all five
`*_clean.py` files' CACHE to just `= DEST`, and eepro_clean.py's filter to
a positive `f.endswith(".html")` check (danceconvention/scoringdance/
worlddanceregistry/wsdc's filters were already strict positive patterns --
`^\d+\.json$` / `^\d+_\d+\.html$` -- so only eepro's needed it). Verified
all five CACHE paths resolve and list the expected file counts.
**How to apply**: after a path/folder restructure, a script that runs
clean without error is not evidence the restructure was safe for it --
only actually re-running it is. Verify by execution, not by grep.

**[33]** 2026-09-15 — **Built `Analysis/coverage_audit.py`, the
generalized/reusable version of the check that found [32]'s eepro gap:
for every cached raw page/event across all four scraped platforms,
compare a platform-specific "real content" signal against how many rows
it actually produced in that platform's cleaned CSV, and flag substantial
content with zero output.** Deliberately built each platform's content
signal from that platform's own documented payload shape (division-header
chunks for eepro, RANDOM_PARTNER ranking entries for danceconvention,
`<tr>` count for scoring.dance, named data rows for worlddanceregistry)
rather than a generic size/byte heuristic -- the point is to catch a
parser failing to recognize something it should, not just measure file
size. **Result: all four platforms are clean.** eepro: zero unrecognized
division-header patterns anywhere in the cache (confirms [32]'s fix was
complete, not just enough to close the specific pages a third-party dump
happened to reveal). danceconvention: zero. worlddanceregistry: zero (its
133 "row with no usable placement" rejections, spot-checked, are
legitimate -- novelty/off-format prelim rounds like "Krazy Canuck
Challenge" and "NON WSDC ... Lumbar Jack/Jill" that genuinely publish no
numeric placement, correctly excluded rather than guessed). scoring.dance
initially showed 257 zero-output pages with real content -- but ALL 257
belong to events with zero output ANYWHERE (Bachata, Zouk, Ceroc, SILC
festivals: "Ceroc Champs 2025," "Bachata Sensual Congress Germany," etc.)
-- exactly `sd_clean.py`'s deliberate non-WCS filter (WSDC-link density
< 10%) working as designed, not a parsing gap. Folded that
event-has-output-elsewhere check into the audit itself so future runs
don't re-surface this same false-positive class.
**How to apply**: keep `coverage_audit.py` in the loop after any
`*_clean.py` change -- it is the direct, no-external-dump-needed
generalization of the diagnostic that found [32], and re-running it costs
seconds against the full cache.

**[34]** 2026-09-15 — **Masters and Sophisticated are NOT WSDC-pointed
divisions -- corrected directly by Todd, overriding an earlier wrong
assumption baked into this pipeline since its first division-parsing
code.** WSDC's own point ladder has exactly six divisions: Newcomer,
Novice, Intermediate, Advanced, All-Star, Champion. Masters and
Sophisticated are real, WSDC-tracked divisions -- they carry their own
`division_abbr` (MSTR/SPH) in wsdc_placements.csv with real nonzero
`points` values, similar in magnitude to the six pointed divisions (avg
~3.3-3.6, same as ADV/ALS/CHMP) -- but per Todd, that recorded number does
not count toward the point ladder. This surfaced while investigating [33]
follow-on work: `dancer_identity.py`'s `LEVEL_KEYWORDS` had included
`("sophisticated", "SPH")` and `("master", "MSTR")` since [before this
log started], and [29]'s EXCLUSION_TERMS writeup explicitly reasoned
"this project's own LEVEL_KEYWORDS... already treats Masters (MSTR) and
Sophisticated (SPH) as legitimate WSDC-pointed divisions... excluding
them here would silently contradict that existing decision" -- an
assumption that was simply never confirmed with Todd and turned out
wrong. wcs_elo's own EXCLUSION_TERMS (the list [29] adapted) had "master"/
"sophisticated" in it from the start; [29] diverged from the source list
on a guess instead of asking.

**Fixed**: removed `master`/`sophisticated` from `LEVEL_KEYWORDS`, added
them to `EXCLUSION_TERMS` instead -- they're now treated exactly like
Strictly/Routine/Pro-Am: real divisions, kept as scraped-only rows with
raw division text, `wsdc_pointed_division=False`, never WSDC-joined. Also
fixed `merge_sources.py`'s `merge_wsdc_source()`, which had hardcoded
`wsdc_pointed_division: True` for every brand-new WSDC-only row regardless
of division -- added `WSDC_POINTED_DIVISIONS = {NEW, NOV, INT, ADV, ALS,
CHMP}` and made new-row construction pointed-aware: pointed divisions keep
the WSDC abbreviation in `division` (matching scraped-side convention),
non-pointed ones (MSTR/SPH, and also INV/JRS/PRO/TCH -- Invitational/
Juniors/Professional/Teacher, the same `division_abbr` family, also
present in wsdc_placements.csv and never previously accounted for) now
show the descriptive `division_name` ("Masters," "Sophisticated," ...)
instead of a bare code, same convention as every other non-pointed
division elsewhere in the schema. A structural side effect, not a bug:
Masters/Sophisticated results can no longer cross-source-join against
WSDC at all (the join key now compares raw scraped text against WSDC's
short code, which will never match) -- same behavior every other
non-pointed division already has, not a new gap.

**Re-ran the full pipeline and verified live**: `dancer_identity.py`
16,808 -> 16,758 resolved names, conflicts DROPPED 120 -> 107 (Masters/
Sophisticated no longer share triangulation slot space with genuinely
pointed divisions, removing a contamination source analogous to [28]'s
Strictly/J&J conflation). `merge_sources.py` 589,199 -> 597,030 merged
rows (150,796 WSDC-only additions, up from 142,965 -- Masters/
Sophisticated WSDC placements that used to get wrongly "consumed" by a
join now correctly surface as their own rows), overlap rows 53,926 ->
46,117 (Masters/Sophisticated no longer counted as false overlaps), place
conflicts 190 -> 168 (same effect on the [28] mechanism). Spot-checked
both a scraped Masters row and a brand-new WSDC-only Masters row: both
show `wsdc_pointed_division=False` with the expected division text
("Jack & Jill CTST Masters Finals" scraped-side, "Masters" WSDC-only-side).
**How to apply**: a domain-specific classification decision (which WSDC
divisions are pointed) is not something to infer from a sibling project's
code and then reason backward to "must have been an intentional scope
choice" -- when [29] noticed wcs_elo's list disagreed with this project's
own LEVEL_KEYWORDS, that disagreement itself was the signal to ask, not
to pick a side and document a justification for it.

**[35]** 2026-09-15 — **Page-template census, applied deliberately to
danceconvention/scoring.dance/worlddanceregistry (the third audit
approach discussed with Todd, after [32]/[33]): found and fixed one real
bug in scoring.dance, confirmed worlddanceregistry's undocumented payload
fields are redundant/out-of-scope rather than lost data, and confirmed
danceconvention's non-RANDOM_PARTNER divisionType handling (already
investigated during [33]'s roster-recall work) needs no further action.**

**scoring.dance: real bug, fixed.** `sd_clean.py`'s title regex
`<title>([^<]*?) results - ([^<]+)</title>` requires no literal "<"
between the tags -- but "Junior Jack&Jill (<18y)" (and similar Junior
division names) contain an unescaped "<" in the raw HTML, so the pattern
never matched. 14 pages, 8 real events, were rejected ("no parseable
title") and contributed ZERO rows -- not because Junior divisions are out
of scope (they correctly are, via `EXCLUSION_TERMS`'s "junior"), but
because the title-parsing stage rejected them before division-level
scoping ever ran, discarding real competitor names and judge marks along
with the (correctly-excludable) division label. Fixed by switching to
`.*?` (which still stops at the first `</title>`, just doesn't refuse to
cross a literal "<"). Rows kept: 167,329 -> 167,478; the "no parseable
title" rejection reason is now empty.

**worlddanceregistry: no bug, documentation gap only.** Census of every
cell `t` (type) code across the full cache turned up four undocumented
codes beyond the six `wdr_clean.py`'s docstring listed (2/3/4/5/6/9): 7
"Scores Sum" and 8 "Average" (pure rollups of the type-9 judge marks
already captured -- redundant), 11 "Medal" (Gold/Silver/Bronze, only on
already-out-of-scope Pro-Am Strictly rounds), and 12 (11,354 occurrences
-- a per-opponent pairwise comparison grid, header like "1--1"/"1--2",
appearing even on WSDC-pointed finals rounds). Checked whether any of
these carry information NOT already captured via type 5 (name)/6 (place)/
9 (judge marks)/2 (callback)/3 (rank) -- none do; type 12's pairwise grid
is genuinely finer-grained scoring detail than any of the four sources'
schemas capture, not a gap specific to this source. Also re-verified,
directly against the full WDR division census, that every division
currently classified `wsdc_pointed_division=True` is genuinely WCS Jack &
Jill (no Balboa/Blues/Lindy Hop/Boogie Woogie/Rockabilly Jive/Solo Jazz/
Country 2-Step contamination slipping through the JNJ_MARKERS/
EXCLUSION_TERMS combo) -- confirms [32]'s marker-requirement design
generalizes correctly to a fourth source's own "Mix & Match <style>"
naming convention without needing a style-specific filter the way
scoring.dance needed its own WSDC-link-density check. Docstring updated
to record the four extra codes and why they're deliberately unextracted,
so a future reader doesn't have to re-derive this.

**danceconvention: already settled during [33]'s investigation** (its own
divisionType census -- RANDOM_PARTNER handled, RANDOM_COUPLE/OPEN_COUPLE/
PROAM_*/SWITCH_JNJ/TEAM/PERM_COUPLE out of scope by design, tiny
rejection counts) -- no new findings, not repeated here.

Re-ran the full downstream pipeline after the scoring.dance fix: dancer_
identity.py unchanged (16,758 resolved, 107 conflicts -- the 149 new rows
are all Junior, correctly out of scope), merge_sources.py 597,030 ->
597,226 merged rows.
**How to apply**: a page-template census is worth running per-source even
after [32]/[33] came back clean elsewhere -- each source's own payload
shape (HTML title regex, JSON cell type codes, divisionType enum) hides a
different class of edge case, and "the pipeline currently produces
plausible output" was already true for scoring.dance's 14 silently-empty
pages before this census ran.

**[36]** 2026-09-15 — **Silent-drop audit (the fourth approach discussed
with Todd): read every `continue`/`return` in all five `*_clean.py` files
and checked whether it logs to that source's own `rej` Counter. Found and
fixed seven blind spots across four files -- all pure visibility
additions (none changed a single accepted output row), because the goal
is catching the NEXT [32]-style gap early, not re-litigating this one.**

- **eepro_clean.py**: `parse_tables()`'s residual `else: continue` (any
  division header matching none of the three known patterns) had zero
  trace even after [32]'s fix -- the exact blind spot that let 1,043
  tables hide for as long as they did was still structurally invisible
  for any FUTURE unrecognized template. Threaded `event`/`rej` into the
  generator so it logs `"unrecognized division header"` now. Also found
  two silent row-level drops in `main()`'s inner loop (`len(cells) <
  name_idx + 2` and a blank/stray name cell) that were bundled into one
  unlogged `continue` -- split and logged separately.
- **dc_clean.py**: the `divisionType != RANDOM_PARTNER` scope exclusion
  (confirmed correct in [33]/[35]) still logged nothing -- fine while
  every divisionType value in the cache is already vetted, but a brand
  new value from a future scrape would have been invisible. Now logged
  as `"out of scope: divisionType=<value>"` per type.
- **sd_clean.py**: `parse_table()`'s `if not names: continue` (a row
  with no usable competitor-name cell) and `main()`'s `if not tbody_m:
  continue` (a table block with a `<thead>` but no `<tbody>`) were both
  silent. Threaded `event`/`division`/`rej` into `parse_table()` (same
  pattern `wdr_clean.py`'s `normalize_round()` already used). Found 2
  real occurrences once visible (Global Grand Prix 2022 and Warsaw
  Halloween Swing 2023, both "Jack&Jill Novice prelim") -- negligible
  scale, not chased further, but no longer invisible either.
- **wsdc_clean.py**: had NO rejection-tracking infrastructure at all --
  the only cleaner without one, despite WSDC being this pipeline's
  source of truth. Its one `continue` (a dancer's `placements[style]`
  value not being a dict) has fired 0 times across all 27,820 cached
  records, so this was pure insurance, not a live bug -- but added a full
  `wsdc_rejections.csv` (Counter, write, docstring, final print) matching
  every other source's pattern, so it's no longer the one exception.
- **worlddanceregistry**: re-confirmed clean (every `continue` in
  `normalize_round()` already logs; the one silent `continue` found,
  inside the type-9 judge-mark cell loop, is normal per-cell control
  flow -- a blank mark for one judge, not a dropped row -- correctly left
  unlogged).

Re-ran all four changed cleaners: eepro 137,056, danceconvention 63,789,
scoring.dance 167,478, and wsdc_placements.csv 198,939 rows -- all
byte-identical to their pre-audit counts, confirming these were pure
visibility additions. Downstream pipeline not re-run since no cleaner's
input to it changed.
**How to apply**: "the rejections file has entries" is not the same
claim as "every drop reaches the rejections file" -- [32] happened
specifically because a `continue` with no counter is invisible to even a
careful read of the rejections output, so the only way to find the next
one is to read the SOURCE for uncounted `continue`/`return` statements
directly, the way this entry did, not to trust that a clean-looking
rejections.csv means nothing is missing.

**[37]** 2026-09-15 — **`wsdc_pointed_division` renamed to
`wsdc_pointed_competition` and redefined: no longer decided by scraped
division TEXT matching, but by CONFIRMED WSDC placement evidence at the
competition level, group-inherited to every record in that competition.**

Prompted by Todd's "big picture" framing of where event/competition
splitting should happen (the crosswalk, not per-source heuristics) and a
direct follow-up question that surfaced a real gap: scoring.dance hosts
Bachata/Zouk events with their own "Novice Jack&Jill" divisions using the
exact same level-naming convention as WCS, with ZERO WSDC linkage --
verified directly against the raw cache (15 such divisions inside
currently-excluded events, 0/116, 0/64, 0/58, ... WSDC-linked rows across
every one of them). Text matching (JNJ_MARKERS + LEVEL_KEYWORDS) cannot
tell these apart from genuine WCS division text alone -- scoring.dance's
own event-level WSDC-link-density filter was the only thing preventing
this from reaching `wsdc_pointed_division=True`, meaning removing that
filter (as briefly considered for the "capture everything, filter
downstream" proposal) would have reintroduced exactly the contamination
[35]/[36]'s work was protecting against, just one level up.

Todd's fix, stated plainly: "wsdc_pointed_division should be purely
determined by there being points assigned from wsdc" -- confirmed via a
follow-up that this means COMPETITION-level, not row-level: if WSDC has a
confirmed placement for ANYONE in "Advanced Jack and Jill, MADjam, 2025,"
EVERY record from that competition is `wsdc_pointed_competition=True`,
including a prelim entrant who never finaled (no WSDC placement of their
own) and a finalist whose identity never resolved (no wscid to look up in
the first place) -- the competition's pointedness doesn't depend on any
one person's individual match outcome.

**Implementation** (`merge_sources.py`): the old per-row `bool(level)`
signal is renamed `looks_pointed` and now used ONLY as an intermediate
candidate signal gating which rows attempt the WSDC join (unchanged
behavior there). A new final pass, run after `merge_wsdc_source()` so it
sees every row including brand-new WSDC-only ones, builds
`pointed_competitions` -- every (wsdc_event_id, wsdc_event_date,
division_abbr) triple with at least one WCS placement in
`WSDC_POINTED_DIVISIONS` anywhere in `wsdc_index` -- and stamps
`wsdc_pointed_competition = (wsdc_event_id, wsdc_event_date, division) in
pointed_competitions` on every row. An uncrosswalked event has blank
wsdc_event_id/date, which can never appear in `pointed_competitions`
(always built from real WSDC keys), so this same mechanism transparently
subsumes "must have crosswalk-matched" without a separate explicit gate.

**Verified live**: 403,171 of 597,226 merged rows are
`wsdc_pointed_competition=True`, across 10,475 confirmed competitions.
Spot-checked all four cases directly: a prelim row with no WSDC backing
of its own correctly inherits True from its competition; an unresolved
`n:<slug>` identity correctly inherits True the same way; all 14,326
unmatched-event rows correctly read False; all 35,048 Masters-division
rows correctly read False (division text alone can never put a row in
`pointed_competitions`, confirming [34] still holds under the new rule).
**How to apply**: "the text looks like X" and "X is confirmed" are
different claims with different failure modes -- text matching degrades
gracefully wrong (a plausible-looking division that isn't actually
pointed) exactly where two dance styles share vocabulary, which is
precisely where [35] found scoring.dance needed a non-text signal
already. When a column name doesn't say which claim it's making, that
ambiguity is worth surfacing before building more on top of it, not
after -- this fix was one rename and one late pass because it was caught
during a design conversation, not after the false-positive shipped.

**[38]** 2026-09-15 — **Capture-everything plan implemented: `sd_clean.py`
and `dc_clean.py` no longer filter by dance style / divisionType at all --
every event and every competition is kept, and scoping to WCS/pointed
happens only downstream (crosswalk + [37]'s `wsdc_pointed_competition`).**
Reopened after [37] neutralized the original blocker: scoring.dance's
event-level WSDC-link-density filter was the ONLY thing standing between
non-WCS "Jack&Jill"-labeled divisions (Bachata/Zouk festivals use the same
format and level names) and a false pointed classification -- with
`wsdc_pointed_competition` now requiring actual confirmed WSDC evidence
rather than division text, that filter's job is already covered
downstream, on stronger evidence than a link-density heuristic ever had.

**sd_clean.py**: removed the `WCS_LINK_DENSITY_MIN` event-level filter
entirely (previously dropped an event if <10% of its rows linked a WSDC
id). Rows kept: 167,478 -> 173,527 (+6,049, exactly the previously-
excluded count); event editions: 264 -> 309 (+45).

**dc_clean.py**: removed the `divisionType == RANDOM_PARTNER` filter and
generalized the row-construction algorithm to handle every divisionType
(OPEN_COUPLE/Strictly, PROAM_*, RANDOM_COUPLE, PERM_COUPLE, SWITCH_JNJ,
TEAM) uniformly, rather than adding type-specific parsing. Investigated
the raw JSON first rather than guessing: every non-RANDOM_PARTNER type
shares RANDOM_PARTNER's exact `rounds`/`rankings` shape, differing only in
whether `partnerName` is present per entry (fixed-couple formats carry it
on nearly every round, not just the final; role census confirmed
`competitorRole` never mixes within a round except in 7 of 1,106 rounds,
all Pro-Am). New rule: an entry newly introduced at its own round becomes
a "couple" row when partnered, individual otherwise; an entry merely
carried forward into a later cumulative round is always individual --
generalizing RANDOM_PARTNER's own hardcoded round-0-only special case
instead of special-casing each new divisionType separately.

**Bug found and fixed during verification, not after shipping**: the
first version of the generalized algorithm dropped the "mirror entry"
step OLD code had (splitting a partnered entry into TWO standing tuples,
one per role, at recording time) -- without it, a partnered entry only
carried ITS OWN name forward into later cumulative rounds, silently
losing the partner's row there. Caught by writing a direct old-vs-new
comparison against the full cache BEFORE trusting the refactor (not just
checking the total looked plausible): RANDOM_PARTNER's own row count came
out 53,104 against an expected 63,789 -- a real 10,685-row regression,
affecting 760 of 906 RANDOM_PARTNER contests. Root-caused, fixed (mirror
entry restored, generalized to fire on ANY partnered entry, not just
round 0), and re-verified byte-for-byte against `process_contest()`
itself (not a reimplementation): RANDOM_PARTNER-only output now reproduces
the exact pre-refactor baseline, 63,789 rows, zero contest-level mismatches.
Total dc_results.csv: 63,789 -> 82,494 rows; event editions: 231 -> 232.

**Re-ran the full downstream pipeline and verified live.** `event_
crosswalk.py`: total attempted grew 664 -> 710 (+46: danceconvention +1,
scoring.dance +45, matching the previously-deleted-at-clean-time events
now correctly flowing through), matched 600 -> 601, UNMATCHED 64 -> 109
(+45) -- this is the exact behavior Todd originally expected and asked
about when the plan was only discussed, not yet implemented: previously-
invisible non-WCS events now correctly surface as unmatched rather than
vanishing before the crosswalk ever saw them, available for the "future
analytical value" Todd named as the reason for wanting this in the first
place. `dancer_identity.py`: 16,758 -> 16,794 resolved names, conflicts
flat at 107. `merge_sources.py`: 597,226 -> 631,043 merged rows, place
conflicts 168 -> 177 (minor, expected from more complete data surfacing a
few more genuine WSDC-vs-scraped numeric disagreements) -- and critically,
**`wsdc_pointed_competition`'s confirmed-pointed-competition count held
EXACTLY at 10,475**, unchanged from before this entire change, despite
raw capture nearly doubling for danceconvention and growing 3.6% for
scoring.dance. Spot-checked directly against the 15 confirmed-pure-
non-WCS events from [37]'s investigation (Ceroc Champs, Bachata Sensual
Congress Germany, Zouk 1st German Open, ...): 3,498 rows now present in
merged_results.csv, 0 with `wsdc_pointed_competition=True`.
**How to apply**: when a refactor generalizes existing logic rather than
adding a parallel path, verify it against the OLD logic's own output on
the SAME input before trusting a plausible-looking total -- "82,494 total
rows, up from 67,614" looked like a clean, explainable delta and was
almost shipped as one; only a direct byte-for-byte comparison against the
untouched code path caught that the increase was hiding a 10,685-row
regression underneath it.

**[39]** 2026-09-15 — **`merged_results.csv` (one file) replaced with
FIVE outputs, split by what's actually confirmed about each competition
rather than merged into one table with boolean flags -- Todd's redesign.**

`wsdc_event_pointed_leveled_competitions.csv` (WSDC-matched event, WSDC
has a confirmed placement, division is one of the six point-ladder
levels), `wsdc_event_pointed_other_competitions.csv` (same, but Masters/
Sophisticated/Invitational/Juniors/Professional/Teacher), `wsdc_event_
other_competitions.csv` (WSDC-matched event, but no WSDC placement
evidence for THIS competition -- Strictly, Routine, Pro-Am, ...),
`non_wsdc_event_competitions.csv` (the event itself never crosswalk-
matched at all), `merge_conflicts.csv` (unchanged name, now the only
place ANY of the five outputs write disagreements to). All four
competition files share an identical column schema -- no column encodes
which file a row came from, only the filename does. Confirmed with Todd
directly which two of the five get WSDC-merge treatment (5th-source join,
place-preference, points, and the ability to produce a conflict): BOTH
pointed_leveled AND pointed_other, sharing the one conflicts file --
only wsdc_event_other and non_wsdc_event skip merging and conflict
detection entirely, rows kept as-is even when two sources disagree.

**This reopened part of [34].** Making pointed_other real required
Masters/Sophisticated to be WSDC-join-ELIGIBLE again (division text must
normalize to "MSTR"/"SPH" to attempt the join, exactly like the six
ladder levels) -- so `master`/`sophisticated` moved back from
`EXCLUSION_TERMS` into `LEVEL_KEYWORDS` in dancer_identity.py, reversing
[34]'s CODE change. [34]'s INTENT (Masters/Sophisticated don't count
toward the point ladder) is fully preserved, just relocated: recognition
(does this text match a real WSDC division) and pointedness (does that
division sit on the ladder) are now two separate questions --
`WSDC_RECOGNIZED_DIVISIONS` (recognition, dancer_identity.py) vs
`WSDC_POINTED_DIVISIONS` (ladder membership, merge_sources.py) -- where
[34] had conflated them into one LEVEL_KEYWORDS decision. Side effect,
correctly re-enabled rather than a regression: dancer_identity.py's
placement triangulation now also matches Masters/Sophisticated finalists
again (it stopped when [34] excluded them from LEVEL_KEYWORDS), part of
why conflicts grew 107 -> 120 on the dancer_aliases side.

**Slot-conflict detection (identity AND place) is now restricted to
`WSDC_RECOGNIZED_DIVISIONS`** -- previously any final-round slot with
disagreeing sources could reach `finals_by_slot`/merge_conflicts.csv
regardless of division; a Strictly final with two sources disagreeing is
now never even checked, both rows flow through untouched into whichever
of the two non-merging outputs applies.

**Which of the five files a competition lands in is computed exactly
like [37]'s `wsdc_pointed_competition` was** -- from `wsdc_index`
directly (a `wsdc_competition_kind` map: every (wsdc_event_id,
wsdc_event_date, division_abbr) WSDC has ANY real placement for, tagged
"leveled" or "other"), not from any individual row's own join outcome,
so a prelim row or an unresolved identity still lands in the correct
pointed_* file by way of any other record in the same competition. An
uncrosswalked event (blank wsdc_event_id) can never be a hit in that map,
so non_wsdc_event_competitions.csv falls out of the same mechanism
without a separate check.

**Verified live, full pipeline re-run.** `dancer_identity.py`: 16,794 ->
16,844 resolved names (Masters/Sophisticated triangulation restored),
conflicts 107 -> 120. `merge_sources.py`: 623,204 total rows, routed
403,501 leveled / 54,922 other-pointed / 143,003 wsdc-event-other /
21,778 non-wsdc-event (sums exactly); conflicts 177 -> 203 (now spanning
both pointed outputs -- spot-checked merge_conflicts.csv directly:
division counts include ALS/ADV/CHMP/NOV/INT/NEW (leveled) alongside
MSTR/SPH (other), same file). Spot-checked schema identical across all
four competition files; a Masters overlap row correctly shows
`division="MSTR"` (not raw text) with `result_from_wsdc=True` in
pointed_other; a Strictly row at a WSDC-matched event correctly lands in
wsdc_event_other with `result_from_wsdc=False`; zero `result_from_wsdc=
True` rows leak into wsdc_event_other or non_wsdc_event (checked
directly, both 0). Deleted the now-superseded `merged_results.csv` and
updated `Analysis/todds_scratch.ipynb` (which read it directly) to load
and concatenate all four competition files instead, tagging each row
with a `competition_bucket` column -- re-executed, identical chart output
to before (event-instance-level counts are unaffected by this change).
**How to apply**: reversing part of an earlier decision's CODE is not the
same as reversing its INTENT -- [34]'s "Masters/Sophisticated aren't
pointed" stays true here, it just now lives in a different mechanism
(bucket routing) than the one [34] originally used (LEVEL_KEYWORDS
exclusion), because the new design needed a question LEVEL_KEYWORDS
alone couldn't answer: not just "is this text a real WSDC division" but
"is it specifically a laddered one."

**[40]** 2026-09-15 — **`division` shows WSDC's own full name ("Advanced,"
"Masters," ...) instead of the internal abbreviation, in all five [39]
outputs.** `load_division_names()` reads `division_abbr -> division_name`
straight from wsdc_placements.csv (each abbreviation maps to exactly one
name in the live data, e.g. ADV -> "Advanced," verified before relying on
it) and the translation is applied ONLY at write time, inside `write_csv`
-- every join key, slot key and routing decision earlier in `main()`
still compares on the abbreviation, so translating any sooner would have
broken the WSDC join, the identity/place-conflict slot keys, and the
leveled/other/wsdc-event-other/non-wsdc routing itself. A raw,
unrecognized division string (Strictly, Routine, "Classic," ...) isn't a
key in `division_names` and passes through unchanged. Applied uniformly
to `division` wherever it appears, including merge_conflicts.csv, not
just the four competition files. Verified live: identical row/routing
counts to [39] (623,204 rows, same 403,501/54,922/143,003/21,778 split --
pure output formatting, no logic change), leveled file's divisions are
now exactly {Advanced, All-Stars, Champions, Intermediate, Newcomer,
Novice}, other-pointed's are {Invitational, Juniors, Masters,
Professional, Sophisticated, Teacher}, and a sampled wsdc_event_other row
still shows an untouched raw division ("Classic").

**[41]** 2026-09-15 — **Two bugs fixed in `Scrapes/scoringdance/sd_clean.py`
for non-final (prelim/semi/quarter) rows: `place` was sometimes actually
the "Sum of marks" judge total, and `role` was blank far more often than
necessary.** Both found by Todd on one real row (Billie Nell, BTO Open
2025, Novice, semi: `role` NaN, `place` 40 -- her actual semi placement
was 3rd). **Bug A (place)**: `parse_table()`'s placement detector (`if
re.search(r"<b>", cell) and ordinal_to_int(text) is not None`) doesn't
check `is_final`, and `ordinal_to_int()`'s regex makes the "1st"/"2nd"
suffix optional, so it also matches a bare number -- confirmed live, the
Sum-of-marks cell on a prelim/semi table is `<td...><b>40</b></td>`,
bolded, no suffix, silently overwriting the correct row-order fallback.
Fixed by gating the whole `<b>`-cell placement check on `is_final`; only
finals actually have a genuine ordinal placement cell (confirmed: no Sum
column on final tables at all, and their placement cell is always a real
"1st"/"2nd"/... in `<b>`), so prelim/semi rows now always get `place =
rownum`, as the module docstring already claimed they should. **Bug
(role)**: confirmed again live (fetching `181_index.html` and both
`<table>` blocks of `181_3427.html`) that a J&J prelim/semi round's two
per-role `<table>` blocks genuinely carry no distinguishing label
anywhere -- not in either `<thead>`, not in the page heading, not in the
event index page's round links -- so `extract_role(division)`'s
text-match (the only thing feeding role before this fix) was structurally
unable to resolve these rows; only the division's own text ("leader"/
"follower" literally in it) ever worked, which prelim/semi J&J division
text never contains. Fixed with a new `resolve_roles()` pass in
`sd_clean.py`, run once per full corpus after all pages are parsed: build
`(event, division-root)` -> `{leader wsdc_ids}` / `{follower wsdc_ids}`
from FINAL rows (finals already carry real role via couple-position, per
`sd_slots()`'s existing `split_couple` logic), then for each `(event,
division-root, table_index)` group of non-final rows, check whether any
wsdc_id in that group also appears on one side of that same event+
division's final -- whichever side matches, tag the whole table (the
split is one table = one role, consistently). A tied/ambiguous group
(overlaps both sides -- 418 groups, 420 rows, mostly distinct
same-named-root divisions across different years/brackets colliding) is
left unresolved and logged to `sd_rejections.csv` rather than guessed.
`sd_results.csv` gained a `role` column; `merge_sources.py`'s `sd_slots()`
now prefers it (`row.get("role") or extract_role(division)`) -- a
backward-compatible fallback, so eepro/danceconvention/worlddanceregistry
are untouched. Verified live: Billie Nell's exact row now reads `role=
leader, place=3` all the way through to
`wsdc_event_pointed_leveled_competitions.csv`. Corpus-wide: 148,940
non-final rows, 110,787 (74.4%) now get a resolved role (up from
effectively 0 before, since prelim/semi division text essentially never
says "leader"/"follower"); the remaining 38,153 stay blank -- same as
before, not a regression -- because nobody from that table's competitors
reached a final to cross-reference against (36,912 of those rows have no
wsdc_id captured at all on the page itself, the hard floor on this
technique). Re-ran the full pipeline end to end: event_crosswalk (601/710
matched, unchanged), dancer_identity (16,844 resolved names, unchanged),
merge_sources (623,204 total rows, identical 403,501/54,922/143,003/
21,778 routing split and 203 conflicts to [39]/[40] -- role/place content
changed, bucket routing did not, as expected since `merge_wsdc_source`'s
WSDC-join eligibility is `round == "final"` only, never touching
non-final rows). **How to apply**: when a per-source cleaner can't read a
fact directly off one page, check whether the SAME source's own data
elsewhere (here: that source's final round for the same event+division)
already encodes the fact unambiguously before reaching for a heavier
cross-source solution -- kept the fix entirely inside `sd_clean.py`
(Todd's stated preference) rather than pulling WSDC or another source in
to resolve scoring.dance's own role ambiguity.

**[42]** 2026-09-15 — **Split the coalesced `division` output column into
two: `raw_division` (always the untouched, as-scraped text) and
`wsdc_division` (WSDC's own recognized division name only, blank
otherwise), across all five `Modelling/merge_sources.py` outputs.**
Previously `division` was `level if level else row.get("division", "")` --
a single field that silently switched meaning row to row (a normalized
WSDC name for recognized divisions, raw scraped text otherwise), losing
the original text entirely whenever a division WAS recognized. Todd asked
for both to always be available. Implementation: the internal dict key
`division` still holds only the WSDC-recognized abbreviation (now `level
or ""` instead of falling back to raw text -- verified this changes
nothing downstream, since every consumer of `r["division"]` either
already gated on `is_recognized`/membership in `WSDC_RECOGNIZED_DIVISIONS`
first, or only ever ran on rows where `level` was already truthy); a new
`raw_division` key carries the untouched source text everywhere a row is
built, blank only for WSDC's own unmatched-placement rows (no scraped
page exists for those). Both keys are exposed as separate output columns
via the existing `(output column, internal key)` indirection already in
place for exactly this kind of decoupling -- `write_csv`'s division-name
translation (WSDC abbreviation -> full name, [40]) now targets
`wsdc_division` specifically, leaving `raw_division` untouched everywhere.
`merge_conflicts.csv` gets `raw_division` too: the "place"-conflict shape
(one row) carries its own; the "identity"-conflict shape (multiple
disagreeing sources) carries every distinct raw text among them, pipe-
joined, same convention already used there for `sources`/`raw_names`.
Verified live: identical routing to [39]/[40]/[41] (623,204 total rows,
403,501/54,922/143,003/21,778 split, 203 conflicts -- pure schema change,
no logic change), a `wsdc_event_other` row correctly shows a populated
`raw_division` ("Jack & Jill All American Finals") with blank
`wsdc_division`, a `leveled` row shows both ("Jack & Jill WSDC Advanced
Finals" / "Advanced"), and a WSDC-only synthetic row correctly shows blank
`raw_division` with a populated `wsdc_division` ("Intermediate"). Updated
both notebooks in `Analysis/Todd's Scratch/` that read these CSVs
directly: `competitor 8870 history.ipynb`'s display columns now show
`raw_division`/`wsdc_division` side by side; `merged table summaries.ipynb`'s
`build_competitions()` recreates the old coalesce locally
(`wsdc_division` if set, else `raw_division`) purely for grouping, with a
`fillna("")` done FIRST -- caught live that skipping this silently broke
the wsdc_event_other bucket's competition count (662 instead of ~5300),
because `pd.read_csv(..., dtype=str)` still reads a blank CSV field as
NaN, `NaN != ""` is True, so `.where()` kept NaN instead of falling back
to `raw_division`, and pandas drops NaN group keys by default. Re-executed
both notebooks clean after the fix: leveled/other_pointed competition
counts unchanged (10,475 / 2,120), wsdc_event_other now 5,301 (was
correctly ~5,303 before this column split, the 2-row difference being
ordinary [41] data movement, not a grouping artifact).

**[43]** 2026-09-16 — **Non-final `place` should be a dense rank (ties
share a rank, next rank never skips), not raw row order -- fixed on
worlddanceregistry, scoring.dance and eepro; danceconvention needs no
fix; one separate eepro bug found and flagged, not fixed.** Todd spotted
it live: Billie Nell's WDR "WSDC Jack & Jill - Swing - Novice - Prelim
Round 1" row showed `place=3`, but her judge marks (all-Y, the maximum
possible Scores Sum) were identical to 18 other competitors who'd
gotten `place` 1-19 straight down the table -- she was actually tied
for 1st. Root cause, verified live in each source's raw cache before
touching any code:
- **worlddanceregistry** (`wdr_clean.py`): the payload's own "#" cell
  (type 3) is plain row order, not a rank at all -- confirmed on the
  exact block above (Bib-adjacent sequential numbering 1-50 regardless
  of tied scores). Every non-final row also carries a "Scores Sum" cell
  (type 7, already deliberately excluded as its own output column per
  [35] since it's a pure rollup of `judge_marks` -- still fine to use
  internally as a sort key). Restructured `normalize_round()` to collect
  a whole block's rows first, then compute a real dense rank off Scores
  Sum whenever the block has no genuine finals placement cell (type 6).
  Verified against the full corpus (only 7 cached events) before
  shipping: all 3,308 rank-fallback rows have a parseable Scores Sum;
  row/rejection counts unchanged (4,691 kept, 133 rejected either way).
- **scoring.dance** (`sd_clean.py`): [41] fixed `place` wrongly
  capturing the bolded "Sum of marks" (Σ) cell instead of the true
  placement, by gating that capture on `is_final` -- correct, but left
  non-final `place` at plain `rownum`, the same un-ranked ordering bug.
  The Σ cell was right there the whole time, just correctly no longer
  mistaken for `place` -- now captured as `sum_score` (handles the
  fractional values `ordinal_to_int()` can't, e.g. "24.5") and used the
  same way: collect a table's rows first, dense-rank by Σ whenever the
  table isn't a final. Verified against the corpus: every one of
  148,942 non-final rows carries exactly one bolded numeric cell (0 with
  zero, 0 with more than one), so there's always a sort key; total row
  count unchanged (173,527).
- **eepro** (`eepro_clean.py`): same bug, more visible. A "Count"-header
  prelim table's leading cell is *already* a genuine, tie-aware
  STANDARD/skip rank straight from the site for every callback-
  qualifying row (e.g. four Y-Y-Y competitors correctly sharing "1",
  next distinct value "5", not "2") -- but is left BLANK for every
  eliminated competitor below the callback line, where the existing
  `place: leading cell if numeric (finals), else running order` comment
  already admitted the fallback was plain row order. Rather than only
  patching the blank rows (which would leave one table using two
  different ranking conventions -- skip up top, dense below), recomputed
  the WHOLE table's dense rank from its "Sum" column uniformly, so
  `place` means the same thing (dense rank, no gaps) everywhere in the
  merged output, matching WDR and scoring.dance. Verified against the
  whole corpus (1,220 pages) before shipping: `header[0]` cleanly
  partitions every division table into exactly three kinds -- "Count"
  (3,408 tables, ALL of which also carry a Sum column -- the ones fixed
  here), "Place" (3,139 tables, genuine finals, already individually
  ranked, left untouched), and "Competitor" (325 tables -- see below).
  Row count unchanged (137,056).
- **danceconvention** (`dc_clean.py`): investigated, NO fix made or
  needed. Its `rank` field is danceconvention.net's own computed overall-
  standing rank (per the module docstring, not something derived from row
  order here), and 44% of its non-final rounds already show genuine
  duplicate rank values -- real ties, not an artifact of us reading the
  wrong field. More fundamentally, this source carries NO judge marks or
  scores at all (`judge_marks` ships blank for every dc row, by design --
  see [2]), so there is no independent signal here to compute our own
  rank from even if we wanted to override the site's convention; `rank`
  is the only placement information that exists for this source.
- **eepro's third table layout, found while investigating and fixed same
  day on Todd's direction ("for these the avg should provide the
  rank")**: the 325 "Competitor"-header tables (Pro-Am/Average-scored
  rounds, e.g. "FOLLOWER AM: Pro-Am Strictly Swing Intermediate") have no
  leading rank/count column at all -- `parse_tables()`'s header always
  read `cells[0]` as the placement cell regardless, so for these it was
  actually reading the competitor's own NAME as "lead," never matching
  the numeric-place regex, and falling through to row order every time.
  These tables carry a real trailing "Place" column (after "Avg") that
  was never parsed at all -- a different bug (wrong column entirely, not
  a ranking-convention question) from everything else in this entry.
  Initially planned to dense-rank the whole table off "Avg" uniformly,
  same as the other three fixes -- but validated that plan against the
  corpus first (same never-guess discipline) and it would have been
  WRONG: two rows can display the identical rounded Avg (e.g. both
  "92.20") and still get DIFFERENT site places (1st and 2nd) --
  `asdc2024_proamssleaders.html`, "Pro-Am Strictly Swing Intermediate Am
  Leaders" -- because the site's real tiebreak uses more precision than
  the displayed 2-decimal Avg. Treating a displayed-Avg match as a
  genuine tie produced a 7% mismatch rate (72 of 1,027 rows) against the
  site's own explicit Place column when checked. Final approach: trust
  the site's own explicit Place for the top group exactly as given
  (verified across the whole corpus first: all 325 tables' explicit
  group is a clean, contiguous 1..k with no gaps or ties -- fully
  trustworthy); for the rows below that (the ones with NO site-given
  place at all, where Avg genuinely is the only signal available),
  compute a dense rank off Avg, continuing the numbering after the
  explicit group rather than restarting at 1. Row count unchanged
  (137,056); re-ran the full pipeline after this change too -- identical
  601/710 crosswalk matches, 16,844 resolved names, 623,204 merged rows,
  same 403,501/54,922/143,003/21,778 routing, 203 conflicts.

Re-ran the full pipeline after each fix (event_crosswalk -> dancer_identity
-> merge_sources): identical throughout (601/710 crosswalk matches, 16,844
resolved names, 623,204 merged rows, same 403,501/54,922/143,003/21,778
routing split, 203 conflicts) -- `place` isn't part of any join, slot, or
routing key, so only row content changed, never which bucket a row lands
in. Confirmed Billie Nell's WDR Novice prelim row now reads `place=1`
(tied for 1st) end to end through `wsdc_event_pointed_leveled_competitions.csv`.
**How to apply**: "the page shows a number in the place-looking column" is
not the same claim as "that number is a real rank" -- three of four
sources turned out to hand back either plain row order or a rank with
gaps in at least some rows, only checkable by fetching live pages and
comparing against the actual judge marks/scores sitting right next to it,
never by trusting the column label alone.

**[44]** 2026-09-16 — **Correction to [43]: non-final `place` should be
standard competition rank (RANK(), gaps -- 1,2,2,4), not dense rank
(1,2,2,3).** Todd corrected mid-session, right after [43] shipped: "I
don't actually want rank to be dense_rank. I want rank (ie with gaps)."
Same three files, same sort keys (WDR's Scores Sum, scoring.dance's Σ
cell, eepro's Sum/Avg columns) -- only the tie-to-rank mapping changed,
from "rank = position among DISTINCT sorted scores" to "rank = position
of the FIRST row at that score in the full sorted list" (equivalently,
1 + count of rows with a strictly better score), which is exactly the
convention eepro's own site was already using for its populated "Count"
cells (noted in [43] itself: "four Y-Y-Y competitors all correctly
sharing '1', next distinct rank '5'" -- that comment described gapped
rank all along; [43]'s CODE just didn't match it). Verified live after
the fix: WDR's Montreal Westie Fest 2024 Novice Leaders prelim block --
19 tied at 1st, next distinct score correctly jumps to 20th (not 2nd);
scoring.dance's BTO Open 2025 Novice semi table -- 3 tied at 1st, next
jumps to 4th; eepro's Count-table example reproduces the site's own
original 1,1,1,1,5,6,7,... sequence exactly, now carried consistently
through the previously-blank rows too. Row counts unchanged in all three
files (4,691 / 173,527 / 137,056); re-ran the full pipeline -- identical
601/710 crosswalk matches, 16,844 resolved names, 623,204 merged rows,
same 403,501/54,922/143,003/21,778 routing, 203 conflicts, confirming
(again) that `place`'s exact convention doesn't touch any join/routing
key. **How to apply**: when a user names a specific ranking function
("dense rank," "RANK()," etc.), implement that literal function --
don't infer intent from a single example alone. The one example given in
[43] (Billie Nell tied for 1st instead of 3rd) was consistent with BOTH
dense and standard rank, since gaps only become visible on the NEXT
distinct value after a tie group, which wasn't part of the original
report.

**[45]** 2026-09-17 — **Every `*_rejections.csv` (eepro, danceconvention,
scoring.dance, worlddanceregistry, WSDC) gained a `source_url` column.**
Todd asked directly; implementation per source: eepro/danceconvention/
scoring.dance/worlddanceregistry all already had a page/round `url`
computed somewhere in scope at (or before) every rejection call site --
threaded through as a new parameter where the rejecting code lived one
function away from where `url` was built (`parse_tables()`/`parse_table()`
both needed a new `url=` argument), and one danceconvention rejection
needed `url = rec.get("fetched_url", "")` moved earlier in the loop since
it fired before the line that used to define it. `source_url` joined the
existing `Counter` key tuple in every case (not a separate lookup), so a
rejection reason that fires on more than one page now correctly produces
one row per page rather than one collapsed row -- the counts were already
per-(event, division/round, reason); this just adds the page identity
that count was silently aggregating away. One exception needed a genuine
decision: scoring.dance's `resolve_roles()` ambiguous-role rejection
groups rows across BOTH a division's prelim AND semi page at once (see
[41]), so there is no single url for it -- resolved by joining every
distinct `source_url` already sitting on that group's rows with `|`,
same convention `merge_conflicts.csv` already uses for its own multi-
value columns. WSDC needed a different call entirely: unlike the other
four, its data comes from a POST to an API endpoint (`wsdc_scrape.py`),
never a fetchable per-record page, so there is no real per-wscid URL to
point at -- `source_url` there is the lookup FORM
(`https://points.worldsdc.com/lookup2020/`) on every row, documented
inline as not a deep link; the `wscid` column (already present) remains
the actual precise pointer into the local raw cache for this source.
Verified live: all 5 `*_clean.py` re-run with identical row counts
throughout (137,056 / 82,494 / 173,527 / 4,691 / 198,939 results rows;
0 / 20 / 420 / 4 / 0 rejection rows respectively -- unchanged from before
this change, confirming it only added a column, never changed WHICH rows
get rejected), full downstream pipeline re-run with identical numbers
(601/710 crosswalk, 16,844 resolved names, 623,204 merged rows, same
403,501/54,922/143,003/21,778 split, 203 conflicts). `Analysis/Todd's
Scratch/sql workspace.ipynb`'s rejections tables pick up the new column
automatically on its next run (it loads by filename, no per-column
mapping to update).

**[46]** 2026-09-17 — **`wdr_clean.py` recovers all 133 previously-
rejected "row with no usable placement" rows using the "Average" cell
(type 8) as a rank fallback.** Todd noticed the new `source_url` column
on `wdr_rejections.csv` ([45]) made these visible and asked for the fix.
Root cause, already identified while building [43]/[44] but left
unresolved at the time: 4 blocks (percentage-scored Pro-Am/All-American
rounds -- BTO Open 2024's "Krazy Canuck Challenge" Leaders/Followers,
Charlotte Westie Fest 2022's "All American", Montreal Westie Fest 2024's
"Lumbar Jack/Jill") carry neither a genuine placement cell (type 6) nor a
Scores Sum (type 7) -- judges score these 0-100, not Y/N/Alt, so there's
no "Sum of marks" to rank by -- but they DO carry an "Average" cell (type
8), previously ignored entirely (docstring already listed it as
deliberately not extracted, alongside Sum, since [35] treated both as
pure rollups of the judge marks already captured -- true for output
columns, but Average is exactly the signal this fallback needs). Fixed
by capturing `avg_score` (type 8) per row alongside the existing
`sum_score`, and computing a second standard (gapped) rank off it,
descending, used only when a row has no place AND no Scores Sum to rank
by. Verified against the whole corpus before shipping: all 133 previously
-rejected rows have a parseable Average (0 still missing), and the
Charlotte Westie Fest All-American block spot-checked directly --
39 rows, all-distinct Average values, clean 1-39 with no ties. Re-ran
wdr_clean.py: 4,691 -> 4,824 rows (exactly +133), rejections 133 -> 0.
Re-ran the full pipeline: event_crosswalk (601/710, unchanged --
Pro-Am/All-American divisions were never WSDC-recognized text either
way) and dancer_identity (16,844 resolved, unchanged) both flat, as
expected; merge_sources 623,204 -> 623,423 rows (+219, the 133 new rows
couple-split into leader+follower pairs), landing entirely in
`wsdc_event_other_competitions.csv` (143,003 -> 143,222) since none of
these divisions map to a real WSDC one -- `wsdc_event_pointed_*` and
`non_wsdc_event_competitions.csv` counts unchanged, confirming the new
rows didn't leak into the wrong bucket. `readme.ipynb` and `Analysis/
Todd's Scratch/sql workspace.ipynb` re-executed to pick up the new
totals.

**[47]** 2026-09-17 — **Fixed a real bug in `sd_clean.py`'s `resolve_roles()`
([41]): a final couple row with a blank leader-side wsdc_id had the
FOLLOWER's id silently miscounted as the leader's, corrupting the
leader/follower reference sets 1,300 final rows use to backfill role on
prelim/semi tables.** Todd caught this by spot-checking a specific
"ambiguous role" flag (Marion Storck, Warsaw Halloween Swing 2023, Jack&Jill
Novice) against the live site and finding she was clearly in the follower
position in both prelim/semi AND finals -- not the switch-dancer case I'd
first concluded from the (buggy) data. Root cause, confirmed against the
raw HTML: `wsdc_ids` for that final row was `"|16570"` -- Victor Hong
(leader, position 0) has no WSDC profile link on the page at all, only
Marion Storck (follower, position 1) does. The old code built `ids = [w
for w in r["wsdc_ids"].split("|") if w]`, filtering out the blank leader
slot BEFORE indexing -- so the single remaining element (Marion's id)
became `ids[0]`, read as the LEADER's id. My own investigation two turns
earlier reported this as a genuine switch-dancer case without re-checking
the raw HTML first, which is exactly the discipline this project is
supposed to hold itself to; re-verifying against Todd's screenshots
caught it. Fixed by indexing the two `wsdc_ids.split("|")` positions
directly, independent of which one is blank, instead of compacting the
list first. Verified against the whole corpus before shipping: 1,300 of
24,365 final couple rows have this exact blank-leader/present-follower
shape (the mirror case -- leader present, follower blank -- was always
harmless, since a blank follower slot just means no follower entry gets
added, not a wrong one). Re-ran sd_clean.py: row count unchanged
(173,527), non-final role resolution improved 74.4% -> 90.3% (110,787 ->
134,497 of 148,940 rows), and the "prelim/semi table role ambiguous"
rejection collapsed from 420 rows/418 groups down to 37/37 -- confirming
most of the OLD ambiguous flags were this exact bug corrupting one side
of the comparison, not real switch-dancer ambiguity. Re-ran the full
pipeline: identical throughout (601/710 crosswalk, 16,844 resolved names,
623,423 merged rows, same 403,501/54,922/143,222/21,778 routing, 203
conflicts) -- `role` isn't part of any join/routing key, so only row
content changed. `readme.ipynb` and `Analysis/Todd's Scratch/sql
workspace.ipynb` re-executed. **How to apply**: `[w for w in x.split(sep)
if w]` is a footgun the instant position matters -- it silently
renumbers whatever survives the filter. When a fixed-width thing (a
couple's leader/follower slots, a table's fixed columns) is split and
some slots can legitimately be empty, check each index directly instead
of filtering first and trusting the resulting order.

**[48]** 2026-09-17 — **Added a third `role` value, "switch", for
divisions where leader/follower dynamically swaps within the dance
(Switch/Switchly/Switch It Up/Switch Roles J&J and Strictly), applied
across all four scraped sources.** Todd's proposal, prompted by [47]'s
Marion Storck investigation surfacing a genuinely ambiguous case
(Arousa Westie Fest 2026's "Switch Jack&Jill") that wasn't actually a
bug -- role legitimately isn't a fixed leader/follower fact for these
divisions, so forcing one is wrong regardless of how the ambiguity gets
resolved. Confirmed no WSDC-join risk before implementing (Todd
independently confirmed the same): none of these divisions match
`WSDC_RECOGNIZED_DIVISIONS` in the live corpus, and `extract_level()`
already requires an explicit J&J/level marker match that switch-only
division text never provides -- also closed that gap defensively by
adding "switch" to `dancer_identity.py`'s `EXCLUSION_TERMS`, so a future
division combining both ("Switch Novice Jack&Jill") can never become
WSDC-eligible either. Detection is a plain case-insensitive "switch"
substring match on division/contest text -- verified against the whole
corpus first: catches every real variant across all four sources
(Switch, Switchly, Switch It Up, Switch-It-Up, Switch Role, Role Switch,
Strictly Switch) with no false positives found.

Implementation differs by source because "where role gets cleaned" isn't
architecturally the same file for all four: danceconvention and
scoring.dance already store `role` in their own clean-stage output
(`dc_clean.py`/`sd_clean.py`), so the fix landed there; eepro and
worlddanceregistry have no clean-stage role column at all -- role is
computed entirely inside `Modelling/merge_sources.py`'s `eepro_slots()`/
`wdr_slots()` from division text at merge time, so that's genuinely
their functional "role cleaning" step, and the fix landed there instead.
All four `_slots()` functions in merge_sources.py were updated to check
for role="switch" (or detect it directly, for eepro/wdr) BEFORE the
existing couple-split logic, which would otherwise force a leader/
follower label onto a switch final's "name1 and name2" pairing
regardless.
  - **danceconvention**: found while implementing that this fix is a
    strict correctness improvement, not just a design choice -- checked
    a real switch contest's raw JSON directly, and DC's own
    `competitorRole` field is LITERALLY ALWAYS "LEADER" across every
    round, for everyone, never "FOLLOWER" as a primary value. Our
    existing mirror-entry logic was inventing a fake "FOLLOWER" purely
    from that constant, meaning every switch-division row in
    `dc_results.csv` was already mislabeled before this fix (and, worse,
    the SAME PERSON could show up with different labels in different
    rounds/mirror positions -- checked one dancer directly and confirmed
    this). Switch contests now emit one individual row per person
    (role="switch", no couple-merging at all, since there's no real
    leader/follower fact to pair on) instead of the "couple" row +
    downstream re-split dance every other partnered contest uses --
    dc_results.csv row count rose 82,494 -> 82,680 (+186) as a direct,
    expected consequence (a couple that used to collapse into one row
    now correctly emits two).
  - **scoring.dance**: confirmed live that a switch prelim page renders
    as ONE `<table>` (not the two leader/follower tables a regular J&J
    round has), consistent with there being no role split to render at
    all. `role="switch"` is now set directly at row-append time in
    `main()` (for BOTH final and non-final rows -- previously finals got
    no role at all from sd_clean.py, purely inferred via `split_couple()`
    downstream), and `resolve_roles()` now skips switch rows entirely on
    both sides: they never feed the leader/follower reference sets
    (a switch dancer's wsdc_id legitimately belonging to both sides
    would only pollute those sets for OTHER divisions), and their own
    group is never re-examined. Ambiguous-role rejections dropped from
    37 to 3 -- the remaining 3 are Pro-Am divisions (SwingCouver 2025),
    a different, unrelated case, not investigated here.

Verified live end to end: `sd_clean.py` row count unchanged (173,527,
pure relabeling); re-ran the full pipeline -- event_crosswalk unchanged
(601/710), dancer_identity unchanged (16,844 resolved, confirming the
EXCLUSION_TERMS addition had zero live effect, as expected since no
switch division currently carries a level word); merge_sources shows
`wsdc_event_pointed_leveled_competitions.csv` and
`wsdc_event_pointed_other_competitions.csv` and
`non_wsdc_event_competitions.csv` row counts COMPLETELY UNCHANGED
(403,501 / 54,922 / 21,778) -- confirming switch rows only ever land in
`wsdc_event_other_competitions.csv`, never touching a WSDC-pointed
bucket, exactly as intended. Spot-checked a merged switch row directly:
`role=switch`, `wsdc_division` blank, `result_from_wsdc=False` -- never
attempted a WSDC join, as expected. `readme.ipynb` and `Analysis/Todd's
Scratch/sql workspace.ipynb` re-executed. **How to apply**: a role/status
field doesn't have to be binary just because the two options that exist
today are the only ones seen so far -- when a category (switch dancing,
here) makes an existing binary distinction genuinely not apply, adding a
third value beats forcing a guess into one of the original two, provided
it's checked downstream doesn't assume only two values were ever
possible.

**[49]** 2026-09-17 — **Split `Modelling/merge_sources.py` (805 lines,
`main()` alone doing five genuinely distinct jobs) into three files
across two folders, per Todd's direction.** New structure:
  - **`Merge and Clean/normalize_sources.py`** -- pure per-row
    normalization (today's `eepro_slots`/`dc_slots`/`sd_slots`/
    `wdr_slots`, identity resolution, WSDC event-match attachment). No
    cross-row logic. Writes `normalized_results.csv`.
  - **`Merge and Clean/merge_wsdc.py`** -- all the cross-row logic:
    cross-source identity-conflict resolution (`finals_by_slot`) and the
    WSDC-as-fifth-source merge (`merge_wsdc_source`). Writes
    `merged_results.csv` (not yet routed) and `merge_conflicts.csv` (both
    conflict types are produced here, so the file belongs with merge, not
    routing).
  - **`Modelling/route_competitions.py`** -- routes each competition into
    ONE of the four final files by confirmed WSDC evidence, and applies
    the `wsdc_division` full-name translation at write time. Nothing
    else -- exactly what Todd asked the Modelling folder to be reduced to.
  - **`Merge and Clean/constants.py`** -- the handful of things genuinely
    needed by more than one of the three files above, centralized rather
    than duplicated (Todd's explicit preference): `WSDC_POINTED_DIVISIONS`/
    `WSDC_OTHER_DIVISIONS`/`WSDC_RECOGNIZED_DIVISIONS`, and the small
    loader helpers `read_csv`/`load_wsdc_index`/`load_division_names`.
    Deliberately takes no config.py dependency and builds no paths of its
    own -- every loader takes the path(s) it needs as an argument, so it
    stays agnostic about which stage is calling it or where that stage's
    data root is.

Two real gotchas found and handled while splitting, both from introducing
an actual on-disk CSV where an in-memory list used to flow straight
through: (1) `is_recognized` was a Python bool in the single-file version;
round-tripped through `normalized_results.csv` it becomes the literal
text "True"/"False", and BOTH are truthy strings -- `merge_wsdc.py` now
explicitly converts it back (`r["is_recognized"] = r["is_recognized"] ==
"True"`) right after reading, with a comment flagging why, since silently
treating every row as recognized would have been a very quiet, very bad
bug. (2) `result_from_wsdc`/`result_from_other_source` have the exact
same shape (Python bool -> CSV text) but turned out to need no fix --
verified they already got str()'d to "True"/"False" in the ORIGINAL
single-file version too, at ITS final write step, so nothing downstream
(including the four competition files themselves, and every notebook this
session that's already compared against them with `== 'True'`) was ever
looking at a real bool for these two columns in the first place.

Verified before deleting the old file, not after: ran the new three-stage
pipeline end to end and diffed all 5 outputs against the OLD
`merge_sources.py`'s last run, byte-for-byte (`diff -q`) -- IDENTICAL on
all 5 (the four competition files plus `merge_conflicts.csv`). Only then
was `Modelling/merge_sources.py` deleted. Updated `readme.md` (pipeline
diagram, a new "Merge, clean and model" section replacing "Modelling",
the run-order list) and `readme.ipynb` (added a `MERGE_CLEAN` path
constant; `merge_conflicts.csv` now loads from its new location) and
`Analysis/Todd's Scratch/sql workspace.ipynb` (added `normalized_results`/
`merged_results` tables, fixed `merge_conflicts`'s new path) to match --
both notebooks re-executed clean, same numbers as before the split
(623,445 merged rows, 403,501/54,922/143,244/21,778 routing, 203
conflicts). **How to apply**: verifying a refactor means diffing the
actual bytes the old and new code produce, not just re-reading the new
code and convincing yourself it's equivalent -- the `is_recognized` bug
above is exactly the kind of thing that a byte-diff catches immediately
and a code read alone easily misses, since the two files package the same
final logic completely differently (one CSV round-trip apart) yet look
individually reasonable.

**[50]** 2026-09-17 — **Fixed the last 3 "prelim/semi table role ambiguous"
flags in `sd_clean.py`'s `resolve_roles()`: a single degenerate final row
(same wsdc_id in BOTH the leader and follower slot) was poisoning the
ambiguity check for the WHOLE table, not just its own entry.** Todd
pushed back on one flagged case (SwingCouver 2025, "Pro-Am Adv. J&J
(AmL)") after checking the live page directly and seeing a normal-looking
two-table leader/follower prelim with a normal combined final -- right to
be skeptical, since nothing about the page itself looked ambiguous.
Traced to the exact final row: `"Henry Phan and Henry Phan" wsdc_ids=
"17223|17223"` -- both name cells on the live page genuinely say "Henry
Phan," same WSDC profile link, confirmed in the raw HTML directly (not a
scraping artifact). Almost certainly scoring.dance's own placeholder
behavior for this Pro-Am format: when the pro partner's info wasn't
entered, the site duplicates the amateur's own name/id into the pro's
cell rather than leaving it blank. `resolve_roles()` had no defense
against this -- one row with an identical id on both sides puts that id
into BOTH `finals_leader` and `finals_follower`, so any prelim/semi table
containing that competitor gets flagged ambiguous regardless of how
clean every OTHER competitor's signal in that same table is. Verified
this was the exact and complete explanation before fixing: all 3
remaining ambiguous flags in the whole corpus corresponded 1:1 to the 3
final rows in the whole corpus with this same-id-both-sides shape (all 3
at SwingCouver 2025, all Pro-Am). Fixed by excluding such a row from
contributing to EITHER `finals_leader` or `finals_follower` at all --
it carries no real role signal either way, so it should settle nothing
rather than settle both sides wrong. Re-ran sd_clean.py: row count
unchanged (173,527), ambiguous-role rejections 3 -> 0, Henry Phan's own
prelim row now correctly resolves to `role=leader` along with everyone
else in his table. Re-ran the full pipeline: identical throughout
(601/710 crosswalk, 16,844 resolved names, 623,445 merged rows, same
403,501/54,922/143,244/21,778 routing, 203 conflicts) -- role-only
change, as expected (Pro-Am was never WSDC-recognized anyway). `readme.
ipynb` and `Analysis/Todd's Scratch/sql workspace.ipynb` re-executed;
Todd's own ambiguous-rows query cell in the latter now correctly returns
empty. **How to apply**: a data-quality problem in ONE row can have a
blast radius much larger than that row -- here, a single final entry's
oddity silently degraded role resolution for an entire prelim table's
worth of unrelated competitors, which is exactly the shape of bug that
"trust the user's live-page sanity check over the tool's own flag" is
built to catch.

**[51]** 2026-09-17 — **`dc_clean.py`'s carried-forward rows (a competitor
who advanced past a round) now get `place=1` for that round, not their
eventual overall standing rank.** Todd's direction, following the
carry-forward mechanism explanation: danceconvention's raw data only ever
gives a real per-round rank to competitors ELIMINATED in that round; a
competitor who advanced has no such rank for the round they advanced out
of, only the fact that they advanced. The old code filled that gap by
reusing their eventual final standing (e.g. Jessica Davidson, who placed
3rd overall, previously showed `place=3` in her prelims and semis rows
too) -- which implied a precision this source never actually has at the
row level. Todd's reasoning: since all we genuinely know is "they made
it through," everyone who advanced out of a given round is equally the
best that round's row can honestly say about them, so they're all tied
for 1st in it. Fixed in the `carried_forward` emission loop only --
`own_round` rows (a competitor's own, real elimination point) are
untouched, still their genuine site-given rank. Verified live:
re-ran dc_clean.py (82,680 rows, unchanged) and confirmed Jessica
Davidson's rows directly -- `final: place=3` (real, unchanged), `semis:
place=1`, `prelims: place=1` (was 3, now 1). Re-ran the full pipeline --
identical throughout (623,445 merged rows, same 403,501/54,922/143,244/
21,778 routing, 203 conflicts), confirming non-final `place` never
touches the WSDC-join or routing logic for this source (only `round ==
"final"` rows are ever join-eligible, and a competitor's own final-round
row was never part of `carried_forward` to begin with). `readme.ipynb`
and `Analysis/Todd's Scratch/sql workspace.ipynb` re-executed.

**[52]** 2026-09-18 — **`config.json` merged into `config.py`; the JSON
file is gone.** Todd's direction, after adding a second setting
(`wsdc-shared-drive`, pointing at a local sync of the WSDC's own shared
Google Drive folder -- source data this repo doesn't generate itself and
never writes to) and wanting both settings' explanations visible right
where a future analyst would actually edit them, not off in a bare JSON
file with no comments of its own. `DATA_ROOT` and `WSDC_SHARED_DRIVE` are
now plain module-level variables in `config.py`, each with the
explanation that used to live only in this file's docstring (or nowhere,
for the new setting) directly above it; `data_root()`/`dest_dir()` are
unchanged in behavior, and a new `wsdc_shared_drive()` reads the second
setting the same way, returning `None` (not raising) when it's left
unset, same as before. Updated every stale `config.py / config.json`
mention across the four scrapers that had one (`eepro_scrape.py`,
`dc_scrape.py`, `sd_scrape.py`, `wsdc_scrape.py`), `readme.md` (the
"Data Storage"/"Configuration" sections Todd had just added, plus the
"Where else to look" pointer), and `readme.ipynb`'s intro cell. `[1]`
(the original decision introducing `config.json`) is left as-is,
per this log's own append-only rule -- it was accurate when written.
Verified live: `config.data_root()` and `config.wsdc_shared_drive()`
both resolve and exist on disk; re-ran `route_competitions.py` end to
end (identical 623,445 merged rows, same routing split) and
`readme.ipynb`/`Analysis/Todd's Scratch/sql workspace.ipynb` (both
re-executed clean) to confirm nothing downstream broke. **Worth
flagging, not acted on without being asked**: `WSDC_SHARED_DRIVE`'s
current value is Todd's own personal, machine-specific Google Drive
path, now sitting in a TRACKED source file rather than a config file
that could be gitignored -- fine for a single-analyst repo today, but
worth a second look (e.g. defaulting this constant to `None` in the
committed version, with each analyst setting their own locally) before
this repo ever has more than one person editing `config.py`.

**[53]** 2026-09-18 — **`eepro_clean.py`'s `event_year` now falls back to a
4-digit year in the event's own heading when the URL slug has none --
fixes all 515 blank-`event_year` rows in the corpus, all one event.**
Todd asked why all the blank rows had a real, visible year ("Palm
Springs Swing and Hustle Dance Classic - 2019") and whether it could be
recovered. Root cause: `event_year` was computed from `slug =
fn.split("_")[0]` (e.g. `"bigapple2026"` -> `2026`) BEFORE the event name
was even extracted from the page, with no fallback -- this one event's
slug, `"palmspringsdanceclassic"`, simply carries no year at all (unlike
every other cached eepro event), so the regex had nothing to match.
Verified live first: confirmed all 515 blanks share this one slug/event,
and confirmed the event heading (already correctly extracted into the
`event` column via the existing `<h2><center>` regex) reads "...  -
2019" plainly. Fixed by reordering -- extract `event` first, then try
the slug for a year, falling back to a bare `\b(20\d\d)\b` match in the
event name only when the slug has none, so nothing about the (working)
common case changes. Re-ran eepro_clean.py: row count unchanged
(137,056), 0 blank `event_year` rows remain, all 515 now read `2019`.
Re-ran the full pipeline: identical crosswalk match count (601/710) --
this specific event was verified directly to now be crosswalk-matched
with high confidence (`recall=0.908`) to WSDC's own "Palm Springs Swing
Dance Classic" (event_id 51, August 2019) -- and identical downstream
merge/routing numbers throughout (623,445 merged rows, same
403,501/54,922/143,244/21,778 split, 203 conflicts). `readme.ipynb` and
`Analysis/Todd's Scratch/sql workspace.ipynb` re-executed.

**[54]** 2026-09-18 — **`dc_clean.py` fixed two bugs in `process_contest()`
that were dropping tied couples and fragmenting advancing couples into
disconnected individual rows.** Todd spotted this by comparing
`dc_results.csv` against the live danceconvention.net results page for
"All American Jack & Jill" at event 6270420: the prelims round showed
tied-rank ranges on the site (`"21 - 22"`, `"24 - 26"`, `"27 - 28"`,
`"30 - 38"`) that our data had collapsed to one couple per rank, plus a
pile of `leaders`/`followers` rows at `place=1` for couples that were
never actually uncoupled. Verified both against the raw JSON before
touching any code. Bug 1: `seen_couple_ranks` deduped on bare `rank`,
which is correct for skipping a couple's own second (mirrored) entry but
also silently dropped every OTHER couple that happened to tie at the
same rank -- confirmed live: this contest's rank 30 has 9 distinct
couples, and only the first one encountered was being emitted; the
other 8 (16 raw entries) were discarded entirely, not merged, just
gone. Bug 2: the `carried_forward` loop always emitted `ROLE_WORD[role]`
(an individual leader/follower row), never a `couple` row, even though
`partner` is known for every carried-forward entry (it's inherited
unchanged from that competitor's own elimination round) -- every
finalist carried into an earlier round's output was needlessly split
into two disconnected `place=1` rows instead of one. Fixed by replacing
the rank-only dedup with a couple-identity key, `(elim, rank,
frozenset({name, partner}))`, used in both loops, and by giving
`carried_forward` the same partner-pairing logic `own_round` already
had (still emitting `place=1` per `[51]`, just as one `couple` row
instead of two individual ones). Verified live: re-ran `dc_clean.py` and
confirmed this exact contest's prelims now shows 2/3/2/9 couples at
ranks 21/24/27/30 respectively, matching the live site exactly, with the
16 finalists appearing as 16 `couple` rows (zero `leaders`/`followers`
rows for this contest, down from 32). Corpus-wide, `dc_results.csv` went
from 82,680 to 70,959 rows (net decrease -- the carried-forward
collapse from 2 rows/couple to 1 removed more rows than the tie-dedup
fix restored). Re-ran the full downstream pipeline: crosswalk match
count unchanged (601/710); `normalized_results.csv` 480,514 -> 486,686;
`merged_results.csv` 623,445 -> 629,611; conflicts 203 -> 207; routing
403,557/54,930/149,236/21,888 (all four still sum to 629,611). Not yet
committed/pushed to git -- Todd has not asked for that since the last
push (`1d28987`).

**[55]** 2026-09-18 — **`sd_clean.py` now tags fixed-pair final rows
`role="couple"` instead of leaving `role` blank.** Todd noticed
`sd_results.csv` had 37,178 blank-`role` rows and asked specifically
about the ones where `competitors` is a paired "X and Y" value (e.g.
"Tommy Hoarau and Lucie Pierau"). Root cause: `role` is only ever set
two ways in this file -- the page-level "switch" division check in
`main()`, or `resolve_roles()` cross-referencing non-final rows against
a matching final's leader/follower split -- and NEITHER path ever
touches a final row itself, so every final row with a fixed-partner
"X and Y" `competitors` value (23,902 of them, both genuinely-partnered
divisions like Strictly and Jack&Jill's randomly-paired final round)
was landing at `role=""`, indistinguishable from the OTHER kind of blank
in this column: a genuinely unresolvable prelim/semi row where no one
from that table reached finals (13,276 of them, confirmed single-name,
left alone here). Fixed in `main()`'s row-append loop: when a row's own
`role` is still unset and its `competitors` contains `" and "` (the
exact separator `parse_table`'s is_final/2-name branch always uses),
set `role="couple"`; a page-level `role="switch"` is checked first and
never overridden, since a partnered switch final can also render as
"X and Y" and "switch" is more specific. Verified live: both of Todd's
named examples now read `role=couple`; corpus-wide breakdown went from
`leader=70613, follower=63822, ''=37178, switch=1914` to `leader=70613,
follower=63822, couple=23902, ''=13276, switch=1914` -- leader/follower/
switch counts untouched, the 13,276 remaining blanks confirmed all
single-name (0 have `" and "` in `competitors`), row count unchanged
(173,527). Re-ran the full downstream pipeline: identical numbers
throughout to `[54]`'s run (601/710 crosswalk match, 629,611 merged
rows, same 403,557/54,930/149,236/21,888 routing split) -- this is a
pure label addition on a field normalize/merge/route never keyed off of.

**[56]** 2026-09-18 — **`sd_clean.py`'s `resolve_roles()` now falls back
to matching `competitors` TEXT against a division's final when no
wsdc_id overlap exists at all, recovering 10,101 more resolved rows.**
Todd asked why My Swing 2026's "Newcomer Jack&Jill prelim" stayed
unresolved despite a real final existing for that division right there
on the site -- traced it to that final's own rows carrying zero
`wsdc_ids` (`'|'` on every one of its 12 couples), so the existing
id-only cross-reference had nothing to intersect against regardless of
what the prelim table held (only 2 of its 83 rows even had an id, and
neither matched anyone in the final). Todd's direction: add a name-based
fallback, reasoning that same-name collisions are naturally rare within
one division's field, and that this specifically matters for newcomer
divisions -- a wsdc_id is only issued after a dancer's first WSDC point,
so an entire newcomer field can go through scoring.dance without a
single row of its own ever linking one, even with a perfectly good final
to compare against. Implemented as a strict fallback, not a replacement:
the existing id-based path runs first and unchanged; only when a
prelim/semi table's id-overlap is 0/0 does it fall back to intersecting
that table's `competitors` names (casefolded) against name sets built
from the final's own "leader and follower" position split (the same
position convention `split_couple()`/`sd_slots()` already rely on
downstream for every source, not something new here). Mirrors the
id path's own safety net: if a table's names match BOTH the final's
leader and follower names, it's rejected as ambiguous rather than
guessed, so a same-name collision fails safe. Verified live: My Swing
2026's prelim now resolves correctly (Quy Tran/Tania Surjanto/Stefanus
Lie/Catra Diningrat -- all confirmed leaders in that division's own
final -- all four now read `role=leader`). Corpus-wide: blank-role rows
dropped from 13,276 to 3,175 (10,101 recovered: leader +5,098, follower
+5,003); only 6 rows hit the new ambiguous-by-name rejection, all from
"Role Rotation" bachata divisions where the same dancer legitimately
appears as both leader and follower across different final couples
(these divisions aren't named "switch," so they don't get the existing
switch-detection skip -- a separate, pre-existing gap, not touched
here). Re-ran the full downstream pipeline: identical numbers throughout
to `[55]`'s run (601/710 crosswalk match, 629,611 merged rows, same
403,557/54,930/149,236/21,888 routing split) -- like `[55]`, `role` here
feeds descriptive/analytical correctness, not a join key beyond what
wsdc_id crosswalking already resolves independently.

**[57]** 2026-09-18 — **`sd_clean.py`'s `parse_table()` now fills a
final round's genuinely-blank partner-name cell with a `"(name not
provided)"` placeholder instead of silently dropping the slot.** Todd
noticed "Boogie By the Bay" / "Strictly Intermediate final" had two rows
(5th, 10th) missing a follower name, with `role` consequently blank even
though the rest of the division was fully resolved -- and asked for a
more robust fix, reasoning a real competitor was clearly there, just
unnamed. Confirmed live: the raw page has `<td class=""></td>` for the
partner, positioned right after the leader's name cell and before any
judge (TITLE-bearing) cell begins -- a real, structurally-present slot
the source page itself just never filled in (bib #, judge marks,
wsdc_id, and placement for the row are all otherwise normal). Previously
`parse_table()` only ever captured a cell as a name when its text was
non-empty, so this slot was silently invisible -- the row looked solo,
and `competitors` being a single name meant `role` fell through to
blank exactly like every other unresolved case, indistinguishable from
a row that was genuinely never paired.

First pass at a fix (matching ANY blank cell in the name-cell region)
overreached badly: some divisions on this site are inherently solo
(e.g. "Line Dance" formats) but the page's results-table template still
renders an empty 2nd-name column on literally EVERY row regardless --
verified live, "SwingTime Denver 2024" / "Line Dance High Jack&Jill
final" has all 12 of its rows with that same blank `<td class=""></td>`,
which is a template artifact, not 12 missing partners. Fixed by scoping
per TABLE, not per row: a blank slot only gets filled with the
placeholder if some OTHER row in that same table has a genuine 2-name
pair (real evidence the division IS a couple format); if no row in the
whole table ever has 2 real names, every blank slot is dropped exactly
as before (solo row, unchanged behavior). Verified live: this collapsed
the naive-fix's 157 flagged rows down to 25, all now spot-checked as
genuine (divisions where most rows have two real names and only a
couple are missing one -- e.g. "SwingCouver 2025" Pro-Am J&J finals,
several "Boogie By the Bay" Strictly finals); the false-positive
clusters (Line Dance, several Bachata/SILC/"Top Cat" solo-format
finals) correctly dropped back out. The two originally-reported rows
now read `'Bobby Leitmann and (name not provided)'` /
`'Jared Smythe and (name not provided)'`, both `role=couple` (the
placeholder's `" and "` satisfies `[55]`'s couple-detection directly, no
separate change needed there). Not applied to `eepro_clean.py`'s
similar-looking 260 blank-name rows (a different root cause -- a raw
`&nbsp;` where eepro's own event-listing table renders no name cell
content at all for that placement, not a paired-format partner slot) --
flagged to Todd as a related but separate question, not addressed here.
Re-ran the full downstream pipeline: `normalized_results.csv` 486,686 ->
486,711 (+25, one new leader+follower slot pair per placeholder row);
`merged_results.csv` 629,611 -> 629,636 (+25); routing
403,558/54,930/149,259/21,889 (still sums to 629,636); crosswalk match
unchanged (601/710).

**[58]** 2026-09-18 — **`sd_clean.py` no longer writes `table_index` to
`sd_results.csv`.** Todd asked whether it was used anywhere later in the
pipeline; a repo-wide grep confirmed it isn't -- `normalize_sources.py`'s
`sd_slots()` reads `role`/`competitors`/`place`/`wsdc_ids`/`judge_marks`
only, and neither `merge_wsdc.py` nor `route_competitions.py` reference
it at all. Its only real job is telling apart a prelim/semi round's two
same-page, unlabeled tables long enough for `resolve_roles()` (`[41]`,
`[56]`) to resolve `role` -- once that's done, within `sd_clean.py`
itself, it's dead weight in the output. Kept on each row dict through
`resolve_roles()` (still needed there) and dropped only at the final
CSV write, via `fieldnames` + `extrasaction="ignore"` rather than
stripping it from every row by hand. Verified live: `sd_results.csv`'s
header no longer has the column, row count unchanged (173,527). Re-ran
the full downstream pipeline: numbers identical to `[57]`'s run
throughout (486,711 normalized rows, 629,636 merged rows, same
403,558/54,930/149,259/21,889 routing split, 601/710 crosswalk match) --
confirms the grep's finding that nothing downstream ever touched it.
`schemas.md` updated to drop the `table_index` row and refresh
`competitors`/`role`'s descriptions for `[55]`-`[57]` (couple role,
name-based resolve_roles() fallback, missing-partner placeholder),
which had drifted out of date across those three entries.

**[59]** 2026-09-18 — **A shared `callback` column (Y/A1/A2/A3/N,
blank for finals) now runs end to end: `wdr_results.csv`'s existing
column renamed, and added fresh to `eepro_results.csv`,
`dc_results.csv`, and `sd_results.csv`, then threaded through
`normalized_results.csv` -> `merged_results.csv` -> all four
`Modelling/*.csv` files.** Todd's own shorthand for it, and the
vocabulary this repo now uses everywhere: `Y` = proceed to the next
round, `A1`/`A2`/... = alternate (promotes only if a `Y` no-shows),
`N` = eliminated, blank = a final round (no "next round" to advance out
of, so the concept doesn't apply). Todd initially asked for the column
to be named `result`; mid-implementation he reversed that ("Actually
keep this column name (or change back) to 'callback'"), so everything
below and the column itself are named `callback` throughout, not
`result` -- worth noting since `wsdc_placements.csv` (a different file,
untouched here) already has its OWN, unrelated `result` column (WSDC's
final numeric placement or `"F"`), which would have collided in meaning
with a same-named column elsewhere in the pipeline had the original name
stuck.

Per-source derivation, each verified live against the raw cache before
shipping:
  - **worlddanceregistry**: simple rename of the existing `callback`
    cell (type 2) -- already `Y`/`A1`/`A2`/blank; `S<n>` (WDR's own
    internal elimination-order number for the non-advancing group)
    collapsed to a plain `N`, since only "did they advance" is part of
    the shared vocabulary, not WDR's own numbering.
  - **eepro**: derived from two columns only "Count"-header (Y/N/Alt
    callback-style) tables carry, confirmed present on all 3,408 of
    them -- `Promote` (`X` for every advancing row, outright `Y` or
    alternate alike) and `Alt` (`ALT1`/`ALT2`/... narrowing an `X` row
    down to which alternate, blank for an outright `Y`). Verified `Alt`
    is never populated without `Promote=X` across the whole corpus.
    Finals ("Place"-header) and Pro-Am/Average-scored ("Competitor"-
    header) tables carry no such column at all -- blank.
  - **danceconvention**: no per-round scores exist here at all (this
    source's whole model, per the module docstring), so this can only
    ever be a plain advanced-or-not flag, not the real vocabulary --
    `N` for `own_round` (this competitor's real elimination round),
    `Y` for `carried_forward` (advanced past this round, mirroring
    `[51]`'s `place=1` logic), blank for the final (`round_idx == 0`).
  - **scoring.dance**: the page itself color-codes each prelim/semi row
    by outcome via the row's own `<tr class="...">` -- confirmed live:
    `class="callback"` (green, `Y`), `class="alternate"` (yellow,
    numbered `A1`/`A2`/... by the order alternate-classed rows appear
    in the table, which is already score-sorted), no class at all
    (grey/white, `N`). Finals gated on `is_final` rather than trusted
    from class alone, since one page ("All Mediterranean Semi & Final
    prelim," a genuine prelim round whose DIVISION TEXT happens to
    contain the word "final") would otherwise have leaked 12
    `callback`/3 `alternate` rows into a should-be-blank final -- a
    separate, pre-existing `is_final` mis-detection bug for that one
    division, flagged below, not fixed here.

`normalize_sources.py`'s four `*_slots()` functions each grew a 6th
tuple element (`callback`), passed straight through untouched --
couple-splitting duplicates it onto both the leader and follower slot,
same as every other shared field. `merge_wsdc.py` passes it through
unchanged for every scraped-source row and leaves it blank for a
brand-new WSDC-only row (WSDC's placement records carry no per-round
advancement concept, only a final standing). `route_competitions.py`'s
`OUTPUT_COLUMNS` grew the same column for all four terminal files.

Verified live end to end: corpus-wide per-source counts --
`wdr_results.csv` `Y=1758, N=1420, A1=132, A2=131, blank=1383`;
`eepro_results.csv` `N=52414, Y=48795, blank=31563, A1=2061, A2=2032,
A3=190, A4=1`; `dc_results.csv` `N=32761, Y=21720, blank=16478`;
`sd_results.csv` `Y=71079, N=67752, blank=24587, A1=4343, A2=3670,
A3=2096` (matches the raw `<tr class>` census exactly: `callback`=71091,
`alternate`=10112, minus the 15 rows on the one mislabeled-final page).
Full pipeline re-run: identical row counts throughout to `[58]`'s run
(486,711 normalized, 629,636 merged, same 403,558/54,930/149,259/21,889
routing split, 601/710 crosswalk match) -- confirms `callback` is purely
descriptive here, never a join/routing key. `schemas.md` updated for all
five affected tables (`wdr_results.csv`'s rename, the three new columns,
and the four `Modelling/*.csv` files).

**Worth flagging, not acted on without being asked**: verifying eepro's
"Promote"/"Alt" columns surfaced a separate, apparently pre-existing bug
in `place` itself (not `callback`) for "Count"-header tables' NON-
promoted rows. The page's own tiebreaker text reads "lowest sum used as
tiebreaker, Y=1, ALT1=2.1, ..., N=3" -- i.e. a LOWER Sum is better,
confirmed by the promoted group's own leading Count column running in
ascending-Sum order (1..9). But `rank_by_sum` (this file's existing
standard-rank computation for these rows, `[43]`/`[44]`) sorts
`reverse=True` (descending), which assigns `place=1` to the WORST
performer in the non-promoted group instead of the best -- verified live
on MADjam 2019's "Strictly Swing Sophisticated Prelims": "Pascal Emond
and Valérie Pamphile," the table's single worst Sum (21, dead last, not
promoted), currently gets `place=1`. Not yet quantified corpus-wide or
fixed -- a real, possibly wide-reaching correctness issue, but a
separate one from this entry's actual ask.

**[60]** 2026-09-18 — **Fixed the `[59]`-discovered `place` inversion in
`eepro_clean.py` for "Count"-header (Y/N/Alt callback) tables: the
site's own leading Count number is now trusted directly for every
promoted row, instead of a Sum-based recomputation sorted backwards.**
Root cause confirmed: `rank_by_sum` sorted by Sum `reverse=True`
(descending, best-Sum-last) and was applied uniformly to EVERY row in
the table, promoted or not -- but for this table type, a LOWER Sum is
the better result (`Y`=1 point per judge, `N`=3, per the page's own
footer text: "lowest sum used as tiebreaker ... Y=1, ALT1=2.1, ALT2=2.2,
ALT3=2.3, N=3"), so the sort had it backwards for the whole table, not
just the non-promoted portion. Verified live before touching code:
MADjam 2019's "Strictly Swing Sophisticated Prelims" had its single
WORST performer ("Pascal Emond and Valérie Pamphile," Sum=21, not
promoted) at `place=1`, and its best ("Christopher Lo and Bella
Viramontes," Sum=7, Count=1 on the page) at `place=15`.

The fix isn't simply flipping the sort direction, though -- checked
first, and the site's own Count column turns out NOT to be a pure
Sum-based standard rank either. Verified against the whole corpus (3,408
Count-header tables, 105,493 rows): the Count cell is populated with an
integer if and only if `Promote="X"` (0 mismatches in a 200-file sample,
10 in the full corpus -- handled defensively, not specially). 2,899 of
3,408 tables already show a clean standard (gapped) rank straight off
the page (e.g. `1,1,1,1,1,1,7,8,8,...,8,18,...`), confirming the
computed-rank APPROACH is generally right -- but the rest have some
same-Sum rows broken into distinct consecutive numbers by something the
page's own footer text names explicitly ("all ties broken by head
judge") and this scrape has no access to. So instead of recomputing
place for the promoted group at all, the fix trusts the page's own
Count number for every row where `Promote="X"` (exactly mirroring how
`is_avg_table`'s existing `rank_by_avg` logic already trusts the site's
explicit `Place` for ITS own top group, `[44]`) -- a standard (gapped)
rank by Sum, ASCENDING this time, is still computed, but only for the
rows the page gives no Count number at all (the non-promoted group),
continuing the numbering from the last explicit Count value rather than
restarting at 1.

Verified live: MADjam 2019's table now reads Christopher Lo at `place=1`
through Patrick Plagens at `place=9` (exactly matching the page's own
Count column), then Gerry Morris at `place=10` through Pascal Emond at
`place=18` (ascending by Sum, continuing after 9); Wild Wild Westie
2026's heavily-tied "Wild Wild J&J Prelims" (`1×15, 7, 8×9, 10, 11×10,
18×10, ...` for the promoted group, `A1`/`A2`/`A3` landing at exactly
`place=41/42/43`) reproduces the page's own numbering exactly too. This
bug affected `place` for essentially every Count-header row in the
corpus -- up to 105,493 of eepro's 137,056 rows (~77%), though the
NEW-vs-OLD delta wasn't quantified row-by-row (the pre-fix file wasn't
kept) -- only non-final rounds, since Count-header tables are always
prelim/semi/quarter, never finals. Re-ran the full downstream pipeline:
identical numbers throughout to `[59]`'s run (601/710 crosswalk match,
486,711 normalized, 629,636 merged, same 403,558/54,930/149,259/21,889
routing split) -- confirms this only ever touched non-final `place`
values, which the crosswalk/identity/WSDC-join logic doesn't key on.
`readme.ipynb` and all three `Analysis/Todd's Scratch` notebooks
re-executed clean.

**[61]** 2026-09-18 — **New `total_competitors` column: how many
individuals of THIS ROLE competed in this exact round (e.g. 50 leaders
vs 62 followers if the field's uneven, per Todd's explicit direction --
not a couple count), added in `normalize_sources.py` and carried through
`merge_wsdc.py` to all four `Modelling/*.csv` files.** Todd asked where
in the pipeline this belonged; the answer settled on `normalize_sources.py`
specifically because it's the first (and only) point where all four
sources already share one common `round`/`role` grouping, so the
counting logic is written once, not four times per-source. Computed as
a plain `Counter` over `(source, event_edition_id, raw_division, round,
role)` -- three choices worth spelling out: (1) grouped by `raw_division`
(the untouched, as-scraped text), not the normalized `division`
abbreviation, since `division` is blank for any WSDC-unrecognized
division and would otherwise lump entirely unrelated divisions sharing
that blank together; (2) grouped WITHIN one source (`source` is part of
the key), computed BEFORE `merge_wsdc.py`'s cross-source merge -- that
stage's own docstring states prelim/semi rows are never deduplicated
across sources, so counting after the merge could double a field two
platforms both scraped; (3) danceconvention's carried-forward rows
naturally fall out of this correctly with no special-casing needed --
a prelim round's count already includes everyone who danced at least
that far, exactly the intent. Verified live: "All Star SwingJam 2022"'s
"all american jack and jill" prelim (the event from `[54]`'s couple-tie
investigation) now reads `total_competitors=38` for both leaders and
followers -- matches by hand: 16 carried-forward finalists + 22 more
couples eliminated in the prelim itself (4 singles at places 17-20, plus
the tied groups at 21/24/27/30 totaling 18 couples) = 38. Re-ran the
full downstream pipeline: identical numbers throughout to `[60]`'s run
(486,711 normalized, 629,636 merged, same 403,558/54,930/149,259/21,889
routing split) -- a pure additive column, never a join key. Blank only
for a brand-new WSDC-only row (no scraped round to count at all) --
verified live, exactly the 123,582 `result_from_other_source=False` rows
in `wsdc_event_pointed_leveled_competitions.csv` and none with a real
scraped source. `readme.ipynb` and all three `Analysis/Todd's Scratch`
notebooks re-executed clean.

**[62]** 2026-09-18 — **New `wsdc_result` column in `merged_results.csv`:
WSDC's own raw `result` value (wsdc_placements.csv's own column, e.g. a
number or `"F"`), verbatim, wherever this row matched a WSDC finals
record.** Todd asked specifically for `merged_results.csv` (not the
final `Modelling/*.csv` files, so not propagated further -- easy to add
if wanted). Distinct from `place` on purpose: `merge_wsdc.py`'s existing
place-specificity rule (module docstring, "WSDC as a fifth source")
means `place` shows whichever side is more specific -- an `"F"` (WSDC:
finalist, no rank given) vs `11` (a scraped source's real number) slot
ends up showing `11` in `place`, silently dropping the fact that WSDC
itself only ever recorded "F" for that person. `wsdc_result` is the only
column that always shows literally what WSDC recorded, independent of
what `place` ends up resolving to. Set in both places `merge_wsdc_source()`
already touches a row: the matched (non-conflict) branch now also sets
`r["wsdc_result"] = wsdc_row["result"]`, and a brand-new WSDC-only
appended row copies its own `place` value into `wsdc_result` too (the two
happen to be identical there, since `place` for those rows comes
straight from WSDC with nothing to reconcile against). Blank for a row
with no WSDC match, same as `points`. Verified live: 197,100 of 629,636
merged rows are non-blank; 24,294 rows show the exact "F vs numeric"
case the column exists for (e.g. Arizona Dance Classic 2024, Novice
follower, `place=6/7/8` from a scraped source with `wsdc_result=F`).
Row count unchanged (629,636) -- purely additive, no downstream
re-run needed (nothing past `merge_wsdc.py` reads this column yet).
`schemas.md` updated for `merged_results.csv`.

**[63]** 2026-09-18 — **New `wsdc_division` column in `merged_results.csv`:
`division`'s WSDC abbreviation (`ADV`, `NOV`, ...) translated to its full
name (`"Advanced"`, `"Novice"`, ...), added ALONGSIDE `division` rather
than replacing it.** Todd asked for `division` itself to become the full
name; not done that way on purpose -- `merge_wsdc.py`'s own existing
comment already documented why not: `division` stays the abbreviation
through both this file and `normalized_results.csv` specifically because
`route_competitions.py`'s routing lookup, and every join/slot key before
it, compares on the abbreviation, so translating it this early would
break that. Added a new column instead, using the exact same
`load_division_names()` lookup (`constants.py`) `route_competitions.py`
already uses for its own `wsdc_division` output column and
`merge_conflicts.csv` already uses for `wsdc_division` there too --
`division_names` was already being loaded in `merge_wsdc.py`'s `main()`
for that second use, just not applied to `merged_results.csv` itself
until now. Verified live: all 12 recognized abbreviations translate
correctly (`ADV`->`Advanced`, `NOV`->`Novice`, `INT`->`Intermediate`,
... `TCH`->`Teacher`), blank `division` stays blank `wsdc_division`
(157,423 rows). Confirmed no interaction with `route_competitions.py`,
which builds its own `wsdc_division` output column straight from
`division` (the abbreviation) and re-translates it independently at
write time, never reading this new column at all -- re-ran the full
downstream pipeline to confirm: identical 403,558/54,930/149,259/21,889
routing split. Row count unchanged (629,636) -- purely additive.
`schemas.md` updated for `merged_results.csv`.

**[64]** 2026-09-18 — **`eepro_clean.py`'s `place` fallback (for
"Count"-header rows the page gives no Count number at all) now sorts by
Sum in whichever direction that specific table's own point scale says
is better, instead of assuming "lower is better" for every table.**
Todd pointed out eepro's `Alt` column carries more precise alternate
data than what "just infer alternates from Sum ties" would give -- while
verifying that (already correctly handled since `[59]`, confirmed
against Todd's own pasted example: "DC Swing eXperience 2024"'s "Jack &
Jill Leader Advanced Prelims", where two competitors tied at the exact
same Sum, 24.5, get correctly split into `Y` and `A1` straight from
their own `Alt` cells), the SAME table's `place` values turned out
wrong. Root cause: that table's own header legend reads "Y=10,
ALT1=4.5, ALT2=4.3, ALT3=4.2, N=0" -- a HIGHER Sum wins here -- but
`[60]`'s fallback-rank fix (verified only against MADjam 2019's
"Strictly Swing Sophisticated Prelims", legend "Y=1, ALT1=2.1, ..., N=3",
where a LOWER Sum wins) assumed the low-is-better direction universally.
Checked the whole corpus before fixing: all 3,408 Count-header tables
have a parseable "Y=.../N=..." legend, and there are exactly two
conventions in real use -- `Y=10,N=0` (3,036 tables, 89%) and `Y=1,N=3`
(the other 372, 11%) -- meaning `[60]`'s fix had the fallback ranking
backwards for the 89% majority. The misleading part: BOTH conventions
share the exact same "lowest sum used as tiebreaker" boilerplate phrase
in the page's own text regardless of which one actually applies, so that
phrase can't be used to tell them apart -- only the real `Y=`/`N=`
numbers can. Fixed by parsing each table's own legend (`re.search(r"Y=
([\d.]+).*?N=([\d.]+)", ...)`, done once per table in `parse_tables()`,
comparing the two numbers directly) and sorting the fallback group
`reverse=` that result instead of a hardcoded ascending sort. Verified
live: "Jack & Jill Leader Advanced Prelims"'s non-promoted group now
reads Brittney Bush (Sum=24.2, the best of that group, closest to the
callback line) at `place=27` (right after the promoted group's last
Count, 26) through Michael Blackburn (Sum=0, all `N`s, the true worst)
at `place=41` -- exactly reversed from before this fix, and MADjam
2019's own already-correct example (a `Y=1,N=3` table) re-verified
unchanged. Row count unchanged (137,056). Re-ran the full downstream
pipeline: identical numbers throughout (601/710 crosswalk match,
486,711 normalized, 629,636 merged, same 403,558/54,930/149,259/21,889
routing split) -- like `[60]`, this only ever touches non-final `place`
values on rows the page gives no Count number for, which
crosswalk/identity/routing logic doesn't key on. The true scope of rows
whose `place` actually changed from `[60]`'s output wasn't quantified
(the pre-fix file wasn't kept) -- likely substantial, given 89% of
tables were affected, but bounded to each table's own non-promoted
group only (the promoted group was already correct in both versions,
since it's always trusted directly from the page's own Count number).

**[65]** 2026-09-18 — **New `partner_name` / `partner_identity` columns in
`merged_results.csv`: whoever a competitor danced with for that row,
captured at the SOURCE (`normalize_sources.py`), with a WSDC-placement
fallback in `merge_wsdc.py` for rows with no scraped source at all.**
Todd asked for this after using the Flask app's own Partner column
(same-turn feature, place-based join reconstructed after the fact) --
before building it this way, worked through a plan first (see the
in-conversation writeup) that identified why reconstruction-after-the-
fact has real blind spots a source-level capture doesn't: a shared
`place` value can't disambiguate which leader pairs with which follower
when MULTIPLE couples tie there, and danceconvention's carried-forward
rows (`[51]`/`[54]`) share `place=1` for EVERY competitor who advanced
past a round, meaning basically none of those could ever resolve via a
place-based join even though `dc_clean.py` already knows the real
pairing internally.

Implementation: `split_couple()` (`Crosswalks/dancer_identity.py`,
unchanged) is the ONE place across all four sources' own `*_slots()`
functions where the raw `"X and Y"` pairing text is still intact, right
before it gets discarded after splitting into two rows -- extended each
`*_slots()` function's return tuple with a 7th element,
`partner_raw_name`, set on BOTH resulting slots whenever `split_couple()`
succeeds (blank otherwise -- most commonly a Jack & Jill prelim/semi
round, which randomly re-draws partners each heat with no fixed pairing
to capture on any source, confirmed genuinely absent, not a gap). One
exception found live: danceconvention's switch-division rows never
called `split_couple()` in the first place (`[48]` -- DC's own
`competitorRole` field is unreliable for these, so there was never a
real leader/follower fact to preserve, and by extension no partner fact
either) -- `partner_raw_name` is unconditionally blank there, a genuine
per-source asymmetry, not an oversight. `main()` resolves
`partner_identity` through the exact same `resolve_identity()` /
`dancer_aliases.csv` machinery `identity` itself already uses.

Guarded against asserting someone partnered themselves, two different
ways: `partner_of()` skips setting a partner at all when the two split
names are textually identical (DECISIONS.md [50]'s "Henry Phan and Henry
Phan" duplicate-data-entry shape, or two different people who both
happen to carry the source's own identical redaction placeholder, e.g.
`"******* *******"` on both sides -- can't tell those two cases apart
from text alone, so both are left blank). A SECOND, rarer case turned up
only once this was actually run against the full corpus: `identity` and
`partner_identity` matching even though the raw NAMES were textually
different -- not a bug in this file, but a pre-existing
`dancer_aliases.csv` resolution collision (two genuinely different
people's names both resolving to the same wscid), just never visible
before there was a `partner` column to expose it. Found live: 5
couple-pairs (10 rows), e.g. "Raven McCoy" and "Heber Jairo Lopez
Zalba," both real, clearly different people, both resolving to wscid
23313. Added a second guard comparing the RESOLVED identities (not just
the raw text) and blanking both sides when they match, `redacted`
excepted (that placeholder is shared by design across many different
real people, so `redacted == redacted` isn't a collision at all). The
underlying alias-resolution bug itself is flagged here, not
investigated or fixed -- out of scope for this entry.

For rows with NO scraped source at all (`merge_wsdc.py`'s WSDC-only
rows), `wsdc_finals` -- the SAME unambiguous-only
`(event_id, event_date, division_abbr, role, place) -> {wscid}` index
`load_wsdc_finals_index()` already built for the identity-conflict
tiebreak, now also passed into `merge_wsdc_source()` -- backfills
`partner_identity`/`partner_name` by matching the OPPOSITE role at the
same place; applied both to brand-new WSDC-only rows and to any matched
row whose scraped source came up with no partner of its own. Verified
against the whole `wsdc_placements.csv` corpus BEFORE implementing: of
119,491 WCS finals rows, 116,703 (97.7%) have exactly one opposite-role
person at that same slot; 2,466 (2.1%) have no one on the other side at
all (an asymmetric field); 322 (0.3%) are a genuine tie (multiple
candidates, can't tell which pairs with which) -- both of the latter
left blank, same "don't guess" principle as everywhere else in this
pipeline. Verified live post-implementation: of the actual 143,132
WSDC-only rows in `merged_results.csv`, 89,661 have a genuinely numeric
place and 87,510 of THOSE (97.6%) got a partner, matching the
simulation almost exactly; the other 53,471 WSDC-only rows have a
non-numeric result (`"F"`, finalist-no-rank) and none got a partner --
correctly so, there's no specific place to match an opposite-role person
against when the result itself isn't a number.

Corpus-wide: 287,281 of 629,636 merged rows (45.6%) now carry partner
info, in line with the plan's own ~45% estimate. Zero rows remain
self-referential by identity (guard verified against the whole corpus
post-fix). Re-ran the full downstream pipeline: identical numbers
throughout (486,711 normalized, 629,636 merged, same
403,558/54,930/149,259/21,889 routing split) -- purely additive, never a
join key. Scoped to `merged_results.csv` only, per Todd's own request
(mirrors `[62]`'s `wsdc_result` scoping) -- not propagated to the four
`Modelling/*.csv` files; easy to add if wanted. The Flask app's own
`find_partner()` (same-turn feature) becomes redundant once this ships --
it can read `partner_name`/`partner_identity` straight off the row
instead of its own per-request join, and will be MORE correct doing so
(covering danceconvention's carried-forward rows it currently can't) --
not switched over in this entry, since the app reads from
`merged_results.csv` directly and Todd hasn't asked for that follow-up
yet.

**[66]** 2026-09-18 — **Added "Swing In Bloom 2026" (WDR uuid
`1bfd3bb1-4262-11f0-9a29-0aa72bbce9ea`) to `known_uuids.txt` and scraped
it -- Todd noticed it showing up as a WSDC-only row (no scraped source)
and asked why the danceconvention scrape had missed it.** It hadn't:
`dc_event_editions.csv` has zero events matching "bloom" -- this event
was never on danceconvention.net at all, it ran on
worlddanceregistry.com, a different platform entirely, confirmed by the
URL Todd sent. The real gap was in WDR coverage specifically, and it's
structural, not a scraping bug: `wdr_discover.py`'s own module docstring
already documents why -- WDR "has no sitemap, no directory listing and
no search," so discovery is the union of four imperfect channels
(Wayback Machine CDX, Common Crawl -- already measured and documented as
finding "close to zero" for this domain -- a local-cache grep of the
other three sources' own scraped HTML for stray WDR links, and a manual
`known_uuids.txt` escape hatch). None of the first three has any way to
find a brand-new event's UUID before something/someone has archived or
linked to it publicly -- confirmed live running `wdr_discover.py` after
adding the UUID: wayback/commoncrawl/local_cache contributed 0 new
candidates between them, only the manual channel found it. Scraped
(`wdr_scrape.py harvest`), cleaned (`wdr_results.csv` 4,824 -> 5,490
rows), and ran the full downstream pipeline: crosswalk match 601/710 ->
602/711 (the new event itself matched to WSDC), normalized 486,711 ->
487,523, merged 629,636 -> 630,357, routing
403,898/54,989/149,581/21,889. Verified live: wscid 8870's two rows for
this event that were previously WSDC-only placeholders (partner known
only via the `[65]` WSDC-placement fallback) now show real scraped data
from `worlddanceregistry` -- including a whole "Goose - Final" division
that wasn't represented AT ALL before, since it isn't a WSDC ladder
division and so had no WSDC placement record, fallback or otherwise, to
stand in for it.

**[67]** 2026-09-23 — **New `Analysis/Todd's Scratch/load_wsdc_clone_backup.py`:
converts "wsdc clone backup.sql" (a 224MB Navicat/mysqldump export of
WSDC's own live MySQL database -- 32 tables, `dancers`/`placements`/
`competitions`/`events`/`tiers`/..., 406,024 rows, sitting on the WSDC
shared drive) into a native DuckDB file, ATTACHed into "sql
workspace.ipynb" as a `wsdc_clone` schema (e.g. `wsdc_clone.placements`)
for Todd to explore.** This is WSDC's own authoritative source data --
richer and more direct than the public-site scrape `wsdc_dancers.csv`/
`wsdc_placements.csv` are built from (e.g. `placements` already carries
`leader_id`/`follower_id`/`leader_points`/`follower_points` directly, no
reconstruction needed).

`brew install mysql` (the first approach, Todd's own initial choice) hit
a real blocker: this machine's Command Line Tools are too outdated for
Homebrew's mysql formula, needing a `sudo` action outside what's
reasonable to do unilaterally. Todd's direction once that came up:
parse the dump directly instead, no MySQL server at all.

DuckDB can't read the dump's raw SQL text as-is -- confirmed live,
its parser rejects MySQL's backtick-quoted identifiers outright
(`CREATE TABLE ...(\`id\` int...)` is a syntax error) and doesn't apply
MySQL's backslash string escaping the same way. Rather than regex-edit
the dump's SQL text into DuckDB-compatible SQL text (real risk of
subtly corrupting an escaped string, e.g. `'Jack & Jill O\'Rama'`, a
real value found live in the `audits` table), `load_wsdc_clone_backup.py`
parses each `CREATE TABLE`/`INSERT` statement itself with a proper
character-by-character tokenizer (not regex-splitting), converting every
MySQL literal into a real Python value (`None`/`str`/`int`/`float`/
`bytes`) and inserting via DuckDB's own parameter binding -- the same
mechanism DuckDB's driver already uses correctly for `?` placeholders,
so there's nothing to re-escape by hand at all. One MySQL-specific gap
found live and handled: MySQL's "zero date" placeholder (`0000-00-00`,
historically valid there with no strict-mode validation) isn't a valid
date under standard SQL -- DuckDB rejected it outright on the first
run ("date field value out of range") -- converted to `NULL`, which is
what it actually means. MySQL type -> DuckDB type mapping documented in
the script itself (unsigned ints get DuckDB's own native `UINTEGER`/
`UBIGINT`/etc rather than widening everything to `BIGINT`; `tinyint` is
NOT assumed to mean boolean, kept as a plain integer, since this dump
has at least one column using tinyint values above 1).

Verified live before trusting it: parsed row counts for all 32 tables
matched the raw file's own `grep -c "^INSERT INTO"` counts exactly (e.g.
121,495 for `placements`, 28,574 for `dancers`, 147,043 for
`geonames_cities`) -- zero rows silently dropped or malformed. Spot-
checked the escaping-sensitive "O'Rama" audit row: round-tripped with
the apostrophe intact. Output written to
`config.dest_dir("wsdc_clone_backup")/wsdc_clone_backup.duckdb` --
outside the git repo entirely (same as every other derived-data output
in this pipeline), so no `.gitignore` change needed. "sql
workspace.ipynb"'s load cell now `ATTACH`es this file read-only under
its own `wsdc_clone` schema (not merged into the notebook's existing
bare-name tables) specifically so `wsdc_clone.dancers`/
`wsdc_clone.placements` stay unambiguous against the notebook's own,
differently-sourced `wsdc_dancers`/`wsdc_placements` CSV tables. Unlike
every CSV table in this notebook (loaded all-`VARCHAR` on purpose, per
the notebook's own docstring), `wsdc_clone`'s tables keep their real
converted types. One-time/manual: re-run `load_wsdc_clone_backup.py` by
hand if the backup file itself is ever replaced on the shared drive --
not wired into the regular scrape/clean pipeline, since it's a
manually-provided external file, not something this repo scrapes
itself.

**[68]** 2026-09-23 — **New `Analysis/Todd's Scratch/extract_scoring_software.py`:
scans all 530 files in the "WSDC Results Form" shared-drive folder
(526 .xlsx + 4 .numbers, "2023 Events".."2026 Events") for each event's
own "Scoring Software:" field, matches each file to a `wsdc_event_id`
via its own "Event Name:" field (against `wsdc_event_editions.csv` --
the same event_id space `merged_results.csv` already uses), and writes
`scoring_software.csv` (`wsdc_event_id`, `scoring_software` -- Todd's
own requested two columns, one row per confidently-matched file) plus
`scoring_software_unmatched.csv` (filename/extracted fields/reason, for
everything NOT confidently resolved -- logged rather than guessed,
same discipline as everywhere else in this pipeline).**

Two structural findings before any matching logic: (1) the label's ROW
position isn't fixed -- confirmed live across a same-day sample spanning
all four years, at least two real template variants exist (one with an
extra title row, pushing "Scoring Software:" from row 6 to row 8) -- so
this searches every cell for the label text rather than reading a fixed
cell. (2) one real file ("Swing In Bloom wsdc-surcharge-report (22).xlsx")
has a numeric-typed cell literally containing the text "(None)", which
`openpyxl` refuses outright ("could not read worksheets... invalid
XML") -- switched to `python_calamine`, which reads it fine; the 4
native Apple Numbers files needed `numbers_parser` instead, same
label-search logic applied to both.

Matching a form's own free-text event name to `wsdc_event_editions.csv`
turned out to be the harder half of this, and went through three real
iterations, each triggered by a confirmed live failure, not
speculation:
  - **v1** (plain `difflib.SequenceMatcher.ratio()`, year-filtered by
    the file's own folder): wrong on short/abbreviated names -- "MADjam"
    scored below threshold against its own registry name, "MADjam (Mid
    Atlantic Dance Jam)," because ratio penalizes the length mismatch
    even though it's an exact substring. Worse, sometimes confidently
    WRONG: "Global Grand Prix Swing Dance Championships 2023" matched
    "Liberty Swing Dance Championships" over the real answer, "Global
    Grand Prix - West Coast Swing Reunion," because the two irrelevant
    events happen to share a longer literal run of characters
    ("Swing Dance Championships") than the real match shares with its
    own distinctive brand name.
  - **v2** (added substring containment, word-set Jaccard overlap, and
    a shared-leading-word-prefix bonus, keeping the max of all four):
    fixed the above, but surfaced a NEW failure mode verified live:
    short strings give plain ratio a lot of undeserved credit from
    coincidental character overlap -- "Flowstate" vs "Westy Nantes"
    (two unrelated events) scored 0.57 on ratio alone, clearing the
    0.55 pass threshold. Fixed by only trusting ratio when both strings
    are >=12 characters.
  - **v3** (three more confirmed live cases): a leading "The " defeated
    substring containment even when everything after it matched exactly
    ("The Waterloo Ontario Open" vs the registry's own "Waterloo Ontario
    Open West Coast Swing Championships") -- stripped as a normalization
    step. Acronym periods split single letters into separate tokens
    ("C.A.S.H. Bash" -> "c a s h bash," not "cash bash") -- periods now
    stripped before the generic non-alphanumeric-to-space step. A
    country abbreviation with no textual relationship to its expansion
    ("The NZ Open" vs "New Zealand Open") needed an explicit, narrowly-
    scoped exception -- `ABBREVIATIONS = {"nz": "new zealand"}`, one
    entry, added only after confirming this exact case, not a
    speculative dictionary. Also added a word-level superset signal
    (every word of the shorter name appears somewhere in the longer
    one, just not contiguously) for cases like "BTO Open" vs the
    registry's "By-Town Open (BTO)," where the abbreviation sits at the
    end in parentheses rather than contiguous with the rest.

Verified live before trusting the final run: re-audited every match
scoring below 0.75 by hand after each iteration (down to a single case
by v3, "Asia WCS Open 2025" -> "Asia West Coast Swing Open," confirmed
correct -- it's the only "Asia"-named event in `wsdc_event_editions.csv`
for 2025 at all). Final tally: 449 of 530 files matched (84.7%), 81
unmatched and logged -- 67 of those are ALL from 2023 specifically
(confirmed: 100% of the "no Scoring Software: label found" cases),
meaning that field was added to the WSDC form template starting in
2024 and genuinely doesn't exist on the 2023 version, not a parsing
gap; the remaining 14 are genuine name-matching misses (8 too
ambiguous to call, e.g. "Capital Swing Convention" (0.92) vs "Swing In
Capital" (0.92) -- a true tie between two real, plausible events -- 5
below threshold, 1 file with no "Event Name:" label at all). The same
`wsdc_event_id` legitimately repeats across multiple rows in the output
(187 distinct event_ids across 449 rows) -- a recurring event gets one
row per year/edition matched, and 42 of those ids show more than one
distinct `scoring_software` value across editions, which is real,
expected data (an event switching software providers between years),
not a bug. Output: `config.dest_dir("wsdc_scoring_software")/
scoring_software.csv` and `.../scoring_software_unmatched.csv`, outside
the git repo like every other derived output in this pipeline.
One-time/manual, like `[67]`: re-run by hand if the shared-drive folder
gets new files.

**[68a]** 2026-09-23 — **`find_label_value()` fix: stops instead of
misreading the NEXT field's label as this field's value, when the real
value is genuinely blank.** Found while summarizing `[68]`'s own output
for Todd: two "ColoradoCountryClassic2026" files (identical form,
submitted twice) have a genuinely empty "Scoring Software:" cell (a
paper-scored event, no software used at all), immediately followed on
the same row by the next field, "Paper/Tablet:" -- the old
"first non-empty cell to the right" logic kept scanning past the blank
value cell and returned the literal text "Paper/Tablet:" as if it were
the scoring software used. Fixed: scanning now stops and returns `None`
the moment it hits another cell that itself looks like a label (ends
with `:`), rather than continuing past it. Verified live: both files
correctly move from `scoring_software.csv` (wrongly showing
`"Paper/Tablet:"`) to `scoring_software_unmatched.csv` (reason: "no
'Scoring Software:' label found," accurate -- there genuinely isn't one
filled in). One real, legitimate `"-"` value (Sea Dance Fest 2024,
literally entered as their answer, presumably meaning "none/paper") is
unaffected -- it's followed by more blank cells, not another label, so
the original "first non-empty cell" logic still correctly reaches and
returns it. Final count: 447 matched (down 2 from `[68]`'s 449), 83
unmatched (up 2) -- outputs regenerated.

**[69]** 2026-09-24 — **Full repo restructure into a 5-layer data
convention (`01_raw` -> `02_intermediate` -> `03_primary` ->
`04_feature` -> `05_model_input`), done as one single migration, not
phased.** Todd's own framing: two new data sources are joining this
pipeline soon (WSDC's shared-drive spreadsheets and MySQL backup, `[67]`/
`[68]`, plus likely more scoring-system SQL dumps down the line), and
this repo is about to be shared with a team -- the flat `raw/scrapes/
<source>/` layout (raw cache and cleaned CSVs colocated) and one-off
scratch scripts for new sources didn't scale to either goal. Confirmed
decisions, in order:

  1. Split raw cache from cleaned output on the DATA side: `01_raw/
     <source>/` (cache + scrape-state files like `_checked.json`,
     `_discovered_ids.json`, `events.csv`) vs `02_intermediate/<source>/`
     (the tidy `*_results.csv`/`*_event_editions.csv`/`*_rejections.csv`
     files) -- reversing `[30]`/`[31]`'s same-day revert of exactly this
     split, done deliberately this time as part of a larger, considered
     restructure rather than in isolation.
  2. CODE is grouped by source, not mirrored across all 5 data layers --
     each source's scrape+clean scripts live together under `sources/
     <name>/`. Cross-source stages (crosswalk, merge) get their own
     layer-numbered code folders (`03_primary/crosswalks/`,
     `03_primary/merge/`) instead.
  3. The 2 new external sources (WSDC results-form spreadsheets, WSDC
     MySQL backup) read LIVE from the shared drive every run, no local
     raw copy -- Todd's explicit choice over the recommended
     snapshot-for-audit-safety alternative. They have no `01_raw/`
     presence at all, only `02_intermediate/wsdc_results_forms/` and
     `02_intermediate/wsdc_mysql_backup/`.
  4. `Crosswalks/` folds into `03_primary/` (entity resolution = joining
     into business entities); `Modelling/` becomes `05_model_input/`, not
     `05_models` (`route_competitions.py`'s output is routed,
     analysis-ready data, not a fitted statistical model); `04_feature/`
     is created empty now (Todd has concrete plans for it), data-side
     only -- no matching empty code folder.
  5. The old bare `wsdc` source is renamed `wsdc_registry` throughout
     (code, data, and every cross-reference), to disambiguate it from the
     two new `wsdc_results_forms`/`wsdc_mysql_backup` sources.

Concrete mapping: `Scrapes/<source>/` -> `sources/<source>/` (code,
same nesting depth, `sys.path.insert` counts unchanged); `Crosswalks/`
and `"Merge and Clean"/` -> `03_primary/crosswalks/` and
`03_primary/merge/` (one level deeper -- `sys.path.insert` bumped from
one `".."` to two); `Modelling/` -> `05_model_input/` (same depth,
unchanged); the two `Analysis/Todd's Scratch/` scratch scripts
(`extract_scoring_software.py`, `load_wsdc_clone_backup.py`) moved into
their own new `sources/wsdc_results_forms/` and `sources/
wsdc_mysql_backup/` folders and now write to `02_intermediate/` instead
of a flat top-level data folder; `wsdc_lookup_app.py` and the 3
exploratory notebooks stayed in place (downstream consumers, not
sources) with just their path constants updated.

Data moved with whole-directory `mv` (same technique as `[31]` --
`wsdc`'s raw cache alone is ~27,821 files, too many for a glob argument
list): each scraped source's folder renamed wholesale onto `01_raw/
<source>/`, then only the small known set of clean CSVs moved out to
`02_intermediate/<source>/`, never globbing the raw cache. Hit exactly
the ordering hazard flagged beforehand: `config.dest_dir()` auto-creates
any path it's asked for, and the empty `05_model_input/` created ahead
of time by the layer-setup step caused `mv Modelling 05_model_input` to
nest `Modelling/` *inside* it rather than rename onto it -- caught
immediately by checking `ls` after each move, fixed by flattening the
nested folder back up one level. No other step hit this, since every
other target didn't already exist when its `mv` ran. Discarded, not
migrated: `raw/dumps/` (empty, unused since `[31]`) and `Modelling/
merge_conflicts.csv` (a stale pre-`[49]` duplicate -- the real one is
`"Merge and Clean"/merge_conflicts.csv`, now the sole `03_primary/merge/
merge_conflicts.csv`). A real bug caught during migration, not just a
doc gap: `wdr_discover.py`'s `local_cache_candidates()` independently
reconstructed `raw/scrapes/<source>` rather than reusing `DEST`, which
would have silently stopped finding local-cache candidates post-move
without ever raising an error -- fixed to build off `01_raw/<source>`
like everything else.

Pending work from earlier this session (`[66]`-`[68a]`) was committed
separately first, so the restructure itself landed as its own clean,
reviewable rename-heavy commit rather than mixing in unrelated content
changes -- Todd's explicit choice when asked.

Verified live, full downstream re-run post-migration, every number
identical to the pre-migration baseline: event crosswalk 602/711
(84.7%); dancer identity 16,872 resolved (121 conflicts); normalized
487,523 rows; merged 630,357 rows; routed 403,898/54,989/149,581/21,889
(sums to 630,357); `wsdc_results_forms` 447 matched/83 unmatched;
`wsdc_mysql_backup` regenerated, all 32 tables present. `readme.ipynb`
and all 3 `Analysis/Todd's Scratch/` notebooks re-executed top to bottom
via `jupyter nbconvert --execute` with zero errors and zero unexpected
`None`s; `sql workspace.ipynb` loaded all 61 tables (29 CSVs + 32
`wsdc_clone.*`), same count as before the move. `wsdc_lookup_app.py`
smoke-tested live: looking up wscid 8870 (Todd Coulthard) against the
new `03_primary/merge/merged_results.csv` path returned all 51 results
correctly.

**[70]** 2026-09-24 — **`[69]`'s "group code by source" decision reversed:
CODE now mirrors the 5-layer convention directly too, not just DATA.**
Todd's own correction after seeing the resulting tree: `sources/<name>/`
still put a scrape script and its clean script side by side in one
folder, which defeated the point of separating "raw" from "intermediate"
on the code side the same way `[69]` already did on the data side. Fixed
by creating this repo's own flat `01_raw/` and `02_intermediate/` code
folders (siblings of the existing `03_primary/`/`05_model_input/`) and
moving every `*_scrape.py`/`wdr_discover.py`/sidecar file into `01_raw/`,
every `*_clean.py` into `02_intermediate/`, with the source-prefixed
filename (`eepro_`, `dc_`, `sd_`, `wdr_`, `wsdc_`) doing the
disambiguation within each now-flat folder instead of a subfolder --
verified no filename collisions before moving (`sources/` had none, so
neither does the flat layout). `extract_scoring_software.py` and
`load_wsdc_clone_backup.py` land in `02_intermediate/` alongside the
`*_clean.py` scripts, not `01_raw/` -- consistent with `[69]`'s decision
that these 2 external sources have no `01_raw/` presence at all (read
live from the shared drive, write straight to `02_intermediate/`).
`sources/` removed entirely.

Every moved file is now 1 level deep from repo root instead of 2, so
every `sys.path.insert` count for the `config` import dropped from two
`".."` to one; the two doc-comment `../../DECISIONS.md` references (in
`wdr_discover.py` and `wdr_clean.py`/`dc_clean.py`) became `../`.
`wdr_discover.py`'s own comment about `known_uuids.txt` living "in this
folder, not raw/" was reworded -- both scripts now sit in this repo's
own `01_raw/` code folder, the same name as (but a different location
from) the DATA root's `01_raw/worlddanceregistry/`, so the old wording
no longer disambiguated anything.

One real slip during this move, caught immediately, not shipped: the
first attempt ran every `mv` before the target `01_raw/`/`02_intermediate/`
code folders existed (they'd never been created, since code never
mirrored the data layers before `[69]`), so all 15 `mv`s failed --
but the `rm -rf sources` at the end of that same script ran anyway
(bash's `set -e` didn't stop it) and deleted the originals, which had
never actually moved. No data lost: every file was already committed in
`[69]`'s own commit, so `git checkout -- sources/` restored them intact
before retrying the move correctly, this time as individually-checked
`mv` commands rather than one unguarded script.

Verified live: `py_compile` on all 13 moved `.py` files; the config
import resolves to the real repo-root `config.py` from the new 1-level
depth; all 5 `*_clean.py` scripts and both external-source scripts
re-run from their new locations and reproduce the exact same numbers as
`[69]`'s own verification (137,056/70,959/173,527/5,490/198,939 rows;
447/83 scoring-software match; all 32 `wsdc_clone` tables); `sql
workspace.ipynb` re-executed clean. No DATA-side path changed at all --
this was a pure code-location move, `dest_dir()` calls untouched.

**[71]** 2026-09-24 — **`[69]`'s "read live, no local raw copy" decision
reversed for both external sources.** Todd's own correction, after seeing
the finished tree, that these 2 sources were the only ones with no
`01_raw/` presence at all -- inconsistent with every other source, and
losing the audit trail/offline-availability benefit a raw copy gives
(the original recommendation this decision had turned down in the first
place). Reversing it well means `01_raw/` has to stay current on its own,
not just get a one-off snapshot that goes stale -- so each source gained
a small fetch script matching the `*_scrape.py` pattern every other
source already has, rather than folding the copy into the existing
processing script:

  - `01_raw/fetch_wsdc_results_forms.py` (new) -- syncs the shared
    drive's "WSDC Results Form" folder (530 files, 4 year-subfolders)
    into `01_raw/wsdc_results_forms/`, preserving the year-subfolder
    layout `extract_scoring_software.py`'s own discovery logic depends
    on. Incremental: a file already present locally at the same size is
    never re-copied (`shutil.copy2`, same idempotent-skip idea as every
    other scraper's resume-safety, e.g. eepro's cache-skip-if-exists).
  - `01_raw/fetch_wsdc_mysql_backup.py` (new) -- same idea for the single
    224MB `wsdc clone backup.sql` file, into `01_raw/wsdc_mysql_backup/`.
  - `02_intermediate/extract_scoring_software.py`'s `FORMS_DIR` and
    `02_intermediate/load_wsdc_clone_backup.py`'s `SOURCE` both
    repointed from `config.wsdc_shared_drive()` to the new local
    `01_raw/` copy -- neither script touches the shared drive directly
    anymore, matching every `*_clean.py`'s own "reads `01_raw/`, writes
    `02_intermediate/`" shape exactly.

Verified live: both fetch scripts run clean against the real shared
drive (224MB `.sql` copied in one shot; 530/530 form files copied across
4 year folders), a second run of each correctly skips every file as
already up to date, and both process scripts re-run against the new
local copy reproduce the exact same numbers as `[69]`'s own verification
(447 matched/83 unmatched; all 32 `wsdc_clone` tables, same row counts
per table). `sql workspace.ipynb` re-executed clean against the
regenerated `.duckdb` file.

**[72]** 2026-09-25 — **`05_model_input/route_competitions.py` replaced
by `03_primary/merge/calculated_fields.py`: `competition_bucket` is now
ONE computed column on the merge table, not a reason to split it into
four separate files.** Todd's own correction after seeing the finished
tree: a competition's WSDC-evidence category is a per-row fact about
`merged_results.csv`, the same kind of thing `wsdc_division` (`[63]`)
already is -- fragmenting the table into four files to express it broke
the "03_primary is the joined, enriched business-entity table" idea `[69]`
set up in the first place, and forced every downstream consumer to know
which of four files to open rather than just filtering one table.

What changed, concretely:
  - New `03_primary/merge/calculated_fields.py`: reads `merged_results.csv`
    plus `wsdc_placements.csv`, computes `competition_bucket` with the
    EXACT same evidence `route_competitions.py` used (`wsdc_index` built
    from confirmed WSDC placements, independent of which rows happened to
    join or end up WSDC-only, so a prelim row or an unresolved identity
    still gets the right bucket by way of any other record in the same
    (WSDC event, division) competition that does), and writes
    `competitions.csv` -- every `merged_results.csv` column unchanged,
    plus that one new column. No column renaming: `route_competitions.py`
    used to rename `event`->`event_name`, `identity`->`wsdc_id`,
    `raw_name`->`competitor_name`, `source`->`other_source`,
    `source_url`->`other_source_url` for its four "final" files; that
    renaming served no purpose once there's only one output table, so
    `competitions.csv` keeps `merged_results.csv`'s own native names
    throughout. It also no longer re-translates `division` to a full
    name at write time -- `merged_results.csv` already carries that as
    `wsdc_division` (`[63]`, added by `merge_wsdc.py`), so
    `load_division_names()` isn't called here at all, removing a
    redundant computation `route_competitions.py` used to duplicate.
  - `competition_bucket` values renamed to be self-explanatory out of
    context (previously the four FILENAMES carried that meaning, so the
    internal values could be terse): `"leveled"` -> `"wsdc_pointed_leveled"`,
    `"other"` -> `"wsdc_pointed_other"`, plus `"wsdc_event_other"` and
    `"non_wsdc_event"` unchanged. Matches naming `competitor 8870
    history.ipynb` had already independently invented for this exact
    concept (see below) -- picked over `[72]`'s own draft internal names
    specifically to match that existing precedent.
  - `05_model_input/` removed entirely, both code (`route_competitions.py`)
    and data (the four `wsdc_event_pointed_leveled_competitions.csv`
    etc. files) -- nothing else used that layer, and Todd confirmed nothing
    should replace it there; `04_feature/` remains the only intentionally-
    empty reserved layer.
  - Every doc-comment cross-reference to `05_model_input/route_competitions.py`
    across `constants.py`, `merge_wsdc.py`, `normalize_sources.py`,
    `dancer_identity.py`, `dc_clean.py`, `sd_clean.py` updated to point at
    `calculated_fields.py`/`competition_bucket` instead (`DECISIONS.md`
    entries themselves are append-only and were left untouched).
  - `readme.md`/`schemas.md` updated: the old `## 05_model_input/` schema
    section is now a `### competitions.csv` subsection under
    `## 03_primary/merge/`, documented as "same as `merged_results.csv`
    plus `competition_bucket`" rather than re-listing every column.
  - Four notebooks updated: `readme.ipynb`'s final cell now does
    `competitions["competition_bucket"].value_counts()` instead of
    looping over 4 files; `sql workspace.ipynb`'s `CSV_FILES` swaps the
    four routed files for one `competitions.csv` entry; `competitor 8870
    history.ipynb` (which had already independently invented a
    `competition_bucket` column by concatenating the four files and
    tagging each with its own bucket name -- exactly the gap this
    decision closes) now reads `competitions.csv` directly, no
    concatenation needed; `merged table summaries.ipynb` filters
    `competitions.csv` by `competition_bucket` into the same three
    `leveled`/`other_pointed`/`wsdc_event_other` DataFrames its charts
    already expected, and its `_grouped()` helper's column references
    updated to `merged_results.csv`'s native names (`wsdc_event_date`,
    `source`, not the old `event_date`/`other_source`).
    `wsdc_lookup_app.py` untouched -- it already read `merged_results.csv`
    directly, never the routed files, so nothing about it needed to
    change.

Verified live: `calculated_fields.py` reproduces the exact routing
`route_competitions.py` used to produce, as row COUNTS now grouped by
`competition_bucket` instead of split across files -- 403,898
`wsdc_pointed_leveled`, 54,989 `wsdc_pointed_other`, 149,581
`wsdc_event_other`, 21,889 `non_wsdc_event` (identical to every prior
verification of this same split, back to `[69]`). Full pipeline re-run
end to end (crosswalk through `calculated_fields.py`) reproduces every
number unchanged (602/711 crosswalk; 16,872 resolved/121 conflicts;
487,523 normalized; 630,357 merged). All 4 notebooks re-executed clean
via `jupyter nbconvert --execute`; `sql workspace.ipynb`'s new
`competitions` table loads all 630,357 rows; `wsdc_lookup_app.py`
smoke-tested live, still returns all 51 results for wscid 8870.

**[73]** 2026-10-08 — **danceconvention divisions only get a WSDC
`division` when DC's own `divisionType` is `RANDOM_PARTNER` (Jack &
Jill), not from division-name text alone.** Found from a row Todd flagged:
Shooba Dooba Swing 2024's "AM Intermediate" final was bucketed
`wsdc_pointed_leveled` despite having no `wsdc_result` anywhere. Its
`divisionType` is `PROAM_JNJ`. `extract_level()` exempted
danceconvention from the J&J-marker text check on the stated grounds that
"dc_clean.py already filters to divisionType == RANDOM_PARTNER" -- true
when written, stale since `[38]` made `dc_clean.py` keep every
divisionType. "am intermediate" carries no "pro", so `PRO_AM_RE` missed it
too, and it normalized to `INT` -- sharing a `division` with the real
Intermediate J&J at the same event, so it inherited that competition's
`competition_bucket`, AND four dancers who made both finals had WSDC's
placement (`F`, 1 point) attached to their Pro-Am row as well as their
real J&J row (`merge_wsdc.py` keys on division code, not raw division),
double-counting points.

Across the whole DC cache, 10 non-`RANDOM_PARTNER` contest names were
getting a division code: `PROAM_JNJ` "AM/Am Novice", "AM/Am
Intermediate", "Jack'n'Jill Newcomer"; `OPEN_COUPLE` "WSDC SS Novice",
"WSDC SS Intermediate", "Master's Choice"; `RANDOM_COUPLE` "Masters J&J".

What changed:
  - `dc_clean.py` writes a new `division_type` column (DC's
    `divisionType`, verbatim) on every `dc_results.csv` row.
  - `extract_level()` takes `division_type`; for danceconvention it
    replaces the text J&J check with `division_type == "RANDOM_PARTNER"`
    (exclusions still apply first). Both danceconvention call sites pass
    it -- `normalize_sources.py`'s `dc_slots()` and `dancer_identity.py`'s
    own slot extraction, so Pro-Am rows also stop feeding place-based
    identity triangulation.
  - `schemas.md` documents the new column.

Verified live (re-ran `dc_clean.py` through `calculated_fields.py`):
830 rows lost a division code (am novice 221, am intermediate 136,
master's choice 58, wsdc ss intermediate 9, wsdc ss novice 6, plus the
same-named-as-real-J&J contests) and moved to `wsdc_event_other`
(`wsdc_pointed_leveled` -373, `wsdc_pointed_other` -64,
`wsdc_event_other` +457). One more name resolves (16,872 -> 16,873,
ekaterina kurganova -> 13811), none changed or lost. Crosswalk unchanged
(602/711). WSDC placements attached to more than one scraped row: 48 -> 29
(cross-division 36 -> 17); the remaining 29 are separate problems, not
division-text ones (wrong-year crosswalk matches, and parallel
CSDC/AANCE finals of the same competition), handled separately.

**[74]** 2026-10-08 — **Every WSDC placement now attaches to at most one
scraped competition: one-to-one event crosswalk per source, CSDC/AANCE
parallel finals excluded, and a `merge_wsdc.py` backstop.** Follow-up to
`[73]`, which left 29 WSDC placements (58 rows) attached to two scraped
rows each. Two separate causes, neither about division text:

  1. Two years of one event crosswalked to the same WSDC edition (12 of
     the 29). `event_crosswalk.py` matches every scraped instance
     independently against WSDC editions within year+/-1, so when WSDC
     has no edition for a scraped year, that year's returning regulars
     still clear the 0.5 recall floor against the NEXT year's edition. All
     four pairs were danceconvention, the earlier year always the weaker
     match: Australasian WCS & Zouk Champs 2016 (0.600) vs 2017 (0.960),
     Shooba Dooba Swing 2017 (0.500) vs 2018 (0.708), Shakedown Swing 2017
     (0.562) vs 2018 (0.906), The Australian Classic 2024 (0.686) vs 2025
     (0.829). Worse than the double-attached points: `dancer_identity.py`
     triangulated the wrong year's finalists onto real wscids by place --
     "kjell schwab" (2016) and "lachlan mcinnes" (2017) were both 12897.
     (`[23]` cited Shakedown Swing 2017 -> August 2018 as a correct "one
     year off" match; it was only unchallenged because the 2018 instance
     hadn't been scraped yet.)
  2. Parallel finals for a different points body alongside WSDC's own (17
     of the 29): eepro's Capital Swing 2026 "Jack & Jill <level> Finals
     (CSDC)" next to "... (WSDC)" for Novice/Intermediate/Advanced, and
     worlddanceregistry's Meet Me in St. Louis 2023 "Jack & Jill - AANCE
     Final - Intermediate - Final" next to the plain Intermediate final.
     Same dancers, different placings, same division code.

What changed:
  - `event_crosswalk.py`: new `one_to_one()` pass after matching -- per
    (source, WSDC edition), only the highest-recall instance keeps the
    match; the other goes to `event_crosswalk_unmatched.csv` with a
    reason naming who took it. Not retried against its next-best
    candidate (the true edition for its year is what's missing). Sharing
    an edition ACROSS sources is still allowed (two platforms covering one
    event).
  - `dancer_identity.py`: "csdc" and "aance" added to `EXCLUSION_TERMS`.
    Checked first against every source's live division names: they match
    only the 9 CSDC eepro divisions and 2 AANCE worlddanceregistry ones
    (the second being an AANCE Strictly, already blank).
  - `merge_wsdc.py`: `wsdc_join_key()` factored out of
    `merge_wsdc_source()`, plus a new `wsdc_displaced_rows()` backstop --
    when one WSDC placement is claimed from more than one scraped
    competition (source, event_edition_id, raw_division, role), only the
    competition with the most WSDC matches overall keeps it; the rest stay
    scraped-only. `main()` prints how many rows it displaced (0 live).
    Deliberately scoped to CROSS-competition claims only: a first version
    picked one owner row per key, which also swept up 149 rows where one
    wscid appears TWICE in the same final and silently changed their
    existing place-conflict handling (190 -> 2 conflicts). Those are a
    separate, pre-existing identity problem (two scraped names resolving
    to one wscid within one final), left as they were.

Verified live (re-ran `event_crosswalk.py` through `calculated_fields.py`):
crosswalk 602 -> 598/711 (exactly the four earlier-year instances);
dancer_aliases 16,873 -> 16,898 resolved, conflicts 121 -> 97, 6 names
moved off a wrong-year wscid (kjell schwab 12897 -> 7898, emma priest,
ingrid van der aa, sergey bessonov, valeriya glukhova re-resolved; paul
crane now unresolved); merge place conflicts 190 -> 151. WSDC placements
attached to more than one scraped competition: 36 (pre-`[73]`) -> 0.
`competition_bucket` vs. pre-`[73]`: `wsdc_pointed_leveled` -1,095,
`wsdc_pointed_other` -101, `wsdc_event_other` +176, `non_wsdc_event` +973.

**[75]** 2026-10-08 — **Manual division overrides: new
`DIVISION_OVERRIDES` table, first entry BTO Open 2023's "pre-novice jack
and jill (wsdc nc)" -> `NEW` (Newcomer).** Todd's correction: at WSDC 324
April 2023 (danceconvention event 7252340, By-Town Ontario Open), the
"pre-novice ... (wsdc nc)" contest IS WSDC's Newcomer division. The text
rule read "novice" and assigned `NOV`, which was wrong two ways: the
contest's 11-per-role final matched 0 of WSDC's Novice placements, and
all 15 of WSDC's Newcomer placements there (5 leader / 10 follower) were
left WSDC-only with nothing scraped to join to.

No general rule fits ("pre-novice" isn't a WSDC term and "nc" isn't
reliably Newcomer elsewhere), so this is a per-contest override rather
than a new keyword:
  - `dancer_identity.py`: `DIVISION_OVERRIDES`, keyed on (source,
    native_event_id, raw division text as written by *_clean.py) -> WSDC
    abbreviation, and `level_for(source, row)`, which checks it before
    falling back to `extract_level()`. Every per-source slot function in
    `dancer_identity.py` and `normalize_sources.py` (8 call sites) now goes
    through `level_for()`, so identity triangulation and the merge always
    agree. Overrides bypass `extract_level()`'s exclusion and J&J checks
    deliberately -- they're the human answer.
  - `schemas.md`: `division` notes the override precedence.

Verified live (re-ran `dancer_identity.py` through `calculated_fields.py`):
the contest now carries `NEW`; 13 of WSDC's 15 Newcomer placements at the
event join to it (9 follower, 4 leader; 2 stay WSDC-only). Every row
outside `wsdc:324:April 2023` is byte-identical to the previous run, and
`dancer_aliases.csv` is unchanged.

**[76]** 2026-10-08 — **Censored contests: new `CENSORED_CONTESTS` set,
first entry Simply Adelaide West Coast Swing 2024's Novice J&J
(danceconvention 8355090 -> WSDC 330 November 2024).** Todd's call:
danceconvention's own page doesn't display these Novice finals properly,
and the data is too irregular to use. Confirmed in the data: the scraped
"final" (24 follower / 6 leader rows) holds only elimination standings
(places 23-38), none of WSDC's 25 real Novice finalists (5 numbered
couples + 15 `F` followers / 5 `F` leaders), and joined 0 WSDC placements.

Different from a `[75]` override -- there is no correct division to
assign; the rows themselves are unusable:
  - `dancer_identity.py`: `CENSORED_CONTESTS`, same (source,
    native_event_id, raw division) key as `DIVISION_OVERRIDES`, and
    `drop_censored(source, rows)`, applied right after every results
    `read_csv()` -- both of `dancer_identity.py`'s passes (placement
    triangulation, plain name match) and `normalize_sources.py`. A
    censored contest neither appears in `normalized_results.csv` nor votes
    on anyone's wscid (its fake places could otherwise triangulate names
    onto the wrong finalists).
  - WSDC's own placements for the competition are untouched -- they still
    arrive through `merge_wsdc.py` as WSDC-only rows, so the competition
    stays in `competitions.csv` with WSDC's authoritative result.
  - Not applied in `event_crosswalk.py`: the censored contest's
    competitors really did attend, so they still count toward roster
    recall.

Verified live (re-ran `dancer_identity.py` through `calculated_fields.py`):
exactly 30 danceconvention rows dropped (70,959 -> 70,929); the
competition now shows WSDC's 25 placements only, all
`wsdc_pointed_leveled`; every other row in `competitions.csv` identical
to the previous run; `dancer_aliases.csv` unchanged.

**[77]** 2026-10-08 — **`round` gains a fourth value, `"quarter"`, and
worlddanceregistry's numbered prelim rounds are labeled by counting back
from the final.** Todd's convention for how competitions name rounds: the
first round is always "prelims", and "quarters"/"semis" are only used
when the field needs them -- final; prelims -> finals; prelims -> semis ->
finals; prelims -> quarters -> semis -> finals. Until now
`normalize_sources.py` only knew prelim/semi/final, so every quarterfinal
was silently labeled `prelim`.

What changed:
  - `round_bucket_from_text()` (eepro, scoringdance, worlddanceregistry's
    final label) recognizes "quarter", checked before "final" so a "Quarter
    Final" label can never read as the final itself.
  - `dc_slots()` maps `dc_clean.py`'s existing positional `"quarters"`
    label to `quarter` instead of collapsing it into `prelim`. All 4
    danceconvention 4-round J&J contests were checked against DC's own
    `roundName` ("Quarterfinals", "Quarters", "1/4 ") -- positional labels
    were right in every case.
  - worlddanceregistry never labels semis or quarters, only "Prelim Round
    N" before "Final". New `wdr_prelim_rounds()`/`wdr_round()` apply the
    convention: per contest (source_url + division text before " - Prelim
    Round N"), the last numbered round is the semi when there are 2+, the
    one before it the quarter when there are 3+, the rest stay prelim.
    `main()` computes this per row before `wdr_slots()` runs, since one row
    alone can't see how many rounds its contest had.
  - Final-only guards: `dancer_identity.py`'s three text-based finals
    checks now reject "quarter" as well as "semi"; `sd_clean.py`'s three
    `"final" in division` checks go through a new `is_final_page()` that
    rejects "quarter". Neither had a live case (scoring.dance writes
    "quarter", not "quarterfinal"), so `sd_clean.py`'s output is
    byte-identical -- they only stop a future "quarterfinal" label from
    silently becoming a final.
  - `schemas.md`'s `round` documents the four values and the convention.

Verified live (re-ran `sd_clean.py`, then `dancer_identity.py` through
`calculated_fields.py`): 6,493 rows moved off `prelim` -- danceconvention
447 -> quarter, eepro 2,626 -> quarter, scoringdance 2,764 -> quarter,
worlddanceregistry 559 -> semi and 97 -> quarter. Round totals now prelim
291,295 / quarter 5,934 / semi 66,265 / final 266,773. No `final` row
changed, so WSDC matching, place conflicts (151), `competition_bucket`
counts and `dancer_aliases.csv` are all identical. The only other column
that moved is `total_competitors` on 1,168 danceconvention rows -- a
correction: DC's prelim and quarter rounds share one raw_division, so
`[61]`'s field size was counting both rounds together (e.g. 197 = 129
prelim + 68 quarter) until they became separate rounds.

**[78]** 2026-10-08 — **scoring.dance prelim/semi/quarter tables take the
clear-majority role when they overlap both sides of the final, instead of
being rejected outright.** Found from a row Todd flagged: Bavarian Open
2024 (WSDC 233 September 2024) Newcomer J&J prelim had 19 rows with no
role. `resolve_roles()` (`[41]`/`[56]`) tags each unlabeled table by
matching its competitors against the same division's final, and rejected
any table matching BOTH final leaders and final followers. Here one dancer,
Moritz Stender, entered both roles -- he's in both prelim tables and
followed in the final -- so the leaders' table matched 10 final leaders
and 1 final follower and was rejected; the followers' table (0 leader
matches) resolved normally.

Measured across the full scoring.dance corpus before changing anything:
only 6 tables were rejected this way. Bavarian Open was the only lopsided
one; the other 5 are "Role Rotation" J&J contests at Bachata events
(4-5 vs 4-5 matches, 245 rows), where dancers swap roles by design and a
blank role is the right answer.

What changed: new `majority_role()` in `sd_clean.py`, used by both the
wsdc_id and name paths of `resolve_roles()` -- one side only -> that side
(unchanged); both sides -> the majority, but only when it has at least
`MAJORITY_MIN_MATCHES` (3) matches and `MAJORITY_MIN_SHARE` (75%) of all
matches; otherwise still rejected to `sd_rejections.csv` as before.

Verified live (re-ran `sd_clean.py`, then `dancer_identity.py` through
`calculated_fields.py`): exactly 19 `sd_results.csv` rows changed (Bavarian
Open 2024 Newcomer prelim, blank -> `leader`), no other column or row
moved; ambiguous-role rejections 6 -> 5 (the Role Rotation tables). In
`competitions.csv` the same 19 rows changed and nothing else -- field sizes
now 19 leaders / 28 followers; `dancer_aliases.csv`, WSDC matching and
bucket counts unchanged.

**[79]** 2026-10-08 — **"johnvitational" removed from `EXCLUSION_TERMS`:
Liberty Swing's Champions J&J finals (2023-2026) now carry `CHMP`, joining
their own prelims.** Todd flagged WSDC 96 (Liberty Swing Dance
Championships) `CHMP` as missing finals for 2023-2026. The finals were
never missing from the scrape -- all four are in `eepro_results.csv`
(9-11 couples each, from `jjfinals.html` in 2023/2024,
`jjchampionsfinals.html` in 2025, and the bottom of the combined
`jjchampions.html` page in 2026). Liberty names that final "Jack & Jill
Champions (Johnvitational) Finals", and "johnvitational" -- inherited from
wcs_elo's `EXCLUSION_TERMS`, never discussed here -- blanked its
`division`, while the same competition's "Jack & Jill Leader/Follower
Champions Prelims" got `CHMP`. So any `division = 'CHMP'` query saw
prelims with no final.

"johnvitational" appears nowhere else in the corpus (only these 4
finals). Removing the term lets the text rule read "Champions" -> `CHMP`;
"invitational" stays excluded (and isn't a substring of "johnvitational").

WSDC itself has NO `CHMP` placements at Liberty for 2023-2026 (every other
division is there), so these finals stay scraped-only: no `wsdc_result`,
no `points`, and the whole competition remains `wsdc_event_other`, same as
the prelims already were.

Verified live (re-ran `dancer_identity.py` through `calculated_fields.py`):
exactly 78 `competitions.csv` rows changed (`division` blank -> `CHMP`, the
four finals), nothing else; `dancer_aliases.csv`, WSDC matching and bucket
counts unchanged.

**[80]** 2026-10-08 — **A competition's first round is always `prelim`:
`relabel_missing_prelims()` fixes sites that called a two-round
competition's first round a "semi".** Todd flagged 7 competitions whose
rounds read `[final, semi]` with no prelim -- by `[77]`'s convention
(prelims always come first; semis/quarters only when needed) the "semi"
is really the prelim. Checked against the source pages first: Capital
Swing 2019 (eepro) Intermediate/Advanced have only "Semis" tables on a
page that carries prelims for every other division; Palm Springs NYE 2018
(eepro) leaders had only a "Semis" table while followers had prelims ->
semis; Warsaw Halloween Swing 2019's own scoring.dance index lists a Novice
semi and final, no prelim. In each case no earlier round exists to find.

Todd's direction: a general rule, not per-contest overrides and not a new
output column. `normalize_sources.py`'s new `relabel_missing_prelims()`
runs over all normalized rows (before `total_competitors`): per (source,
event_edition_id, division, role), `division` set, if no `prelim` exists
the non-final rounds are relabeled counting back from the final (semi ->
prelim; quarter, semi -> prelim, semi). Grouped by division code because
eepro/scoringdance name every round's page differently; `raw_division`
still carries the site's own wording. Every relabel is printed.
Per-role on purpose -- Palm Springs leaders become prelim while its
followers keep prelim -> semi.

Verified live (re-ran `normalize_sources.py` through
`calculated_fields.py`): the rule found exactly Todd's 7 competitions and
nothing else -- 199 rows `semi` -> `prelim`; no other column changed; no
`[final, semi]` competitions remain. WSDC matching, conflicts and bucket
counts unchanged.

**[81]** 2026-10-09 — **`extract_role()` ignores "Leader Tier N"/"Follower
Tier N" phrases, so eepro's tiered WSDC finals split their couples.**
Found by the new data quality notebook's check 7.4 ("couples kept as one
person"). Some eepro events name their finals with WSDC tier metadata for
both roles, e.g. "Jack & Jill Advanced Finals (WSDC) - Leader Tier 4,
Follower Tier 4" or "... Finals - Leader Tier 5/Follower Tier 5".
`extract_role()` took the first role word it found ("follower"), so the
page was treated as single-role and every "A and B" couple on it became ONE
follower row named after both people -- 19 WSDC finals (236 couple rows)
across NEW..CHMP, MSTR and SPH, only 93 of them matching WSDC, and
`dancer_identity.py` had tied 93 such couple strings to a wscid.

Fix: `LEADER_TIER_RE` strips "(leader|follower)s? tier N" before the role
check, so a tier-only mention no longer marks a page single-role and its
couples split leader-first like any other final. Deliberately narrow:
eepro's Pro-Am ("AM Follower PRO Leader") and Hi-Lo ("HI Leader LO
Follower") pages also name both roles, but there the pairing IS the
format and couple order isn't guaranteed leader-first, so they're left
as they were (non-WSDC, `division` blank). Same function feeds both
`dancer_identity.py`'s finals triangulation and `normalize_sources.py`.

Verified live (re-ran `dancer_identity.py` through `calculated_fields.py`):
the 236 couple rows became 236 leader + 236 follower rows, 438 of 472 now
matching a WSDC placement (was 93 of 236), none left unsplit;
`dancer_aliases.csv` lost exactly the 93 couple-string aliases and gained
4 real names (16,898 -> 16,809); the WSDC-only rows those finals now
absorb disappeared accordingly; every other change is those dancers' own
rows at the same events picking up identities. Place conflicts (151) and
displaced placements (0) unchanged.

**[82]** 2026-10-14 — **Typed data from `02_intermediate` onward, Kedro
style: a central `catalog.py`, Parquet files (plus a CSV copy), and every
value cast once, when `02_intermediate` is written.** Todd's ask: tighten
the modelling pipeline by type-casting columns at the proper stages per
Kedro conventions. Before this, every stage wrote and read CSV through
Python's `csv` module, so every value was text at every stage and each
reader re-cast what it needed on the fly (`int(row["place"])`,
`_points_num()`, `r["is_recognized"] == "True"`, `TRY_CAST`/`strptime` in
notebooks). Dates were "June 2024" text, `place` mixed numbers with WSDC's
"F", flags were the strings "True"/"False", and lists were pipe-joined.

Decisions (Todd's choices in parentheses):
  - `catalog.py` (repo root, tracked -- unlike the gitignored `config.py`)
    declares all 26 datasets: layer, folder and every column's type (text,
    integer, decimal, boolean, date, list of text). `save()` casts each
    value to its column's type and raises -- naming dataset, column and
    values -- on anything uncastable or a missing/unexpected column, so a
    bad value fails the stage that produced it. `load()`/`load_df()` read
    typed data back.
  - Layers: `01_raw` untouched; all casting happens in `02_intermediate`
    (every `*_clean.py` and `extract_scoring_software.py` now ends in
    `catalog.save()`); `03_primary` reads typed data and casts nothing.
  - Format: Parquet + a CSV copy alongside (Todd's choice) -- the Parquet
    is what code reads; the CSV is for eyeballing only.
  - Identifiers (wscid, event ids, native ids) stay text: labels, not
    quantities, and `identity` mixes wscids with "n:<name>"/"redacted".
  - WSDC's month-only dates become the 1st of the month.
    `event_edition_id` keeps its "wsdc:96:June 2024" wording.
  - `place` in `merged_results`/`competitions` stays text so WSDC's "F"
    can live in it (Todd's choice); everywhere else `place` is an integer.
  - Blank strings become nulls.

Bugs the typing surfaced or fixed:
  - `dc_event_editions.divisions`: two danceconvention division names
    contain "|" ("pro-am strictly intermediate | follows"); the old
    pipe-joined string split each into two bogus entries. Real lists fix it.
  - `merge_wsdc.py`'s identity-conflict WSDC tiebreak ("WSDC's own wscid
    wins outright", `[49]`) never ran: `place` arrived as text ("3") while
    the WSDC finals index is keyed by integer, so the lookup could never
    match. It now works. No effect today -- no finals slot is covered by
    two scraped sources yet -- but it will fire once one is. The slot's
    WSDC event is also now taken from the row instead of re-parsed out of
    the `event_edition_id` text.
  - 260 eepro rows whose competitor name is a lone non-breaking space are
    now null rather than whitespace; `is_redacted()` treats a missing name
    as anonymous, keeping their identity `redacted` as before.

Verified: every one of the 26 datasets, re-run from 01_raw caches, is
identical (value for value, after casting) to the pre-typing CSV output,
except `dc_event_editions.divisions` (the "|" fix above). All seven
consumer notebooks and `wsdc_lookup_app.py` were switched to typed data
and run end-to-end without errors; spot-checks (Data Quality Check 6.1,
the 2025+ first-point medians, readme's column-fill table, the lookup
app's 51 results for wscid 8870) match their pre-typing values.

**[83]** 2026-10-14 — **`competitions` becomes `results`: renamed, reordered
columns for readers, `division` dropped, and `event_edition_date` holds
each event's actual start date.** Todd's spec for the final table:
`wsdc_event_date` -> `event_edition_date`, `event` -> `event_edition_name`,
`raw_name` -> `competitor_name`, `division` removed (`wsdc_division`
carries it), the dataset renamed to `results`, columns in his order.
`identity`/`partner_identity` keep their names -- Todd's call after seeing
they hold a WSDC id (88.7% of rows), a provisional `n:<name>` (9.8%) or
`redacted` (1.5%), so a "wsdc_id" name would overpromise.

Where: only in the final step, `calculated_fields.py`. `results` is the
consumer-facing contract; `normalized_results`/`merged_results`/
`merge_conflicts` are internal working tables whose join/slot keys use
`division`, `identity` and `wsdc_event_date` throughout -- renaming at the
end leaves that verified logic untouched. `division` still decides
`competition_bucket` before being dropped. `merge_conflicts` keeps its
names (Todd's call). `event_edition_name` keeps each row's own source's
name (Todd's call), so it can differ within one edition.

`event_edition_date`, per Todd ("try to scrape the actual event date"):
the event's START date wherever a scraped source has one, applied to
every row of the edition (WSDC-only rows included), else the 1st of WSDC's
event month (the end month). danceconvention and scoring.dance already had
exact dates. eepro's results pages have none, but its per-year listing
pages label every event with its date range -- `eepro_scrape.py`'s
discovery already fetched them, and now caches them
(`year<YYYY>_index.html`); `eepro_clean.py` parses them into a new
`event_date` on `eepro_results`/`eepro_event_editions` (all 162 events).
Two eepro quirks found on the way: New Year ranges are written with the
start year on the 2021-2023 pages ("December 30-January 2, 2021" is WSDC's
January 2022 edition) but the end year on the 2024-2025 pages ("Dec
31-Jan 5, 2025" on the 2024 page), and "June 5-8, 2024 - Disco America"
is a typo on the 2025 page -- so the start year is the listing page's own
year, which holds for all 170 labels (reading the label's year instead
silently broke three WSDC matches). worlddanceregistry has no dates (its
8 events are all WSDC-matched, so they get WSDC's month).

Verified live: `results` has the same 630,158 rows as `competitions` and
every carried-over column identical value for value; `event_edition_date`
is never blank -- 22,862 non-WSDC rows newly dated, 440,652 refined from
WSDC's month to the real start date (at most 28 days apart, e.g. a
late-December start WSDC files under January), 166,644 unchanged. The
event crosswalk is unchanged (same 598 matches), only eepro's
`scraped_date` gaining full dates. Consumers moved to `results`: Data
Quality Check (each check returns the same row count as before against
`competitions`, except 4.1, which gains 2013 now that non-WSDC rows have
dates), the SQL workspace's own queries, readme.ipynb, both older
scratch notebooks and `wsdc_lookup_app.py` (still 51 rows for 8870);
division-code filters there now use WSDC's names ('NOV' -> 'Novice').

**[84]** 2026-10-14 — **Competition Results analytical dataset for sharing
with other analysts, exported to the data root -- never committed.**
Todd's ask: a shareable folder with the `results` data (CSV + Parquet), a
schema document and an example notebook. First drafted under `Analysis/`
in the repo, then moved out at Todd's direction: the CSV is 205 MB (over
GitHub's 100 MB limit) and the repo's standing rule is that data isn't
stored in it.

`Data Modelling/analytical_datasets/competition_results/` holds the
versioned pieces -- `export.py`, an analyst-facing `schema.md` (written for
people who've never seen the pipeline: row grain, every column, the
`competition_bucket` values, coverage caveats) and `Competition Results
Examples.ipynb`. `export.py` copies `results.parquet`/`results.csv` plus
those two files to `<data root>/Analytical Datasets/Competition Results/`.
The exported folder is self-contained: the notebook reads
`results.parquet` from its own folder with plain DuckDB SQL and needs no
repo, `config.py` or `catalog.py`. Re-run `export.py` after the pipeline
to refresh the shared copy.

The notebook's examples: events per year; events per year by data source;
WSDC dancers per year by role (with the caveat that much of the climb from
~2013 is coverage -- before scraping, only WSDC finalists are visible);
the biggest events of the last full year; median prelim size by division;
finding a dancer's WSDC id and their results history. Verified by
executing the exported notebook from inside the data folder with no repo
on the path: no errors, all five charts render.

**[85]** 2026-10-14 — **WSDC scraper: a `--refresh` mode, and the sweep now
resumes past the highest real dancer.** Todd asked for a full refresh of
every source before sharing the dataset. Two gaps surfaced in
`wsdc_scrape.py`'s resume logic, which only ever spent requests on ids
above the highest id it had ever *tried*:
  1. Dancers already cached were never re-fetched, so a plain re-run
     missed every point earned since the last sweep. New `--refresh`
     re-downloads every cached dancer (rewriting a record only if it
     changed), checkpointing in `_refresh_progress.json` so an hours-long
     run can resume, and re-reading the CSRF token after a failure. A
     dancer who no longer answers keeps their record and is counted.
  2. The sweep stops after 500 consecutive misses, and those trailing
     misses were remembered as checked -- but they sit exactly where WSDC
     assigns its next ids, so every dancer registered since the previous
     run was silently skipped forever. The sweep now resumes just past the
     highest cached dancer and re-checks the ids beyond it; gaps below
     (like the one near wscid 5900) stay skipped.

Run 2026-10-14 (all sources): eepro +3 events, danceconvention +3,
scoring.dance +12, worlddanceregistry and the shared-drive files
unchanged. WSDC refresh: 27,820 dancers re-fetched in ~2.6h -- 6,027
records changed (mostly WSDC editing event names/locations/URLs, plus
new placements), 5 no longer answer (kept); the corrected sweep found 278
dancers registered since 14 September (wscid 29066-29344). `results`
644,524 rows (was 630,158), 2,790 events (was 2,770), latest event
2026-10-09. 747 rows moved from `non_wsdc_event` to WSDC buckets as
WSDC published editions for previously unmatched events.

**[86]** 2026-10-15 — **World Dance Registry coverage recovered: 45 event ids
taken from wcs_elo's data, 8 -> 53 events.** Comparing `results` with
wcs_elo's cleaned dataset (its `cleaned_v2.csv`, rebuilt after restoring
its Git LFS data) showed the biggest coverage gap was this platform:
wcs_elo had 53 events, this repo 8. WDR has no public event index, so this
repo's discovery (wayback + commoncrawl + `known_uuids.txt`) had only ever
found 8; wcs_elo had 53 via its starter data. Every one of wcs_elo's WDR
urls carries the event's UUID, so the 45 missing ones were appended to
`01_raw/known_uuids.txt` (commented with event name and provenance) --
the existing manual channel, no code change. `wdr_discover.py` probed all
45 live; `wdr_scrape.py` fetched all 45 with 0 errors; `wdr_clean.py` kept
40,081 rows (was 5,490; wcs_elo had 39,587 for the same events) with 0
rejections.

Effect on `results`: 644,524 -> 685,667 rows; worlddanceregistry rows
7,214 -> 53,100; 4,742 WSDC-only placements now matched to scraped rounds
(Charlotte WestieFest 2023-2026, The Chicago Classic, Trilogy Swing, etc.,
which previously had WSDC's finals only). 44 of the 45 events
crosswalk-matched to WSDC editions; the 45th, Bama Jamma 2024, isn't a
WSDC event (no edition; wcs_elo couldn't match it either), and since WDR
publishes no dates its `event_edition_date` is blank -- the first blank
in `results`. Left blank rather than guessed; the schema docs now say
blank happens only for a non-WSDC WDR event.

**[87]** 2026-10-15 — **A dancer placing twice in one final no longer loses
the second placement.** Short of leaders (or followers), an All-Star or
Champions final can have someone dance twice with two partners -- e.g.
Konstantin Baranov 1st and 4th at wsdc:170 March 2019. `merge_wsdc.py`
joins WSDC's placement records on identity, not place, so BOTH rows
matched the dancer's one WSDC record: the first took it, and the second,
its place disagreeing with WSDC's, was logged as a "place conflict" and
dropped from `results`. Found by comparing field sizes with wcs_elo's
cleaned data: 143 finals had `total_competitors` above their row count.
169 of the 171 place conflicts were this case, every one agreeing with
the dancer's OTHER row -- not conflicts at all. New
`same_dancer_join_rows()`: when several rows share one join key, only one
takes the WSDC placement -- the row whose place matches WSDC's, else the
first -- and the rest stay plain scraped rows (no points). This also
rules out WSDC points attaching twice when WSDC records an "F".

Effect: `results` 685,667 -> 685,836 rows (+169, all scraped finals
rows); WSDC-only rows, merged rows and total points unchanged; finals
whose `total_competitors` exceeds their row count 143 -> 2 (the 2
remaining real conflicts, wsdc:340 November 2025 Intermediate, WSDC 5th
vs danceconvention 4th, still in `merge_conflicts`).

**[88]** 2026-10-16 — **`wsdc_result` removed from `results` (kept in
`merged_results`).** Todd's call: not valuable enough for the shared
dataset. It only ever differed from `place` where WSDC recorded a bare
"F" and a scraped source had the number (`place` keeps the number, [62]);
whether a row matched WSDC at all is already `result_from_wsdc`, and
`points` and `competition_bucket` never read it. It stays in
`merged_results` so WSDC's raw "F" remains available for data-quality
checks. Updated to match: `calculated_fields.py`'s `RESULTS_COLUMNS`,
the `results` schema in `catalog.py`, `schemas.md`, the analytical
`schema.md`; in Todd's Scratch, the Data Quality Check notebook (2.1's
match rate now counts `result_from_wsdc`; the WSDC-only numbered-places
check reads `place`, which on a WSDC-only row is WSDC's result; the two
"F"/numeric-result checks read `merged_results`) and
`wsdc_lookup_app.py` (`COALESCE(callback, place)`). Shared Competition
Results export regenerated.

**[89]** 2026-10-17 — **eepro Pro-Am and Hi-Low couples split into
dancers.** `eepro_slots()` treated any division naming a role ("...Am
Leader") as one dancer per entry, so in two contest types that name a
role AND list couples, "Sam Lucas and Abi Schneider" became one
competitor (6,468 rows, ~700 competitions; found by Todd at Derby City
Swing 2025):
  - **Hi-Low** ("Jack & Jill Hi-Low (Adv AS Ch Leader)", "Swing Crush
    Hi-Lo ..."): the role names the higher-level side; both dancers
    compete, listed leader first like every eepro couple -> split into a
    leader and a follower row, each the other's partner. 1,487 -> 2,574
    rows; 98% of roles agree with the dancer's WSDC role history.
  - **Pro-Am**: the amateur, in the named role, then the pro. Todd's
    call: only the amateur gets a row, with the pro as `partner_name` --
    the amateur is the one judged, a pro dances with many amateurs (one
    person holding several places in a round otherwise), and it matches
    the eepro Pro-Am pages that list amateurs alone. Row count unchanged.
    The amateur's role is the one after "AM" when the name gives both
    ("AM Leader PRO Follower" -- the role check alone read that as
    follower), else the named role. 94.5% agree with WSDC role history;
    the rest look genuine (regular followers leading as amateurs).
`results` 685,836 -> 686,923 rows; no couple names left in eepro Pro-Am
or Hi-Low contests. Other sources' Pro-Am contests: [90].

**[90]** 2026-10-17 — **Pro-Am across all sources: one row per amateur,
the pro only as partner.** [89]'s rule (Todd's call) extended to every
source and to contests that don't name a role. Each source lists Pro-Am
couples its own way -- found by which name repeats within a contest (a
pro dances with several amateurs): eepro, scoring.dance and
worlddanceregistry list the amateur first; danceconvention lists the
LEADER first, so its amateur is whichever side the division names.
All in `normalize_sources.py`'s `proam_pair()`:
  - The amateur's role from the division name: "AM Leader" (checked
    first, so "AM Leader PRO Follower" reads right), shorthand "F"/"L",
    "(AmF)", "lowF", "[f]", a trailing "f", or a lone lead/follow word.
  - No role named (routines, "ProAm Jack&Jill", "ProAm Challenge"):
    KNOWN_PROS -- every pro from a role-named contest with the role they
    dance, rebuilt from the scraped data each run (995 names), not a
    hand-kept list -- picks out the pro; the amateur takes the other role.
  - Neither or both partners known (Todd's option A): eepro/scoring.dance/
    WDR take the first name as the amateur, role from their WSDC
    placements (else blank); danceconvention, where order says nothing,
    keeps both rows -- 282 couples in 42 competitions, listed for review
    in `Review Lists/proam_unresolved_couples.csv` (data folder).
  - A known pro in the amateur's slot next to someone who isn't swaps
    (some scoring.dance routines list the pro first).
  - scoring.dance prelims list each dancer separately, pros included: in
    a role-named contest a known pro of the other role gets no row, anyone
    else is an amateur in the named role (sd_clean's role backfill had
    copied the final's leader-first split, labelling amateur followers
    "leader").
WDR's roles were also swapped before this: its amateur-first couples went
through the generic leader-first split, so Bethany DeGraff (amateur
follower) was a "leader" and her pro Ryan Pflumm a "follower".

Effect on Pro-Am rows, and how often their role matches the dancer's
majority WSDC role: worlddanceregistry 7,017 -> 4,586 rows, 54% -> 95%;
danceconvention 2,792 -> 2,235, 97% -> 98%; scoring.dance 1,281 -> 899,
56% -> 79%; eepro 94.5%, unchanged. `results` 686,923 -> 682,892 rows;
WSDC-pointed buckets unchanged (Pro-Am is never WSDC-pointed). Left as is:
~20 eepro routine entries written "A with B" (not split at all), and
amateurs who genuinely enter one Pro-Am several times.

**[91]** 2026-10-17 — **Open items from the wcs_elo comparison resolved:
4 events scraped, 2 rescued by WSDC-id overlap, 647 "with" couples split,
Pro-Am role ordering tightened.**
  - **Event 42 (Floorplay Swing Vacation) is not a problem here.** The
    ~700 unmatched rows and 26 disagreeing places were wcs_elo dating
    every WDR Floorplay page a year early (its "2022" page on January
    2022); each page's finalists match the WSDC edition `results` gives
    it (2021 page -> Jan 2022 ... 2025 page -> Jan 2026). Likewise eepro's
    New Year events (countdown/spotlight/freedom): each lands on the
    January edition its finalists match. No change.
  - **4 events never scraped, now are.** `eepro_scrape.py`: theopen2018's
    index links its pages as "./page.html", which `harvest()`'s pattern
    didn't accept (17 pages, the only event affected); atlanta2018 and
    dcsx2018 appear on no year index -- new `01_raw/known_slugs.txt`,
    always harvested (slugs from wcs_elo's raw data). `sd_scrape.py`:
    City of Angels 2026 (id 315) dropped off the rolling /recent listing
    between runs; discover() now also probes every id missing from the
    known range each run (82 today: 43 404s, 39 with no results yet).
    All 4 matched with high confidence (recall 0.85-0.91): WSDC 68 Nov
    2018, 211 Oct 2018, 181 Nov 2018, 187 Apr 2026 -- each went from
    WSDC's finals only to full rounds (~1,000-1,200 scraped rows).
  - **Crosswalk second chance** (`rescue_unmatched_events()` in
    `normalize_sources.py`, new dataset `event_crosswalk_rescued`): the
    crosswalk scores by name overlap before dancers are resolved, so
    events whose platform spells names unlike WSDC (Russian events in
    transliteration) scored under its floor despite near-total overlap.
    With identities resolved, an unmatched event's finalists' WSDC ids are
    scored against WSDC editions within its year +/-1; matched at the
    crosswalk's HIGH_CONFIDENCE_RECALL (0.75) if no same-source event holds
    the edition. Rescued: Shooba Dooba Swing 2017 -> WSDC 241 (Moscow Xmas
    Dance Camp) Jan 2017, recall 0.94; SOK 2017 -> WSDC 279 (Swing Open
    Kazan) Jun 2017, 0.97. Next best unmatched candidate scores 0.74, and
    Westie Fest 2013 (wcs_elo matched it to WSDC 194) only 0.47 -- left
    unmatched. `calculated_fields.py` reads the rescues for start dates.
  - **"Amateur with Pro"**: 647 eepro Pro-Am rows wrote couples with
    "with", not "and" -- each was one competitor ("Michele Fischer with
    Robert Royston"). Now split through `proam_pair()` like any Pro-Am
    couple; e.g. Michele Fischer resolves to wscid 8317.
  - **Pro-Am order, WSDC-history swap**: some scoring.dance events list
    the leader first even in follower contests ("ProAm lowF": Sean
    McKeever, 159 WSDC placements all leading, before Tina Schiefer). In a
    role-named contest, a pair also swaps when BOTH WSDC histories say so
    (>= 3/4 of 3+ placements): the amateur's slot usually dances the other
    role AND the partner usually the named one -- so an amateur leader who
    usually follows, with a pro who also follows, stays. scoring.dance
    Pro-Am role agreement 79% -> 82%; the rest are mostly single-name
    prelim rows in contests naming no role.
`results` 682,892 -> 686,888 rows, 2,789 events; WSDC-only rows 138,098
-> 137,550 (548 now merged with scraped finals). Pro-Am review list
282 -> 279 couples.

**[92]** 2026-10-17 — **danceconvention Pro-Am: the amateur's role comes
from the page itself, not the division name.**
Every PROAM_* contest (PROAM_JNJ, PROAM_STRICTLY, PROAM_MIXED) lists each
entry under a "Leaders" or "Followers" header with the pro in [brackets]:
the ranked competitor is always the amateur, `competitorRole` is the
amateur's role, `partnerName` the pro (`proName`, when present, is the same
person -- sometimes in Cyrillic). Checked across every Pro-Am contest in
the 34 events on the review list. `dc_clean.py` now writes this as
`proam_amateur` ("leader"/"follower") on couple rows of PROAM_* contests;
`normalize_sources.py`'s `dc_proam_pair()` uses it ahead of the
division-name / KNOWN_PROS logic of [90], and feeds those pros into
KNOWN_PROS (995 -> 1,126 names). It also catches PROAM_* contests whose
name doesn't say Pro-Am (event 7229412's "Jack'n'Jill Newcomer").
PERM_COUPLE and OPEN_COUPLE "Pro-Am" contests read LEADER on every entry,
so they say nothing and still fall through to [90].
`dc_results` otherwise unchanged (72,195 rows, identical). danceconvention
Pro-Am rows in `normalized_results` 2,446 -> 2,117; `results` 686,888 ->
686,347. Review list 279 -> 10 couples: PERM_COUPLE routines with no known
pro (Australasian 2016 zouk, Best Of The Best 2016), one Best Of The Best
2019 J&J final entry, and one pair with a redacted name.

**[93]** 2026-10-17 — **worlddanceregistry Pro-Am: the page labels the
amateur, so no swaps.**
Every WDR Pro-Am block heads its name columns "Am" and "Pro" (or just "Am"
in prelims) -- 4,586 rows, every Pro-Am row WDR has. `wdr_clean.py` used to
discard those headers and join names in column order; it now writes
`proam_labelled` (true for those rows). `proam_pair(order_known=True)`
takes the first name as the amateur outright, skipping [90]'s known-pro
swap and [91]'s WSDC-history swap; the role still comes from the division
name, or for routines (68 blocks name no role) from KNOWN_PROS / WSDC
history. `load_known_pros` reads WDR the same way.
Effect: 6 WDR rows flipped to the labelled amateur (e.g. Erica Smith's pro
David Waugh had been the row; Luke Applin with pro Noelle Hoeppner, as the
page has it, even in a Followers contest). Other sources unchanged;
KNOWN_PROS 1,126 -> 1,124; `results` 686,347 rows.
Checked and NOT available elsewhere: eepro marks the amateur only by order
("Am and Pro") and the role only in division text (164 of 793 Pro-Am
headers name none); scoring.dance's JSON-LD leader/follower slots are
positional, and its bib goes to whoever is listed first (a known pro in
19 of 228 single-bib couples), so neither is an amateur marker. Their
[90]/[91] logic stays.

**[94]** 2026-10-17 — **Pro-Am: the pro keeps a row too, tagged by side
(Todd's call, revising [89]/[90]).**
[90] kept only the amateur's row, so a misidentified pro silently deleted
an amateur's result, and pros' activity couldn't be studied. Now both
partners of a Pro-Am couple get a row, with a new `proam_side` column
(`normalized_results` -> `merged_results` -> `results`): `"amateur"` or
`"pro"`. The pro dances the opposite role to the amateur, so a
misidentification now only mislabels the pair and flips their roles; no
result is lost. All the identification logic ([90]-[93]) is unchanged,
only what it does with the answer.
  - Lone names in Pro-Am contests: eepro prelims and WDR's "Am"-only
    columns list amateurs ("amateur"); danceconvention's unpartnered
    PROAM_* entries are the competitor ("amateur"); scoring.dance prelims
    tag a known pro of the other role "pro" (it had no row before) and
    anyone else in a role-named contest "amateur".
  - Blank: non-Pro-Am rows, the 10 unresolved danceconvention couples (20
    rows), and 243 scoring.dance rows (mostly the Krazy Canuck prelim,
    lone names in a contest naming no role).
  - `total_competitors` counts amateurs only; a pro row carries the count
    of the amateurs' role it partnered, so one pro dancing with three
    amateurs doesn't inflate the field.
  - 52 eepro lone-name "amateur" rows are people who are usually pros
    (Emily Schubert, Alex Raposo, 2018-2023 finals) -- most likely
    amateurs then who turned pro later; left as is.
Effect: `results` 686,347 -> 696,989 rows, all 10,642 added rows pros
(eepro 6,726, WDR 2,431, danceconvention 1,100, scoring.dance 385); every
existing row, `total_competitors` included, unchanged. Competitor analyses
of Pro-Am should filter to `proam_side = 'amateur'` (analytical
schema.md says so).

**[95]** 2026-10-17 — **WDR safety net, and a Pro-Am review list with
reasons.**
  - WDR's "Am"/"Pro" labels ([93]) are wrong in some routines: the pro sits
    in the Am column. Under `order_known`, a known pro labelled "Am" next to
    a "Pro" who isn't one now swaps. Fixed exactly the two pairs found
    (Kyle Fitzgerald / Betty Muise, Swing In Bloom 2026; Julie
    Edwards-Auclair / Nathan Hemann, Meet Me in St Louis 2025) and touched
    nothing else; the four other [93] flips stay.
  - `Review Lists/proam_unresolved_couples.csv` (data folder) gains
    `reason`, `source` and `note` columns, rebuilt from `results`: 30
    entries -- `unresolved couple` (10: both partners, `proam_side` blank),
    `likely swap` (6: the row's amateur is usually a pro elsewhere AND its
    pro usually an amateur, counted from `proam_side`), and `no role` (14
    competition rounds, one entry each, where Pro-Am rows have no
    leader/follower role -- 89 of the rows are scoring.dance's Krazy Canuck
    prelim). Not listed: Pro-Am roles that differ from a dancer's usual
    WSDC role -- danceconvention has 18 even with the role on the page, so
    they are mostly genuine.

**[96]** 2026-10-17 — **scoring.dance printed WSDC ids checked against
WSDC's own placements.** Todd asked why "jean-paul marchand" sat in
`dancer_aliases_conflicts` (7758:8 | 7762:6) when 7762 is plainly him and
7758 is Jamie Singley. Cause: BTO Open 2025's scoring.dance pages print
7758 beside his name on all 8 of his rows -- the id is typed in by the
event per registration, and `dancer_identity.py` took it as ground truth
-- while WSDC's placements for those same finals (Masters 3rd,
Sophisticated 3rd), and four other finals elsewhere, say 7762. It also
cost him his identity on 28 scraped rows and doubled 6 finals in `results`
(a WSDC-only row plus an unmatched scraped one).

New `contradicted_sd_ids()`: a printed id is dropped, for that name at
that whole event, when in some final there the slot the name occupies is
held by exactly one WSDC dancer who isn't the printed id, AND WSDC doesn't
place the printed id at that level and place in the other role either.
The second condition was found necessary, not assumed: the first version
flagged 177 rows, 136 of them couples scoring.dance lists follower-first
-- the printed ids were right, the leader-first split put each name in the
other's slot -- and it "resolved" Lauren Jones to her partner's id. With
it, 35 printed ids are dropped.

Effect: 4 conflicts cleared, each now matching the WSDC dancer of that
name -- jean-paul marchand -> 7762 (not Jamie Singley), arnold cheong ->
26581 (printed 27026 isn't in WSDC's registry), lauren michaels -> 22761
(23521 isn't either), pojui huang -> 29309 (not Wyatt Bucci); one resolved
name corrected, trevon cheney 2691 (Jake Sprouse) -> 20691 (Trevon
Chaney, 26 placements); no new conflicts. Conflicts 103 -> 99. `results`
696,989 -> 696,976 (13 duplicated WSDC finals now merged), `n:` rows
61,846 -> 61,780.

Found, not fixed: those follower-first couples (~68 scoring.dance finals
pairs) also get their roles swapped in `results` and feed wrong votes into
placement triangulation.

**[97]** 2026-10-17 — **scoring.dance finals listed follower-first put back
in order.** Found while fixing [96]: scoring.dance lists a final's couples
leader first, except in some contests that list EVERY couple follower
first. Nothing on the page says so; the ids it prints beside each name
do -- WSDC's placement for that final's leader slot holds the second
printed id, its follower slot the first. Checked across the corpus: 23
contests have such couples and none of them has a single couple the right
way round (mostly All-Stars finals -- Westie Pink City 2024, SaunaSwing
2025, Mooseland Swing 2025, TLV Swingfest 2023, ...), so the contest is
treated as reversed as a whole.

New `fix_sd_couple_order()` in `dancer_identity.py`, called by both
`dancer_identity.py` and `normalize_sources.py` when they load
scoring.dance rows: in a reversed contest, final rows get their two names
(and printed ids) swapped back, and prelim/semi rows get leader<->follower
swapped -- sd_clean.py's resolve_roles() labels each of those tables by
matching it against the final, so they had inherited the reversal.

Before, every dancer in those contests had the wrong role in `results`,
their finals couldn't merge with WSDC's placements (WSDC-only duplicates
instead), and placement triangulation bound each name to their partner's
id. Effect: 186 more scraped finals rows merged with WSDC (WSDC-only rows
137,537 -> 137,351; `results` 696,976 -> 696,790); conflicts 99 -> 92 with
none new (e.g. lauren l. l. j. jones -> 17280, nick king -> 3961, pato
lankenau -> 14485, each no longer split with their partner's id); three
resolved names corrected from their partner's id to their own (alejandro
preciado 21595 Amber Warder -> 21591, jean-luc jusserand 20876 Marie
Berthier -> 26029, milena nikolova 25640 -> 26477); 123 names that needed
a supermajority now have unanimous votes. Printed ids dropped by [96]: 35
-> 31.

**[98]** 2026-10-17 — **A scraped tie that WSDC broke is not a place
conflict.** The last 2 rows in `merge_conflicts` (Emil Lau / Amanda Chung,
wsdc:340 November 2025 Intermediate final) were a tie: danceconvention's
own data gives them and Keith Lee / Alice Nuryati `"rank": 4, "interval":
2` -- tied across 4th-5th -- and the page merely lists one couple first;
WSDC broke the tie, 4th and 5th. merge_wsdc.py saw scraped 4 vs WSDC 5,
both numeric, and dropped the rows as a conflict. Todd's call: when k
dancers of one role share scraped place p in the same final, a WSDC place
from p+1 to p+k-1 is WSDC breaking the tie -- the row takes WSDC's place
(and points); anything outside that range is still a conflict. Not tied
to danceconvention's `interval` field, so it holds for any source. The
page's display order is NOT used as a tiebreak where WSDC has no record
(it isn't alphabetical and nothing says it reflects the judging).
Effect: place conflicts 2 -> 0, `merge_conflicts` empty; both rows back
in `results` as 5th with WSDC's point (696,790 -> 696,792).

**[99]** 2026-10-17 — **WSDC Results Forms: the 2023 template's "Scoring
System:" label.** Todd noticed BTO's form (`Bytown Ontario Open - BTO
wsdc_event_report_7252340.xlsx`) states its software in row 48 --
"Scoring System: danceConvention.net" -- while
`extract_scoring_software.py` reported "no 'Scoring Software:' label
found". Of the 69 forms with that reason, 64 used the 2023-era template's
"Scoring System:" label (43 filled in, 21 blank); 4 have no scoring label
at all (Countdown Boston, FloorPlay Swing, SwingCouver, SwingVester); 2
are the Colorado Country Classic 2026 forms, whose "Scoring Software:" is
blank. SOFTWARE_LABELS now accepts "Scoring System:" too, and the reason
separates a label left blank from no label at all. Effect: matched 447 ->
488, unmatched 83 -> 42 (23 blank, 4 no label, the rest event-name
matching). Not done: the values aren't normalised (danceConvention.net /
DanceConvention / Danceconvention / Dance Convention are listed apart).

**[100]** 2026-10-17 — **Scoring software names merged; form's own text
kept.** The forms spell one system many ways (danceConvention.net /
DanceConvention / Danceconvention / Dance Convention; CountryDanceDirector
/ CountryDanceDirector.com / CDD; ...), so counting events by software
split them. `extract_scoring_software.py`'s SOFTWARE_NAMES maps each
spelling to one name (first matching pattern wins, anything else kept as
written); `scoring_software_raw` keeps the form's text. Where a merge was
in doubt it was checked against the platform the event was actually
scraped from: "Event Pro" -> Event Express Pro (Dance Mardi Gras is on
eepro); "srsrdance.com" -> srsdance.com (typo); "EventMgmt" -> Event
Management (same event's forms); SwingDancer.net (Paul Stoddard) kept
separate from Event Express Pro although its results are published on
eepro. "-" is treated as blank (matched forms 488 -> 487). Left as
written: "Non Professional Shag" (GNDC's form put a division in the
field, not a system). 40 spellings -> 20 names.

**[101]** 2026-10-17 — **Scoring software from "Form Completed by:" when
the form gives none.** Todd spotted that SwingVester's form, with no
software field, is signed "Scoreboard Software ... software@scoring.dance",
and FloorPlay Swing's "World Dance Registry Pro Score ™ ...
support@worlddanceregistry.com". Forms a scoring system generates are
signed by it. Fallback in `extract_scoring_software.py`: when the software
field is blank or missing, use "Form Completed by:" if it names a known
system (a SOFTWARE_NAMES pattern) or uses a system's own email domain
(SYSTEM_DOMAINS: worlddanceregistry.com, scoring.dance,
countrydancedirector.com, immediate.pl, danceconvention.net, eepro.com).
A person's name is not taken as their system. New column
`scoring_software_from` ("label" / "form completed by"). Effect: 16 forms
-- 11 World Dance Registry, 3 CountryDanceDirector, SwingVester
(scoring.dance), Winter Coast Swing (Immediate Scoring, as its other form
says) -- all matched; matched 487 -> 503, unmatched 43 -> 27. Left for
Todd: 6 forms signed by a person -- Mark Slater (City of Angels, Easter
Swing, SoSwing, SwingCouver; other forms say "Mark Slater-Step Right
Solutions") and Paul Stoddard @net2order.com (Countdown Boston, Freedom
Swing; other forms say "SwingDancer.net (Paul Stoddard)" or "Net2Order").

**[102]** 2026-10-17 — **Mark Slater's forms -> Step Right Solutions (Todd's
call); Paul Stoddard's left alone.** Of the 6 forms [101] left signed only
by a person, Todd confirmed Mark Slater's (his other forms say "Mark
Slater-Step Right Solutions"): SYSTEM_PEOPLE in
`extract_scoring_software.py`, recorded as `scoring_software_from` =
"form completed by: person". City of Angels, Easter Swing, SoSwing and
SwingCouver now matched (503 -> 507; unmatched 27 -> 23). Paul Stoddard
stays out on purpose -- his forms point to both SwingDancer.net and
Net2Order -- so Countdown Boston and Freedom Swing remain unmatched.

**[103]** 2026-10-17 — **Results forms matched to events by their
finalists' WSDC ids, not just the event name.** Todd's suggestion: the
forms carry each WSDC division's final on its own tab, with every
finalist's WSDC ID. `extract_scoring_software.py` now collects those ids
and matches the form to the WSDC edition (folder year +/-1) whose own
placements hold the largest share of them -- accepted at >= 0.80 and >=
0.25 clear of the runner-up; otherwise the old name matching decides.
Validated before switching: 526 of 530 forms carry ids (median 79); of
the 511 forms the name matching placed, the ids agreed on 508 (lowest
agreeing share 0.83, lowest margin 0.32). The other 3 were D-Town Swing
2024-2026, which the NAME had sent to WSDC event 264 -- UpTown Swing,
Stockholm -- every id on them is D-Town Swing's (220). Effect: matched 507
-> 520 (516 by ids, 4 by name); the event-name failures went from 15 to 1
(Flowstate: ids inconclusive, 0.50 vs 0.40 -- likely not the WSDC event
its few ids suggest). New columns `wsdc_event_date` and `matched_by`. The
event-name check now only blocks the name fallback (a form with no name
but matching ids is matched). Unmatched now: 8 with no software anywhere,
Flowstate, and Avignon City Swing 2024 (no name and no software field).

**[104]** 2026-10-17 — **Finalist ids read from Apple Numbers forms too.**
The 4 forms [103] still matched by event name were all .numbers files,
which `finalist_ids()` didn't read (same template, same "WSDC ID"
columns). New `division_tabs()` reads either format. All 4 now match by
ids, to the same editions the name had picked (Avignon City Swing 2023,
Rolling Swing 2023, Sea Sun & Swing 2023, 5280 Westival 2026): all 520
matched forms are now placed by their finalists.

**[105]** 2026-10-17 — **One results form per WSDC edition: the latest
saved.** Two editions had two forms: Colorado Country Classic June 2026
(`...v2026.1B.xlsx` and `...v2026.1B (Updated).xlsx`, saved ~10.5 hours
later, one more finalist id) and Honey Fest April 2024 (`Honey Fest.xlsx`
and `Honey Fest wsdc_event_report_8196920.xlsx`, byte-identical). Todd
asked that only the official one go through. `extract_scoring_software.py`
now keeps, per (wsdc_event_id, wsdc_event_date), the form with the latest
modified time -- the shared drive's own, preserved by the sync's
`shutil.copy2` -- and lists the others in `scoring_software_unmatched` as
"superseded by a later form for the same edition: <file>". New column
`filename` on `scoring_software`. Effect: matched 520 -> 518 forms, one
per edition; unmatched 10 -> 12.

**[106]** 2026-10-17 — **SwingDancer.net, Net2Order and "Non Professional
Shag" -> Event Express Pro.** Todd: all three are eepro under the hood
(their events' results are on eepro). SOFTWARE_NAMES maps them to Event
Express Pro, reversing [100]'s choice to keep SwingDancer.net separate.
Event Express Pro 100 -> 106 forms (3 SwingDancer.net spellings on 4
forms, Net2Order, GNDC's "Non Professional Shag"); 20 -> 17 names.
`scoring_software_raw` still shows what each form wrote.

**[107]** 2026-10-17 — **scoring.dance "Role Rotation" contests are
switch contests.** Todd spotted 5 bachata events in `sd_rejections`
("Role Rotation Jack&Jill", e.g. Pure Bachata - Role Rotation Weekend
Cologne 2024/2026): everyone dances both roles, so `resolve_roles()` found
each prelim/semi table matching the final's leaders and followers equally
and rejected it as ambiguous. The rows still reached `results` -- 276
prelim/semi rows with no role, 46 final rows split leader/follower as if
roles were fixed. `sd_clean.py` now gives "Role Rotation" divisions the
same role="switch" as "Switch" ones ([48]); only scoring.dance uses the
name. Effect: all 322 rows are role "switch" (finals keep each other as
partners), the 5 rejections are gone (sd_rejections 7 -> 2), row count
unchanged.

**[108]** 2026-10-18 — **eepro finals read from the page name when the
division text doesn't say.** Todd found two "prelim-only" competitions in
the Data Quality Check (1.1) that were really finals: SwingCouver 2026
"Jack & Jill AdvancedFinals" (no space, so `\bfinals?\b` missed it) and
Swingover 2022 "Jack & Jill All Stars (WSDC)" on `jackjillfinals.html`
(no round word at all). Both were read as prelims, so their finals never
met WSDC's placements. New `eepro_round()` in `dancer_identity.py`, used
by both `eepro_slots()` and `eepro_final_slots()`: quarter/semi/final/
prelim from the division text ("final" also when stuck to the previous
word), else from the page's file name. Every changed row went prelim ->
final, all on finals pages -- mostly Pro-Am, Hustle, Shag and Strictly
contests whose divisions never name the round (`allfinals.html`,
`proamfinals.html`, `sundayfinals.html`), plus "...Finalists"/"Finalss".
Effect: eepro final rows 43,063 -> 44,187; 28 more scraped finals merged
with WSDC placements (WSDC-only 137,351 -> 137,323; `results` 696,792 ->
696,764); prelim-only ladder competitions 11 -> 7 (Champions at Capital
Swing 2025, DCSX 2023, MADjam 2023; Novice at Carnival Swing Cologne
2019).

**[109]** 2026-10-18 — **Contested names classified; row-level wscids only
for different people sharing a name.** Todd asked whether rows that say
outright who they are (Jelena Breuer's scoring.dance rows print 21890) could
take that wscid, leaving `dancer_aliases_conflicts` only for the rest, and
to only HIGHLIGHT likely duplicate registrations. `dancer_identity.py`'s
`classify_conflict()` now gives every conflict a `conflict_type` (new
columns `candidate_wscids`, `conflict_type`, `likely_duplicate_registration`):
  - "possible duplicate registration" (40): every candidate's WSDC name is
    this name (ratio >= 0.85) and none ever placed in the same role at one
    event -- one dancer registered twice (Jelena Breuer: leader id 21869,
    follower id 21890, both at D-Town Swing 2023) or two people who never
    met (Peter Jonsson?). Highlighted with placement counts; rows stay n:.
  - "different people, same name" (3: Anastasia Andreeva/Anastasiya
    Andreyeva, Evie Chan, Monique Thepkaisone): two candidates placed in
    the same role at one event. `normalize_sources.py` gives a row the
    wscid it states -- a scoring.dance printed id not contradicted ([96]),
    or the one WSDC dancer in that final placing (partners: the other
    role's) -- if it's one of the name's candidates; other rows stay n:.
  - "id belongs to someone else" (49): a candidate's WSDC name isn't this
    name, or the id isn't registered -- a mistyped or misattributed printed
    id (16952 Minttu Raudasoja for "anthony lipscomb"; 123459 for 12349;
    2147483647, a software overflow). Left unresolved.
Found, not assumed: the first version applied row-level ids to every
unflagged conflict, and 15 of the ids it attached weren't in WSDC's
registry -- most unflagged conflicts are wrong ids, not namesakes. Effect:
33 rows of the 3 namesake pairs carry their wscid; 15 more scraped finals
merged with WSDC (`results` 696,764 -> 696,749).

**[110]** 2026-10-18 — **A contested name resolves to the one candidate whose
WSDC name it is.** Todd: where a conflict's candidates include exactly one
wscid registered under this dancer's own name, take it -- the other ids are
someone else's (16952 Minttu Raudasoja for "anthony lipscomb") or not in
WSDC's registry at all (1982 for "pj turner", 2147483647 for "elise
mercier"). `dancer_identity.py` resolves such a name with method
"name_verified", the dropped ids kept in `evidence`. `name_matches()`
decides whether a WSDC name is this name: near-identical (ratio >= 0.85),
the same first and last name with a middle name on either side, or the two
swapped. The middle-name and swapped forms were added after checking the
first version's picks: without them "tony nguyen" (22916 Tony Ezio Nguyen,
21 votes, vs 17194 Tony Nguyen, 16) and "ian cameron" (Ian J vs Ian Gray)
would have been resolved to one of two plausible people, and "lyudmila
karpova" would have dropped 13612 "Karpova Lyudmila" -- all three now stay
contested as possible duplicate registrations. [109]'s classification
uses the same test.

Effect: 41 names resolved; conflicts 92 -> 51 (43 possible duplicate
registrations, 3 different people sharing a name, 5 with no candidate
under the dancer's own name: samantha brauner, debra ramsey, jon skelton,
jonathan mine, tessa cunningham-munroe). `n:` rows in `results` 61,684 ->
60,212; 128 more scraped finals merged with WSDC (`results` 696,749 ->
696,621).

**[111]** 2026-10-18 — **Every contested name: a row that states its wscid
gets it; the rest are the review list.** Todd: Jelena Breuer's Bavarian
Open 2023 row prints 21890 -- why not assign it, and highlight only the
rows that say nothing? [109] had applied row-level ids only to the 3
"different people, same name" conflicts. Now for every name in
`dancer_aliases_conflicts`, a row gets the wscid it states -- a scoring.dance
printed id not contradicted ([96]), or the one WSDC dancer in that final
placing -- when it's a candidate registered under the dancer's own name
(`name_matches`, [110]), so a mistyped id (123459 for "jon skelton") is
never attached. Rows that state nothing stay n:<name> and are written to
the new review list `contested_rows_unresolved` (03_primary/merge).
Effect: of the 1,937 scraped rows under the 51 contested names, 698 now
carry a wscid (Jelena Breuer 95 rows 21890, 2 rows 21869 -- her Newcomer
leader final at D-Town Swing 2023, which WSDC records under 21869; Peter
Jonsson 40 and 38 split between his namesakes) and 1,239 remain, across
48 names. `n:` rows 60,212 -> 59,547; 168 more scraped finals merged with
WSDC (`results` 696,621 -> 696,453). A dancer can now carry two wscids
across their rows where WSDC itself registered them twice -- the
`likely_duplicate_registration` hint still flags those for WSDC.

**[112]** 2026-10-19 — **Data quality outputs gathered into one folder,
named by provenance.** Todd: for easier exploration, put every data
quality output in one folder (the data root's "Review Lists", renamed
"Data Quality Checks"), each named for where it comes from. `catalog.py`'s
REVIEW_DATASETS -- the 5 `*_rejections`, `scoring_software_unmatched`,
`event_crosswalk_unmatched`, `dancer_aliases_conflicts`, `merge_conflicts`,
`contested_rows_unresolved` -- now resolve to `Data Quality Checks/
<layer>_<folder>_<name>.parquet` (+ .csv), e.g.
`03_primary_merge_merge_conflicts.csv`, so every pipeline run writes there
and every reader (normalize_sources reads the conflicts; the notebooks load
by dataset name) follows. Existing files moved, not regenerated. The
one-off Pro-Am review list ([90]/[95]) moved there as
`03_primary_merge_proam_unresolved_couples.csv` (built from `results`;
no script regenerates it). "Review Lists" removed.

**[113]** 2026-10-19 — **Data quality outputs written as CSV only.** Todd:
the review files don't need a parquet copy. `catalog.save()` writes only
the CSV for REVIEW_DATASETS ([112]); `catalog.load()`/`load_df()` read that
CSV back as text and cast it to the declared schema (list columns split on
"|") -- checked against the old parquet files before deleting them: all 10
identical. `catalog.path(name)` defaults to the dataset's own format. The
notebooks that load every catalog table (Data Quality Check, SQL workspace,
Division Eligibility, Division Progression) now use `read_csv_auto` for a
.csv path, `read_parquet` otherwise. Existing parquet copies deleted.

**[114]** 2026-10-19 — **One `event_edition_name` per edition.** Todd's
"prelim-only" query flagged BTP 2019's Advanced/Intermediate/All-Stars --
but their finals were in `results`: eepro titles BTP's prelims pages
"BTP- 2019" and its finals pages "BTP - 2019", and the query grouped by
name, so the event split in two. `event_edition_name` was each row's own
source name (WSDC-only rows: WSDC's name, e.g. "D-TOWNSWING" beside
"D-Town Swing 2024"); 441 of 2,789 editions carried more than one.
Todd: one name fits analysts' intuitions better. `calculated_fields.py`'s
`edition_names()` gives every row of an edition the name most of its
scraped rows carry (ties alphabetical), or WSDC's name for an edition with
no scraped rows. Now 0 editions with more than one name. Each row's own
source name is still `event` in `merged_results`. The shared schema.md's
description of the column updated to match.

**[115]** 2026-10-19 — **A split Masters' lower contest gets no WSDC
division.** Todd noticed Palm Springs NYE 2018 runs "Masters Level 1" and
"Masters Level 2" and asked whether to add a "Masters Level 2" division.
About 30 editions split Masters in two, nearly all "Masters Novice" +
"Masters Open" -- already handled: "Masters Novice" holds two level
keywords and gets none, "Masters Open" is Masters. But "Masters-Nov"
(MADjam 2020/2022, Swing Fling 2022) and "Masters Level 1" (Palm Springs
NYE 2018, Palm Springs Classic 2019) were labelled Masters too. Checked
against WSDC's own Masters placements at those 5 events: none of the
lower contest's finalists appear; the "Masters-Open"/"Level 2" finals
match (6-21 finalists each, merged with WSDC). WSDC has one Masters
division, so no new division: `extract_level()`'s LOWER_MASTERS_RE gives a
Masters division marked Novice/Nov/Level 1 no WSDC division (Todd: if WSDC
doesn't record it, it shouldn't carry one). 6 division names, 156 rows,
now `wsdc_event_other`; Masters rows 30,928 -> 30,769.

**[116]** 2026-10-19 — **The rest of a tie WSDC broke takes the remaining
places.** Todd: at Holy Land Open 2016 (Newcomer), danceconvention ties Nir
Karkovsky and Ba Dang at 5th; WSDC records Nir 5th (it lists the top five
only), so Ba Dang is 6th. [98] gives each tied dancer WSDC places its own
place, but Ba Dang has no WSDC id, so nothing told the pipeline. New
`break_remaining_ties()` in `merge_wsdc.py`: in a scraped final tie of k
dancers at place p, when WSDC placed the members it records at DIFFERENT
places within p..p+k-1, the members WSDC doesn't place take what's left of
that range (one left over: the single remaining place; several: tied with
each other at the best remaining place). Left alone when WSDC kept them
tied or placed none. Effect: 3 rows -- Ba Dang and Anna Tereshchenko
(Holy Land Open 2016, leader and follower) and Antony Hamer (Shakedown
Swing 2019, Intermediate), each 5th -> 6th. Row count unchanged.

**[117]** 2026-10-19 — **A tied dancer takes their partner's place.** Todd:
Shakedown Swing 2019 Intermediate ties followers Aneta Miskova and Brianna
Want at 5th, while their partners are 5th (Thomas Sturman, WSDC) and 6th
(Antony Hamer, via [116]) -- a Jack & Jill final couple shares one
placing, so Brianna is 6th. WSDC records followers only to 3rd there, so
[116] can't see it. `break_ties_by_partner()` (run by
`break_remaining_ties()`): a tied dancer whose partner names them back and
holds a distinct place inside the tie's range takes it; the tied dancers'
new places must all differ, else the tie stands. Only in finals where no
name repeats within a role: the first version also "broke" SwingCouver
2025's "Strictly Champions final" -- which lists every couple TWICE at
different places (two sets of placings on one page; a data issue of its
own, not touched here) -- and a Russian Open 2019 Pro-Am with repeated
pros and hidden names. Effect: 1 row, Brianna Want 5th -> 6th.

**[118]** 2026-10-19 — **scoring.dance prelim roles from WSDC histories when
there's no final.** The Data Quality Check flagged Carnival Swing Cologne
2019's Novice prelim: 30 rows with no role. `sd_clean.py`'s
`resolve_roles()` labels each prelim/semi table (one per role) by matching
it against the division's final -- and scoring.dance publishes no Novice
final for that event. But the page prints WSDC ids: in its first table all
6 dancers with a WSDC history mostly lead, in the second 15 of 18 mostly
follow. New fallback `roles_from_history()`, only for a division with no
final at all: each table gets the role most of its dancers hold most of
their WSDC placements in, under the same majority_role() guard (>= 3
dancers, >= 75%); the division must have exactly two tables, coming out as
opposite roles, else they stay role-less. Reads `wsdc_placements`
(without it, nothing changes). Effect: Carnival Swing Cologne 2019 Novice
prelim -> 10 leaders, 20 followers; ladder-division rows without a role
30 -> 0. Also labelled ~1,000 rows of non-WSDC contests with no final page
(High-Low, Icebreaker, All-European/All-Mediterranean, Sepp & Heidi, Crazy
Canuck prelims/semis). Row count unchanged.

**[119]** 2026-10-19 — **A final's field size from WSDC when the scraped page
lists fewer.** Todd: Korea Westival 2018's Novice final should have 15
competitors, not 5. danceconvention's own data has only the 5 ranked
couples; WSDC records 15 followers (10 as "F", unranked finalists), so the
scraped `total_competitors` undercounted and the 10 WSDC-only rows had
none. `calculated_fields.py`'s `final_field_sizes()`: for a WSDC-pointed
final (edition, wsdc_division, role) with a scraped page, if WSDC records
more finalists than the page lists, every row of that final -- scraped and
WSDC-only -- gets WSDC's count. The larger of the two counts, never their
sum: an unmatched scraped name's WSDC record is a WSDC-only row of its
own, so summing (1,115 finals would have changed) double-counts. Effect:
21 finals (247 rows), mostly danceconvention top-5 pages -- Korea
Westival 2018, Best of the Best 2017/2018, Fall in Swing 2018, NZ Open
2015, Odyssey 2024. WSDC-only finals with no scraped page stay blank
(WSDC lists only point earners, maybe not the whole field). Both
schema.md descriptions updated.

**[120]** 2026-10-19 — **Hidden-name finalists merged with WSDC's record of
their placing.** Todd: Odyssey West Coast Swing 2024's Novice final showed
3rd and 5th twice -- danceconvention's hidden "******* *******" rows and
WSDC-only rows for Stephanie Wray (3rd) and Aimee Vulinovich (5th, partner
Bianca Davis on both sides). Hidden names are kept out of name matching
(one shared placeholder string), so the WSDC merge never joined them.
`merge_hidden_finalists()` in `merge_wsdc.py`, for one WSDC-pointed final
(edition, division, role, place): when the hidden row is the ONLY scraped
row in that placing, WSDC has exactly one record there not already on a
scraped row, and -- if both name a partner -- the partners agree, the
hidden row takes WSDC's id, name, points and result, the WSDC-only row is
dropped, and a scraped partner row that pointed at the hidden name points
at this dancer. Todd went ahead with WSDC's name on the row (it was already
in `results` via the WSDC-only row). Effect: 526 merged across 158
editions (52 more matched on placing but their partners disagree -- left
alone); `results` 696,450 -> 695,924; hidden-name finalists in WSDC
divisions 1,412 -> 886.

**[121]** 2026-10-19 — **danceconvention round scoresheets harvested, parsed
and used to complete each Jack & Jill round (supersedes [2]).** Todd found
Odyssey West Coast Swing 2024's Novice final and prelims missing
competitors and pointed at the round's scoresheet PDF. danceconvention's
results page is not the whole record: its final listed 5 of 10 couples,
and its prelim only some of the dancers not called back; the scoresheet
(`/eventdirector/en/roundscores/<roundId>.pdf`) has everyone, with every
judge's mark, alternates, and the names the page hides. [2] had declined
the PDFs as too costly to parse; wcs_elo has since solved it, so it was
ported:
  - `01_raw/dc_scores_scrape.py` (from wcs_elo's dc_scores_scrape.py):
    queue built from our event caches, 1 request/s, backoff, per-resource
    403s recorded (2013-era sheets), canary probe against a site-wide
    block. 3,338 sheets queued, 3,324 fetched (225.7 MB, ~72 min), 14
    refused -- all 2013-era.
  - `02_intermediate/dc_scores_clean.py`: wcs_elo's parser ported
    UNCHANGED (column rebinning by header x-position; finals 3 lines per
    couple; layout told structurally, never from localized titles) into
    `dc_score_sections` / `dc_score_competitors` / `dc_score_marks`. New
    dependency: pdfplumber. 4,342 of 4,463 sections parse cleanly (97.3%;
    Jack & Jill 98.4%); 121 fail with a recorded reason (no-legend 63,
    row-pattern 30, ...) and those rounds keep page data only. 77,714
    competitors, 379,815 marks.
  - `dc_clean.py` completes each Jack & Jill (RANDOM_PARTNER) round's
    `standing` from its sheet before emitting rows, so added finalists
    flow into earlier rounds as callbacks like page finalists: a sheet
    couple missing from the final is added at its place; a hidden-name
    final entry takes the sheet's names; a prelim/semi dancer not called
    back and missing from the page is added, ranked as the page ranks
    (everyone who advanced + their position by judges' total, ties
    shared -- reproduces Odyssey's 11, 12, 12, 14, 15 and continues 16,
    16, 16, 19); alternates become A1/A2 instead of N; matched rows get
    `judge_marks` JSON (blank on prelim couple rows, which can't hold two
    people's marks). Prelim roles from the section title (English
    Leaders/Followers, Russian Партнеры/Партнерши, French
    Cavaliers/Cavalières), else the role most of its dancers hold on the
    page.
  - Names on the page are kept; where the sheet spells a dancer
    differently, the sheet's spelling goes in new `alt_competitors` (Todd:
    keep it to catch missed identity matches), and `normalize_sources.py`
    tries it only when the page spelling doesn't resolve to a wscid
    (partners too). Guards, each found by reading every alternate: a final
    sheet listing couples FOLLOWER first (some events do) is detected per
    sheet and flipped; at one place, names count as one person only when
    near-identical after dropping accents/marks, or when the partner
    matches and neither name appears anywhere on the other source ("Jaffa
    -" / "David Jaffit") -- page and sheet that simply disagree on a
    partner (Mateusz Karabela's at 3rd) are left alone; a prelim dancer
    spelled differently counts as the page's dancer at that rank only if
    the names are similar, else is neither aliased nor added (no double
    count).
Effect: danceconvention rows 109,316 -> 112,747 (+2,754 competitors the
pages omitted); hidden names 8,311 -> 6,237; 41,093 rows with judge marks
(were 0); 2,567 alternates; Odyssey's Novice final 1-10 with places and
WSDC points (6-10 had been WSDC "F" only). [120]'s hidden-name merges fall
526 -> 83 and [119]'s WSDC-sized finals 21 -> 6, as the sheets now fill
those finals themselves. `results` 695,924 -> 698,981; new unresolved
(`n:`) danceconvention rows +2,559, mostly prelim dancers with no WSDC id.

**[122]** 2026-10-19 — **Scoresheets with no judge legend are kept (judges by
initials); unusable sheets listed for review.** Of [121]'s 121 sections that
didn't parse, 63 failed "no-legend": older sheets print the judges'
initials as column headers and no legend of full names at all (e.g.
Shooba Dooba Swing 2018's Advanced final, roundscores/2212646.pdf) --
wcs_elo's parser required the legend, so the whole section was dropped
(no competitors, no marks) though the table reads fine. Todd: keep them.
`dc_scores_clean.py` no longer fails a section for a missing legend: the
judges are recorded by initials, and new `judge_names_listed` marks such
sheets. Every row check still applies, so 12 of the 63 still fail, now on
their marks (bad/mixed-mark-vocab). Result: 4,393 of 4,463 sections parse
(98.4%, was 97.3%); 70 fail (row-pattern 30, bad-mark-vocab 16,
results-not-dense 7, unparseable-result 5, missing-judge-mark 4,
mark-out-of-range 3, incomplete-rows 3, mixed-mark-vocab 2); 78,021
competitors, 381,457 marks. New review list `dc_score_failures`
(`Data Quality Checks/02_intermediate_danceconvention_scores_dc_score_failures.csv`):
the 70 sections plus the 14 sheets the site refused (2013-era HTTP
403s), with sheet and results-page links; added to the Data Quality
Check notebook as section 0.2.

**[123]** 2026-10-19 — **Scoresheets complete every couple format, and Jack &
Jill finalists get their own prelim rows.** After [121]/[122] only 36% of
danceconvention rows carried judge marks; Todd asked for both fixes:
  - A Jack & Jill (RANDOM_PARTNER) finalist was carried back into the
    earlier rounds as a COUPLE row with their final partner -- but Jack &
    Jill prelims rotate partners every heat, so that partner was wrong, and
    one couple row can't hold two people's separate prelim marks. Now one
    row per dancer (role leaders/followers, no partner), each with their
    own marks. Fixed-couple formats keep couple rows, since the couple
    danced every round together. (`results` already had one row per
    dancer; what changes is the partner and the marks -- non-final
    danceconvention rows with a partner 41,336 -> 20,176.)
  - Sheet completion now covers every format but Switch and Team
    (Strictly, Pro-Am, random/permanent couples): finals as before; couple
    prelim/semi sheets via `_couple_prelim()` -- orientation checked per
    round, couples the page lacks and didn't call back added and ranked
    the page's way, a page couple at that rank spelled differently kept
    as alternates, both partners carrying the couple's marks; Pro-Am
    couples added from a sheet take the contest's amateur side.
Effect: danceconvention rows with marks 41,124 -> 80,850 (36% -> 71%;
finals 84%, earlier rounds 66%); competitors added from sheets 2,754 ->
3,650; `results` 698,981 -> 699,757. Known gap: a finalist whose sheet
spelling differs ("Anjelika Thieves"/"Thwaites") gets marks in the final
but not in the prelim, where sheet and page are matched by exact name.

**[124]** 2026-10-19 — **Scoresheet marks matched across scripts and
spellings; hidden prelim names filled; no-votes dancers get NO marks.** Todd
asked why 29% of danceconvention rows still had no judge marks after [123],
then for every fix found. The causes, measured on `results`: Russian sheets
print names in Cyrillic while the page prints them in Latin letters
(~15,400 rows); older sheets leave out dancers with no Yes/Alternate marks
(7,114); hidden page names (3,391); names on a sheet whose marks weren't
attached (3,006); spelling variants (783); unparsed/refused sheets and
Switch/Team formats (1,873, left as they are). Fixes:
  - **Parser** (`dc_scores_clean.py`): Russian results ("-> след.тур" =
    callback, "альт. N" = alternate N) were read as neither callback nor
    cut (French "remplaçant" = alternate, 12 lines, added too -- takes
    effect on the next parse); dotted ("K.A.C.", Capital Swing 2023) and
    numeric ("5", Shakedown Swing 2019) judge initials stopped the header
    scan, shifting every later column one place (a judge's mark read as the
    sum, the sum inside the result); "- 59" (cut, ranking beside it) now
    reads as cut; a long name wrapped above and below its line ("ANDRE LUIZ
    LEITE DA" / "SILVA", The After Party 2025) read as a couple, which turned
    the whole Advanced leaders section into a couple sheet -- 0 of 86
    leaders got marks. Sections parsed are unchanged (4,393 of 4,463).
  - **Matching** (`dc_clean.py`): names compare transliterated (Cyrillic ->
    Latin, transliteration choices like y/j/i and kh/h folded, either name
    order). Every prelim/semi sheet line, individual or couple, is matched
    to a page dancer of that round and role one-to-one: exact name first,
    then the most alike pairs (likeness >= 0.8, every part of the name
    alike -- so "Mikhail Popov" never pairs with "Mikhail Petrov") whose
    callback agrees with the page. Couple prelim sheets listing followers
    first are turned round by name. Before matching, a Cyrillic sheet name
    takes the event page's Latin spelling when exactly one page name is
    clearly it.
  - **Fewer false additions**: before, a Cyrillic sheet dancer matched no
    one and was ADDED as a new person -- 2,337 Cyrillic-named duplicates
    in `dc_results`. A sheet dancer is now added only when no unmatched page
    dancer holds their rank; a hidden page dancer at that rank takes the
    sheet's name instead (1,221 hidden prelim names filled, as finals
    already did). Ranks from "1 = YES, 3 = NO" sheets now count a LOWER
    total as better (they were ranked backwards).
  - **No-votes dancers**: on a sheet that says it omits dancers with no
    Yes/Alternate marks, once every line not called back is matched, each
    page dancer cut in that round whom the sheet left out gets every
    judge's NO mark (the legend's: 0 or 3) -- 2,919 dancers. Where any such
    line is unaccounted for, nothing is inferred.
Effect: danceconvention rows with marks in `results` 80,850 of 113,523
(71.2%) -> 98,367 of 110,016 (89.4%; finals 95.2%, earlier rounds 86.9%);
competitors added from sheets 3,650 -> 625; Cyrillic names in `dc_results`
2,337 -> 830 (sheet names with no Latin spelling anywhere on their event's
page -- mostly omitted cut dancers and hidden finalists); `results`
699,757 -> 696,248. Still without marks: page dancers missing from their
round's sheet (~2,900, e.g. St.Petersburg WCS Nights 2026 Novice prelims
list more leaders than its sheet), no-votes dancers where a sheet line
couldn't be matched (~1,770), hidden names (2,138), unparsed or refused
sheets and Switch/Team as before. Judges' names on Russian sheets stay in
Cyrillic in `judge_marks`.

**[125]** 2026-10-19 — **A dancer can place twice in one final: sheets matched
by name AND place.** Todd found Alda Zeila twice at 5th in Old Town Swing
2016's Newcomer Jack & Jill final. With more followers than leaders, two
leaders danced twice: the scoresheet (roundscores/745344.pdf) has Simo
Kankaanpää 3rd (with Kristiina Mäkinen) and 5th (with Alda Zeila), Niko
Keurulainen 2nd and 7th. The page hid both names at 5th. [121]'s finals
completion skipped a sheet dancer whose name was already on the page
anywhere, so Simo never filled the hidden leader at 5th; Alda filled the
hidden follower with Simo as partner, and the still-hidden leader's entry
named her too -- two couples at 5th. Worse, marks were stored by name, so
a dancer's second placing overwrote the first: Simo's 3rd-place row
carried his 5th-place marks, Niko's 2nd his 7th.
`dc_clean.py` now matches a final's sheet couple to the page entry at the
SAME place (a name placed elsewhere doesn't count), keys a final's marks
by name and place, and gives a dancer who placed twice one row, not two,
in the earlier rounds. 252 finals on the sheets have a dancer placing
twice; 285 final rows' marks change; `dc_results` 83,535 -> 83,529;
`results` 696,248 -> 696,242. Data Quality Check 3.1 drops from 19 to 16
cases, the identical-placement one gone. Remaining there, from the
danceconvention page itself: St.Petersburg WCS Nights 2024 lists Tatiana
Boikova both cut at 22nd in the Sophisticated prelims and 3rd in its final.

**[126]** 2026-10-19 — **A vote naming a dancer whose WSDC name has nothing in
common with the scraped name needs 3+ votes to count.** Todd found "heber
jairo lopez zalba" (WSDC 23316) carrying Raven McCoy's id 23313 on every
row, from German Open 2022 on. Its only evidence was one placement-
triangulation vote: scoring.dance lists City of Angels Swing 2024's
Newcomer 2nd-place couple the other way round from WSDC's record (Heber
following, Raven leading), so the scraped 2nd-place follower slot matched
WSDC's 2nd-place follower, Raven. `name_verified` ([108]) only checked names
when votes conflicted; a single unopposed vote was never checked.
`dancer_identity.py` now drops a printed-id or triangulation vote for a
dancer whose WSDC name shares no part with the scraped name -- no part
>= 0.75 alike or sharing its first 3 letters, so "maddy skinner" still
matches Madeleine Platts' registration and "abi jennings" Abigail
Schneider's -- unless 3 or more votes back it (a real name change many
results agree on, e.g. Elisabeth Garlington / Betty Cashion, stands). Votes
are dropped before the plain name match, so Heber then matches his own
registration exactly. Dropped: 140 votes for 115 names -- couples listed
the other way round (Kat Nichols / Donald Surrett, Louise Carstens /
Andrew Morris), scrambled anonymised names ("xqle jrlzlqrhrc"), WSDC test
ids 1 and 2 printed for real dancers, and Heber -- listed in new review
file `Data Quality Checks/03_primary_crosswalks_dancer_aliases_name_mismatch.csv`.
`results` 696,242 -> 696,264. Seven WSDC-vs-scraped place conflicts the
wrong aliases had hidden now surface in `merge_conflicts` (e.g. event 167,
September 2026: the page has Louise Carstens / Andrew Morris 2nd/3rd, WSDC
3rd/2nd). Kept by the 3-vote bar though the names differ, for Todd to
check: paul gudeman -> Oliv Haight (31 votes), stanislav ivanov -> Alex Kim
(29), tatrics -> Alena Ivanova (6), andreea luca -> Ada Zeira (4),
elisabeth garlington -> Betty Cashion (4).

**[127]** 2026-10-20 — **Name checks on identity votes: first names must
match, two names in one round are two people, mistyped ids dropped, votes
counted per event, and Todd's confirmed list replaces the 3-vote waiver.**
Todd found [126] still too permissive and asked for the scraped names per
WSDC id (Data Quality Check 3.8, new) and better rules. Of 2,175 WSDC ids
with 2+ scraped names, 141 names (3,401 rows) were under 0.8 alike to the
registered name, ignoring accents and word order. The clearest wrong ones
shared a surname with a different first name -- a partner or relative:
Felicia -> Noelle Hoeppner (248 rows), Laurel -> JP Walker, Stephen ->
Angus Cronin, Timothy -> Emma Kenny. Genuine ones: married names (Madeleine
Platts -> Maddy Skinner), nicknames and initials (JP / James, Liz /
Elizabeth, Slava / Viacheslav). `dancer_identity.py` now:
  - **Counts votes once per name, dancer and event.** A scoring.dance
    printed id on every row of one event is one organizer's entry -- "kil
    nam kim" had 12 votes from 5 events.
  - **Classifies each vote's names** (`name_relation()`): `same` (first and
    last name alike: spelling >= 0.8, same first 3 letters, initials,
    transliteration -- Kyrylo / Kirill -- a short form inside the long one,
    or a nickname from the carltonnorthern/nicknames list, 2,252 names,
    downloaded once into `01_raw/reference/` in the data folder);
    `surname differs` (first name alike, not by an initial alone);
    `first name differs`; `nothing alike`; `not a WSDC id`.
  - **Keeps** `same` and `surname differs` (married names). **Drops** the
    others, and any name listed in the same competition round as the
    dancer under their own name -- one round can't hold one person twice,
    though one event can (Alyssa Glanville / McKeever is listed under both
    names at 8 events, in different divisions). Ids WSDC's registry
    doesn't have are typos (an organizer's "135775" for 13575,
    "38137394"); none of the 12 had a WSDC placement.
  - **Todd's decisions override**: `03_primary/crosswalks/confirmed_name_changes.csv`
    in the data folder (`scraped_name`, `wscid`, `decision` = `same person`
    / `different people`, `note`), created empty. [126]'s 3-vote waiver is
    gone -- a name change with nothing alike stands only once confirmed.
  - Lists every vote that isn't `same` in `dancer_aliases_name_review`
    (replaces [126]'s `dancer_aliases_name_mismatch`), with years each
    name appears and whether they overlap -- a weak signal, kept as a
    column only: organizers often use an old name for years (Julia
    Sianto / Leonard).
Effect: 2,666 rows lose a doubtful id (now `n:`), 145 move to another id
(mostly from a mistyped id to the dancer's exact-name registration: Inna
Mironova, Lee Easton, Justin Carter), 72 gain one (Debra Ramsey -> Debbie
Ramsey Boz by nickname). Unresolved scraped rows 61,066 -> 63,660;
`results` 696,264 -> 696,542. Review file: kept 321 surname changes;
dropped 70 first-name-differs, 91 nothing-alike, 77 two-in-one-round, 42
not-a-WSDC-id. Awaiting Todd's confirmation (now unresolved): Stanislav
Ivanov / Alex Kim, Paul Gudeman / Oliv Haight, Joschka / Yoshi Tryba,
Zhenya / Eugeniya Dudukina. (Elena Afonasova / Yelena Fedotova share a
round at Swing & Snow 2020 -- two people.)

**[128]** 2026-10-20 — **More first-name forms recognised; Todd's
confirmation list pre-filled with suggestions.** Of [127]'s 300 dropped
name/id pairs, the ones needing a decision were the 44 "first name
differs" / "nothing alike" pairs backed by 2+ events. Several were the
same person in a form the rules missed, so the rules now also recognise:
Slavic and Polish diminutives and a few other short forms the English
nickname list lacks (`EXTRA_NICKNAMES`: Kasia / Katarzyna, Zhenya /
Eugeniya, Ira / Irina, Aggie / Agnieszka, Mel / Michelle, Carly /
Charlotte, Alyx / Alexandra, Trey / John ...); a nickname WSDC gives in
brackets ("Hoang Nguyen (Jason)"); a short first name spelled out in full
("Ju" Ansorge / Ju Anaïs -- only a lone initial is too weak); and a scraped
name that is just the surname ("bichon bichon", "jaffa -"), new relation
`surname only`, kept when the surname matches (6). That leaves 26 pairs.
They are written to `confirmed_name_changes.csv` with Claude's suggested
decision and the evidence (events, rows, years each name is used): 12
"same person" -- mostly a consistent run of events where the scraped name
stops and the WSDC name takes over (Alexia / Eulalie Maire, 27 events),
or an adopted English name (Thai Anh / Leo Nguyen); 4 "different people"
(relatives in the same years, e.g. Robert / Jason Basanese); 10 blank for
Todd (Stanislav Ivanov / Alex Kim, Tim Kenny / Emma Kenny ...). The file
takes effect on the next run of `dancer_identity.py`, so it is not rerun
until Todd has reviewed it. Name check now: kept 323 surname changes and
6 surname-only; dropped 55 first-name-differs, 88 nothing-alike, 78
two-in-one-round, 42 not-a-WSDC-id. `results` 696,542 -> 696,489.

**[129]** 2026-10-20 — **The one loose end on each side of a final is one
dancer.** Todd: MADjam 2026 showed two WSDC-only rows -- Carolin Mattox
(9968, Novice follower 1st) and Karen Silva (22868, Intermediate follower
"F") -- beside eepro's unresolved "lane mattox" (1st, the same partner) and
"karen schafer da silva" (8th). Where that's the only issue, the match is
safe to deduce; he asked for a general rule. Lane's triangulation vote had
been dropped by [127]'s name check (first name differs); Karen had none,
since triangulation can't use an "F". The rule, for one WSDC-pointed final
(edition, division, role): exactly ONE scraped row still unresolved and
exactly ONE WSDC finalist on no scraped row, places that fit (the same, or
WSDC's "F" with the scraped place below every place WSDC ranked), partners
that don't disagree where both are wscids, and no other scraped dancer with
a wscid WSDC doesn't place whose name could be this record's (that's two
loose ends -- [126]'s couple listed the other way round; a first version
blocked on any such dancer, which also stopped both MADjam cases over
couples WSDC simply doesn't record at 16th/17th). Todd's choices:
  - **Names:** anything but "nothing alike" is accepted -- including "first
    name differs", which [127] drops for votes. A hidden or unreadable name
    (`n:unknown`, Cyrillic that normalizes to blank) has none to compare.
    `confirmed_name_changes.csv` overrides either way.
  - **Reach:** the final row always (`merge_wsdc.py`'s `merge_loose_ends()`,
    after [120]'s `merge_hidden_finalists()`: the row takes WSDC's id,
    points and result, the WSDC-only row is dropped, a partner row pointing
    at the old identity follows); the name everywhere only when the names
    are alike -- same, surname differs, surname only (`dancer_identity.py`
    method 4, `loose_end_votes()`, vote method `loose_end`). So Karen
    Schafer da Silva is 22868 on all 12 of her MADjam rows; Lane Mattox is
    9968 on her final row only, her prelims staying `n:lane_mattox`.
Every candidate final is listed in the new review file
`Data Quality Checks/03_primary_merge_loose_end_review.csv`. Before
building it, measured on `results`: 523 finals had one loose end each side
with fitting places. Kept despite [127]: Felicia -> Noelle Hoeppner, the
lone loose follower at Noelle's place with Noelle's partner in several
finals (Tulsa Spring Swing 2024, The Chicago Classic 2022, Freedom Swing
2023) -- [127] had called this name a relative; the row-level merge now
says otherwise for those finals, the name itself still unresolved. Also run
here for the first time: Todd's reviewed `confirmed_name_changes.csv`
([128]), so the totals below include it. Effect: 218 loose-end votes for
175 names; 250 final rows merged (79 hidden names, 78 first name differs,
58 same, 33 surname differs, 2 surname only); skipped 30 nothing alike, 12
possibly another dancer's record, 8 confirmed different people, 1 places
don't fit. Aliases 17,614 -> 17,801; unresolved scraped rows 63,221 ->
60,820; WSDC-only rows 136,362 -> 135,806; `results` 696,489 -> 695,933.
No final gained a wscid twice in one role (350 before and after).

**[130]** 2026-10-20 — **A one-round contest that ranks everyone and calls
nobody back is a final.** Todd: MADjam 2026's "ProAm Spotlight Int/Adv",
"ProAm Spotlight New/Nov" and "Rising Star" were all finals, shown as
prelims. eepro names no round for them and they sit on routines.html, so
[108]'s `eepro_round()` fell back to "prelim". A prelim always carries
callbacks (Y/N/alternates); these rank every couple 1..N with judges'
marks. Measured across sources before choosing the rule: of every
prelim-labelled scraped round, the ones with no round word in the name, no
callbacks and every row placed were all eepro (1,060) -- every other group
names its round or has callbacks (danceconvention's 1,168 un-named prelims
all have callbacks), and none of the 1,060 has another round of the same
contest at its event. `normalize_sources.py`'s
`ranked_single_rounds_are_finals()`, per (source, event_edition_id,
raw_division): every row a prelim with a place and no callback, no round
word in the name, and no other division at the event that is this contest's
other round (the same name without round words) -> `final`. Run before the
crosswalk second chance, which reads finals. Effect: 14,460 eepro rows in
1,062 contests (routines, Pro-Am strictlies and J&Js, Rising Star, Amateur
Just Dance ...; 802 at WSDC events outside WSDC divisions, 260 at non-WSDC
events), `round` only; no WSDC-pointed division is touched, so nothing else
in `results` changes (695,933 rows before and after). Left as prelims: 38
eepro rounds named "Prelims" with no callbacks recorded.

**[131]** 2026-10-20 — **scoring.dance: a drawn couple's two bib numbers are
not a name.** Todd: Aloha Open 2026's "All Aloha J&J final"
(scoring.dance results/6636) had Shane Russell as a follower partnered by
"657/661"; he led, Emily Huang followed. The page prints the couple's two
bibs in one cell ("657/661"), then the leader and follower. `sd_clean.py`'s
`parse_table()` skipped a bib cell only when it was digits, dots and
dashes, so the slash made it the first "name": the leader became the second
name and the follower was cut. Now digits, dots, dashes, slashes and spaces
are never a name. Found on every contest where couples are drawn and both
bibs printed -- All-American/All-European/All-Canadian/All Brexit Jack &
Jill, Easter Egg Scramble, Sepp & Heidi, Jackpot & Jill, Loki's Lottery,
Crazy Competition ...: 3,451 rows on 98 pages, finals, semis and prelims.
In prelims and semis the row had kept ONLY the bibs (a prelim row keeps its
first name), so those rows now carry the leader. Effect: `sd_results`
181,770 rows (unchanged); `n:` identities made of digits 3,538 -> 1 (an
eepro row, Wild Wild Westie 2025, where the page printed bib "320" as a
name); unresolved scraped rows 60,820 -> 57,621; 4,683 `results` rows
changed; `results` 695,933 (unchanged). Not changed here: a scoring.dance
prelim or semi listing couples (these, and strictly prelims -- City of Angels
Swing 2024 "Strictly Advanced prelim" has 17 couples, 17 leader rows) keeps
only the leader; the follower is not in `sd_results`.

**[132]** 2026-10-20 — **scoring.dance couples' prelims and semis keep both
dancers, in leader-first order.** Found while fixing [131]: a prelim or semi
row kept only its first name, so every follower of a prelim that lists
couples was missing -- City of Angels Swing 2024's "Strictly Advanced
prelim" lists 17 couples, `sd_results` had 17 leaders. Todd asked for both.
`sd_clean.py`'s `parse_table()` now writes "leader and follower" (role
`couple`, which `resolve_roles()` leaves alone) for a prelim/semi row when
at least half the table's rows name two dancers; a few partners beside
mostly single dancers (a Jackpot & Jill draw, a Pro-Am J&J's one listed
pro: 16 of 52 and 1 of 32 rows) keep the one-dancer rows they had.
Names are now read only before the judges' columns: Valentine Swing 2024's
Newcomer prelim has a "+0.1" score cell after them, which had made the
table look paired. Finals are read exactly as before.
  **Order.** Keeping the second name exposed that the page isn't always
leader first, and not per contest: Monterey Swingfest 2025/2026 list their
All-American prelims follower first (first names usually follow in WSDC:
66 of 67) and their finals leader first; Berlin Swing Revolution 2025's
"History Jack&Jill" final is follower first. [97] only fixes contests it
can check against WSDC's placements at that event. New
`couples_follower_first()`, run before `resolve_roles()`: per couples table,
from the printed WSDC ids, a first name who usually leads and a second who
usually follows vote leader-first, the reverse follower-first; the table
flips on >= 5 follower-first votes and >= 90%, counting only settled
histories (>= 3 placements, >= 80% one role), with >= 2 votes from each
side of the couple, Newcomer and Switch/Pro-Am tables skipped. Measured,
not assumed: a first version (any history, >= 3 votes at 75%) flipped 277
tables, and on the pages where [97] can check against the event's own
WSDC placements it was wrong on 10 of 31 -- 23 Newcomer finals reversed,
women who led as newcomers and follow now (Ava Schwartz, Rose City Swing
2026). The final rule agrees with [97] on all 20 pages both can judge, none
against; [97] still catches the other 3 (it reversed 23 contests, now 3).
Effect: 78 tables flipped (50 finals); 16,708 prelim/semi couple rows on
592 pages; `results` 695,933 -> 712,760 (16,827 rows, almost all
followers); unresolved scraped rows 57,621 -> 60,276 (the new followers
include unresolved names); WSDC-only rows 135,806 -> 135,799. Of the new
and changed prelim/semi rows with a settled WSDC role, 6.0% disagree with
it, vs 9.1% for the existing ones. 100 new rows have a "(name not provided)"
partner, as [57] does for finals.

**[133]** 2026-10-20 — **`identity_info`: how each row's identity was chosen,
and the other ids the evidence names (dry run -- no identity changes).**
Todd: data entry errors everywhere make a single "correct" answer hard;
keep one identity, explicit ids first, and record conflicts beside it so a
lookup can show every row that might be a dancer's. New column
`identity_info` on `normalized_results`, `merged_results` and `results`, JSON
`{method, basis, detail, alternatives: [{wscid, reasons: [{reason,
detail}]}]}`, defined in `Data Modelling/03_primary/merge/identity_info.py`.
Found in building it: a row's identity comes from its NAME (dancer_aliases,
voted across events), not from the row; the per-event evidence was thrown
away inside `dancer_identity.py`. So `dancer_identity.py` now saves every
vote and its outcome to the new `identity_votes` (87,328: 86,563 kept, 404
dropped by [127]'s name check, 344 contested, 17 outvoted), and
`normalize_sources.py` gives each row: its method (the alias method, or
printed_id / wsdc_placing / unresolved / hidden_name), basis (explicit_page
when the page printed this id on this row, else inferred), and as
alternatives the printed id when it differs (printed_id_differs /
printed_id_contradicted), this event's dropped, outvoted and contested
votes for its name, and a contested name's candidates. `merge_wsdc.py` adds
the WSDC side: basis explicit_wsdc where WSDC's placement joins, wsdc_record
for WSDC-only rows, hidden_finalist / loose_end merges, [129]'s skipped
pairs (loose_end_skipped), and new `same_slot_alternatives()`: a WSDC record
no row took and the page's rows that could be it (same place; for an "F",
below WSDC's ranked places, at most 2 of each) name each other
(wsdc_record_same_slot / scraped_row_same_slot). Effect: every one of
712,760 rows has identity_info; 3,496 list alternatives; no other column
changed. The lookup app's dancer page shows each row's method and a new
"Possible matches" table -- rows assigned to someone else, or unresolved,
whose identity_info names this dancer (Alex Kim 10047: 136 rows under
"stanislav ivanov", where scoring.dance printed 10047 each time; Carolin
Mattox 9968: Lane Mattox's MADjam 2026 prelims).
  Measured for the next steps, not yet applied: (1) the printed id winning
outright would mostly hurt -- of 598 rows whose printed id differs from
their identity, 180 print an id WSDC doesn't have and 161 one whose name has
nothing in common with the row's; it would help unresolved rows with a
related or unreadable name (~220). (2) Only 568 of 135,806 WSDC-only rows
are in a final the page also covers; 402 have a same-slot candidate, ~160
of them a single candidate with a hidden or related name.

**[134]** 2026-10-20 — **identity_info applied: unresolved rows take a related
printed id, WSDC records merge into the page's row in the same slot, and
`couple_key` replaces `partner_identity`.** Todd's choices on [133]'s
measurements:
  - **Printed id, only for rows with no id of their own.**
    `normalize_sources.py`'s `printed_id_for_unresolved()`: an unresolved or
    hidden row takes the id the page printed on it when it's registered,
    WSDC's placings at the event don't contradict it ([96]), Todd hasn't
    marked them different people, and the names relate (same, surname
    differs, first name differs, surname only) or the name is hidden or
    unreadable. Printed ids are matched by position when two unreadable
    names collide on one key. Rows that already had an id keep it; a
    differing printed id stays an alternative. 186 rows (method printed_id).
  - **WSDC record merged into the page's row in the same final slot.**
    `merge_wsdc.py`'s `merge_same_slot()`, after [129]'s loose ends: a WSDC
    record no row took and a page row that didn't take a WSDC placement,
    each the other's only candidate (`same_slot_pairs()`: same place; for an
    "F", below every place WSDC ranked, at most 2 of each), names related or
    the page's hidden, partners not disagreeing. WSDC's id wins; the id the
    page's name had resolved to stays as `page_resolved_id`. MADjam 2022
    Newcomer: helene horowitz, 10th, is now 20361 (WSDC's record, 1 point),
    3478 an alternative. 159 merged; "nothing alike" pairs stay two rows,
    cross-linked (same_slot_alternatives(), 498 rows).
  - **`couple_key` instead of `partner_identity`.** partner_identity was
    resolved from the partner's NAME, separately from the partner's own row,
    so the two drifted (142 scraped rows disagreed -- e.g. amanda turner's
    partner pointer 20920 while brittany richardson's own row is 22782 -- and
    [120]/[129] had to patch pointers by hand). `normalize_sources.py` gives
    the rows one scraped couple entry splits into a shared `couple_key`;
    `merge_wsdc.py`'s `wsdc_couple_keys()` keys a WSDC-only leader and the
    follower WSDC places with them when that follower has no couple of its
    own (41,746). `results` drops `partner_identity` and carries
    `couple_key`; the partner is the other row with the key (170,246 pairs,
    289 single rows whose partner row was dropped). partner_identity stays
    inside the pipeline (normalized/merged_results), where [120]/[129]'s
    partner checks use it. The lookup app derives it at startup.
Effect: `results` 712,760 -> 712,599 (159 WSDC-only rows merged, 2 more by
loose ends); unresolved/hidden scraped rows 68,561 -> 68,299; WSDC-only
135,806 -> 135,645; no final gained a wscid twice in one role (350 before
and after).

**[135]** 2026-10-20 — **A WSDC dancer's aliases: a name unlike theirs that
independent events keep pairing with their id is their alias.** Todd, on
Stanislav Ivanov / Alex Kim (10047): add the name as an alias of the id, and
attach the id wherever the name appears; typos will need tie-breaks, which
should mostly be clear. Measured first: of the name/id pairs [127]'s name
check dropped (ids WSDC has), 182 rest on one event -- mostly typos and
couples listed the other way round -- 10 on two, 19 on three or more
(stanislav ivanov -> 10047 on 23). `dancer_identity.py`'s name check no
longer drops "first name differs" / "nothing alike" outright; such a pair is
kept as an alias when, besides [127]'s checks (not a WSDC id; both names in
one competition round -- two people, which still rejects elena afonasova ->
Yelena Fedotova on 9 events, felicia -> Noelle Hoeppner on 15 and william ->
Bert Martin on 6; Todd's confirmed list either way):
  - the name isn't itself registered to another WSDC dancer (49 rejected);
  - independent events back it: 2+, or one where the printed id and WSDC's
    own placement in that slot agree -- one triangulation vote alone is how
    [126]'s reversed couple got through (68 rejected, Lane Mattox's 1 among
    them); a "nothing alike" name needs 3+ events or both kinds of evidence:
    a first version also aliased "jason abner" to Hana Titania on 2 events,
    both triangulation, a couple reversed twice.
Tie-breaks between candidates are the existing ones (supermajority,
name_verified, contested); `identity_info` keeps the losers. New review
table `Data Quality Checks/03_primary_crosswalks_wsdc_aliases.csv`: every
non-identical name per wscid with its events (WSDC-backed / printed),
years and status -- 383 aliases (323 surname changes, 6 surname-only, 12
Todd-confirmed -- paul gudeman -> Oliv Haight among them -- and new: 8
first-name-differs and 1 nothing-alike, Stanislav Ivanov's), 6
lost tie-breaks, 244 rejected. Of the 10 pairs [128] left blank in
`confirmed_name_changes.csv`, 9 are now aliases (Stanislav Ivanov / Alex
Kim; Tim and Timothy Kenny / Emma Kenny; Dalynne / Wanda Roberts; Igal /
Gabriel Korb; Rebecca / Reina Ludwick; Mishelle / Mannchee Yam; Jun / Joe
Wang; James / Stuart McKellar) and Jason Abner / Hana Titania is rejected;
a "different people" line there overrides. The lookup app lists a
dancer's aliases on their page. Effect: 421 scraped rows across 10 names
take a wscid (Stanislav Ivanov 298 -> 10047, which now has 454 rows);
unresolved scraped rows 68,299 -> 67,880; WSDC-only rows 135,645 ->
135,617; `results` 712,599 -> 712,571; no final gained a wscid twice in
one role (350).

**[136]** 2026-10-20 — **Old identity review files retired; one
`identity_review` from identity_info.** Todd: retire them. Removed, code and
files: `dancer_aliases_name_review` ([126]/[127]; superseded by
`wsdc_aliases` and `identity_votes`), `contested_rows_unresolved` ([111];
a contested name's candidates are in the row's identity_info) and
`loose_end_review` ([129]; identity_info's loose_end / loose_end_skipped).
Kept: `dancer_aliases_conflicts` -- `normalize_sources.py` reads it, and the
Data Quality Check notebook -- and `merge_conflicts`, which now holds only
place conflicts (7), not identity ones. New `identity_review` (written by
`calculated_fields.py`, `Data Quality Checks/03_primary_merge_identity_review.csv`):
every `results` row whose identity_info names another id, with its method,
basis and each alternative with its reasons, sorted by how many such rows
the identity has -- 2,849 rows, 646 identities, led by "felicia hoeppner"
(111 rows; 17182 Noelle Hoeppner, dropped because both names share a
round). The Data Quality Check notebook's section 0.10 now reads it.
`results` unchanged.

**[137]** 2026-10-20 — **scoring.dance blurred names are hidden names.** Todd:
on pages like SwingTime Denver 2024's "Champions Jack&Jill final"
(results/2267) the blurred names are redacted. scoring.dance blurs a hidden
competitor by printing a scrambled stand-in ("Becazoon Dexflaas", "Gyqgndd
Rwyyubfoi") in a cell or span of class "blured"; each had become its own
`n:` identity (the scrambled names [126] dropped votes for). `sd_clean.py`
now keeps a blurred name as the shared hidden-name placeholder
"******* *******", so it's `redacted` downstream like danceconvention's,
and drops the row's blurred judges' marks, scrambled too. Effect: 38 rows on
8 pages (SwingTime Denver 2024, Bavarian Open 2023, Budafest 2024,
SwingVester 2024/25, French Open 2024 ...); [120]'s hidden-finalist merge
then gives finalists WSDC's record of their placing -- SwingTime Denver
2024's 4th and 5th are Sean McKeever / Victoria Henk and Austin Kois /
Alyssa McKeever (hidden-finalist merges 83 -> 95); `results` 712,571 ->
712,559; WSDC-only rows 135,617 -> 135,605.

**[138]** 2026-10-20 — **eepro tier labels stripped from names.** Found with
Todd at Summer Hummer 2026's Classic final: "r1 - sam vaden", "r2 - ryan
pflumm" -- a NASDE tier label the page put before the leader's name, which
left each unresolved. Across all sources the pattern is eepro only: "R1 - " /
"R2 - " (12 rows, Classic and Classic NASDE finals) and "SV3 - " (2,
Showcase NASDE finals). `eepro_clean.py`'s `strip_tier_labels()` removes a
leading label of letters then a digit then " - " from each name; a first
initial ("K. Jeselle Clark", "W. Keith Barnhill") has no digit and is never
touched, nor is "651 - DQ - Registration Error" (an entry, not a dancer).
Effect: 14 eepro rows; Keerigan Rudd, Sam Vaden, Ryan Pflumm, Myles Munroe
and Rodrigo Thomaz resolve on them; unresolved scraped rows 59,532 ->
59,519; `results` unchanged in size (712,559).

**[139]** 2026-10-20 — **A couples table flips on one column's evidence when
the other column prints no ids.** Todd: D-Town Swing 2024's "Jack&Jill
All-European" semi and final had the roles reversed. The page lists them
follower first (Muriel Guthoff / Michael Kuss, Lucie Renaud / Maxence Martin;
Benji Schwimmer followed Dominik Neugebauer) -- 24 and 10 follower-first
votes against 1 -- but links only the first column's dancers, so [132]'s
guard (>= 2 follower-first votes from EACH side) could never pass. It was
added against one-sided evidence that a second column could have
contradicted; here there's nothing in the other column to disagree. Now a
table also flips, at the same >= 5 votes and >= 90%, when one column has no
printed ids at all (Newcomer still skipped). Measured first: 3 more tables
-- the D-Town semi and final, and Boogie by the Bay 2024's "Next
Generational JAck&Jill (JunF) final", junior followers listed first,
unlinked, beside their leaders (its "(JunL)" twin lists the junior leaders
first, correctly). None is a WSDC contest, so [97] can't check them.
Effect: 81 tables flipped (52 finals), was 78; 126 `results` rows change
role; row counts unchanged.

**[140]** 2026-10-21 — **A one-letter misspelling of exactly one registration
resolves to it.** Todd: why is "melodie palletta" unresolved at Global
Grand Prix WCS 2025's All-Star/Champs Battle final? She's Melodie Paletta
(16285, 61 events of evidence under that spelling); this row has no printed
id, the contest isn't WSDC's, and plain name matching (method 3) needs the
exact name. Measured before choosing: 1,099 unresolved names were >= 0.9
alike to one registration, but that bar also catches different people
(daniel steenerson / Daniel Stevenson). `dancer_identity.py`'s new method
3b, `spelling_variants()`, after the exact-name match: an unresolved name
one edit from exactly one registration's name (a letter added, dropped,
changed or two swapped) resolves to it, method `spelling_variant` -- unless
the surname is under 3 letters, the name is also another registration's by
nickname, initial or middle name, both names share a competition round, or
the name's years miss the dancer's WSDC years by more than 2 (Todd's
confirmed list either way). Checked against names evidence had already
resolved: without the other-registration guard it agreed on 433 of 438
(david kahn is one letter from David Hahn, but is Dave Kahn; chris lo /
Chris Low vs Christopher Lo; jon ham / Jon Pham vs Jonathan Ham); with it,
321 of 321. A held-back match is listed in `identity_votes` on each event the
name appears at (outcome `dropped: <why>`, never a vote), so its rows carry
a `spelling_variant` alternative in identity_info. Effect: 635 names resolve
(1,638 rows, Melodie's among them), 439 held back (1,262 rows flagged);
unresolved scraped rows 59,519 -> 58,048; WSDC-only rows 135,605 -> 135,580;
`results` 712,559 -> 712,534; no row that had a wscid changed it; no final
gained a wscid twice in one role (350).

**[141]** 2026-10-21 — **danceconvention: the scoresheet's dancer wins when
only they are backed.** Todd: at Wild Wild Westie 2022 the 7th-place
leader disagreed across the scoresheet PDF, the webpage and WSDC (which
gives only "F"). The All-Stars final page has "Mélodie Paletta" 7th leading
Mara Flores; its scoresheet has bib 300 as Mara Flores / Byron Brunerie;
WSDC records Byron (and Roberto Corporan) as unranked finalists. Byron (bib
143) is called back on the prelim and semi scoresheets; Mélodie is on no
sheet, and the page names her only in the final -- its prelim/semi rows for
her were carried forward from that final by `dc_clean.py` ([65]). So the
results page carried a data-entry error; two of three sources agree.
[121] only ever used a scoresheet's name as a spelling fallback when the
page's name didn't resolve. Measured with the earlier rounds' SCORESHEETS as
evidence (the page's own earlier rows are partly rebuilt from its final, so
using them biased the count toward the page): of ~815 finals slots where
page and scoresheet name someone differently -- two-thirds surname changes
-- 333 are backed only by the scoresheet, 41 only by the page, 327 by both,
114 by neither. `normalize_sources.py`'s `scoresheet_backed_names()`: in a
danceconvention final, when the scoresheet names someone other than the
page (not a spelling of the same name) and only the scoresheet's dancer is
on an earlier round's sheet of the contest or among WSDC's finalists for
that final, the row -- and that dancer's rows in the contest's other rounds
and as a partner -- takes the scoresheet's name; the page's id stays as
`page_name_differs` in identity_info. Never when the scoresheet's spelling
would leave a dancer the page resolved unresolved: a first version did that
311 times ("fadzli jumahat" / "muhamad fadzli bin jumahat"). Effect: 186
rows take the scoresheet's dancer -- 119 newly resolved, 33 to another id
(mostly danceconvention listing Chris Pugmire where the sheets and WSDC have
Ani Fuller, at six events in 2016-17), 34 unresolved either way. Wild Wild
Westie 2022's All-Stars final: Byron Brunerie 7th (11139, WSDC's point),
and with him matched, [129]'s loose end gives the hidden 9th-place leader
WSDC's other finalist, Roberto Corporan. Unresolved scraped rows 58,048 ->
57,983; WSDC-only rows 135,580 -> 135,573; `results` 712,534 -> 712,527; no
final gained a wscid twice in one role (350).

**[142]** 2026-10-21 — **A small couples final flips on 4 unanimous votes from
both sides.** Todd: Bavarian Open 2019's "Jack&Jill Juniors final" had the
roles reversed. scoring.dance lists all six couples follower first ("Eileen
Winkler and Byron Brunerie", "Melodie Paletta and Oliver Iwainski"), but
only 4 of its dancers have a settled WSDC role (Melodie and Fanny Paletta
following, Byron Brunerie twice leading) -- 4 follower-first votes, none
against, below [132]'s 5. Now 4 votes are enough when none disagree and
both sides of the couple vote (>= 2 each); the one-sided case of [139]
still needs 5. Measured first: this is the only table it changes (3 votes
would add none). Not a WSDC contest, so [97] can't check it. Effect: 82
tables flipped (53 finals), was 81; 12 `results` rows change role.

**[143]** 2026-10-21 — **New name/id pairs to decide are appended to
`confirmed_name_changes.csv` automatically.** Todd asked whether the file
fills itself as new potential matches appear: it didn't -- the pipeline only
read it, and its suggested lines ([128], and 42 Claude added by hand from
`identity_review` the same day) were one-offs. Todd chose to have the
pipeline append to the file itself rather than write a separate candidates
list. `calculated_fields.py`'s `append_name_candidates()`, after
`identity_review`: every name/id pair whose alternative reason asks whether
the name is that dancer (contested_name, spelling_variant,
name_check_dropped, page_name_differs, loose_end_skipped, outvoted,
printed_id_differs -- not the same-slot pairings the merge rules settle),
with a registered wscid, on 2+ rows across 2+ events (one event is usually
one mistyped entry; 1+ row would add 659, 2+ rows 427), not in the file yet,
is appended with the decision blank, its evidence in the note and count
columns, biggest first. Lines already there are never changed; a blank
decision does nothing. First run: 171 pairs (103 held-back spelling
variants, 61 names with two registrations); a second run adds none. Also
applied the same day, Todd's decisions: Felicia Hoeppner is Noelle Hoeppner
(17182, 261 rows); Beth Andrews is Beth Calverley's new name (14953);
William, Bert and Burt Martin are one dancer (14248); Magdalena Bakinowska
is Magdalena Bosiacka (16606); Elena Afonasova and Yelena Fedotova are
different people (one Swing & Snow 2021 prelim row keeps 16633: its
scoresheet itself names Yelena Fedotova). Unresolved scraped rows 57,983 ->
57,677.

**[144]** 2026-10-21 — **DQ and TBD notes stripped from names; an entry with
no dancer is a hidden name.** Fifteen scraped names carried a note typed
into the name field -- 14 eepro, 1 scoring.dance: a disqualification
("guigo sortica (dq)", "lauren anikis *dq", "Lionel Hebert (DQ)", "dq age -
matteo bernardi", "hailey toro v-too many weight support moves dq - blue
jeans w/o approval"), a placeholder ("TBD Murmylo", "tbd"), or no dancer at
all ("DQ", "651 - DQ - Registration Error"); each was its own `n:` identity.
Todd: the DQ isn't worth recording -- strip it and resolve the name, and
treat an entry with no dancer as redacted. `normalize_sources.py`'s
`strip_name_note()`, applied to every name and partner name before it is
resolved: a name with "dq"/"tbd"/"tba" in it keeps the first segment that
is a plain name (split on " - ", " v-", brackets and "*"; no digits, the
note words dropped); none left -> the shared hidden-name placeholder, so
`redacted`. Effect: 9 dancers resolve (Guigo Sortica, Caroline Skaar, Angie
Bryan and Benjamin Plante at Phoenix 4th of July 2025; Lauren Anikis,
Lionel Hebert, Hailey Toro, Matteo Bernardi, Mikele Da Silva Bois); 5
entries become `redacted`; "TBD Murmylo" is "Murmylo", unresolved.
Unresolved scraped rows 56,946 -> 56,932.

**[145]** 2026-10-21 — **`row_info` replaces `identity_info`, adding how the
result, role and round were settled; a final keeps the page's place.**
Todd: Best Of The Best 2026's Newcomer final showed no 2nd or 3rd. The page
has Louise Carstens / Lauren Mills 2nd and Andrew Morris / Giselle Bennett
3rd; WSDC the reverse; and a place conflict dropped both rows from
`results` entirely (Todd's early choice not to guess). Using WSDC's place
instead broke Festival City Swing Edinburgh 2026: leaders there danced
twice (Joanna Jacklin 1st and 3rd), WSDC places only Cameron Holden 1st and
Tone Regine Lland 2nd, its points placing among eligible dancers, so
forcing it gave two 1sts and no 4th. Todd: prefer the scraped placement;
`points` and an info column tell what WSDC did. So `place` is where the
dancer finished in the final, as the page reports it, and WSDC's place,
where it differs, is recorded on the row; the 7 conflicts stay listed in
`merge_conflicts` with both places. Ties WSDC broke still set `place`
([98]/[116]/[117]) -- they add detail the page didn't give rather than
contradict it -- and a WSDC-only row keeps WSDC's place.
  Todd chose one JSON column for every such note, subsuming [133]'s
`identity_info`: **`row_info`** = `{"identity": {...}, "result": {...},
"role": {...}, "round": {...}}`, on `normalized_results`, `merged_results`
and `results`. `identity` is [133]'s object, on every row; the others
appear only where something was inferred or overridden, each with a
`method`:
  - result (merge_wsdc.py, calculated_fields.py): `wsdc_place` where it
    differs from `place` (28,690 rows -- mostly WSDC's "F"); a tie WSDC
    broke, with `page_place` (6); a place from WSDC where the page gives
    none; page and WSDC disagreeing (7); field size from WSDC,
    `total_competitors_source` / `page_count` ([119], 54).
  - role: a scoring.dance table matched to its final by ids (127,737) or
    names (7,425), its dancers' WSDC histories (951), a couples table put
    leader first (4,688) or a contest flipped by [97] (52) -- recorded by
    `sd_clean.py` in a new `sd_results.role_source` column -- and Pro-Am
    contests naming no role (4,982). Roles read off the page get none.
  - round: one-round contests made finals ([130], 14,460), worlddance-
    registry numbered prelims counted back from the final ([77], 5,854),
    eepro rounds from the page's file name ([108], 1,078), semis relabelled
    where there's no prelim ([77]/[80], 199, with `page_round`).
The lookup app reads `row_info.identity` for Possible matches and shows
the other sections in a Notes column on the dancer page. `identity_review`
reads `row_info.identity`; its own columns are unchanged. Effect: the 7
conflicting rows are back in `results` (712,529 -> 712,536); both finals
run 1-10 for each role; identities unchanged.

**[146]** 2026-10-21 — **A dancer the scoresheet restores ([141]) takes that
round's marks from the scoresheet.** Todd: Byron Brunerie's prelim and semi
marks at Wild Wild Westie 2022 (All-Stars) were missing. Those rows exist
only because [141] put him where the page has Mélodie Paletta, and the page
names her only in its final -- `dc_clean.py` carried her into the earlier
rounds from there ([65]), so no scoresheet marks were ever matched to them.
His bib (143) has marks on the prelim and semi sheets. `normalize_sources.py`'s
`scoresheet_backed_names()` now also collects, for each swapped dancer, the
marks on each earlier round's sheet of the contest (one bib with marks, else
none), and a swapped row with no marks of its own takes them. Effect: 204
rows gain marks; nothing else changes. Also, in the lookup app, `row_info`
notes are shown in the competition page's tables (Todd's choice over one
coalesced section): a Notes column with what's specific to the row (WSDC's
place differing, a tie broken, field size from WSDC, possible other
identities) and the round's shared role/round notes once under its heading;
and the WSDC's-record section lists role, points and competitor, by points
then place.

**[147]** 2026-10-21 — **Hidden danceconvention dancers' marks matched by place,
never by name; hidden dancers are never zero-filled.** Todd: always check the
scoresheet. Wild Wild Westie 2022's All-Stars semi had a hidden leader
("******* *******") 1st with no marks; its prelim hidden leaders had all-zero
marks. The scoresheets hide the same dancers but keep their bibs: semi leaders
379 (called back: 10, 10, 10, 4.2, 10) and 163 (cut); prelim leaders 379 and
163, both called back with mostly 10s. Two faults in `dc_clean.py`, both from
every hidden name being the same placeholder:
  - [124]'s "a sheet that leaves out dancers with no marks" gives NO from every
    judge to each page dancer of the round it can't match to a sheet line --
    and a hidden page dancer can never be matched by name, so hidden dancers
    who were called back got zeros (527 hidden prelim/semi rows were all
    zeros). Hidden page dancers are now never zero-filled.
  - a hidden sheet line's marks were stored by name, so one hidden dancer's
    marks could land on every hidden row in the round. They're now stored by
    place, as finals' are ([125]), and looked up by place for a hidden row in
    any round.
And the one hidden dancer called back in a round on the sheet is the one
hidden dancer on the page called back there -- a dancer eliminated in a later
round, whose row here is carried forward at place 1 ([51]) -- so they take its
marks; with two or more hidden on either side nothing is assigned. Effect: 627
`dc_results` rows, all hidden dancers', change marks: 51 called-back hidden
dancers take their sheet line's marks (the semi's 1st: bib 379's), hidden rows
with all-zero marks 527 -> 31 (those left were cut, and the zeros are theirs);
13 rows' `alt_competitors` lose a hidden partner's borrowed name, which nothing
used. `results` otherwise unchanged.

**[148]** 2026-10-21 — **Show what the sources say; corrections and where a
row came from go in `row_info`.** Todd asked where else the pipeline could
keep the website's and scoresheets' values and note the conflicts. Three
changes, none to any identity:
  - **Synthesized rows are marked.** `dc_clean.py` records an `origin` on
    each `dc_results` row that isn't simply on the page: carried forward
    from the round the dancer reached ([51]/[65] -- the page lists a
    finalist only in the final; their prelim and semi rows are rebuilt),
    from the round's scoresheet only, or a name the scoresheet gives where
    the page hides it ([121]). It reaches `row_info.source.method` (37,185
    carried forward, 4,337 hidden names named by a scoresheet, 634
    scoresheet-only), and scoring.dance's blurred names say so (76). The
    Mélodie Paletta prelim rows of [141] were exactly such rows.
  - **The page's own name text is kept** where `results` shows another:
    `row_info.source.page_name` (a scoresheet's dancer, [141]; a TBD note
    stripped, [144]) and `page_text` (eepro's text before a tier label was
    stripped, [138]; `eepro_results` gains `page_competitors` to carry it).
    A disqualification noted in a name is about the result (Todd), so it's
    `row_info.result` -- "disqualified: the page notes a DQ", with the
    page's text as `page_note` (13 rows).
  - **The page's field size and ties stay.** [119] replaced
    `total_competitors` with WSDC's count where WSDC records more finalists;
    the page's count now stays and WSDC's is `result.total_competitors_wsdc`
    (82 rows). [98]/[116]/[117] replaced a page tie with WSDC's order; the
    tie now stays and the broken place is `result.tie_break_place` (6
    rows), which [116]/[117] read in place of `place`.
Also fixed: [147] keyed a hidden dancer's marks by place only for
one-dancer prelims; `_couple_prelim` still keyed scoresheet-only hidden
couples by the shared hidden name, and which of them got which marks
depended on Python's set iteration order -- 13 rows changed marks between
two identical runs. Keyed by place there too; two runs with different hash
seeds now produce identical `dc_results`. The lookup app shows the
tie-broken place, WSDC's finalist count, the page's name and a DQ in the
Notes column, and origins once under each round's heading.

**[149]** 2026-10-21 — **danceconvention is built from the round scoresheets
first, the results page second.** Todd: "First build from the pdf, then only
backfill if/when necessary." Every danceconvention event has scoresheets; a
round's sheet lists everyone who danced it, by bib, with every judge's mark,
callbacks and alternates, from the scoring system -- the page lists each
dancer once, at the round they went out in, and is where the hand-made errors
were ([141]'s Wild Wild Westie 2022). New `02_intermediate/dc_clean_sheets.py`
builds each contest; `dc_clean.py` runs it (its `main()` takes a
`CONTEST_BUILDER`; `process_contest()` still reads the page), so the pipeline
command and `dc_rejections`/`dc_event_editions` are unchanged. Per round:
  - **Rows come from the sheet** (74,330 of 84,698): callback Y/A1../N and
    marks from the sheet; a final's place from the sheet; advanced = called
    back, or on the next round's sheet by bib (a promoted alternate).
  - **Each sheet line is matched to the page's row**, one-to-one: (0) its bib
    -- or, from a couple final, a partner's sheet name -- was matched to a page
    dancer in a later round (30,563; bibs are stable within a contest: 4 of
    33,602 dancers had two; never relied on across contests); (1) the same
    name(s), both partners of a couple; (2) the most alike names, advanced
    alike; (2b) a couple sharing one partner, each the other's only candidate
    (1,301: the page and sheet disagree on the other partner); (2c) one dancer
    a line with the same first name, each the other's only candidate (342:
    a changed surname -- Jade Ruiz / Jade Bryan, Olesya Ulanova / Yarosh);
    (3) a final's place; (4) hidden dancers, advanced alike, in turn.
  - **The page decides names** ([124]: identities, WSDC matching and aliases
    are built on page spellings): a matched row keeps the page's name, the
    sheet's in new `sheet_competitors` (7,471) and, Latin-lettered, in
    `alt_competitors` ([121]'s fallback); the sheet names only a dancer the
    page hides or doesn't list (a Cyrillic one transliterated, its text in
    `sheet_competitors`). **The page decides a cut dancer's place** in a
    prelim/semi (the sheet prints none). Where the page's callback or a
    final's place differs, the sheet's stands and the page's is kept:
    `page_callback` (296; mostly N on the page, called back or dancing the
    next round on the sheet -- Todd: the sheet's wins) and `page_place` (232).
  - **The page backfills** what the sheet lacks, each with its `origin`: a
    sheet that leaves out dancers with no marks ([124], 6,429); dancers tied
    for the round's last place, not on the sheet -- registered, likely didn't
    dance (1,804; Moscow Westie Fest 2025 lists 73 prelim followers, its sheet
    53); unexplained (263); carried forward, not on this round's sheet (808).
    Sheet-only dancers get rows (1,194; Todd: yes, with a note -- `origin`,
    which reaches `row_info.source.method`).
  - **Left to the page as dc_clean.py makes it:** rounds with no parsed sheet
    (23), switch/team contests (42), rounds the page splits by role and the
    sheet scores as couples (2), and a final whose sheet places no one
    (Simply Adelaide 2024: a prelim's callback sheet -- the page's lone round
    is labelled a final; to look at separately).
`row_info` gains `result.page_place`, `result.page_callback` and
`source.sheet_text`; the lookup app shows them in Notes. `dancer_identity`'s
name check ([127]: both names in one competition, so two people) skips
sheet-only rows -- they can be a page dancer under another name the build
couldn't pair; counting them dropped 20+ name-change aliases (Ashley Daniels /
Snow, Beth Farinha / Cronin). Against the page-first build: `dc_results`
83,529 -> 84,698 rows; in `results`, danceconvention rows with judge marks
97,913 -> 101,941, unresolved 14,771 -> 14,151, nameless 181 -> 7, WSDC
finalists with no scraped row 135,502 -> 135,463 (none lost; NZ Open 2015's
finals list 5 couples on the page, 15 on the sheet), no other source's
identities changed, points unchanged. A side-by-side comparison before the
switch (82,950 rows paired): names never changed, marks never lost, 82
couples-prelim rows' marks corrected (the old build zero-filled or shifted
them).

**[150]** 2026-10-21 — **The scoresheet parser reads finals whose header it
misread.** Three finals were linked to sheets that placed no one ([149]); two
were real final sheets the column parser misread: judges' initials printed
too tight to separate ("LCEMCPF EKMDSZS NW", Best Of The Best 2025), run into
the placement matrix ("KMSKMMARAS1-11-21-3...", Swing Dance Mania), or a
judge's "initials" a 6-letter first name ("Miguel", NZ Open 2015). The judge
scan stopped short, the sheet read as a prelim with no judges, and with no
judges nothing failed it -- "ok", with places like "4 - - 1". Pro-Am finals
scored one dancer a line (not the leader / data / follower three) failed
outright ("row-pattern"). `dc_scores_clean.py` now retries a finals header
("1-1" in it) that failed or read with no judges, by position: the judges are
the legend lines above whose first words joined spell the header's text
before "1-1"; N is the number of data lines (checked against "1-1..1-N" where
it reads); each data line's cells are the words right of the first judge
column, on it and the lines beside it (a tally printed "4" above "(17)"),
grouped where they overlap, bracketed totals joining the nearest cell; words
are split at a narrower gap there (pdfplumber x_tolerance 1.5: marks "16"
"19" came out "1619"). It's kept only if every mark is 1..N and the places
run 1..N. A prelim header read with no judges and leftover columns now fails
("header-misread") instead of passing. Failed sections 70 -> 18: 54
recovered (about 40 Pro-Am finals; NZ Open 2015's finals; Austin Rocks, Best
Of The Best 2025/2026), 588 more sheet lines, ~3,800 more marks; no other
parsed row changed. Spot-checked against the page: NZ 2015 J&J Novice, KIWI
fest 2014 Pro-Am, Asia WCS Open 2024 Pro-Am agree place for place.

**[151]** 2026-10-22 — **The last failed scoresheets read (17 of 18).**
Todd: go ahead with every proposal. Each failure was looked at sheet by
sheet; none was a missing mark in the data:
  - **Ties printed as a range** (7 finals: Holy Land Open, Korea Westival,
    SOK 2017, Saint Petersburg WCS Nights, Shakedown 2019, Shooba Dooba,
    Spooky Westie 2025): relative placement couldn't split two couples and
    the sheet prints "5-6" for both. Accepted when exactly that many couples
    share the range. Both take the better place, 5, as ties do everywhere
    (Todd); the range is kept -- `dc_results.place_range`, and since [153]
    `results.scoresheet_place` -- and shown in the lookup app's Notes.
  - **Stray lines read as dancers** (4 prelims: Fall in Swing 2018, Shakedown
    2019): the next section's event name, "2018 Fall, Fall in Swing", and a
    judge legend line whose initials are a number, "5 Kylie Davey", looked
    like bibs. A line with no mark and no result is no dancer.
  - **1-100 raw scores** (3 prelims: The After Party's One World J&J,
    Ukrainian Open 2019 Pro-Am): the legend says "raw scores from 1 to 100";
    marks 0..100 accepted when it does.
  - **A mark past the field** (Korea Westival 2024: an 8 in a final of 7 --
    a couple scratched after marking): marks up to 3 past N accepted when
    the places run 1..N.
  - **Head judge remarks** (Swingsation 2019 "Dropped to 5th place due to too
    many weight support moves", Ukrainian Open 2017 "7th by the head
    judge"): words with letters right of the names are remarks, not cells,
    in [150]'s read by position; a result's own mark ("6(†)", "4 (*)")
    stays with it.
MY Swing 2025's Open Strictly final prints 8 marks a couple for 7 judges --
whose the 8th is can't be told -- and stays failed, its round the page's.
Sections failed 18 -> 1; rounds with no usable sheet 23 -> 11.

**[152]** 2026-10-22 — **Rounds the page publishes no results for are built
from their scoresheets.** Some event pages publish only a contest's final
(WesterOz 2025, Wild Wild Westie 2023's Novice and Intermediate J&J) or only
its prelims (Simply Adelaide 2024's Novice J&J -- which the round labels then
called a final); the scoresheets exist for every round. Rounds are now
labelled from every round with page results or a sheet, the page's rows
relabelled to match (1: Simply Adelaide's prelim), and a round with a sheet
but no page results is built from the sheet alone ([149]'s rows, matched to
nothing), `origin` "on the round's scoresheet only; the page publishes no
results for this round". 87 rounds in 74 contests, 3,538 rows; every sheet's
final flag agreed with its round's position. Measured before switching on
(Todd: "Let's do it!"): danceconvention rows with marks +3,945, unresolved
+453 (prelim-only dancers, fewer chances to resolve), WSDC matches, other
sources' identities and points unchanged. `dc_clean_sheets.UNPUBLISHED_ROUNDS`
(env `DC_UNPUBLISHED_ROUNDS=0` to turn off). [76]'s censoring of Simply
Adelaide 2024's Novice J&J is lifted: its page "final" was those prelim
standings; its real final, semis and prelims now come from the sheets.

**[153]** 2026-10-22 — **`results` keeps each source's place: `place` becomes
`scoresheet_place` and `wsdc_place`.** Todd: in pursuit of recording and
presenting the data as is, don't keep one chosen `place`. `place` held the
scraped place, or WSDC's where the page gave none, with WSDC's otherwise only
in `row_info.result.wsdc_place` where it differed. Now:
  - `scoresheet_place`: the place the scoring source gives -- a danceconvention
    final's scoresheet (a tie as printed, "5-6"), else the results page
    (eepro, scoring.dance and worlddanceregistry pages are their scoring
    systems' output; a prelim's page rank, 1 for everyone who advanced).
    Blank where the source gives none and on WSDC-only rows (581,809 rows).
  - `wsdc_place`: WSDC's record of the placing (`merged_results.wsdc_result`,
    [62], kept there only since [88]) -- a number or "F" (199,171 rows; 28,770
    differ from `scoresheet_place`, mostly "F" beside a number).
`row_info.result.wsdc_place` is dropped (the column has it); `page_place`
stays for a danceconvention page disagreeing with its sheet. Pipeline steps
that need one place -- points, ties ([98]/[116]/[117]), WSDC slot matching,
identity triangulation -- still read `normalized_results`/`merged_results`
`place`, the scoresheet's else WSDC's (Todd's choice over WSDC first, which
[145] reverted); every `results` row's scoresheet-else-WSDC equals it except
the 28 tied rows. The lookup app shows the scoresheet's place, else WSDC's,
with WSDC's in Notes where they differ; the competition_results export's
schema.md and example notebook name the two columns.

**[154]** 2026-10-22 — **Tie-break tables skipped; a differing partner and
each row's origin shown.** From a review of what isn't handled well (Todd:
go ahead):
  - A final's "(†) Total Tie Break calculation" table re-prints some of its
    lines; read as another section, Americano Dance Camp 2026's gave 4 junk
    couple rows (names "()"). A section whose every bib another section of
    the round already has is skipped (38 such sections).
  - [149]'s step 2b (a couple sharing one partner) also caught spelling and
    script differences in the other partner. Where the other partner's names
    aren't alike at all (likeness < 0.6), the page and the sheet name
    different partners: `origin` says so (342 couples; the page's partner is
    shown, the sheet's in `sheet_competitors`).
  - The lookup app's competition page showed origins only as counts under
    each round's heading. Each row's Notes now carries a short label: sheet
    only (and whether the page publishes the round at all), page only (the
    sheet omits no-mark dancers / tied last, likely didn't dance / other),
    carried forward, a different partner on the sheet, a name only one side
    gives. The usual origins (both; the page listing them in a later round)
    get none. Its Notes also show the page's place where it differs.

**[155]** 2026-10-22 — **`place` is back, with where each one comes from.**
[153] renamed the scraped place `scoresheet_place`, but about half the scraped
places weren't printed by anyone: scoring.dance's prelim/semi ranks (172,634),
eepro's cut dancers (65,962) and worlddanceregistry's (32,128) are the
pipeline's standard competition ranks from the page's scores ([43]/[44]);
danceconvention's advanced dancers are 1 by convention ([51], 40,148), and its
dancers only a sheet lists are ranked from their marks (1,546). Todd: name it
`place` again and always note its provenance. `results.place` is the scraped
place (a danceconvention final's tie as printed, "5-6"), else WSDC's;
`wsdc_place` stays beside it ([153]). Every placed row has
`row_info.result.place_source`: `results page`, `scoresheet`, `ranked from the
page's scores ([43]/[44])`, `ranked from the scoresheet's marks`, `advanced: 1
by convention ([51])` or `WSDC` (a WSDC-only row, or a page with no place).
Todd chose a row_info note over a column. Places are otherwise unchanged (the
4 [154] rows aside). The lookup app's Notes say where a place comes from when
nothing printed it.

**[156]** 2026-10-22 — **`total_competitors` counts rows.** [94] counted a
Pro-Am's amateurs only, each pro row carrying its amateurs' count, so 377
Pro-Am finals had more rows than their field size and the lookup app flagged
every one. Todd: rows match intuition better than distinct competitors. It's
now the rows of the role in the round, pros included; field size equals the
row count everywhere.

**[157]** 2026-10-22 — **`scoresheet_place` keeps its name; `partner_name`
leaves `results`.** Todd, on [155]: keep the column `scoresheet_place` and say
what's going on in the docs and notes. `results.scoresheet_place` is the
scraped place again, blank on WSDC-only rows (their place is `wsdc_place`);
every scraped row with a place keeps `row_info.result.place_source`, and
schemas.md and the competition_results schema say that about half are the
pipeline's own ranks, not printed. The `WSDC` value of `place_source` goes.
And on [154]'s differing partners, Todd preferred keeping only `couple_key`:
`results` drops `partner_name` (`partner_identity` went in [134]); the partner
is the other row with the key. A stored name could go stale -- rows still
named their partner "******* *******" after the partner's own row was named
from a scoresheet. 182 rows had a partner name with no couple (154 WSDC-only,
28 scraped) and no longer show one. [154]'s note stays: the couple's rows are
the page's, so it is the only record that the scoresheet names someone else.
The lookup app and the competition_results example notebook find the partner
through `couple_key`.

**[158]** 2026-10-22 — **Duplicated pages, a scratch note, and callbacks as
shown.** From another review (Todd: go ahead):
  - **eepro divisions published on two pages were counted twice** (~950 rows).
    An event left an older version of a page online ("jackjillprelimsold.html"
    beside "jackjillprelims.html", Freedom Swing 2020 -- with different
    results: superseded), served a page under two addresses (Northeast Swing
    Classic 2025's "strictly.html" / "strictlyfinals.html"), or printed a
    division on a combined page and its own (Swingover 2023's Pro-Am finals,
    Swingbell Rock 2021's prelims also on its ugly-sweater page, MADjam 2022's
    Switch prelims). Per event (by its address) and division, an "...old" page
    goes when the current page has it, and of the rest the page with the
    fewest divisions is kept; each dropped copy is an `eepro_rejections` row
    (708 tables). Freedom Swing's Novice semis no longer send 24 dancers to a
    final of 12. No dancer is now on two pages of one round.
  - **scoring.dance's same-named contests stay apart.** One division name on two
    results pages of an event with different dancers is two contests (11:
    Ceroc Champs 2025's "Lucky Dip prelim", SwingCouver 2025's "Strictly
    Champions final", Bachata and SILC finals); each division gets its page,
    "Strictly Champions final (page 2984)".
  - **scoring.dance callbacks are only what the page colours.** A prelim/semi
    table with no coloured row said "N" for everyone (Arousa Westie Fest 2026's
    leaders, 23 of whom danced the semi); its callbacks are blank now, as the
    page shows them. Todd: don't infer them.
  - **Called back, not in the next round** (Todd: scratching is common; a note
    is a nice touch): `row_info.result.next_round` on 921 rows -- rounds of one
    competition by source, event and WSDC level (else the division's name
    without its round and role words), the dancer by WSDC id or name. Not
    noted when the next round hides at least as many names as are missing
    (worlddanceregistry hides some: Chicago Classic 2025's Novice Round 2 hid
    exactly the 16 "missing" followers); with fewer, the note adds "or one of
    its N hidden names". Shown in the lookup app's Notes.
Todd also asked to keep as shown: eepro rows with no callback (all have a
place), and Hi-Low-style rows marked N but placed 1.

**[159]** 2026-10-23 — **`ambiguous:<name>`: a name two or more WSDC dancers
share.** A contested name ([109]) whose row nothing settled -- no printed id,
no WSDC placing ([111]) -- kept `n:<name>`, `method` `unresolved`, the same as
a dancer with no WSDC registration at all; only its `contested_name`
alternatives said otherwise, and `n:matthew_davis` read as one unregistered
dancer when it was two registered ones mixed. Todd: give these their own
record type. `normalize_sources.mark_ambiguous()`, last, makes every row of
such a name `ambiguous:<name>` (48 names, 1,244 rows in `results`; 47 shared
by 2 WSDC dancers, 1 by 3), `method` `ambiguous`, `detail` "N WSDC dancers
share this name"; the candidates stay its alternatives. Only contested names
-- not the weaker "maybe this id" hints (a spelling variant, a dropped vote),
which stay `n:` with their alternatives. Code that read "not `n:`" as "a WSDC
id" now asks `identity_info.is_wscid()` (digits) or `unresolved()` (`n:` or
`ambiguous:`): merge_wsdc's join eligibility, loose ends, partner checks and
page-resolved alternative; the lookup app's counts, highlighting and search.
Nothing else changed -- rows, WSDC matches and points are identical. The lookup
app lists an ambiguous name's candidates on its page and labels it in search;
schemas.md and the competition_results schema say not to treat it as one person.

**[160]** 2026-10-23 — **The data's notes carry no DECISIONS references.** Notes
written into `row_info` cited the entry behind them -- "advanced: 1 by
convention ([51])", "ranked from the page's scores ([43]/[44])", "carried
forward ... ([51]/[65])" -- on 342k rows; they read as clutter to anyone using
the data or the lookup app. Todd: remove them. `identity_info.dumps()`, which
writes every `row_info`, drops a reference in parentheses from each note's
text, so the code keeps citing its entries and the data reads plainly.
`calculated_fields` now writes through it too. The readme notebook's identity
section reads without them as well; DECISIONS.md and code comments keep theirs.

**[161]** 2026-10-23 — **A scoring.dance Pro-Am contest's own couples say
which side its amateurs are on.** Todd found Finnfest 2025's "ProAm lowF" final
with 3 of 5 couples the wrong way round. [90]/[94] read a scoring.dance Pro-Am
couple as amateur first, rescued by a known pro or both partners' WSDC role
histories; Finnfest lists the leader first, and in an amateur-follower contest
only couples with a known pro came out right (Vilma Koljonen, wrongly a known
pro from this very final, kept Sean McKeever following her). Events differ --
Swing Creation Hamburg lists the amateur first -- and the page labels neither
(its prelim tables carry no role; sd_clean infers theirs from the final's
order, so they are no evidence: a first try, "scoring.dance lists the leader
first", leaned on them and was wrong). `load_contest_am_pos()` reads each
contest's couples: a dancer in 2+ of them is a pro (a pro partners several
amateurs), or both partners' strong WSDC role histories fit one order; the
majority sets the side every couple starts from. Each couple's own evidence (a
known pro, both histories) still turns it -- a first version that let the
contest's side override it turned Julie Dumont-Samson / Arnaud Perga around
in three routine finals. No evidence, or a tie: the old rules. 30 contests
settled (27 amateur first, 3 leader first); 23 rows in 4 divisions change,
all checked against their pages: Finnfest's lowF final and prelim, and two of
an event's routine finals (June 2025, May 2026) that listed the pro first --
João Parada had been "following" Estelle Chardonnens, Clement Turpain
"following" Anna Muench. Points and WSDC matches unchanged.

**[162]** 2026-10-23 — **A scoring.dance "Choice" couple is oriented by its
own partners; a name Todd confirms resolves even with no other evidence.**
(1) Todd found SwingTime Denver 2024's Masters Choice with roles reversed --
then saw the page's order is simply mixed: a master picks a partner and either
may lead, so the page lists couples leader first for some, follower first for
others. `sd_slots` now turns a couple in a division named "... Choice": a
known Pro-Am pro takes the role they dance as one and their partner the other;
with no one pro, both partners' strong WSDC role histories agreeing turn it
(Robert Royston, no known pro, leading Adela Su). No evidence: the page's
order, as before. Scoped to "Choice" divisions because known pros dance other
roles legitimately elsewhere (Pro Lead/Am Follow, switch, Wild Wild). 44 rows
at SwingTime Denver 2024 and 6 at D-Town Swing 2026 change; points and WSDC
matches unchanged. (2) Todd: "gregory rollinscott" is Gregory Scott (3390). A
`same person` line in `confirmed_name_changes.csv` only ever confirmed evidence
the pipeline had (a vote, a spelling variant, a loose end), and a changed
surname has none of it. `dancer_identity.py` method 5, `confirmed`: a confirmed
name that nothing else resolved resolves to its id. 134 rows (gregory and greg
rollinscott) become 3390.

**[163]** 2026-10-24 — **A printed id's note says whose it is and why the row
shows another.** Todd asked what was wrong with Pojui Huang at Boogie By the Bay
2026: scoring.dance printed 19588 (Wyatt Bucci, a Novice since 2019) beside him,
and WSDC records the Newcomer win as 29309, Pojui Huang's brand-new id. The
pipeline had it right, but the alternative's detail said only "printed on this
row". `identity_info.printed_id_note()` now writes it out: a contradicted id
([96]) names WSDC's dancer in the slot ("WSDC's record of this event places
29309 (Pojui Huang) here, and doesn't place 19588 here, so the page's id is
wrong" -- `contradicted_sd_ids()` now returns that dancer); an id no one holds
says so ("which isn't in WSDC's registry, so it can't be this dancer's");
`merge_wsdc.py` rewrites a differing id's note where WSDC's own record of the
result names the row's id; an unresolved row says the name isn't that dancer's;
and only where nothing settles it does the note say "Nothing at this event
settles which is right". Reason codes are unchanged. Todd: those settled cases
need no dot in the lookup app -- only the last keeps one ("The page printed a
different WSDC id: ..."), and an unregistered id no longer counts as "might be
another WSDC dancer".

**[164]** 2026-10-25 — **danceconvention prelims and semis are ranked from
their scoresheet, callbacks included; no row is generated.** Replaces [51]'s
`place=1` for everyone who advanced. Todd, looking at The After Party 2022:
the scoresheet's Sum ranks its dancers far better, and he never liked the
convention -- scoring.dance, worlddanceregistry and eepro already rank every
non-final dancer from the page's scores ([43]/[44]/[60]), so danceconvention
was the odd one out. `dc_clean_sheets.py` now ranks every line of a sheet-built
prelim/semi among the round's dancers of its role (sections pooled), standard
competition rank, ties shared: by the printed Sum on "10 = YES, 4.x = ALT,
0 = NO; ranking by sum" sheets (highest first), the printed vector norm on
"vector norm" sheets, else the judges' marks totalled ("1 = YES, 2.x = ALT,
3 = NO" sheets, lowest first -- eepro's own scheme). A dancer a sheet leaves
out for having no marks ([124]) ranks where every judge's NO puts them. The
page's own place moves to `page_place` where it differs; `place_basis` (sum /
score / marks) says what ranked it, and `place_source` reads "ranked from the
scoresheet's Sum / score / marks". Before: for dancers cut, the page's place
already matched the Sum rank 89% of the time; the change is mostly the ~11k
callbacks, now 1..68 instead of all 1. And Todd, uneasy about generating rows:
`dc_clean.py` still carries an advanced dancer back into the rounds they
advanced out of (the page lists them only where they went out), but only to
bridge a sheet line to the page's name -- a carried row no sheet line takes
isn't output (988 rows: rounds with no scoresheet for that role, some of them
a role that went straight to the semi -- Americano 2024's Intermediate
leaders, Honey Fest 2023's Novice leaders). Every danceconvention row is now
printed by the page or the scoresheet. Page-only rows stay (a sheet that omits
no-mark dancers, "registered, likely didn't dance"), as printed. Found on the way: matching a
sheet line to the page by the name its bib had in a later round picked any
hidden page dancer for a hidden name ("******* *******" is one placeholder),
leaving 140 hidden callbacks with the page place of someone hidden who went
out -- that step now skips hidden names, which the hidden-dancer pairing
(advanced alike, in turn) already covers.

**[165]** 2026-10-25 — **An ambiguous finalist takes WSDC's finalist of exactly
its name; its earlier rounds in that competition follow.** Todd: Go West
Swingfest 2026's Novice J&J final has "james knight" 6th; two WSDC dancers are
named James Knight, so the row was ambiguous ([159]), and WSDC records the
finalist as 'F' -- 29339 James Knight. [134]'s same-slot merge pairs an 'F'
record only when it has exactly one possible page row, and here two 'F' records
(James Knight, Lanhowe Chen) sat beside two rows below WSDC's top places: none
merged. Now, of several possible rows, a WSDC record takes the one AMBIGUOUS
row of exactly its name, if no other record claims it, in any size of final:
20 rows. And `spread_in_competition()`: a name WSDC's record settles in a final
(wsdc_record, or [111]'s wsdc_placing for a contested name) is the same dancer
in that competition's earlier rounds -- same event, source, division and role --
so its AMBIGUOUS rows there take the final's id (method `same_competition`; one
row per round of that name, one id from the final): 180 rows. Todd, after a
first version also did this for n: names and for rows resolved to another
registration of the name (85 merges, 379 rows): only ambiguous names -- the rest
are as before (Lanhowe Chen's page rows keep 26828; WSDC's 29340 stays
WSDC-only). Not spread to other competitions at the event (Go West's Novice
Strictly james knight stays ambiguous). Points unchanged; WSDC-only rows
134,754 -> 134,734.

**[166]** 2026-10-25 — **Hand-maintained inputs live in the repo's `Manual
Inputs/` folder; a fresh clone can set itself up.** Todd: `confirmed_name_changes.csv`
needs to be versioned -- it's his hand-made identity decisions (same person /
different people, [143]), and it lived only in the data folder -- and any file
that needs manual updates belongs in one folder. `Manual Inputs/` (with a README)
now holds `confirmed_name_changes.csv` (read by `dancer_identity.py`;
`calculated_fields.py` appends new pairs to decide, now a git diff to review) and
`known_uuids.txt` (worlddanceregistry events discovery can't find, [61]; was in
`01_raw/`). The data folder's old copy is deleted. Asked what else would stop the
pipeline running on another machine: `config.py` is gitignored with no template
-- now `config.example.py` to copy -- and there was no package list -- now a
top-level `requirements.txt`, pinned to the versions in use. The nickname list
(carltonnorthern/nicknames, [126]) was downloaded once and never refreshed, and a
failed first download silently turned nickname matching off: Todd wants it part
of the pipeline, so `refresh_nicknames()` downloads it afresh at the start of
every `dancer_identity.py` run (a failed download keeps the last copy, and says
so). The raw scrape caches stay in the data folder (about 1.3 GB, rebuilt by the
scrapers). Todd, after: the folder sits in `Data Modelling/Manual Inputs/`, with the
code that reads it.

**[167]** 2026-10-26 — **`catalog.py` and `schemas.md` live in `Data Modelling/`.**
Todd: they belong with the pipeline they describe; the repo root keeps the
project-level files (readme, `config.py`, `requirements.txt`, DECISIONS).
Every script that reads the catalog now puts `Data Modelling/` on `sys.path`
beside the repo root (still needed for `config.py`, which each person edits at
setup and stays at the root); `catalog.py` adds the root itself for `config`;
`readme.ipynb` and the Analysis notebooks add both. Checked: every pipeline
script loads, the lookup app finds `results` through the catalog, and
`readme.ipynb` runs end to end.

**[168]** 2026-10-26 — **Near-miss aliases go to Todd's decision list; the
lookup app finds a dancer by an alias.** Todd asked where `wsdc_aliases` is made
and whether it's used before the app. `dancer_identity.py` writes it as a review
table: the alias decisions themselves ([135]) already reach every row through
`dancer_aliases`, and only the lookup app read the table ("Also competes as").
Two uses added. (1) `calculated_fields.py`'s `append_alias_candidates()` adds the
names the alias rule rejected, or that lost a tie-break, to
`confirmed_name_changes.csv` for a decision -- on 2+ independent events, the bar
[143] uses, skipping "not a WSDC id" (no dancer) and names Todd has decided.
Most of the 233 near misses rest on one event (typos, couples listed the other
way round); of the 8 that qualify, 3 were in the list already, and 5 are added:
therese andersson / Therése Aurén, tina berggren / Tina Kronberg, ada luca / Ada
Zeira, mariya kuricheva / Mariya Berezina -- likely surname changes, the
"both names in one competition" shape Elena Afonasova had ([166]) -- and chris
pugmire / Ani Fuller. (2) The lookup app's search also matches a dancer's
aliases, exact and typo-tolerant, and says which: "WSDC 16633 · also competes
as Elena Afonasova".

**[169]** 2026-10-26 — **`export.py` uploads the Analytical Datasets to the
shared Drive when `config.py` names it.** Todd: optionally, the pipeline should
publish to the committee's Drive. After writing the export, `publish_to_drive()`
makes `<WSDC_SHARED_DRIVE>/Analytical Datasets/Competition Results/` match it --
copying new or changed files, removing ones the export no longer has (in that
folder only) -- and Google Drive's sync carries it to the committee.
`--no-drive` skips it; no shared Drive configured (or not found), nothing is
uploaded. `WSDC_SHARED_DRIVE` was documented as read-only; `config.example.py`
now says the export writes there too.

**[170]** 2026-10-27 — **Todd's decisions on the one-to-one pairs; duplicate
registrations go to the WSDC database admin.** Of the 149 blank decisions in
`confirmed_name_changes.csv`, 56 are one name against one WSDC dancer. Claude
suggested a decision for each from the names and years in the file (the data
folder and the WSDC lookup weren't reachable), and Todd reviewed them: 37 same
person (mostly surname changes and one-letter spellings; steve chen / Stevie Chen
on Todd's call), 10 different people (chris pugmire / Ani Fuller and ani fuller /
Chris Pugmire are a couple listed the other way round), 9 left blank (two Tony
Nguyens, two Peter Jonssons and two Laura Thompsons, and pairs of real surnames:
Lam/Lau, Cox/Fox, Wu/Ju). Each note starts "Todd 2026-10-27 (why)". The other 93
blank rows are 46 names with 2-3 WSDC ids. The file can't link two ids as one
dancer, so Todd left them blank. 31 look like one dancer registered more than
once; Todd is asking the WSDC database admin to merge them (merge list: Claude
Doc "WSDC duplicate registrations to merge"). Once merged, the next scrape sees
one id and the names resolve. The other 15 are two dancers sharing a name.

**[171]** 2026-10-31 — **`04_feature` gets its first table, `level_spells`, and
`Analysis/Division Progression.ipynb` asks whether moving up is harder than it
used to be.** Todd's question: "is it harder now than in the past to advance
through different divisions?" He chose survival curves, finals needed under each
era's rules, and (later) odds per entry and field strength. He also chose to put
the reusable per-dancer table in the Kedro feature layer reserved in [69].
- **`Data Modelling/04_feature/level_spells.py`** (pipeline step 10, seconds)
  writes `04_feature/progression/level_spells`: one row per dancer, role and
  ladder level, from `wsdc_placements` only (complete back to the 1990s, so no
  scrape-coverage bias).
  - A spell starts at the first pointed record at the level.
  - It ends at the first record at any higher level on or after that (skipping
    one counts; that record forces the move under Chart 3).
  - Otherwise it is censored at the later of the dancer's last WSDC record and
    last scraped round in that role. Scraped rounds extend follow-up for 16,291
    of the 28,816 censored spells.
  - `came_down` marks 682 spells that started after a record above the level
    (e.g. an All-Star back in Advanced).
  - Result: 46,570 spells, 17,754 moved up.
- **Points per final: WSDC records only finalists who earned points.** No WSDC
  record in 2016-2025 has 0 points, while about half are 'F'. So the notebook
  measures points and finals "per pointed result". This is also the survival
  curves' time axis, which is free of scrape coverage and the pandemic. The
  field-held-steady check (scraped division sizes scored under each era's table
  with `wsdc_rules`) reproduces WSDC's actual points per pointed result to within
  about 0.1 for 2023-26. Earlier years run 0.2-0.4 low: the scraped sample is
  thin and leans towards small events.
- **Findings** (as of the Oct 2026 data):
  - Novice and Intermediate: dancers move up holding about the same points in
    every era (median 19-22 Novice, 32-35 Intermediate), whatever the cap was.
    Survival by pointed results is nearly identical from 2010 to 2026 (about 55%
    of Novice starters up by their 5th pointed result).
  - Points per pointed result rose from 2023 as divisions grew, so the same
    points take fewer finals.
  - Advanced is the exception: points at move-up went from about 50 to 61-65
    since the 2021 starters, and 23-28% are up by their 12th pointed result,
    against 37% in 2010-14.
  - In active months (Apr 2020 - Jun 2021 removed), the 2018-19 starters are the
    slowest at every level.
  - Not yet measured: the odds of finaling per entry, and field strength.

**[172]** 2026-10-31 — **Division Progression, section 4: the odds per entry.**
This follows up [171]'s open question: bigger divisions pay more per final, but
are finals harder to reach?
- **Unit:** each WSDC-pointed leveled division per role from 2018, built from
  `results`:
  - entrants: the largest scraped round's count, or the final's if larger;
  - finalists: rows in the final;
  - points: WSDC's.
- **Filter:** a division is used only when its scraped size falls in the tier
  that WSDC's winner points imply. That holds for 4,566 of the 4,640 scraped
  divisions (98%). The others look smaller than their tier, mostly because
  prelims are missing. Divisions we never scraped (WSDC-only) can't be measured.
  A fixed panel of recurring events (a usable division in both 2018-19 and
  2024-26) checks for coverage drift.
- **Findings** (2018-19 → 2024-26):
  - Novice: entrants per role 43 → 64, reaching the final 31% → 21%, points per
    entry 1.14 → 0.99 (panel 1.11 → 0.95).
  - Intermediate: 1.20 → 1.13.
  - Advanced and Newcomer: flat, at about 1.16 and 1.2.
  - Within a tier, the odds barely moved; the drop comes from the shift into
    bigger tiers.
  - Entries needed to reach the typical points at move-up: Novice 18 → 22,
    Intermediate 27-28 → 31, Advanced 44 → 55 (from the higher points held).
  - Time to move up hasn't grown, while WSDC events rose from 146-153 (2018-19)
    to 172 (2025): consistent with dancers entering more often, though entries
    per dancer weren't measured, since they would be coverage-biased.

**[173]** 2026-11-01 — **Division Progression restructured around its answer;
the per-division table moves into `04_feature`.**
- **What the analysis says:** the points table explains the per-entry drop of
  [172] almost entirely. Scoring each division's real final under the table in
  force reproduces WSDC's actual points per entry to within 0.01-0.02.
  - A tier pays a fixed total, so points per entrant halve from a tier's
    smallest size to its largest, and each bigger tier's best is lower (2025
    table: Tier 3 1.75, Tier 4 1.45, Tier 5 1.15, Tier 6 0.86). Novice moved
    into Tiers 4-5.
  - The 2025 Tier 4 cut is worth about 0.01 points per entry.
  - The 2018 table softened the effect: the 2009-17 table on 2024-26 Novice
    fields gives 0.88.
- **Todd's call: the notebook leads with the findings.**
  - Headline 1: Novice and Intermediate are harder per entry because divisions
    grew into bigger tiers that pay less per entrant.
  - Headline 2: Advanced is harder because of the 2023-24 rules.
  - Headline 3: neither is slower in calendar time.
  - The main line is: points held at move-up, tier mix, survival by pointed
    results, odds per entry, and the table decomposition. Active-month
    survival, by-role rates, the fixed-panel check and data checks move to an
    appendix.
  - The old "finals needed" and "same fields under each era's table" sections
    are cut; the decomposition answers both more directly.
- **`Data Modelling/04_feature/division_fields.py`** (step 10, seconds) writes
  `04_feature/progression/division_fields`. It has one row per scraped
  WSDC-pointed leveled division and role, all years and levels: entrants,
  finalists, pointed, points, tier from the winner's points against tier from
  our count (`usable`), and `table_points`.
  - 6,274 divisions, 6,141 usable; since 2018, 5,918 (5,820 usable).
  - It's the base for field-strength work.
- **`wsdc_rules.py` gains two helpers:**
  - `tier_from_winner(on, points)`;
  - `division_points(on, competitors, finalists)`, which scores any table
    against real fields.

**[174]** 2026-11-01 — **Points system proposals: the same expected points per
entrant whatever the division's size.** Todd asked for proposals that normalise
points per entrant, and what his halving idea would do: 1 point for the top half,
+1 for each further halving.
- **Method:** `Analysis/Points System Proposals.ipynb` ranks every entrant of the
  2,999 usable 2024-26 divisions in `division_fields`.
  - Finalists are ranked by place.
  - Dancers out in an earlier round rank below the next round, by their place in
    the round they left.
  - Ranked rows equal entrants in 97% of divisions, and are within 2 in 99.9%.
  - It then scores those divisions under seven systems: the 2025 table and A-F.
- **The proposals:**
  - A: scaled table, today's shape with a total of 1.15 x entrants.
  - B: re-priced tiers, with each tier at 1.15 per entrant at its midpoint
    (Tier 4 17/13/11/9/7, Tier 5 26/21/18/16/13, Tier 6 41/36/30/25/20).
  - C: today's table plus 1 point for top-half non-finalists.
  - D: Todd's halving, with the top half rounded up so small divisions aren't
    short-changed.
  - E: halving from the top quarter, 2 points each.
  - F: halving from the top eighth, 4 points each.
- **Findings:**
  - Normalising means total points grow with the field. Paying only finalists
    (A, B) then makes a big win worth 33-41 points, more than Novice's
    required 30.
  - The halving systems are flat at about 1.00 per entrant at every size, level
    and role, with winners on about log2 of the field. But D moves points from
    the top to the middle: Novice's top 2% earn 5.6 per entry instead of 15.8,
    and the 30th-50th percentile earn 1.0 instead of almost nothing. A third of
    today's top-10% Novice dancers leave the top 10%.
  - E and F keep the fairness with less reordering (70% / 77% of the top 10%
    kept).
  - Paying non-finalists needs full results and a tie rule: 78% of non-final
    dancers share their place, and a tie falls on a halving cut in 45% of
    divisions.
- **Suggested for discussion:** E if the committee will rank and pay
  semi-finalists; B for a table-only change.

**[175]** 2026-11-01 — **Points system proposals: points for the rounds a dancer
reaches** (Todd's variant; `Points System Proposals.ipynb` section 7).
- **The variant:** 1 point for each quarter or semi reached. Finalists then get
  either halving points (G1) or today's tier table (G2). It needs only callback
  lists, which sidesteps [174]'s prelim ties.
- **Round structure grows with the field:**
  - 87% of 5-19-entrant divisions go prelim → final;
  - 94% of 40-79 run a semi;
  - 64% of 130+ also run a quarter.
  So round points partly offset today's big-division penalty.
- **But a flat point per round pays for the rounds the organiser ran.** For
  40-129-entrant divisions, G2 pays 1.39 per entry run prelim → final, 1.54
  with a semi and 1.75 with a quarter too. A cut straight to the final earns
  nothing. Callback shares range 0.20-0.96 of the round (median about half).
- **G2** keeps today's top: 92% of today's top 10% of Novice dancers stay. But
  it raises Novice points per entry from 0.98 to 1.52, so thresholds would have
  to rise.
- **G1** gives 0.94-1.24 per entry, and keeps 58% of today's top 10%.
- **H, proposed as the fix:**
  - Each callback, including into the final, is worth log2(round before ÷ round
    reached), so a halving earns 1 point.
  - Inside the final, finalists earn halving points.
  - The result is flat at 0.90-0.98 per entrant across sizes and round
    structures. It needs only callbacks and final placings, and rewards dancers
    much like D (65% of today's top 10% kept).

**[176]** 2026-11-06 — **Advanced 2018 – Jun 2023 is "allowed 45 / required 60
within 36 months", not "required 45" from 2020.** Todd spotted that the
"required 45 within 36 months, Jan 2020 – Jun 2023" row in `wsdc_rules.py`
didn't fit the points dancers held when moving up.
- **The cause:** the 45 came from a plain calendar 36-month window. WSDC froze
  the window during the pandemic (Apr 2020 – Jun 2021), so 2018–20 points still
  counted in 2022–23. With a window of 36 active months instead, 2018 to mid-2023
  looks the same throughout:
  - 1–4% of point-earning results came from dancers already holding 45+;
  - 0–0.5% came from dancers holding 60+;
  - the maximum held was 57–71.
  A required 45 would have stopped the 45+ results.
- **Move-ups:** dancers held a median 47–50 in the window when they moved up,
  in every half-year from 2018H1 to 2023H2. That's just past 45, an "allowed"
  most dancers use. The summary Todd relayed ("historically 45 points within 36
  months") likely refers to this.
- **The fix:** one row, `ADV` Jan 2018 – Jun 2023: allowed 45, required 60,
  window 36 months. The rows for Jul–Dec 2023 (60, all points) and 2024 on
  (60 / 90) are unchanged.
- **Knock-on changes:**
  - `level_spells` rerun (its rule columns come from the file).
  - `Division Progression.ipynb` section 1 now groups points held at move-up by
    the year of moving up, not the year of first point. The old grouping put
    2021–22 starters, who mostly moved up in 2024+, under the earlier rule;
    that's what made the chart look inconsistent.
  - The notebook's findings were revised: Advanced dancers moved up at 48–50
    points every year 2012–2023, then 63–64 from 2024. Entries needed: Novice
    about 17 → 22–23; Advanced 41–44 → 52–56.

**[177]** 2026-11-06 — **`wsdc_rules.py` now follows WSDC's own rule documents,
2002–2026, saved in `Official Rule Documents/`** (from
https://wsdc-analytics.github.io/rules_evolution_2025_en.html; a README there
lists each one). Each rule cites its documents (`docs`); only two rows are still
inferred: the Newcomer cap of 10 before July 2023, and "no guidance" for Advanced
before 2007.
- **Dates:** rule changes now fall on the documents' effective dates: 2015-02-01,
  2018-01-03 and 2023-07-05. The data-inferred dates (Oct 2015, Jan 2024) are
  gone.
- **Pre-2015 rows:** the rows earlier read as "no cap" are recommendations or
  minimum stays: Novice 20, Intermediate 25, and Advanced 40 to enter
  All-Stars. They're marked `advisory`; nothing forced anyone up, and the data
  agrees.
- **Feb 2015 – Jan 2018:** hard caps applied. Novice was required to move at 15
  and Intermediate at 30. Advanced dancers were allowed into All-Stars with 45
  points within 3 years.
- **Advanced from July 2023:** allowed 60 / required 90, with no time limit.
  The 2024 step in the data comes from a grandfather clause: dancers who
  qualified under the frozen window could move up until Dec 31 2023.
- **All-Stars:** there was never a time limit, and the earlier `window_months=36`
  was wrong.
  - Before 2020 the move up was at each event's discretion.
  - From 2020, events must allow All-Stars with 150 points.
  - From July 2024, 150 / 225 applies where the event runs WSDC Champions.
    Todd confirmed there's no time limit.
- **Champions:** 1 / 10 from July 2024; before that, each event defined it.
- **All-Star maintenance** (3 points in 36 months) ran Jan 2018 – Jul 2023, not
  "before Jul 2023".
- **Points tables:**
  - **Tier 3 paid 1 point to 12th, not 10th, from 2018 to July 2023.** The
    earlier table was wrong. With the fix, `division_points` matches WSDC's
    actual yearly totals to within 0.3% for 2018–23, where it was 1–2% short
    before.
  - New periods: 2004 (finalists to 10th), 2015 (Tier 3 to 15th), and 2011
    (tiers per role). Tier sizes for 2007–10 are counted in couples
    (`size_unit`).
- **Knock-on changes:**
  - `level_spells` and `division_fields` were rerun. `usable` still starts in
    2009.
  - Both notebooks were rerun; points per entry moved by up to 0.02.
  - `Division Progression.ipynb` text was updated: Novice history, the
    Advanced 2023/2024 wording, sources, the All-Stars note (whose earlier
    "130–220 from 2015" didn't match the chart), and the held-points chart,
    which now shows recommended stays in grey.
  - `Points System Proposals.ipynb` is unchanged; it uses the 2025 table.

**[178]** 2026-11-06 — **New analysis: `Analysis/No-Point Rates.ipynb`.** The
question: what share of competitors go a year without a point, and is that
rising?
- **Who counts as a dancer:** a WSDC id, or a name key (`n:`) for dancers
  without one.
  - Todd: WSDC issues an id only with a dancer's first point. Our merge puts
    that id on the dancer's earlier rows too (7,200 pre-first-point Novice
    rows in 2022–26 already carry one).
  - So a name key has never earned a point. None of the 11,900 name-keyed
    Novice rows has points.
  - A first version counted id holders only. That left out exactly the
    dancers who never point: Novice 2025 was 62% instead of 71%, and new
    Novices with a point at 24 months 58% instead of 41%.
  - Left out: redacted rows (they can't be told apart as dancers; at most +1–6
    points) and ambiguous names.
- **Definition:**
  - The denominator is the dancers seen at a level in our scrapes that year.
  - "No point" means WSDC's records show no point for them at that level, in
    that role, that year, at any event.
  - It's read from 2022 on, since scrape coverage before then is under a
    third of events.
  - Newcomer is left out: one point moves a dancer up since July 2023, so its
    share is mostly a product of the rule.
- **Like-for-like comparison with 2018–19:** dancers with the same number of
  scraped entries, counting only points earned at those entries, so the
  coverage of each period can't move it.
- **Career version:**
  - The cohort is Novice starters from 2022–24 (first scraped Novice entry,
    no earlier record at Novice or above), followed for 24 months.
  - An id threshold from the first version was dropped: it assumed ids are
    issued when a dancer first competes.
- **Result:**
  - Novice no-point share: 60% (2022) → 71% (2025–26).
  - Like for like, it rose at every number of entries.
  - Of new Novices, 39–44% earned a point within two years, and only 20–22%
    reached 16 Novice points (allowed to move up); 35–37% stopped without a
    point, most after a single entry.
- **New Novices extended back to 2015 (2026-11-06, Todd's request).**
  - Windows are stretched over the pandemic pause, so every starter gets 24
    active months.
  - Each cohort's results are shown next to that year's scrape coverage.
  - A thinning test (appendix C) shows what low coverage does. 2024's
    events, cut to older coverage levels, give:
    - at 55% of events: 75% of "starters" truly new; the point share reads
      +3;
    - at 14–30%: about half truly new; it reads +5 to +8.
  - So the raw 2015–19 figures (37–48%) are inflated, and the 2022 → 2024
    fall (44% → 39%) is mostly coverage. The finding is now "about 40%,
    steady".
  - "Reached 16 Novice points" is less sensitive: +2 at 55% coverage, +2 to
    +5 at 14–30%. It isn't comparable for 2015–17 starters anyway: from Feb
    2015 to Jan 2018 Novices had to move up at 15.
- **A coverage-corrected estimate for each cohort (Todd's request).**
  - **Method:** thin 2024's events to the cohort's coverage. The start year is
    relative to 2024's coverage, and earlier years relative to 2023's. Use 5
    random draws, and subtract the mean inflation from the raw share.
  - **Inflation:** +5.6 for 2015 down to +1.4 for 2023 on "earned a point",
    and +3.1 to +0.6 on "reached 16".
  - **Corrected:**
    - Earned a point: 38–42% for 2015–18, the same as 2022–24's 39–42%. 2019
      is 33%, because its second year fell in the pandemic.
    - Reached 16: about 14–15% for 2015–18, against 19–21% now. Neither is
      clean: 2015–17 starters faced the 15-point cap, and for most 2018–19
      starters, part of the second year fell in the thin 2021–22 restart.
  - **Assumes** returning dancers did about as well relative to beginners then
    as now. It corrects to 2024's coverage, not to complete data. "Still
    trying" and "stopped" aren't corrected.
  - The role split, timing chart and entries table stay on 2022–24.

**[179]** 2026-11-06 — **The analysis notebooks are SQL-first.** Todd reads and
debugs SQL more easily than pandas.
- **The rule:** every table and chart in `No-Point Rates`, `Division Progression`
  and `Points System Proposals` is one DuckDB query, formatted in Todd's style.
  Python only draws the charts.
- **`Data Modelling/rules_sql.py`** loads `wsdc_rules.py`'s rules as tables and
  macros. Its `tier_for`, `tier_from_winner`, `points_for` and
  `division_points` match the Python functions on 1,695 random cases.
- **The Kaplan–Meier curves** are one SQL table (`km`), a running product over
  whole steps. They are pixel-identical to the Python version.
- **The outputs match the pre-SQL notebooks**, with two exceptions:
  - Division Progression rounds exact halves to even (`round_even`), as pandas
    did.
  - Points System Proposals now breaks ties inside a prelim place by dancer id.
    Before, the order was arbitrary, so the per-dancer figures could change
    from run to run. Three values in the top-10% table moved by 0.01; G1 now
    keeps 58% of today's top 10% (was 59%), and the findings and the artifact
    page were updated.

**[180]** 2026-11-06 — **No-Point Rates: the move-up line is 15, and a new
section 4, "Points come in bigger lumps".**
- **15, not 16 (Todd's request).** Every cohort now uses 15 Novice points. From
  Feb 2015 to Jan 2018 Novices had to move up at 15, so the earlier 16 made
  2015–17 look worse than they were.
  - Corrected for coverage, 2015–16 starters reached 15 at 19–20%, the same as
    2022–24's 20–21%.
  - 2017–18 starters were at 15–16%, and 2019 at about 12% (pandemic).
  - [178]'s "reached 16" figures are replaced by these.
- **Why reaching 15 held up while no-point rose: points come in bigger lumps.**
  - Pointed Novice results averaged 3.9–4.1 points from 2014 to 2022, and 5.0
    in 2025–26. Results worth 10+ carry 65% of Novice points, up from 47–50%.
  - Among Novices each year:
    - no point: 54% → 71%;
    - 1–14 points: 37% → 21%;
    - 15+: steady at 7–10%.
  - New Novices who score reach a median 15–16 points in two years, against
    8–13.
  - Bigger divisions pay the same few finalists more, so Novice is two-speed.
- **Not yet tested:** whether the July 2023 Newcomer rule (one point forces the
  move) sends stronger dancers into Novice sooner.

**[181]** 2026-11-06 — **No-Point Rates section 3 now covers Intermediate and
Advanced too (Todd's request).**
- **The same method** at each level: a starter's first scraped entry at the
  level, no earlier record at that level or above, 24 active months, and the
  coverage correction per level.
- **Lines** (in a `move_up_lines` table):
  - Intermediate 30: forced 2015–17, allowed since 2018.
  - Advanced 45: the All-Stars line until July 2023; 60 since.
- **Results, corrected:**
  - Intermediate: 72–80% of 2015–17 starters scored within two years,
    against 60–66% for 2022–24. Reaching 30: 21–27% then, 24–25% now.
  - Advanced: 73–91% then (24–56 starters a year, noisy), against 68–74%.
    Reaching 45: 13–18% now.
- **The correction is negative** at Intermediate and Advanced: there, the
  returning dancers we can't tell from new ones had danced the level without
  scoring.
- **Unchanged:** section 4 and appendix C stay Novice-only.

**[182]** 2026-11-08 — **Division Progression section 2 now shows all six levels
(Todd's request).** All-Stars and Champions are added to the rates charts and
tables, the by-tier table, "entries needed" (All-Stars only: Champions has no
move-up) and section 2b's table comparison, through new `div_all` and `d2_all`
views. `div` and `d2` keep the four lower levels, so the appendices and the
Novice entrant chart are unchanged.
- All-Stars didn't get harder per entry: 1.11 → 1.16 points per entry, and
  about 35% of entrants earn points in every period.
- Champions is too thin to read before 2024: 4 usable divisions in 2018–19 and
  27 in 2022–23, against 178 in 2024–26.

**[183]** 2026-11-08 — **New notebook: Promotion Rates (Todd's request).** The
share of competitors promoted each year, by division.
- **Move-ups** are from WSDC's records only (`level_spells`: first record at a
  higher division, not counting dancers who came back down).
- **Competitors** are estimated, because WSDC lists only finalists. Dancers with
  a point are known exactly. Dancers without one are scaled up from what we saw,
  using a curve from thinning 2025 and 2026 that maps the capture rate of
  pointed dancers to the capture rate of no-point dancers.
- **The test:** thin 2026 to each earlier year's real capture rate, estimate
  from 2025's curve, compare with the count we have, and repeat the other way
  round. Within 10% in every run mimicking 2022–24, 98% mimicking 2019, 92%
  mimicking 2018 (All-Stars 73%). Skewing the thinning to real event-size
  coverage gave similar errors.
- **Shown:** 2022–26 as the trend; 2018–19 hollow with a ±10% band for Novice,
  Intermediate and Advanced; All-Stars from 2022.
- **Results:** Novice 7.2–8.2% since 2022, flat, against about 8.9% in 2018–19.
- **The limit:** real 2018–19 capture rates are lower than coverage alone would
  predict, suggesting dancers entered fewer events then. The test can't detect
  that.

**[184]** 2026-11-08 — **Promotion Rates section 6: the Tier 3 bias (Todd's
request).** Real results from 2022 on are rescored as if the other tiers paid on
Tier 3's terms, using the per-tier figures Todd supplied (35% of entrants paid,
1.24 points per entry).
- **Scenarios:** Tiers 4–6 pay 35% of entrants (extra 1-point awards to the
  next-ranked entrants); every award outside Tier 3 multiplied up to 1.24 per
  entry; and both, scaled so the total reaches 1.24.
- **Results:** the share of Novices with a point stays at about 44% with the bias
  removed, against an actual fall from 36% to 29%. The share promoted rises by
  at most 0.8 points at any level, with no change in trend.
- **Limits:** only points from 2022 change, behaviour is held fixed, and extra
  awards can only be given in scraped usable divisions (scaled up by their share
  of each year's divisions).

**[185]** 2026-11-08 — **New notebook: Competition Frequency (Todd's request).** Are
dancers entering more often than they used to? Raw entries per dancer can't say,
because they rise as scrape coverage does.
- **Same events:** events scraped at a level in both an earlier year and 2025,
  entries per dancer in each. 2019 against 2025: Novice 1.44 and 1.46,
  Intermediate 1.84 and 1.81, Advanced 2.05 and 2.23, All-Stars 2.51 and 2.68.
- **Same coverage:** real entries per dancer against 2025 thinned to that year's
  coverage. 2019: Novice 1.04, Intermediate 1.08, Advanced 1.04, All-Stars 0.95.
  2022–24 Novice: 0.92–0.94.
- **Reading:** Novice and Intermediate are no more frequent than in 2019; 2022–24
  sit below 2025, a post-pandemic recovery. All-Stars may have edged up; Advanced
  is unclear.
- **Limits:** the same-events test can't see added events; 2018–19 scrapes lean
  towards larger events.

**[186]** 2026-11-09 — **New notebook: Competitions Per Year (Todd's request).** How
many WSDC events do competitors enter in a year? It uses 2025, the best-covered
full year, for each division (roles separately) and across all divisions (each
person once per event).
- **Correction for unscraped events:** recalculate 2025 with a further 10% of
  events randomly removed (20 draws), and extend a straight line through the two
  points to full coverage. Removing 10% and 19%, then predicting the full data,
  came within 1% at every division.
- **Coverage must be matched against all `entries`,** not only those dated 2025:
  editions named for January can be dated the previous December. Counting them
  against the wrong year gave 87% coverage for Novice instead of 90%.
- **Results (2025, corrected):** all divisions average 3.6, median 2; Newcomer
  1.3, Novice 2.8, Intermediate 4.3, Advanced 6.2, All-Stars 7.5, Champions 5.5.
- **Cross-check:** Promotion Rates' separate estimate gives Novice 2.9,
  Intermediate 4.5, Advanced 6.1, All-Stars 7.5.

**[187]** 2026-11-09 — **Competitions Per Year section 5: trends (Todd's request).**
The section 1 correction only reaches from about 90% coverage to full coverage,
so earlier years are compared with 2025 thinned to the same coverage (10 draws)
and that gap is applied to 2025's corrected figure: a ratio for the average, a
difference for the share entering one event.
- **Shown:** 2022–25 as the trend; 2019 hollow with a ±10% judgement band. 2018
  (14–20% coverage), 2020–21 and part-year 2026 are left out.
- **Results:** average events 2022 → 2025: Novice 2.5 → 2.8, Intermediate 3.9 →
  4.3, Advanced 4.6 → 6.2, All-Stars 5.3 → 7.5. Share entering one event: Novice
  46% → 41%, Intermediate 31% → 22%, Advanced 30% → 15%, All-Stars 28% → 15%.
  2019 is about the same as 2025.

**[188]** 2026-11-09 — **New notebook: Entrants Per Division (Todd's request).**
WSDC records every division's tier but not its entrant count, so scraped field
sizes (usable divisions only) are averaged within each year, division, role and
tier, then weighted by WSDC's count of divisions in each tier.
- **Why:** scraped divisions lean towards larger events; a plain average
  overstates field sizes (Novice 2019: 43.8 plain, 41.2 weighted).
- **Possible range:** unscraped divisions at their tier's smallest and largest
  size (Tier 6 taken as 130–180).
- **Test:** 2025 and 2026 hidden down to each earlier year's event-size coverage.
  Mean weighted error within 1.1 points; every run within 10%. With a further
  lean towards larger divisions within a tier, the weighted figure runs high by
  about 4%.
- **Results (entrants per role):** Novice 41.2 (2019) to 61.2 (2025) and 64.4 in
  2026 so far; Intermediate 27.5 to 34.8; Advanced 18.9 to 24.2; All-Stars 15.5
  to 16.8; Champions about flat and thin.

**[189]** 2026-11-09 — **New notebook: Division Advancement Times (Todd's request).**
It rebuilds the insights from the dashboard of the same name in SQL from `results`
and `advancement_rules`.
- **Definition:** first event in a division to first event in the next (later than
  it), each role counted separately, moves since January 2025.
- **Check:** dancer counts, medians and quartiles match the dashboard's saved
  figures exactly, on both the all-rounds and finals-only bases.
- **"Competed again after eligible":** eligibility is tested at each event, under
  the rule in force at that date. Testing it only at the first date a dancer
  reached a mark would count dancers as eligible after a rule raised the mark.
- **Difference from the dashboard:** All-Stars eligibility is 16 of 22 here and 8
  of 12 there, because `wsdc_rules.py` was corrected in [177] (150 All-Star points
  has no time limit). The dashboard predates that.
- **Not carried over:** the dashboard's "Eligible to move" timing option and its
  example-dancer lists, which aren't insights.

**[190]** 2026-11-10 — **The WSDC MySQL backup now arrives as dated dumps.**
The full run on 2026-11-10 stopped at `fetch_wsdc_mysql_backup.py`, because the
shared drive no longer holds "wsdc clone backup.sql". It holds dated dumps named
`wsdcMMDDYY.sql` instead (`wsdc101526.sql`, `wsdc110426.sql`, `wsdc110526.sql`).
- **Change:** the fetch takes the dump with the latest date in its name. If there
  are no dated dumps, it falls back to the old fixed name. The local copy keeps its
  name, `wsdc_clone_backup.sql`, so `load_wsdc_clone_backup.py` is unchanged.
- **Check:** `wsdc110526.sql` (2026-11-05) parsed cleanly: 32 tables, 29,000
  dancers and 123,436 placements. The rest of the pipeline ran through to the
  export.

**[191]** 2026-11-10 — **Guard the shared dataset against a less complete run (Todd's request).**
Each scraper caches what it fetched and never fetches it again, so the cache holds
results pages that are no longer online. A colleague who cloned the repo and ran the
pipeline from an empty cache would get less data, and `export.py` would have
overwritten the fuller copy on the shared Drive without noticing. Two changes:
- **Shared scrape cache:** `01_raw/raw_cache.py` keeps one zip per scraped source in
  the shared Drive's "Raw Cache" folder. `restore` adds the files missing locally and
  never overwrites one; it is the new setup step before the first run. `backup`
  merges local into the Drive copy, keeping the newer of each file, so the Drive copy
  only grows. `export.py` runs `backup` every time. The WSDC backup and results forms
  are left out, since they already come from the Drive.
- **Completeness check before upload:** `export.py` compares the new `results` with
  the Drive's `results.parquet`. It refuses to upload if the new export lacks any
  scraped page (matched on `source_url`, so a page counts however its event is
  keyed), any WSDC-only event edition, more than 1% (and 50 rows) of a source's rows
  in a year, or more than 1% of distinct WSDC ids. Losses go to
  `Data Quality Checks/analytical_datasets_competition_results_export_losses.csv`;
  `--allow-shrink` uploads anyway. The cache backup runs first because it only adds,
  so a refused upload still shares the cache.
- **Manifest:** `export_manifest.json` in the export records the build time, git
  commit and counts by source.
- **Tested:** the current export against the Drive copy finds no losses (0.7 s). A
  copy with Sea to Sky 2026 removed, one Scandinavian Open page removed and a fifth
  of WSDC's 2019 rows removed is flagged on all three: "24 of 24 pages", "1 of 28
  pages", and wsdc 2019 rows 8,440 to 6,780.

**[192]** 2026-11-10 — **The shared scrape cache moves into "Analytical Datasets" (Todd's request).**
`raw_cache.py` now keeps its zips in `<shared drive>/Analytical Datasets/Raw Cache/`,
beside the Competition Results export, instead of a "Raw Cache" folder at the top of
the shared drive ([191]). The existing folder was moved there, so nothing was rebuilt.
`export.py`'s upload only syncs `Analytical Datasets/Competition Results/`, so its
clean-up of files the export no longer has never reaches the cache.

**[193]** 2026-11-10 — **New dataset: competitor_counts, estimated unique competitors per year (Todd's request).**
One standard estimate of how many people compete, so analyses stop re-deriving it.
`04_feature/competitor_counts.py` writes `04_feature/participation/competitor_counts` and
`competitor_count_tests`.
- **Scope (Todd's calls):** ladder Jack & Jill divisions only (Newcomer to Champions),
  calendar years. Slices: overall, by role, by division (both roles), and by division and
  role. Slices overlap, so rows don't add up.
- **Method:** the capture-curve estimator from Promotion Rates ([183]), applied to each
  slice separately, since unique counts can't be summed from parts. Pointed dancers
  come from WSDC and are complete. The no-point dancers seen are scaled up by curves
  from 2025 and 2026 thinned to 5–100% of their events, and the estimate averages the
  two.
- **New: extended to full coverage.** Without this, the curves stop at 2025–26's own
  coverage (90% of events), so every estimate counted what a 2025-sized scrape would
  see, not everyone. Each curve is extended to 100% along the line through its 90% and
  100% points, as Competitions Per Year's `to_full_coverage` does ([186]). The same line
  drawn from the 80% and 90% points predicts the observed year within 1% for every
  slice except Champions in 2025 (2–5%). This adds about 400 dancers (3%) to 2025's
  overall figure.
- **Only rows that pass (Todd's rule, the current year included):** at least 90% of 40
  hide-the-data runs within 10%. No row for 16 slice-years:
  - 2018: Advanced followers, all followers, All-Stars (all three slices), Champions
    (all three), Newcomer (both, followers).
  - 2019: All-Stars followers and Champions (all three).
  - 2022 and 2023: Champions leaders.
  - Not estimated at all: years before 2018, and 2020–21, whose pandemic attendance is
    unlike the calibration years.
- **Uncertainty:** `low`/`high` is the 10th–90th percentile of the test errors at that
  year's capture rate, floored at `pointed + seen_unpointed`. `quality` is high, medium
  or low by the share of the slice's pointed dancers we saw.
- **Checks:** wholes against their parts. Four small breaches in 2018–19, all within the
  ranges, are recorded in `competitor_count_tests`, not corrected. For example, 2019
  leaders plus followers come to 9,630 against 9,721 overall.
- **Results (overall):** 9,736 in 2018 (low), 9,721 in 2019 (medium), 6,899 in 2022,
  9,391 in 2023, 11,607 in 2024, 14,029 in 2025, and 14,418 in 2026 to 1 November.
  2026 already exceeds 2025: WSDC has recorded more pointed dancers in 2026 so far (5,922)
  than in all of 2025 (5,889).
- **Not handled:** the test can't detect attendance habits that differ from 2025–26.
  Name-keyed dancers with spelling variants count twice, a small upward bias.

**[194]** 2026-11-13 — **New dataset: event_editions, one row per event edition (Todd's request).**
One place for everything about an edition, so analyses stop re-deriving dates and locations.
`03_primary/editions/event_editions.py` writes `03_primary/editions/event_editions` and
`Data Quality Checks/03_primary_editions_event_editions_review.csv`. It runs after `merge_wsdc.py`;
`calculated_fields.py` now takes each edition's name and date from it.
- **Editions (3,319):** every WSDC registry edition (2,705); every scraped edition never matched
  to WSDC (112); and 502 editions in WSDC's MySQL backup (`competitionevents`) without registry
  results: 223 cancelled, 40 on hiatus, 152 scheduled (2026–2030), 87 with no results published.
  The 114 backup rows with no date at all (none has a competition) are left out.
- **Matching the registry to the backup, by dancers:** a backup edition of the same WSDC event
  matches when its placements hold ≥80% of the registry edition's dancers (or ≥80% of its own) and
  the registry month is within a month of its start or end. 2,700 match this way and 5 by date
  (November 2026, not yet in the backup's placements); none is unmatched. Dates alone would have
  failed where WSDC's backup mistyped a year (SwingVester 2023–24 stored as 27 Dec 2024 – 2 Jan
  2024; Florida Dance Magic 2024 as 25 Jul 2025 – 28 Jul 2024). The 254 editions crossing a month
  boundary are all dated by their **end** month in the registry, so a backup-only edition's id
  uses its end month too.
- **Dates:** the backup's day dates where they check out (start ≤ end, ≤14 days, registry month at
  either end), else a scraped start date, else the 1st of WSDC's month: 2,361 / 112 / 845. Three
  mistyped years are corrected by a one-year shift; three unusable pairs fall back to the month.
  Backup rows before about 2014 hold only the 1st of the month.
- **Names (Denis Balakin's fix 2 without his rules):** WSDC names each edition separately (the
  registry and the backup both), so renames read correctly by year with no rename table: River City
  Swing to 2023 then Jax Westie Fest, BTO Open to 2025 then Calgary Town Open, Show Me Showdown to
  2025 then Gateway Swing Classic. Status notes in the name ("(Cancelled due to Covid-19)",
  "(Unconfirmed)", 40 spellings) are removed and recorded in `row_info`. **Change to [114]:**
  results now shows WSDC's name for a WSDC edition rather than the name most of its scraped rows
  carry: 691 of 2,808 editions change, nearly all from page titles like "Big Apple Dance Festival
  2024 - 2024" to "Big Apple Dance Festival".
- **Series (fix 1):** `Manual Inputs/event_series.csv`, Denis's 30 merges of legacy and duplicate
  WSDC ids (Swingtime in the Rockies 66 → SwingTime Denver 47, New Year's Dance Extravaganza 39 →
  Countdown Swing Boston 334, …), copied with his notes. 394 WSDC ids form 381 series.
- **Locations (fix 3):** the registry gives each event its **current** location on every edition
  (every BTO Open in Ottawa reads "Calgary, Alberta, Canada"), so it comes last. Order: the
  backup's own row, 2018 on (1,376) > the nearest edition of the same series and name that the
  backup locates (1,093; it changes the city on 596, e.g. River City Swing 2015–17 to Ponte Vedra
  Beach, not Jacksonville; New Year's Dance Extravaganza 1995–2017 to Framingham, as the backup's
  own event record has it) > the event's current location, the registry's text parsed (737, no
  coordinates). Fixed on the way: 9 backup rows abroad with the country defaulted to "United
  States" (Budapest, Gold Coast, Avignon) take the country their own text names; a postcode in
  place of a city ("34280", Sea Sun and Swing 2024) counts as no city; US states become 2-letter
  codes, misspellings included ("Missopuri"). 2,384 of the 3,207 WSDC editions have coordinates.
- **Nothing from wsdc-data-pipeline is read (Todd's call; the hybrid plan is off):** only Denis's
  series map was copied, once, with the commit it came from (be79bd5). His geocoded location
  baseline was tried and dropped: its "manual" rows were 3 Sea Sun and Swing editions the backup
  already locates and 17 Countdown Swing Boston editions all set to "Boston", and its other rows
  repeat each event's current location. A hand-override file was dropped too until there's a
  correction to put in it.
- **Ids that change (Todd's call):** a scheduled edition's id uses its planned month. If WSDC
  moves it, the new id is used and the old one is recorded in `row_info.id_history` and the review
  list, matched through the backup row's id.
- **Effect on results:** only `event_edition_name` and `event_edition_date` change (every other
  column of all 736,165 rows is identical). 1,280 editions get a more exact date, mostly WSDC-only
  editions moving from the 1st of the month to the real start; 58 move into the previous year,
  all New Year's events (Countdown Swing Boston, Floorplay, SwingVester), which start in December
  but which WSDC dates by January.
- **Effect on 04_feature (rebuilt):** `competitor_counts` overall moves by 0–1% (2022: 6,899 →
  6,976). `division_fields` changes on 3 rows: Floorplay 2024 now dated 27 Dec 2024 falls under
  2024's table, 61 points, which is what WSDC awarded (1 January gave 2025's table, 58).
  `level_spells.last_seen_scraped` moves by a median of 4 days on 5,282 spells.
- **Found, not fixed: the crosswalk matched a 2026 scrape to a 2025 edition.** scoring.dance's
  Mountain Magic 2026 page (5 Nov 2026) matched WSDC's November 2025 edition by id overlap (0.53),
  because the registry has no 2026 results yet. results files 2026 Mountain Magic under November
  2025. The review list's `scraped_date_differs` check flags it; the crosswalk could now use the
  backup's scheduled editions as candidates.

**[195]** 2026-11-13 — **The crosswalk only matches a scraped event to WSDC's edition for its own month or the next (Todd's request).**
scoring.dance's Mountain Magic 2026 page (5 Nov 2026) matched WSDC's November 2025 edition at id
recall 0.53: WSDC hasn't published the 2026 results, and a returning field clears the 0.5 floor
against last year. results filed 2026 Mountain Magic under 2025, and its names fed identity votes
for 2025's finals. Found by `event_editions`' `scraped_date_differs` check ([194]).
- **Change:** where the source gives a full date (danceconvention, scoring.dance, eepro's listing
  pages), `event_crosswalk.py` only considers WSDC editions dated that month or the next (WSDC dates
  an event by the month it ends). worlddanceregistry, with only a year, keeps year ±1. The rescue
  pass in `normalize_sources.py` ([91]) uses the same window (`date_window_ok`).
- **Why that window:** every other full-dated match, all 627, already sat in it (537 in the same
  month, 90 a month before WSDC's), so it removes only the wrong one.
- **Effect:** Mountain Magic 2026 is its own edition (`scoringdance:463`, 794 rows) until WSDC
  publishes, and the next run will match it. One page newly matches: danceconvention's SOK 2017
  (9 June 2017) is WSDC's Swing Open Kazan June 2017 (all 35 of its dancers); the rescue's year-wide
  search had picked a Kazan edition already taken. Elsewhere only `row_info` notes change (about 200
  editions, identities unchanged), as the wrong page no longer votes. `competitor_counts` overall
  moves by under 0.1% beyond [194].
- **Not handled:** until WSDC publishes, a just-scraped event has two editions here: the scraped one
  and the backup's scheduled one (Mountain Magic: `scoringdance:463` and `wsdc:31:November 2026`).

**[196]** 2026-11-13 — **event_editions checks WSDC's coordinates and fills gaps from geonames (Todd's request).**
Compared with Denis Balakin's repo, `event_editions` had coordinates for 1,916 of the 2,705 registry
editions against his 2,706 of 2,706, and where both had them, 87 editions were over 200 km apart.
WSDC's backup was the one wrong: Christchurch in Houston, Nîmes in Michigan, Zürich in Kentucky,
Kuala Lumpur in Chile, Monterey with its longitude's sign flipped.
- **The check:** the backup's own `geonames_cities` table (147,043 cities) gives every city's point.
  A backup point is kept when it's within 50 km of a city of that name and country, or within 50 km
  of another kept edition of the same event (the event's usual venue, under a neighbourhood name
  geonames lacks or files elsewhere: Auburndale, MA; "Oakbrook"). Where geonames lacks the city
  ("Mos?ow", "Washinton DC"), a point over 300 km from the event's kept editions is dropped too; all
  5 such points were wrong (San Francisco for Moscow, Texas for Washington). 34 points dropped,
  listed as `backup_coordinates_wrong` in the review list.
- **The fill:** an edition without a point takes its city's geonames point when the name is unique
  in the country (360), or, of several, the one within 300 km of the event's kept editions (148).
  207 stay blank (several same-name cities, none near the event's editions), and 142 more whose
  city isn't in geonames.
- **New column `coordinates_source`:** `wsdc_backup` or `geonames`.
- **Result:** 2,857 of the 3,207 WSDC editions have coordinates (89%, was 74%); registry editions
  2,369 of 2,705 (88%, Denis: 100%). Against Denis's points for the same edition, 2,198 are within
  50 km and 78 over 200 km. Those are mostly ours being right where his repeats an event's current
  city: UCWDC Worlds moved between Orlando, Phoenix and Nashville, and he has Dallas throughout.
- **Not handled:** geonames has no state or province, so several same-name US cities can't be told
  apart by name alone. A few dropped points may have been the real venue under a wrong city label
  (Trinity Swing's point is Belfast, its city Dundalk); the city label wins.

**[197]** 2026-11-13 — **event_editions gains the venue (Todd's request).**
Denis Balakin's Event Growth dashboard shows each edition's venue ("BTO Open, Venue: Delta Downtown
Ottawa"), taken from WSDC's MySQL dump. It's the backup this pipeline already loads:
`competitionevents` holds, per edition, `hotel` (the venue), `address`, `hotel_url`, `hotel_type`
and, from 2024, `sleeping_hotel_name`.
- **New columns:** `venue_name`, `venue_address`, `venue_type`, `venue_url`, `accommodation_hotel`,
  from the edition's own backup row only. Venues change from year to year (BTO: Brookstreet, Kanata
  to 2023; Delta Downtown, Ottawa 2024-25; Deerfoot Inn, Calgary 2026), so unlike the city ([194])
  they're never copied from the nearest edition.
- **Cleaning:** trimmed, single-spaced, trailing commas removed; placeholders ("TBD", "TBC", "N/A",
  "Same") blank. Names are as organisers typed them, not normalised ("Brookstreet" / "Brookstreet
  hotel", "Dearfoot Inn").
- **Coverage:** `venue_name` 1,339 editions: 1 before 2016, 217 of 607 in 2016-19, 477 of 534 in
  2020-23, 644 of 666 from 2024. `venue_type` and `accommodation_hotel` are recorded from 2024 only.

**[198]** 2026-11-13 — **event_editions says which coordinates are the venue's (Todd's call).**
Denis Balakin's Event Growth dashboard places editions at their venue. So does this dataset, mostly:
WSDC geocodes each backup row from its venue address (The Open's Burbank editions sit on the
Marriott Burbank Airport, 34.194, -118.348; BTO 2024-25 on the Delta at 101 Lyon St). Of the
backup's own points on rows with a venue address, 1,042 of 1,111 are over 0.5 km from the city
centre; on rows without one, 18 of 41 are within 0.5 km, so those are city points.
- **New column `coordinates_precision`:** `venue` for the edition's own backup point on a row that
  records a venue (1,273 editions), `city` for every other point (1,584: geonames, another year's
  edition, a backup row with no venue). Venue points: 221 of 607 editions in 2016-19, 438 of 534 in
  2020-23, 613 of 666 from 2024; 1 before 2016.
- **Not done (Todd's call):** geocoding venue addresses for the ~62 editions that have one but no
  venue point (53 whose backup point was wrong, [196], and 9 with none). It would need an outside
  geocoding service, a cache of its answers and a check of each answer against the city; not worth
  it for 4% of addressed editions until an analysis needs venue points throughout.

**[199]** 2026-11-13 — **event_editions places a US city by its state; coordinates for 98.8% of WSDC editions (Todd's request).**
Denis Balakin's editions all have coordinates because he geocoded each event's current location, 211
places in all, through the Google Maps API (Nominatim as fallback), and points every edition at one
of them. That needs an outside service and repeats the current city on editions held elsewhere. The
350 editions still without a point after [196] came from 63 places, mostly well-known US cities
geonames has several of (Houston, Boston, Dallas, Las Vegas) -- `geonames_cities` has no state column.
- **A US city is looked up inside its state:** 51 state bounding boxes (lat/lon ranges, padded 0.1°)
  are in the script. Candidates within 50 km of each other are one place (Kansas City, MO and KS);
  otherwise the one within 300 km of the event's other editions, as before.
- **Names tried in variants:** "(near Reno)" dropped; "Ft."/"St."/"Mt." spelled out ("Ft. Lauderdale",
  "St.Petersburg"); "Washington Dc" -> Washington; "Anaheim/Garden Grove" -> each part; "New York" ->
  "New York City". A misspelt US city is matched to the closest city name in its state (difflib,
  cutoff 0.88: "San Bernadino" -> San Bernardino).
- **Missing country:** a city with no country takes its event's other editions' region and country
  for that city ("Atlanta" -> GA, United States), noted in `row_info.location.country`.
- **Not a city:** a state given as its own city ("Michigan, MI", Motor City Jam 2003-07) or another
  country ("Sweden") gets no point; geonames had matched a small town called Michigan.
- **Result:** 3,167 of the 3,207 WSDC editions have coordinates (98.8%, was 89%); registry editions
  2,672 of 2,705 (98.8%; Denis 100%). Against Denis's points for the same edition, the geonames
  points are within 50 km on 764 of 784 (14 over 200 km: city labels that differ, e.g. The Texas
  Classic in Houston here, Austin there). The 40 without a point are no city ("Cape Cod", "Crimea",
  "Iceland", "Guam"), a city with no country anywhere for its event ("Edmonton", "Vancouver",
  "Richmond"), or garbled ("Mos?ow", "Togliatty").

**[200]** 2026-11-13 — **event_editions gains each edition's officials from its WSDC results form (Todd's request).**
The results forms (`01_raw/wsdc_results_forms`, 530 files, 2023 on) were read only for scoring
software ([99]–[106]). Their Info Summary also names the chief judge, the scoreperson and the judging
panel, with rounds judged on forms written by scoring software ("👑 Charles Brown (38 rounds)").
- **Extraction:** `extract_scoring_software.py` now matches every readable form to its edition, not
  only forms that name their software, and writes `results_form_officials` (one row per edition, the
  latest form, as [105]). `scoring_software` is unchanged (518 rows, identical).
- **The panel:** the cells under the "Judges" heading, left of "Competitions / Divisions Offered",
  down to the form's closing lines; a cell is a judge when it's a name of two or more words (notes
  after " - " and zero-width characters removed: "Stevie Carter - CJ for Advanced J&J"). Most rounds
  first where counted. The chief judge is the "Chief Judge:" field, else the 👑 judge. The form
  holds 42 names at most, so 33 bigger panels (Bavarian Open, BudaFest, GGP, …) are cut off at 42.
- **Coverage:** officials for 527 editions: chief judge 525, scoreperson 524, panel 481, round counts
  192. In event_editions (new columns `chief_judge`, `scoreperson`, `judges`, `judge_rounds`): 122 of
  123 editions with results in 2023, 136 of 138 in 2024, 171 of 172 in 2025, 92 of 160 so far in 2026
  (later forms not yet filed). Correction to a figure given in conversation: forms cover nearly every
  edition with results from 2023, not about 80%.
- **Left for later (Todd's call):** a judges dataset, one row per judge per edition, would let judges
  be counted and followed across events; names here are as forms spell them, not matched to WSDC ids.

**[201]** 2026-11-13 — **A scraped event without WSDC results is one edition with its WSDC edition (Todd's request).**
Mountain Magic 2026 was two editions: `scoringdance:463` (scraped, occurred) and
`wsdc:31:November 2026` (WSDC's backup, "scheduled"), because WSDC hasn't published the results and
the crosswalk ([195]) rightly won't match it to 2025.
- **Rule:** a scraped edition with a day date and no WSDC match, and a backup-only edition, are one
  when the scraped start is within 3 days of the backup's dates (month-only backup rows: its month
  or the one after) and the names share a distinctive word (`event_crosswalk.significant_words`).
  Exactly one candidate is required. The scraped id stays (results uses it); the backup row's WSDC
  fields move onto it (event id, series, dates, location, venue, statuses); the backup row goes.
  `row_info.wsdc_edition` names it, and the review list says `scraped_without_wsdc_results`.
- **17 joined:** Mountain Magic 2026, and 16 that will stay this way -- 14 trial events whose
  results we scraped but WSDC never pointed (Augsburg Westie Station 2023, Swing Crush 2024, The
  Aloha Open 2024, …), Global Grand Prix 2022 (also trial) and Berlin Swing Revolution 2021
  (non-registry). Editions: 3,319 -> 3,302.
- **When WSDC publishes:** the crosswalk matches the scraped page, the edition takes the WSDC id,
  and `id_history` records the scraped one (matched through the backup row's id, [194]).
- results changes only in those 17 editions' names and dates; the feature tables were rebuilt.

**[202]** 2026-11-13 — **event_editions gains `metro`, for counting events per city (Todd's call).**
`city` is each year's own city (Lombard, Waltham, Nelson Bay); Denis Balakin's data uses a metro-level
place per event, which counts better. `metro` groups cities by distance, with no lookup table.
- **Grouping:** each city (with region and country) is the mean of its editions' points. Cities with
  the most editions come first; each becomes a centre unless within 40 km of an existing centre in
  the same country, which it joins. Not chained: a city joins a centre, never a member, so Boston and
  Providence stay apart.
- **Name:** naming after the centre gave suburbs (Newton, Irvine, Herndon, Aurora), since the venue
  suburb often has the most editions and geonames has no population. The metro takes the city its
  editions' registry text names most when that city is in the metro (events describe themselves by
  the main city), else the centre; best-written spelling ("Paris" over "paris"), first part of
  "A/B", "DC" upper case.
- **Result:** 509 cities -> 215 metros. Largest: Boston 143 editions (Newton, Waltham, Framingham,
  Mansfield, …), Anaheim 109 (Garden Grove, Irvine, Costa Mesa, Long Beach), Washington DC 97
  (Herndon, Reston), Chicago 90, Los Angeles 87 (Burbank, Torrance), Phoenix 81, Denver 75.
- **Limits:** 40 km is a judgement: Heathrow-area hotels (Slough, Windsor) form a "Windsor" metro
  apart from London. Where a city label disagrees with its point the label's group can be odd
  (Nottingham-labelled editions at Heathrow fall in London).

**[203]** 2026-11-13 — **The shared Competition Results export includes event_editions (Todd's request).**
`export.py` copies `event_editions.parquet` and `.csv` beside `results`, and `export_manifest.json`
counts its rows (`event_editions_rows`, 3,302). The analyst-facing `schema.md` gains an **Event
editions** section, and its `event_edition_date` / `event_edition_name` entries now describe where
they come from ([194]). Run locally with `--no-drive`; the next normal run uploads it.

**[204]** 2026-11-13 — **Analytical datasets as three sibling folders; rules_sql.py moves to Analysis (Todd's request).**
- **Export layout:** `Analytical Datasets/` now holds **Competition Results** (results, its schema
  and examples notebook), **Event Editions** (`event_editions.parquet` / `.csv`, a new `schema.md`
  and `Event Editions Examples.ipynb`) and **Lookup App**, side by side. Before, event editions
  ([203]) and the app (`lookup app/`) sat inside Competition Results; the export removes those
  leftovers, and the Drive upload mirrors each of the three folders separately (Raw Cache, beside
  them, is never touched). Each data folder has its own `export_manifest.json`.
- **Repo layout:** `Data Modelling/analytical_datasets/` holds `export.py` (moved up from
  `competition_results/`, since it now writes all three), `competition_results/`,
  `event_editions/` and `lookup_app/` (was `competition_results/lookup app/`).
- **Lookup App:** looks for results in its own folder, then `../Competition Results/`, then the
  folder above and the current folder; inside the repo it still falls back to the pipeline's
  outputs. Checked: started from the exported `Lookup App/`, it loads
  `Competition Results/results.parquet` and serves.
- **Event Editions Examples.ipynb:** SQL-first like the Competition Results notebook: editions per
  year by status, events per metro, events per country over time (line ends labelled), one series
  over the years, a map of last year's points (venue vs city), a join to results (WSDC dancers per
  metro), and the most frequent judges. Shipped without outputs; executed once from the exported
  folder with no errors.
- **rules_sql.py** moved from `Data Modelling/` to `Analysis/`, beside the notebooks that use it. It
  adds `Data Modelling/` to its own import path for `wsdc_rules.py`, which stays with the pipeline.
  The 7 notebooks that import it add `Analysis/` to theirs (outputs untouched).

**[205]** 2026-11-13 — **A normal WSDC registry scrape now refreshes dancers likely to have changed (Todd's report).**
Recent events had a fraction of their WSDC placements (Swing City Chicago 15 of 125, Swingside
Invitational 19 of 126, SNOW 21 of 150, all late October 2026). The cause: a plain `wsdc_scrape.py` run
only swept for new ids; a cached dancer's new results came only with `--refresh` (hours), last run
27 October.
- **Change:** a normal run first re-downloads the cached dancers likely to have changed -- every
  dancer WSDC's MySQL backup shows with more placements than our cache (594), and every WSDC id in a
  scraped final of a WSDC division in the last 90 days with no WSDC record of it yet (817) -- then
  sweeps. 1,411 requests (minutes); 1,131 had changed. `--refresh` still re-downloads everyone, and
  the run warns when the last full refresh is over 30 days old (`_last_full_refresh.json`);
  `--no-refresh` is the old behaviour. Either list is skipped when its input is missing.
- **Check:** `event_editions`' review list gains `wsdc_results_incomplete` (registry placements under
  90% of the backup's for the edition, hidden dancers excluded from the backup's count).

**[206]** 2026-11-13 — **The WSDC registry combines WSDC's MySQL backup with the scrape; everything still runs scrape-only (Todd's request).**
- **Why:** the backup holds the registry in full; the scrape is live. Todd: default to the backup,
  but keep the pipeline working without it -- dumps may stop, and people without Drive access use
  this repo with `WSDC_SHARED_DRIVE` blank.
- **`02_intermediate/wsdc_from_backup.py`** builds the registry datasets from the backup: one row per
  dancer and role from `placements`; `event_date` the month the edition ends (reproduces the
  registry's month on every matched row); hidden dancers left out as the registry hides them (Todd's
  call): 4 "Non Scoring Id" placeholder accounts (2,551 placements, 1996-2017), 2 hidden named dancers
  (12), 20 merged duplicates (24) -- 2,587 of 205,007, counted in `wsdc_rejections`; dancers' levels
  from `wsdc_alloweds` (the lookup's cache; can lag). Against the scrape, every placement before
  October 2026 but 11 matches, and points, result, event name and dance style agree on all 201,014
  rows unique on both sides.
- **`wsdc_clean.py` combines:** per edition, the backup's placements unless the scrape has more (an
  event newer than the backup) -- then the scrape's; dancers from the backup plus those registered
  since; hidden dancers out either way. New column `wsdc_placements.record_source` (`backup` /
  `scrape`). Now: 202,903 placements, 202,420 from the backup and 483 from the scrape (7 November
  2026 editions after the 5 November dump); 28,324 dancers (57 added from the scrape). A first run
  doubled the placements (the scrape's event ids are numbers, the backup's text) and stopped at
  identity resolution; keys are now compared as text and a guard stops a doubled build.
- **Effect on results:** 736,266 rows (was 736,284 scrape-only); 261 rows differ one way and 243 the
  other -- mostly Paris Westie Fest 2018, which the two sources file differently, and single finalists.
- **Without the backup or the Drive:** `fetch_wsdc_mysql_backup.py`, `load_wsdc_clone_backup.py` and
  `fetch_wsdc_results_forms.py` say they're skipping and carry on; `wsdc_clean.py` uses the scrape
  alone (checked: identical to the old output); `event_editions.py` runs on empty stand-in tables
  (checked: every edition still has a name and nearly every one a date). A briefly-added
  `WSDC_SOURCE` switch was dropped in favour of this automatic choice.
- **`02_intermediate/compare_wsdc_sources.py`** builds both and lists every placement they disagree
  on (`Data Quality Checks/02_intermediate_wsdc_registry_wsdc_source_differences.csv`).

**[207]** 2026-11-13 — **Judges get WSDC ids, beside their names (Todd's call: no separate judges dataset).**
Judges are named in `event_editions.judges` / `chief_judge` (results forms, 2023 on, full names) and
in `results.judge_marks` (scoresheets: full names; first names only on eepro, scoring.dance and
worlddanceregistry; initials on danceconvention). `03_primary/crosswalks/judge_identity.py` (after
`merge_wsdc.py`) matches them; `event_editions` gains `judge_wsdc_ids` (parallel to `judges`) and
`chief_judge_wsdc_id`, `results` gains `judge_wsdc_ids` (JSON `{name: id}` beside `judge_marks`).
- **Full names, careful:** confirmed decisions; exactly one dancer's registered name (Cyrillic
  transliterated -- `norm_name` drops it); a resembling alias from `wsdc_aliases`; swapped order; the
  registered name inside a longer one (Sharole Lashe Negrete, Tashina Beckmann-King); surname with a
  first name that's a spelling or nickname (Chuck Brown -> Charles Brown) or its initial (KP Rutland ->
  Ken Rutland, labelled separately); a near spelling of one Advanced-or-above dancer. Several
  candidates: the only Advanced-or-above one, else none. Exact registered names at lower levels are
  kept (Sharole Lashe, Yvonne Antonacci: judges who rarely competed).
- **Short names, against the edition's known judges (Todd's idea):** the results-form panel, plus the
  full-name scoresheet judges matched at the edition. A first name, initials or unmatched full name
  takes the one known judge it fits. 398 of the 800 editions with scoresheet judges have a panel; the
  scoresheets' own full names extend it to editions without one ("Sharole Negrete" at one event, from
  its "Sharole Lashe Negrete").
- **Fixed on the way:** the first-name rule took judges written with an initial ("D Canziani") as
  fitting any first name with that letter ("Dawn", "Demery" -> Dani Canziani; "Malia" -> Mia Pastor);
  now only written-out first names count, and only the same name, a listed nickname or a 0.85
  spelling. The near-spelling rule matched "Dawn Garrish" to Dean Garrish (0.75 alike); first names
  now need 0.8. Dawn Garrish has no WSDC registration and stays unmatched.
- **Coverage:** results forms 95% of names; scoresheets 80% of names, 78% of marks (initials on
  danceconvention mostly lack a panel: 1 match). The most frequent judges check out by hand (Bryn
  Anderson, Thibault Ramirez, Robin Smith, Ken Rutland, ...). Unmatched names, most frequent first, are
  in `Data Quality Checks/03_primary_crosswalks_judge_identity_review.csv`; a name that is a dancer goes
  in `confirmed_name_changes.csv`.
- **Without the shared Drive:** no results forms, so no panels -- scoresheet full names still match,
  and first names where the edition's sheets name the judge in full.
- **Rules after review (Todd, same day):** the uncertain matches grouped by evidence -- the same
  dancer matched confidently at the same edition, a known judge elsewhere, a unique surname, none.
  (1) Letters NFKD doesn't decompose (ł, ø, ß, æ, đ) are spelled out and umlauts also tried the German
  way (Kölbener = Koelbener); dotted initials are one word (B.J. Woolston = BJ Woolston): 57 more exact
  matches. (2) Near spellings stand -- every one checked out. (3) A surname-and-first-initial match
  stands only when that dancer is matched confidently, by another method, as a judge somewhere (a
  second pass, applied before short names use the edition's known judges): 31 names left blank and
  listed with their candidate, among them "D Garrish" (Dawn, unregistered -- not Dean), "L Schwimmer"
  (likely Laurie, not Lacey), "AJ Howard" (15 Howards) and "Oz Hampton" (Oscar? -- to confirm). A
  unique surname alone isn't enough: unregistered judges often share a surname with a registered
  relative. Coverage unchanged: results forms 95%, scoresheet marks 78%.

**[208]** 2026-11-13 — **The lookup app links judges and shows judging history (Todd's request).**
- **Links:** a competition page's judge columns head with the judge's name linked (dotted underline)
  where `results.judge_wsdc_ids` has an id, to the dancer's page at its Judging section. An event page
  lists its judges: the results form's panel (chief judge first, rounds judged beside each), else the
  names on its scoresheets -- each linked where matched.
- **Judging history:** a dancer's page gains an "Events judged" stat and a **Judging** section: per
  event, newest first, chief judge or not, the rounds the results form counts, the WSDC divisions
  scored as pills (others counted), and the scoresheets in a collapsible list linking to each
  competition. From the scoresheets (`judge_wsdc_ids`, 85,150 judge-round rows) and the results forms
  (`event_editions`, read from the sibling Event Editions folder, optional). Bryn Anderson: 98 events
  judged, Dec 2017 - Oct 2026; Sharole Lashe: 25, chief judge at 2.
- **Without the new columns or Event Editions** (an older export): no links and no Judging section;
  the app runs as before.
- **Found on the way:** the results forms list some judges several times under different spellings,
  each with part of their rounds (BTO 2025: "Melodie Paletta 9", "Melodie paletta 5", "Mélodie
  Paletta 1"). `event_editions` now merges them -- same WSDC id, or same name ignoring case and accents
  -- adding the rounds: 11,578 panel entries -> 11,325.

**[209]** 2026-11-13 — **Judge matching: first names through the event's known judges, ambiguous initials settled by the event (Todd's review of Chicago Classic 2026).**
Todd's example: the Chicago Classic 2026 form lists "B Anderson" (matched: Bryn Anderson) and "K Rudd",
while the scoresheets say "Bryn", "Keerigan", "KP", "Sharole" -- none matched.
- **A known judge's first names are their dancer's:** the registered first name, and the first names
  of every full name they're matched under as a judge (Ken Rutland: ken, kenneth, kp). "Bryn" -> B
  Anderson, "KP" -> K Rutland. Learned in passes: pass 1, then twice more with what the last added.
- **An initial several dancers fit, settled by the event:** "K Rudd" is Keerigan (Champions) or Keaton
  (Advanced); the event's scoresheets name a "Keerigan" -> Keerigan Rudd.
- **An initial and a longer surname holding the registered one:** "S Lashe Negrete" -> Sharole Lashe.
- **Not settled when an unmatched judge could be the name too:** a first name stays blank if another
  known judge without a WSDC id could have it (written with that initial, or an alike first name) --
  "Dawn" with an unregistered "D Garrish" on the panel.
- **Fixed:** results-form cells hold several judges one per line -- the extractor collapsed them into
  one name ("Robert Cordoba Sharole Lashe Negrete David Appel Billy Shaver"; one was matched to Demery
  Leyva); each line is now one judge, and co-chiefs in the "Chief Judge:" cell join the panel (the
  first stays chief_judge). A name holding two people ("Dawn Garrish/Doug Rousar", "Paul Warden &
  Aggi Powell") is never one judge: it had taught the matcher that Doug Rousar goes by "Dawn".
- **Nicknames, for judges:** the nickname list wasn't loaded in judge_identity.py (dancer_identity
  loads it in its own main()); loaded, it linked names that aren't one person ("Laurie" -> Lara,
  "Robin" -> Robert, "Stephanie" -> Steve, "Michael" -> Michelle). Now: a first name alone matches only
  a first name the judge goes by, a spelling with the same first letter, or a 3-4 letter short form at
  its start ("Kris" / "Kristopher"; not "Flore" / "Florent"); a full name with the surname also takes
  a listed nickname sharing the first letter (Charles / Chuck, Thomas / Tommy) or a trusted
  cross-letter pair (the curated Slavic/Polish list, Liz / Elizabeth, Bill / William, ...) -- not
  Ivan / Jonathan, Amy / Emily. Spelling variants of a first name need the same first letter (not
  Ryan / Bryan).
- **Coverage:** results forms 96% of names (was 95%), scoresheet marks 82% (was 78%); 525,508 results
  rows carry judge ids (was 487,642).
- **Still unmatched by design:** first names whose judge isn't on the event's form and isn't named in
  full on any of its sheets (Chicago Classic 2026: "Chantelle", "Kyle").
- **Frequent judges (Todd's call, same day):** a lone first name the event's own judges can't settle
  takes the only *frequent* judge who goes by exactly that first name (registered, or one they're
  matched under with their surname) and judged within 2 years of the event -- frequent meaning
  matched confidently as a judge at 5+ events, by their own name. Not when a judge without an id at
  the event could have the name. "Chantelle" (Chicago Classic 2026) -> Chantelle Pianetta; "Kyle"
  stays blank (Kyle FitzGerald and Kyle Redd both judge often). Exact first names only: with no
  evidence from the event, spellings and short forms gave "Marcus" -> Marc Heldt and "Matthew" ->
  Matt Auclair. On the way: the first names a judge goes by no longer take a word that is their
  surname, or come from a name matched surname-first ("Martin Maxence" had made "Martin" a first name
  of Maxence Martin). 890 scoresheet names at their events, 170,644 marks; method "first name of the
  only frequent judge with it". Coverage: scoresheet marks 87% (was 82%).


**[210]** 2026-11-14 — **Judge alignment: head-to-head agreement with the rest of the panel, per round (Todd's choice).**
Todd asked for an "Alignment" score: how closely a judge's marks for a round match the result, per
round beside each scoresheet on the judge's page, and an average column. Of the proposals he chose
(b) the rest of the panel, leave one out, scored by (1) head-to-head agreement; shown as raw and
relative, ".75 (+0.05)", shaded by the relative part.
- **Against the rest of the panel, not the result:** a judge's own marks are part of the result (a
  fifth of a 5-judge final), so comparing with it flatters everyone, small panels most. The consensus
  is the mean of the *other* judges' marks.
- **Head-to-head agreement:** for each pair of competitors, did the judge order them as that
  consensus does? alignment = agreed / pairs (Kendall's tau rescaled to 0-1; 0.5 a coin toss). Pairs
  the judge marked equal (two N's) or the consensus has level are left out. One measure for finals
  (ranks) and callback rounds (Y > A1 > A2 > A3 > N, at worlddanceregistry's points 10 / 4.5 / 4.3 /
  4.2 / 0).
- **Relative:** alignment minus the mean of the panel's other judges', so a hard-to-call round
  doesn't count against the judge. The app pools rounds weighted by pairs.
- **Marks:** numbers are ranks or scores (danceconvention prelims; some finals out of 100) -- turned
  round per panel by which way lines the panel's mean up with the actual placings; eepro's "7-SV-1"
  relative-placement codes read as 7; medal letters (G, S, H, GP...) and the "Chiefjudge Adjustment"
  column are ignored. The panel is a role in a Jack & Jill round, or the couple, once, where both
  partners' rows carry the same marks.
- **Minimums:** 3 judges each with usable marks on 4+ competitors. 21,333 panels scored (94% of
  panels with marks; most of the rest are finals of 1-3 couples); 108,905 judge rows, 86% matched to a
  WSDC id (1,323 judges). Pooled agreement 0.74 (prelims 0.76, finals 0.70, semis 0.67).
- **Where:** `04_feature/judge_alignment.py` -> `04_feature/judging/judge_alignment` (every judge
  scored, matched or not, so each consensus is complete); export.py copies it into the Lookup App
  folder, where it's optional. The colour scale is diverging: blue above the other judges, orange
  below, grey within 0.02, darkest at 0.15+ (blue/orange for colour-blind readers; red is the app's
  flag colour).
- **Caveat, on the page too:** this is agreement with colleagues, not correctness -- a judge who sees
  what the others missed scores lower. A round with few ordered pairs (a judge who calls back almost
  everyone) can read 0.00 or 1.00; pooling by pairs keeps it from swamping the averages.

**[211]** 2026-11-14 — **New dataset `competitions`: one row per competition per role at every edition; results-form division data extracted; the lookup app groups rounds by it (Todd's request).**
- **WSDC's entrant counts were never used.** The MySQL backup's `competitions` table holds
  `leader_count` / `follower_count` and `finals_count` for every WSDC division held from 2011 on (its
  blank rows are placeholders for divisions not held). Nothing in the repo read them, and [188]'s
  premise ("WSDC records every division's tier but not its entrant count") was true only of the
  public registry. Checked against the scrapes: of 5,370 scraped divisions matched to the backup, the
  page's largest round equals WSDC's count for 88% and is within 2 for 97% (median difference 0).
  The backup's tier columns are empty.
- **Results forms, now extracted** (`extract_scoring_software.py` -> `results_form_divisions`): per
  division held and role, the Info Summary's contestants recap (counts, prelims / quarters / semis
  held, finals couples; found by its header labels) and each division tab's declared tier. 6,550
  rows from 523 forms. The counts equal the backup's on 99.7% of rows, finals couples on 99.6%: the
  forms confirm the backup, and stand in for it without one ([206]).
- **Tiers agree, so one column** (Todd: a separate column only where sources often disagree). The
  tier the entrant count implies equals the tier the winner's points were scored in on every row
  with both; the form's declared tier differs on 0.8% (44 rows, every one "Tier 6" on a division
  scored in Tiers 1-4: a form slip). `tier` = scored, else implied, else declared; the others are in
  `row_info` and the slips in `competitions_review`.
- **Sources in `row_info`, not columns** (Todd): as in `results`, the columns hold values and
  `row_info` how each was settled, with other sources' values where they differ.
- **Grain and scope** (Todd: include non-WSDC competitions): edition x competition x role. A
  competition is a WSDC division or any scraped contest (Strictly, Pro-Am, routines, local J&Js):
  12,858 WSDC-pointed competitions and 6,034 others. Scraped divisions join into competitions as the
  lookup app did (same key without round and role words; never two with the same round and role),
  now in the pipeline. WSDC's record goes with the scraped competition carrying its division, the
  biggest if two. No edition is scraped by two sources.
- **Coverage:** every WSDC division from 2011 has an entrant count except one edition newer than
  the backup with no form yet; before 2011 none do (finalists, tier and points only).
- **The lookup app reads it** (Todd): `competition_key()` is now a lookup of each scraped division's
  `competition_id` (WSDC's own rows go with their division's), and names come from the dataset.
  Without the file, each division shows as its own competition. On 60 sampled editions (15 per
  source) the event pages' competitions are identical to the old grouping; names now drop round
  words even for a one-page competition ("Jack & Jill WSDC Advanced Finals" -> "... Advanced").
- **Shared** as a fourth export folder, Competitions (`competitions.parquet` / `.csv`, `schema.md`,
  `Competitions Examples.ipynb`, manifest), like Event Editions.
- **Next:** competitor counts and the analyses built on estimated field sizes (Entrants Per Division,
  `division_fields`' `usable`, Division Progression) can use WSDC's counts instead.

**[212]** 2026-11-14 — **competitor_counts method 2: coverage measured in WSDC's entries, and a selection test (Todd: adopt).**
- **Coverage, measured.** Method 1 ([193]) read its curves at the share of WSDC's *pointed* dancers
  the scrapes saw. Now that WSDC's own entrant counts are in `competitions` ([211]), coverage is
  measured directly: `entry_capture` = entries the scrapes saw / WSDC's recorded entries in the
  slice. It drives the curves' x axis, the matching of test runs to target years, and the estimate.
- **A selection test, because the holdout was too lenient.** The holdout thins 2025-26 at random;
  older years' scraped events are a particular set (bigger, travelled events). The new test cuts
  2025 and 2026 to the editions of the event series scraped in an older year, estimates them from
  the other year's curve and compares with the known answer. It decided between the measures
  (mean absolute error, entries vs pointed): 2018 5.0% vs 7.9% (one pointed run +14%), 2019 3.1 vs
  4.1, 2022 3.0 vs 3.4, 2023 1.5 vs 2.6, 2024 1.1 vs 2.5. A slice-year is now published only when
  it passes both tests (selection: both runs within 10%), and `low`/`high` span both tests' errors.
- **2011-2017 stay out** (Todd left it to me if the accuracy allows): WSDC's counts reach back to
  2011, but in 2015-17 only 53-79% of slices pass the selection test, mean errors 9-12% (2017: -18%).
  A few 2015-16 totals pass, but not dependably. 2018 stays the first year.
- **What changed** (old -> new, overall): 2018 9,793 -> 8,630 (-11.9%), 2019 9,760 -> 8,812 (-9.7%),
  2022 6,992 -> 6,433 (-8.0%), 2023 9,413 -> 9,094 (-3.4%), 2024 -1.7%, 2025 -0.1%, 2026 -0.8%.
  Division slices move more (Advanced, All-Stars, Intermediate, Novice -10 to -19% in 2018-19);
  Newcomer barely. Even 2025 Advanced falls 8%: with 90% of its entries seen and ~5.8 entries per
  dancer, few Advanced dancers escape every scraped event (method 1 added 147 above those seen,
  method 2 adds 25). Quality now follows entry coverage, so 2019, 2022 and 2023 drop a grade.
  138 slice-years published (was 130). Growth 2018 -> 2025: +63% (was +43%).
- New columns: `wsdc_entries`, `seen_entries`, `entry_capture`, `entries_per_dancer`. The old
  comparison is in Data Quality Checks (`04_feature_competitor_counts_method_comparison.csv`).
- Also in `competitions`: the scraped entrant count is now distinct dancers (a leader dancing twice in
  a final is one entrant), and the review no longer lists pages without their prelim (242 -> 122 rows).

**[213]** 2026-11-14 — **`division_fields` on WSDC's entrant counts; the analyses rerun on method 2 (Todd: rerun downstream).**
- **`division_fields` covers every WSDC division, scraped or not,** from `competitions` ([211]): entrants
  are WSDC's own counts (every division from 2011). `usable` = WSDC's count in WSDC's tier, from 2009:
  9,713 of 9,785 divisions since 2018 (Division Progression's sample: 7,667 usable, was 4,646 scraped). New `entrants_wsdc`,
  `entrants_scraped`, and `scraped_complete` (scraped within 2 or 10% of WSDC's count: the old
  meaning of `usable`), which the analyses that rank scraped entrants now filter on (Points System
  Proposals, Division Progression's section 5 replay, Promotion Rates' section 4 rescoring). Without
  that filter their rescaling by "usable share" would have stopped scaling. `tier_scraped` renamed
  `tier_entrants`.
- **Entrants Per Division rewritten** on the real counts, from 2011 (was an estimate from scraped
  divisions weighted by tier, 2018 on). The old weighted estimate was within 1 entrant of the real
  average in 39 of 42 division-years, at most 1.7 off. New: Novice held at 40-45 from 2011 to 2022 and
  grew to 62-64 since; Intermediate doubled, 17 (2011) to 35.
- **Division Progression:** Novice 41 -> 61 entrants per role (was 43 -> 64), share reaching the final
  32% -> 22% (was 31% -> 21%), points per entry 1.14 -> 0.99 unchanged; Advanced 40-44 entries in
  2018-23 (was 41-44), 52-57 since; All-Stars points per entry flat at 1.16; Champions no longer thin
  (76 usable divisions in 2018-19, was 4).
- **Promotion Rates** (method 2 counts): Novice 10.1/9.7% in 2018-19, 7.7/8.2% in 2022-23, 7.0-7.3%
  since (was 8.3/8.5% then about 7%): the decline is steeper. Novices with a point: 41-43% in 2018-19,
  38% in 2022, 29% in 2025. The tier bias now explains about 60% of that fall (counterfactual 47% ->
  43%), not all of it.
- **Points System Proposals:** 3,044 divisions (was 2,999); figures moved by 0.02 at most.
- **Competitor Counts:** a selection-test table added. Most 2018-2022 slices' selection runs come in
  3-6% low: the central estimates for those years probably sit a little under the truth (the ranges
  cover it). Not corrected; flagged to Todd.
- **Strengths and Challenges:** 2025 promotion rates 7.1 / 8.0 / 5.8 / 1.2% (was 6.9 / 7.9 / 5.3 /
  1.1%). The board artifact ("How Many People Compete") and the Google Doc are not yet updated.

**[214]** 2026-11-14 — **competitor_counts method 3: corrected for the selection test's bias (Todd: yes).**
The selection test ([212]) found most 2018-2022 slices' estimates 3-6% low: older years' scraped
events see a smaller share of the unpointed dancers than 2025-26's random thinning predicts. Each
slice-year from 2018 to 2024 is now divided by (1 + the mean of its two selection runs' errors);
`selection_adjustment_pct` records it, 0 for the calibration years 2025-26. Per slice, not per year:
the bias differs by division (Newcomer about 0, Novice up to -8% in 2018). The range is the holdout's
10th-90th percentile errors around the corrected estimate, widened to what each selection run alone
implies. Overall: 2018 8,630 -> 8,850 (+2.5%), 2019 8,812 -> 9,131 (+3.6%), 2022 6,433 -> 6,706 (+4.2%),
2023 +1.7%, 2024 +1.1%. Against method 1, 2018 is now -9.6% and 2019 -6.4%. Downstream: Novice
promoted 9.6 / 9.4% in 2018-19 (method 2: 10.1 / 9.7%); the tier bias explains about two-thirds of the
fall in Novices with a point. Competitor Counts, Promotion Rates, Strengths and Challenges and Division
Progression's prose updated.

**[215]** 2026-11-14 — **Lookup app: edition and competition details, and an event-series page (Todd's picks).**
From `event_editions` and `competitions` ([194]-[202], [211]):
- **Event page:** exact dates ("7-10 Aug 2025", the month alone where only the month is known),
  city / region / country, venue and its address, the official hotel, the event's website, and a
  map link (OpenStreetMap; venue-level or city-level, as the coordinates are). Its competition table
  adds entrants (leaders / followers; "N couples" for couples contests), tier per role and finals
  couples, marked * where the count is the scrape's rather than WSDC's. WSDC divisions with a count
  but no results rows are listed too ("WSDC count only").
- **Competition page:** WSDC's count, tiers, finals couples, points awarded, and the format from the
  results form, with rounds it held but we didn't scrape marked "(not scraped)"; a grey dot where the
  scraped field differs from WSDC's count by more than 2 and 10%.
- **Dancer page:** "4 of 60" uses WSDC's count of entrants in the role (was the largest scraped
  round, wrong when only the final was scraped), followed by the tier ("· T4").
- **New: the event series page** (`/series?id=<event_series_id>`, linked from an event as "Every
  edition of ..."): every edition, held or not (cancelled, scheduled, no results), with dates, place,
  venue and WSDC's entries per ladder division, and a chart of entries per division by edition.
Not done (Todd's choice): officials beyond the judges, search by city, an events browse page.

**[216]** 2026-11-14 — **Round formats, Bonnie Cannon Subey, division colours, and lookup-app polish (Todd's requests).**
- **Rounds: a form's list plus any round the page shows.** 178 division-roles had a results form
  listing fewer rounds than the scraped page (a January 2026 Advanced division: form "prelim, final",
  page prelim / semi / final). The danced round is real, so `competitions.rounds` is now the union in
  danced order; `row_info.rounds` = {source: "results_form + scraped", form, scraped}, and each such
  case is in `competitions_review` ("form lists fewer rounds than scraped").
- **Bonnie Jean Cannon Subey (WSDC 6360)** = "Bonnie Subey" = "Bonnie Cannon" (Todd). Added
  "bonnie cannon subey" (13 rows under a name key) and "bonnie cannon" (her judging name, unmatched at
  10 event-sources) to `Manual Inputs/confirmed_name_changes.csv` as the same person; the dancer and
  judge matching both read it. Pipeline rerun from dancer_identity.py.
- **Division colours: the lookup app's, made the rule** (Todd). Newcomer `#c0623a` (terracotta),
  Novice `#e86fa3`, Intermediate `#9a7bf2`, Advanced `#3fb96b`, All-Stars `#3d8bfd`, Champions
  `#e0a526`. Checked with the palette validator: the app's own Newcomer (coral `#f0616d`) failed
  against Novice even with normal vision (difference 7.3, floor 15); terracotta passes every
  adjacent-pair check, normal and colour-blind (the old matplotlib palette failed Intermediate /
  Advanced for red-green readers). Todd chose terracotta. Applied to the app and to every notebook's
  division colours (generic blues for non-division bars left as they were); Colour Guidelines.md
  rewritten; notebooks rerun and reports rebuilt.
- **Lookup app:** the event table's Tier column is gone; Entrants reads "L 15 T2 / F 19 T2", the
  letters and counts in the lead / follow colours and each tier a pill in the tier colours (also on
  the competition header and a dancer's results). "Every edition of ..." sits first in the editions
  row; the event website moved to the series page. Each judge header on a competition page shows,
  on hover, their alignment with the panel in that round (every judge, matched or not). The "Full
  rows from results" sections are removed.

**[217]** 2026-11-14 — **Names: notes, stray digits and placeholders taken out of name cells (Todd's request).**
Results pages sometimes put more than a name in the name cell. `dancer_identity.clean_name()` now
takes out, for display (`results.competitor_name`, `partner_name`) and for matching:
- judging notes after the name: "bonnie cannon v-switched roles more than 8 beats", "chloe ourties
  v(2x) - breakaway";
- digits glued to a name after 3+ letters ("Daric Lion2", "Ursula Krishtal1",
  "monika smorag-maksymiak40"; not "R2D2"), a bib prefix ("sv1-pavel katunin"), a WSDC id in brackets
  ("hayley patton (18203)"), pronouns ("(they/them)");
- a name, or its last 2+ words, typed twice ("Inga Lisa Axman Sara Inga Lisa Axman Sara", "Pilar Lopez
  de Luzuriaga Lopez de Luzuriaga").
`norm_name()` (the matching form) also drops bracketed nicknames and maiden names ("Bor-Kuan (BK)
Song" -> "bor-kuan song"; a name that is all brackets keeps its contents); display keeps them.
scoringdance's "(name not provided)" is anonymous, like danceconvention's "*****" (`is_redacted`).
Team names and couples written in one cell are left alone: they're entries in team and routine
divisions. Result: rows under name keys 56,755 -> 56,482; 146 more rows matched to a WSDC id; 129
placeholder rows now anonymous instead of one fake dancer.

**[218]** 2026-11-14 — **Dancers: a person table, each dancer's entries, and when they became eligible
to move up (Todd's request).** The notebooks and the lookup app each rebuilt the same per-dancer logic:
an `entries` table (identical in Competitions Per Year, No-Point Rates and Competition Frequency,
another version in Division Advancement Times), and a chain from running points at a level to
eligibility in Promotions by Division, Division Advancement Times and Division Progression (four
copies, each slightly different). Three pieces replace them:
- **`dancers` (03_primary/dancers):** one row per person: every identity in `results` (WSDC ids,
  name-only `n:` keys, `ambiguous:` names) and every WSDC id in the registry, placements or
  `judge_identity`; 45,348 people (28,323 WSDC ids, 16,977 name only, 48 ambiguous). One name each
  (WSDC's registered name, else the name the rows use most), other names (accepted `wsdc_aliases`, then
  spellings in their rows), WSDC's registry (dominant role, highest level per role, required and allowed
  level: a snapshot), first/last WSDC placement and appearance, roles, events competed and judged. In 03,
  not 04: it describes who someone is, not something calculated from their results, so it can't read
  04 tables. `dancers_review` lists name-only keys carrying a registered dancer's exact name (8) and ids
  with two registry names. Exported as its own analytical dataset ("Dancers": schema.md, examples
  notebook); the lookup app needs it (Todd: the export always has it): search and a dancer's "Also competes as"
  line read `name`/`other_names`, and the app's copies of `wsdc_dancers` and `wsdc_aliases` are no longer
  exported (an export removes earlier copies).
- **`dancer_entries` (04_feature/progression):** one row per dancer, role and competition at an edition,
  from `results` joined to `competitions`: furthest round, final place, WSDC place and points, scraped /
  division scraped / scraped complete, entrants and tier. WSDC points sum to the same total as `results`.
  On the ladder (WSDC ids) it adds the points held at the level going in, from editions with an EARLIER
  date (day precision; WSDC-only editions are dated the 1st of their month), in 36 active months (the
  pandemic pause excluded), and one level up; the rule in force on the entry's date; and whether the
  dancer was allowed / required to move up going in, and after the entry's own points
  (`allowed_after_entry`, for "did they hold the points when they moved"). Champions has no move-up
  flags: its marks are for entering it. Built with as-of joins on running totals (24 s).
- **`level_spells` + allowed/required dates:** the first month a dancer's WSDC points reached the
  allowed (and required) mark in force, checked at every month they earned points at the level and at
  every later rule change; `allowed_by` says which. Promotions by Division's definition, now shared.
  A rule-change check counts only points from earlier months, and wins a tie with a points check in the
  same month (the dancer was already over the mark): this moves 9 All-Stars from "became eligible in
  2020" to "made eligible by the rule" (13 -> 22), and 1 Novice in 2015 (455 -> 454).
Notebooks moved onto them, outputs checked against the previous run: Competitions Per Year, No-Point
Rates, Competition Frequency (unchanged); Division Advancement Times §6 (1 dancer: the rule taken at
the last entry rather than at the move); Promotions by Division (the corrections above); Division
Progression §4 (now leaves out dancers already past a line when a rule began, as Promotions by Division
does: Novice 2015-26 total 6,238 -> 6,216, mostly Novices holding 15-19 when the cap began in 2015 whom
it used to count when they next earned a point). Promotion Rates §4 and Division Progression §5 keep
their own crossing logic: they replay hypothetical points. Judge Alignment §8 needs levels as of each
judging date, which neither table holds.

**[219]** 2026-11-15 — **Regions, a 05_model_input layer, results ↔ competitions, and who was in each field
(Todd's requests).**
- **Layers ([82] extended):** 03_primary holds one clean table per thing; values derived from other data or
  from a modelling choice are 04 features, in narrow tables keyed by the same ids; a new **05_model_input**
  layer holds the tables people use -- a 03 table with its features joined on, under the plain name. Where
  one exists, the 03 table is renamed `primary_<name>` (Todd's naming; the dbt pattern of plain names for
  the finished tables): `primary_dancers`, `primary_event_editions`, `primary_results`,
  `primary_competitions`. The pipeline's stages read the `primary_` tables (they run first); the notebooks,
  the lookup app and the export read the plain names and get the extra columns, with no code change. Only
  tables with a 05 version are renamed (prefixing all twenty 03 tables would touch ~40 scripts for nothing);
  `results`-only readers inside 03/04 moved to `primary_results`. Files on disk were renamed, not rebuilt.
  Every rebuilt table matches the previous run exactly, except judge_alignment, whose last build predated
  the current results (one Pro-Am panel moved 0.0001; deterministic on rebuild).
- **competition_divisions (03):** which competition each results division belongs to (edition, source, raw
  division, WSDC division -> competition_id; by the scraped division, else the WSDC division). The matching
  `dancer_entries` and the lookup app did separately now lives in `competitions.py`. Every one of the 736,268
  results rows matches exactly one competition (no fallbacks). 05 `results` gains `competition_id`, so the
  shared Competition Results and Competitions files join directly. dancer_entries is unchanged row for row.
- **competition_eligibility (04):** per competition and role, from dancer_entries: ladder entrants (WSDC ids,
  Newcomer-All-Stars), how many were allowed / required to move up going in, the winner (a tie for 1st:
  blank) and the winner's eligibility and points. Joined onto 05 `competitions`. 9.1% of ladder winners
  were already allowed to move up, against 6.3% of ladder entrants.
- **regions (04, `04_feature/regions.py`; explored in `Analysis/Todd's Scratch/Regions.ipynb`):** WCS regions
  and sub-regions found from where the same dancers go, not from geography (Todd: "where similar dancers
  tend to cluster"; his earlier hand-made state lists put Texas in the West and Chicago in the South).
  - *The map (`subregion_map`)*: WSDC series in a pinned window (2022-2026: scraped coverage 87-98%, so every
    entrant) with 30+ dancers; cosine similarity of their dancer lists, each dancer weighted
    ln(series / series they went to); average-linkage clustering cut at 0.97 (regions) and 0.905
    (sub-regions; a group under 5 series joins its region's most similar sub-region). Bachata, Ceroc and
    hustle events (other communities, which formed their own clusters) are left out by using WSDC series
    only. Result: 4 regions (North America, Europe, Asia-Pacific, Russia), 14 sub-regions, each a contiguous
    patch of map though no location went in. Held up: the same regions on 2019+/2023+ windows and other
    size floors (2024+ alone splits Canada off as a region); sub-regions 93-100% agreement (adjusted Rand);
    83-100% kept together over 30 runs on 70% of dancers (least settled: Italy, Spain/Portugal). Texas is
    at the line on 2022+ (joins the Southeast at 0.908) and alone from 2023+: the cut keeps it alone.
    Names from `Manual Inputs/subregion_names.csv` (the place with most of a group's series); other series
    by place, else the nearest grouped series within 800 km (same country first); 15 unplaced (Brazil,
    Tahiti, no location). A refresh is a deliberate change of the window; `subregion_map_review` lists
    unnamed or doubly-named groups and series whose sub-region changed since the last run.
  - *Each edition (`event_edition_regions`)*, so regions are stable and still update: re-clustering each
    year's trailing window was too noisy (year-on-year agreement 0.6-0.9 even with full data). Instead: in
    the map's window, the series' map sub-region; otherwise the edition's entrants vote with their entries
    at other series in the 24 months before it. Each voter's vote is divided by the other series they went
    to, and each sub-region's total by sqrt(its share of all votes): unweighted, heavy travellers' trips to
    the big US sub-regions outvoted the locals (14.5% of Canada's editions voted Canada; 98 dancers had
    Canada as home). Weighted, editions since 2022 match their series' map sub-region 94.3% (92.6%
    unweighted), 91% match their place's sub-region, 65% of Canada's stay Canada; powers 0.4-0.5 are flat,
    so the square root. Taken with 10+ voters and half the vote; else the previous edition's if held in the
    same place (cuts same-place flips from ~7% to ~1%); else a weaker vote; else the place's. Enough data
    back to 2000: 87-100% of editions have 10+ voters (WSDC finalists before 2015). Moved events come out
    right (Spotlight: US Midwest in Detroit, US Southeast in Nashville; Global Grand Prix in France).
    The vote follows the crowd, not the address: SwingCouver's Vancouver editions are US West.
  - *Dancers (`dancer_regions`)*: home = the sub-region of most entries in their latest two years of
    competing (and over the career), following the editions' sub-regions. WSDC holds no home location
    (the backup's `members` table is 8 association members). 05 `dancers` gains home_region/home_subregion;
    05 `event_editions` gains wcs_region/wcs_subregion/wcs_subregion_by (`region` is the state/province).
- **Travel over time** (notebook §9) uses geography, not the vote: an edition's place and a career home by
  place, on WSDC's own recorded results (consistent every year). Canadians' results at US events fell
  from 37-56% a year (2013-19) to 10-14% (2025-26); the same 84 Canadians went from 52% to 24%. Europe's
  events went from 19-22% outsiders (2010-12) to 3-6%.
- requirements.txt gains pandas and scipy.

**[220]** 2026-11-15 — **The regions notebook split in two (Todd's request).** `Analysis/Todd's Scratch/Regions.ipynb`
([219]) is now `Region Determination.ipynb` -- how the regions are found, tested, named and assigned to
editions and dancers, with the maps of the groups and the ties behind them -- and a new `Regional Trends.ipynb`
holds the analysis: who shares dancers with whom since 2022 (map), and travel over time (away from home,
Canada and the US, each region's outsiders, explore a pair, the year-slider map). Each has its own findings;
the trends notebook reads the pipeline's region tables and doesn't depend on the other notebook.

**[221]** 2026-11-16 — **`region` means the WCS region; the state or province is `state_province` (Todd's
call).** `event_editions` had `region` for the state or province and `wcs_region` / `wcs_subregion` /
`wcs_subregion_by` for ours ([219]). Now `primary_event_editions` (03) calls the state or province
`state_province`, and 05's `event_editions` adds `region` and `subregion`; how the sub-region was decided
(`event_edition_regions.assigned_by`) goes into `row_info` as `row_info.subregion.source`, beside the
table's other notes on how values were settled, rather than a column of its own (`model_input.py`'s
`ROW_INFO`). Readers changed with it: `04_feature/regions.py`, the lookup app, the region notebooks and
`Event Editions Examples.ipynb`. Also: a dancer's home now breaks ties (the same entries, last on the same
day) by sub-region name, so reruns agree -- 4 dancers' homes had flipped between runs.

The lookup app shows them: a dancer's home sub-region and the sub-regions of the events they enter; an
edition's and a series' sub-region; and a Region filter on the events list.


**[222]** 2026-11-20 — **event_editions: 17 location fixes found against Denis Balakin's edition points (Todd's request).**
Compared with Denis's `data/event_editions.csv` + `location_info.csv` (wsdc-data-pipeline `origin/main`,
2026-11-19; read for the comparison only, as [194]). Of 2,711 shared editions, 2,505 were within 50 km,
96 at 50-200 km, 77 over 200 km, and 33 had a point only on his side. Most large gaps are his: he gives
every edition the event's current city (Korea Westival in Jeju, Best of the Best in Sydney, SwingCouver in
Portland, UCWDC in Dallas), and "(near Reno)" puts Mountain Magic in Reno. Ours, fixed in
`event_editions.py`:
- **Canadian provinces:** "Richmond, BC", "Vancouver, BC", "Edmonton, ON" had no country, so no point (9).
  A province code or name now means Canada, and a Canadian city is looked up inside its province (boxes
  in the script). Where the province rules out Canada's only place of that name, the label is taken as
  wrong (River City Dance Festival 2006-10 is Edmonton, AB). Not done for the US: geonames often lacks
  the town in the named state, and West Chester, OH would land in Pennsylvania.
- **Garbled city:** the backup's "Mos?ow" (Shooba Dooba Swing 2021-22) takes the registry's city when it
  fits the pattern; the region garbled the same way is dropped (2).
- **Cities geonames lacks:** another edition of the event in the same city lends its point
  (`coordinates_source` `other_edition`: Americano Dance Camp 2021, "Togliatty"); else another place the
  edition names, through geonames: the venue address's parts without numbers, the region (Korea Westival
  2023, Sinchon -> Seoul) or the registry's city when it's in the same state (Swing Dance Mania 2025,
  West Chester, OH -> Cincinnati) (3).
- **Wrong backup points kept:** a US name geonames has only inside a longer one in the state now matches
  it, so Mountain Magic 2024's "Lake Tahoe" point (near Fernley, NV, 70 km off) is dropped and replaced
  by South Lake Tahoe. For a city geonames lacks, the point is tested against the venue address's place
  names, and dropped when WSDC gave the same point to an edition of the event in a differently named
  place (difflib ratio under 0.8): Sea Dance Fest 2023 (Vityazevo) and 2024 (Volna) shared one point near
  Nalchik. 2024 refills from its address, Taman; 2023 stays blank (2, plus 2023).
- **Trailing commas** in backup cities ("Seodaemun-gu,", "Domodedovo,", "King of Prussia,") (3).
- **Tried and dropped:** testing a point against the region's name moved Bad Hofgastein 2027 to Salzburg
  city, and against the registry's city moved San Diego Dance Festival's Irvine venue to San Diego. Both
  are used only to fill a gap, never to reject a point.
- **Result:** 20 editions change. Against Denis: 2,517 within 50 km, 19 with a point only on his side
  (no city: "Michigan, MI", "Cape Cod", "Crimea", "Queensland", "Sweden": left blank, Todd asked for the 17 only). Regions
  ([219]): 13 editions change, Calgary Dance Stampede 2007-10 and 2019-20 from US West to Canada and the
  Edmonton editions newly placed; Portland Dance Festival 2006 and Sea to Sky 2007 now vote Canada (60%
  and 67% of votes), as their crowds' other events are now placed.

**[223]** 2026-11-24 — **event_editions: `series_created_at`, the day WSDC first entered the event (Todd's request).**
For counting new events by month (WSDC is said to have stopped approving new events on 10 June 2026).
The earliest backup `events.created_at` across the series' WSDC ids, so a rename filed under a new id
(Cologne Connection Swing 406 -> Cologne Calling WCS 410) counts once when `event_series.csv` folds it.
WSDC approves a new event by email; the `events` row is made when the organiser sends the details
(name, dates, venue), months later and by a varying lag (the January 2026 batch was entered before any
details came). All 162 rows dated 2010-11-24 are the database's first load: count new events from 2011.
No events row is dated 2022, so 2022's new events likely sit in 2023. Blank for events outside WSDC and
without the backup (scrape-only runs).
Checking it found two `event_series.csv` rows (from wsdc-data-pipeline's MERGE_EVENT_ID_MAP) whose ids
WSDC has since given to new events: 412 -> 374 folded Swing In Paris (2027) into BaroqueSwing (dropped),
and 406 -> 197 put Cologne Connection Swing under 5280 Westival (now 406 -> 410, its rename Cologne
Calling WCS). 409 -> 342 is right and stays: Global Grand Prix ran in Toulouse under 342, then moved to
Paris under 409 in 2026. The map's other ids (420 up) aren't WSDC ids in the backup and change nothing.
Also added 416 -> 170: WSDC's unnamed August 2026 record now holds the 2019 Russian Open edition (moved
from 170 on 19 Nov), so the series is one. Its 4 placements that looked doubled were our own mix of the
old backup and newer registry pages, not WSDC's -- see [224].

**[224]** 2026-11-24 — **WSDC refiled editions: the scrape's stale copies skipped; Paris Westie Fest joins Paris Swing Classic; readme run order fixed.**
The 2026-11-19 backup refiles two editions under another event id: the 2019 Russian Open (170 -> 416,
the unnamed August 2026 record) and the January 2018 Paris Westie Fest (272 -> Paris Swing Classic, 307).
Registry pages cached before the move still show the old id, so 4 dancers re-scraped on 22 Nov had the
Russian Open under both ids (WSDC's own page shows it once). `wsdc_clean.combine()` now skips a scraped
edition the backup lacks when >= 80% of its results (dancer, role, division, points, place) are in the
backup that month under another id. Edition ids follow WSDC: `wsdc:416:March 2019`, `wsdc:307:January 2018`
(the old ids go to `id_history`). Todd: Paris Westie Fest and Paris Swing Classic are one series --
which `event_series.csv` already had (307 -> 272), so nothing to add.
The cause was the readme's run commands: `wsdc_clean.py` ran with the registry scrape, before
`load_wsdc_clone_backup.py` loaded the new backup. It now runs after it. The same block ran
`calculated_fields.py` before `event_editions.py`, which fails when new editions arrive; now
event_editions -> calculated_fields -> competitions (competitions reads primary_results).

**[225]** 2026-11-24 — **The results forms' competitor lists: every entrant at 2023-26 editions (Todd's request).**
For the new-events analysis, which needs who attended, not only who placed. Each WSDC results form's
"Competitors List - NEW!" sheet names every dancer who entered a WSDC Jack & Jill.
`02_intermediate/extract_competitor_lists.py` reads it from the 512 matched forms that have one (147,365
names; 7 left it empty, 4 Numbers files not read): `results_form_competitors`. Layouts: names only (278),
a header (234: danceconvention's export with WSDC ids, Competitor | WSDC #, First | Last, registration
exports with several Name columns -- the dancer's is the one with most distinct values). Name styles:
full names 446, initials 60 (the "wsdc-surcharge-report" export: "S Troy" with zero-width characters),
first names only 6.
`04_feature/edition_competitors.py` matches each name to the results' identity (printed id when the
registry name agrees; then the edition's own results; aliases; a unique registry name; the results'
name; else `n:<name>`) and adds the results' competitors: `edition_competitors`, one row per edition and
competitor, and `edition_competitor_lists`, the counts per edition. Matched: 97% of names (edition 70,312,
printed id 52,905, initials in the edition 12,240, alias 4,781, ...; unmatched 5,571). Checked where an
edition has full scraped lists and a full-names form (376): 99.9% of its Jack & Jill competitors are on
the form. The lists add 14,875 competitors the results don't have, most at the 91 editions whose results
are WSDC's alone (median 70 known competitors -> about 175).
Tried and dropped: matching an initials name against the whole registry ("S Ganz" -> the one S. Ganz):
where scraped lists were complete, 536 of those matches weren't in the edition's results, so mostly
wrong. Such names stay `n:s_ganz`. First-names-only names stay tied to their edition (`n:alex@<edition>`).
Printed ids are accepted on a married or hyphenated name (Sloane Davidson / Keay, Melissa McRobbie-Toll /
Toll) when the first name or a surname part agrees.
Then, combining the two sources better (Todd: "is there value in coalescing the names?"): ~390 form
names were the same dancer as a results competitor under another spelling, counted twice. Now: garbled
characters repaired when read ("Oâ€™Brien" -> "O’Brien"); `series_initial` (an initials name with no
match in the edition: the one dancer with that initial and surname at the event's other years, 1,590);
`edition_pair` (an unmatched form name and a results competitor the form lacks whose names fit only
each other, 79) and `edition_covered` (an unmatched name fitting several such competitors: already
counted, its row dropped, 129). 17 printed ids against a different results id ("MATTHEW HARRIS" 11962 /
Matt Harris 23691) go to `edition_competitors_review`: one dancer with two WSDC ids, or two dancers --
for Todd, not merged. A bug found on the way: "C Lo" fitted "Charlotte Ridgway" (surname as substring).
Grades: worlddanceregistry's scrape holds only part of the field at some editions (Swingapalooza 2025:
112 of the form's 193 names not in it), so "scraped" isn't "complete". `results_coverage`, the share of
WSDC's own entrant counts the results hold, decides: A (90%+, or scraped with no counts), else the form
makes the list whole (B full names, C initials, D first names), else E. WSDC editions graded A-D: about
a third a year in 2016-19, half in 2022, 120 of 126 in 2023, 148 of 149 in 2024, 170 of 172 in 2025.

**[226]** 2026-11-24 — **Two more series links, found listing the new events (New Event Impact.ipynb).**
HONEY FEST (Ufa) ran its 2023 trial under 328 and its registry years from 2024 under 345; Go West
SwingFest (Perth area) ran under 306 to 2019 (cancelled or on hiatus 2020-23) and came back as 367 in
2024. Each is now one series (`event_series.csv` 328 -> 345, 367 -> 306), so neither counts as a new
event in 2024. Not fixable by series: WSDC filed Global Grand Prix Toulouse's December 2022 trial
(scoringdance:73) under 97, Kansas City's old Grand Prix id, so Toulouse (342) reads as new in
December 2023, a year late. SwingIN Festival (Bonn, 2025) is new to WSDC but ran outside it in 2022-24;
the notebook flags such events (`ran_before_wsdc`).

**[227]** 2026-11-24 — **event_editions: a US point is checked against its own state's places; a blank state taken from the location text.**
Found listing events that moved (New Event Impact.ipynb): MADjam and Swing Fling 2023 had the backup's
city "Washington", no state, and a point near Weirton, WV, 340 km from DC. The point was kept because a
"Washington" anywhere in the US was near it (Washington, PA). Now a US edition whose backup state is
blank takes the state from its own location text when that names the same city ("Washington" with
"DC" in the text: DC), and a US or Canadian edition is checked against same-name places in its state or
province only. Changed: the two 2023 points (now Washington, DC), MADjam 2025 ("Washinton DC") filled,
6 more editions given their state; no other point moved. Calgary Town Open (324) is a real move: WSDC's
listing for the id changed from Ottawa (By-Town Open) to Calgary in 2023 and the 2026 edition was there.
Bug fixed (found in step 4 of New Event Impact.ipynb, as an 87% "retention"): four form file names recur
across year folders (Swing Fiction's 2023 and 2024 forms share one name; also Detonation Dance, Show Me
Showdown, Swingapalooza). Forms were looked up by name alone, so both editions got one file's list. Now
the copy in the edition's year folder is read (else the nearest year's).

**[228]** 2026-11-24 — **danceconvention's dancer home locations kept (`dc_dancer_locations`).**
Todd asked to ingest them, aiming eventually for the dancer table. Every ranking entry on a
danceconvention results page carries `competitorCityAndState` / `competitorCountry` (and the partner's),
as the dancer registered: 238 events, 39,405 (event, name, location) rows, 9,907 names. `dc_clean.py`
now writes them to their own table rather than widening `dc_results`, which is unchanged row for row.
A dancer who hides their name hides their location too (`*******`, about 4,300 entries); hidden names
are left out, including 16 that still showed a location, and entries giving no location are dropped.
Text is kept as given ("Moskva", "Moscow, Moscow"). Next: 04 `dancer_reported_locations` (names to WSDC
ids, cities tidied and placed, each dancer's latest home), then 05 `dancers.reported_home_*` beside the
inferred `home_region`. Personal data: city level only, never filled in for a dancer who hid it, and
kept out of shared exports and the lookup app until Todd decides. Coverage is mostly Russia,
Asia-Pacific, Texas and parts of Europe; other scoring systems carry no hometown. (`dc_results.origin`
is row provenance, not a hometown.)

**[229]** 2026-11-24 — **Dancers' reported hometowns matched and placed (`dancer_reported_locations`).**
Step 2 of [228]. Each name in `dc_dancer_locations` takes the identity the results give it at the same
event: 38,926 reports for 9,641 dancers (99.6% of names; 81 left for review where two WSDC ids or an
`ambiguous:` identity share the name, 61 not in the event's results). Places come from the GeoNames
gazetteer (cities of 500+, CC BY 4.0), downloaded whole by `01_raw/fetch_geonames.py`: no per-place
lookups, so nothing about a dancer leaves the machine. Its alternate names cover spellings and scripts
("Moskva", "Москва"; 11 spellings of Moscow), the state named in the text picks between same-name
places, else the largest; misspellings of towns of 20,000+ match closely ("San Fracisco"). 9,278
dancers have a point; 393 reports give only a state, 609 can't be placed (villages under 500, counties,
"South Korea") and keep their text. A country is changed only when it's Afghanistan (a list's first
entry, left unchosen: "Wellington, AF") or not a code. Found and not done: changing other countries
to fit the city. "Riga" under nine countries is dancers at Riga Summer Swing typing the event's city,
so the country they gave is the better fact, and a disputed place (Simferopol) keeps the country the
dancer gave. Every report is kept, dated, so a dancer's moves show; `dancers` (05) is next: current home
and the full history as JSON (`reported_locations`, with coordinates). Personal data: kept out of shared
outputs until Todd decides.

**[230]** 2026-11-24 — **Reported hometowns on `dancers`, kept private.**
Step 3 of [228]. `dancer_reported_locations.py` also writes `dancer_reported_homes`, one row per dancer,
and `model_input.py` joins it onto `dancers` (05). It can now join several 04 tables to one dataset.
Four columns, as Todd chose (no as-of, since, confirmed or region-match columns): `reported_home_city`,
`reported_home_state`, `reported_home_country` (the latest spell's place) and `reported_locations`, JSON
holding every spell with its point, first and last dates, spellings and each edition's own and partner
entries, so all the reports are there for analysis. 9,641 dancers have one; 130 have more than one
spell, mostly one-off event cities between two spells at home. Private: `catalog.PRIVATE_COLUMNS` lists
them, and `export.py` writes `dancers` without them (tested into a scratch folder, not published), so
the shared Dancers folder and the lookup app don't carry them. To share them later, remove them from
PRIVATE_COLUMNS and document them in `analytical_datasets/dancers/schema.md`.

**[231]** 2026-11-24 — **A dancer's home sub-region is now over all their years, not the latest two.**
Tested against where dancers say they live ([230]): for 8,673 dancers with a reported home and an
inferred one, the sub-region of the mapped series nearest their reported home was the answer. Most
entries in the latest two years (the old rule, [219]) agreed 80.1% of the time; over all years, 81.1%.
Other ways scored no better or barely: editions weighted 1/ln(size) 80.7%, recency-weighted 80.3%, the
geographic middle of their events 79.0%, the most-attended series 77.0%, the first event 70.4%; each
edition weighted by how local its crowd is, over all years, 81.7%, not worth its complexity (Todd: take
the simple all-years rule). The limit is travel, not the method: 7% never competed in their home
sub-region, and the predicted home country matches the reported one 80-81% of the time. Weakest where
neighbours are close (Germany, Netherlands & Switzerland 43%; Canada, UK & Ireland, US Midwest and
Northeast about 50%), strongest in Russia, Australia & New Zealand and US West (89-96%). The sample leans
to danceconvention's events (Russia, Asia-Pacific, Texas). `dancer_regions` keeps `home_*`, `home_share`
and `entries` (was `recent_entries`) over all years, and drops `career_home_*` (now the same thing).
1,713 dancers' homes changed sub-region (314 region). Region Determination.ipynb and Regional
Trends.ipynb read `entries` now; Regional Trends already used a career home of its own.

**[232]** 2026-11-24 — **The results forms' competitor lists count in the regions' votes and homes.**
`regions.py` now reads who was at each edition from `dancer_entries` plus `edition_competitors` ([225]),
dropping first-name-only names (`n:<name>@<edition>`). The lists add 14,313 dancer-editions since 2022
(+8%) across 404 editions, where only finalists were scraped: 12.5 more voters per edition since 2023.
The map keeps to `dancer_entries`; changing its input is a deliberate refresh, for later. Effect: no
2023-26 edition changed sub-region. Because each vote is weighted by its sub-region's share of all
votes, the lists shift weights slightly everywhere: 13 older editions near the 50% line changed how
they were settled (vote or previous edition) but not their sub-region, and 2 changed, both from Canada
to US Northeast: Vermont Swing Dance Championships 2012 and Upstate Dance Challenge 2018 (both US events).
Homes: 252 changed sub-region and 2,420 more dancers have one, but 2,415 of those are name-only dancers
seen only on the forms, who aren't in `dancers` (it holds WSDC's registry plus the results), so
`dancers` gains 5. Agreement with reported homes ([231]): 81.1% to 81.4%. Also: the vote tally and share
are rounded (9 and 6 places) and a tie goes to the sub-region first by name, so a rerun gives the same
answer whatever order DuckDB sums in (checked: two runs identical).

**[233]** 2026-11-24 — **Checking the competitor estimate against the forms' lists; form names matched across nearby events; dancers outside the ladder (Todd's requests).**
From 2023 the lists ([225]) name nearly everyone at nearly every WSDC event, so the overall
`competitor_counts` figure can be counted directly. At first the direct count came out 7-13% above the
estimate. Two things made up the gap, not missing competitors:
- **The lists aren't only ladder Jack & Jill entrants.** They include Masters, Sophisticated and
  Juniors, and many forms list every competitor at the event: where the results hold the field, 1,840
  listed dancers (2023-26, at 251 of 413 such editions) had only a Strictly, routine or similar result
  there. [225]'s "every dancer who entered a WSDC Jack & Jill" is a floor, not the definition.
- **Some dancers were counted twice:** first-name-only forms (430-470 a year in 2023-24), initials not
  linked across events, and name variants.
`edition_competitors.py` now matches what's left after its other rules against dancers competing
within a year of the edition (never one already at it): `nearby_name`, the same surname with a first
name that is the same, a short form (Max / Maximilian), a listed nickname (one a nickname OF the other:
Margaret and Magdalena both being "Maggie" isn't enough) or a spelling variant, middle names ignored;
or the same first name and a near-identical surname (Mowrey / Mowery). `nearby_initial`, for initials
forms: the one dancer with that initial and surname. Tested by hiding each edition's own results:
4,854 right and 17 otherwise for full names (most of the 17 the same dancer under two identities in the
results), 450 right and 1 otherwise for initials. Adds 126 nearby_name and 1,148 nearby_initial matches;
about 325 fewer duplicates a year. Regions ([232]) and the 05 tables rerun on it.
Result, in Competitor Counts.ipynb section 7: the direct count (less dancers outside the ladder and
first-name-only lists) is within 2.5% of the estimate in 2023-26 (+2.5%, +0.4%, +1.7%, -0.2%), above it
by about the duplicates still in it. The estimate stands.
**Still in the results:** about 800 name keys are another spelling of a dancer already there
(342 join a WSDC id: Max Eckel 26964 / "Maximilian Eckel"; about 230 pairs of name keys: Aleksei /
Aleksey Chumak, Greg / Grégoire Marois), some 3,000 rows, and a few registrations are one dancer twice
(Anita Palkovi 24392 / Palkovics 25805). Merging them changes `results` and everything downstream, so
it's for Todd to decide, not done here.
**Outside the ladder** (section 8): dancers with results at WSDC events in the year and no ladder entry,
in Masters, Sophisticated or Juniors only, or only in other competitions (Strictly, routines, pro-am);
a dancer a form lists at an event where the results have nothing for them is left out (competition
unknown). 2025: 1,357 (214 Masters / Sophisticated / Juniors, 1,143 other competitions), about 9% of
all competitors. A floor: Strictly and routine entrants show only at scraped events (154 of 172 in 2025,
77 of 123 in 2023), and non-WSDC events are left out.

**[234]** 2026-11-24 — **Name variants in the results merged: a name key that is another spelling of a dancer joins them (Todd's request).**
[233] found about 800 name keys (`n:<name>`) that are another spelling of a dancer the results already
hold. `normalize_sources.merge_name_variants()`, after the ambiguous names ([159]), folds a key into the
one identity competing within a year of it whose name is `dancer_identity.names_alike()`: the same surname
(or a shared part of a double one) with a first name that is the same, a short form at least two letters
shorter and not its feminine form (Max / Maximilian, Jon / Jonathan; not Daniel / Danielle), a one-letter
variant (5+ letters, not only a different final vowel: Aleksei / Aleksey, not Maria / Marie or Michele /
Michael; 4 letters with a letter added, an accent lost: "pawe" / Paweł), or a listed nickname of the
other (Aaron / Erin and Hannah / Susan, which the list pairs, excluded); or the same first name and a
surname one letter off (Mowrey / Mowery). Guards, each from reading every merge the first rule made:
never two names at the same edition; never a dancer whose main role (80%+ of their rows) is the other one
(Dan / Danielle, Chris / Crystal); never where both give middle names and they differ (Ting Hsuan /
Ting Wei Chang); a WSDC id matched on its registry name only, not names its rows carry (those had Minh
Phan as Hai Phan); team names left alone; never against a `different people` decision. Two name keys
join only when each is the other's only match, the bigger keeping its key. `edition_competitors`'
`nearby_name` ([233]) uses the same rule, now in `dancer_identity.py`; its held-out test: 4,865 right,
16 otherwise (most of those the same dancer under two identities).
Result: 277 name keys join a WSDC id and 169 join another name key (1,287 rows), e.g. "maximilian eckel"
-> Max Eckel 26964, "aleksey chumak" -> aleksei chumak, "greg marois" -> gregoire marois. Rows take method
`name_variant`. Every merge is in `name_variant_merges` (Data Quality Checks) for review; about 10 rest on
a nickname or one letter and could be two people (Lynn / Caroline Martin, Bobby / Bert Martin, Wendy /
Gwen Smith, Jonathan / Nathan Wong, Aubrey / Audrey Rossi): undo any with a `different people` line in
`confirmed_name_changes.csv` (its wscid column takes a name key too). Not merged: a dancer with two WSDC
ids (Anita Palkovi 24392 / Palkovics 25805) -- WSDC's registry, not ours to join.
Pipeline rerun from normalize_sources.py, and competitor_counts with it: name keys 17,038 -> 16,592,
`dancers` 45,469 -> 45,023, rows and WSDC ids unchanged. Competitor Counts' check ([233]) now -1.3% to
+2.6% (2023-26); the estimates moved under 1% (partly newer data since their last run).

**[235]** 2026-11-25 — **The results forms' competitor lists become a dataset, and fill in dancers' attendance (Todd's request).**
The forms' lists ([225]) name people the results can't: everyone knocked out in a round we don't have
(at events whose results are only WSDC's finals) and people who entered only outside the Jack & Jills
([233]). For dancers active in 2023-26, about 7% more events (most in 2023-24, as scraping caught up).
Todd: make the lists a top-level dataset, named **Results Form Competitor Lists**; count a dancer's events
as one number (22, not "18 + 4"); and give the people only a list names a page, since their history rows
keep it from looking empty. Built:
- `results_form_competitor_lists` (05): `edition_competitors`' list rows -- edition, identity, the dancer's
  and the form's name, the printed id, how it was matched, and whether they have a result there. Its own
  export folder, with schema.md and an Examples notebook.
- `event_editions` (05) gains `competitors` (results and list together) and `attendance_grade` (A-E).
- `dancers` (05): `events`, `first_seen_date` and `last_seen_date` count the editions only a list places
  someone at (5,887 dancers); `row_info.identity_methods.competitor_list` says how many. The people a list
  names who have no result anywhere are added (678): a name, events, dates, home region, nothing the
  results would give. Todd preferred `row_info` to a new column: `row_info.name.source` is
  `results_form_competitor_list` (filter it out to count people with a result).
- The lookup app: Events counts both; a list-only event is a muted row in the history ("On the competitor
  list · no placement recorded", "matched by name" where only a name settled it); list-only people have
  pages and come up in search.
Reading the list-only people first turned up matching faults, fixed in `edition_competitors.py`:
- Initials. An unmatched "A Davis" was one `n:a_davis` across every event. Todd wasn't comfortable adding
  initials-only people, and they aren't identifiable: an unmatched initials name is now kept to its
  edition (`n:<name>@<edition>`), like first-names-only, so never a dancer.
- A name two or more registered dancers share was a new person (Kathy Palmer, 16 events, all of them in
  the results as `ambiguous:kathy_palmer`; Ian Cameron, the registry's Ian J and Ian Gray Cameron): now
  `registry_ambiguous`, the results' ambiguous identity -- where 2+ registrations have the name, or the
  results already hold it as ambiguous -- and `in_results` sees the results' ambiguous rows.
- Couples on one line ("Sepp & Heidi") split into two names; square-bracketed country tags ("[HU]")
  dropped before matching; one-word names kept to their edition; teams and division labels caught in
  the lists ("All-European Avalanche", "Country Swing (Leader)", "Jackpot&Jill with") left out.
- A full name outside `nearby_name`'s year: Todd confirmed the list's "Ambre Nogueira" (March 2023) is
  27798, registered as Ambre Hireche Nogueira, whose first result is at the same event two years later.
  New `series_name`: the one dancer at the event's other editions, not this one, whose name fits
  (`names_alike`), as `series_initial` does for initials. 32 names, e.g. Bambi Peeble -> Preble, Felix
  Wager [DE] -> Wagner, Arthur Scott -> Loki Scott (who competes as both), and one Ian Cameron where only
  one of the two competes at that event.
List-only people went from 1,409 to 678; dancers 45,023 -> 45,701 (5,887 with list events counted). Notebooks rerun: New Event Impact and
the board paper (New Event Pause Options.md) moved a point or so, conclusions unchanged; Competitor
Counts' check now -1.6% to +0.6%.

**[236]** 2026-11-25 — **Name keys a WSDC id's own evidence names: spellings merged, the rest queued for Todd (Todd's request).**
Todd: "Arthur Scott" was a separate record, a name key on 40 rows, while the page printed 18322 (Loki
Scott) beside "Arthur Scott" at WSDC event 8 (October 2024) and WSDC's finals link the name to 18322.
Todd confirmed them the same; a `same person` line in `confirmed_name_changes.csv` settles it. Neither
rule caught it: Arthur isn't a spelling of Loki ([234]), and [234] never merges two identities seen at
one event -- these were, because 18322's WSDC-backed finals sat beside the name key's prelims.
The pattern, systematically: a name key whose exact name a WSDC id's own explicit rows carry (its id
printed, or WSDC's record of the result), no other id's rows carrying it, the two never in the same
round. 56 name keys (about 570 rows) before this change, three kinds:
- spellings of the registered name: `merge_wsdc.merge_evidenced_spellings()` folds them in, after WSDC's
  records are matched to rows (that's where most of the evidence comes from, so it can't be in [234]'s
  merge, which runs before). It lets the two share an event, requiring only that they never share a
  round; the name must pass [234]'s rule against the registered name (`names_alike`, middle names not
  differing), main roles agree, no `different people` line. Rows take method `name_variant`.
- other names, very likely the same person (married names: Evgeniya Kilkis / Romanenkova; name changes:
  Arthur / Loki Scott; chosen names: Chung-Kai / Neil Yu) -- and
- the evidence itself wrong, a partner's id on the row (Larry / Rebecca Hammett, Uriel Salazar / Hannah
  Uriel). No rule tells these two apart, so `calculated_fields.append_evidence_name_candidates()` queues
  each in `confirmed_name_changes.csv`, decision blank, with the evidence in its note; Todd's decision
  applies at the next run from `dancer_identity.py`.
Result: 5 spellings folded automatically (Chris Pirkle, Deb Ashcroft, Byron Brunnerie, Lilla Karina Kovacs,
Marion D'Angelo); fewer than the ~15 estimated, because the spelling rule is strict by design ([234]):
Elizabeth / Elli, Evelyn / Evie, Alena / Alyona and the surname-first names (Dmitriyev Artem) don't pass
it, so they're queued with the rest. 44 lines queued for Todd. Arthur Scott's 48 rows are 18322's.
Name keys 16,590 -> 16,585; dancers 45,694. Notebooks rerun; figures quoted in New Event Impact, the board
paper and Competitor Counts unchanged.

**[237]** 2026-11-25 — **Name keys whose events match a WSDC dancer's: spellings folded in on context (Todd's request).**
Todd asked whether matches could come from events that fit: same area, same level, the right years.
[234] folds a spelling only into a dancer competing within a year who is never at the same event; [236]
needs a WSDC id's own explicit rows to carry the exact name. Neither catches Alex / Alexandria Maradey,
whose names sit at the same events in different competitions (a Strictly beside the Jack & Jill).
`calculated_fields.merge_context_spellings()` (after `merge_wsdc`, before the field sizes) folds a name
key into a WSDC dancer when all of these hold: the key's name is a spelling of the registered name
(`names_alike`, middle names not differing); they share an event but never a round; their years are
within 3 of each other; their levels fit (median level within 1 in the same or an adjacent year); their
main area is the same (where most of their events were: the state or province in the US, Canada and
Australia, else the country); their main roles (80%+ of rows) agree where both have one; they never
partnered each other; no `different people` line; and the dancer is the key's only such candidate.
Rows take method `name_variant`.
Tested before building: scored against WSDC ids whose results carry two names (the same person) and
pairs of registrations sharing a surname (different people), the context features separate them well
(cross-validated AUC 0.92), but only among alike names. For a different first name on the same surname
(a family member, a married name) or the same first name on another surname, context doesn't tell same
from different, so those aren't matched and no review queue was added; [236]'s queue covers the
evidence-backed ones. Among alike names, the different-people pairs that passed were one person
registered twice.
Result: 27 name keys folded (e.g. Alex Maradey -> 10595 Alexandria Maradey, Alexander -> 16072 Alex
Robles, Bry -> 27917 Brylee Landers, Vlad -> 21627 Vladyslav Sitalo, Trisha -> 27036 Patricia Ladouceur,
Julia -> 20601 Julia Peixoto Barbosa). All 27 reviewed by hand, events side by side: all the same
dancer. Bethany / Beth Brown's levels look crossed in 2023 (Bethany in Novice prelims, then Beth in
Newcomer), but Bethany's Novice entries were all prelim exits, which doesn't rule out Newcomer; both
follow the same European circuit. Dancers 45,694 -> 45,667.
