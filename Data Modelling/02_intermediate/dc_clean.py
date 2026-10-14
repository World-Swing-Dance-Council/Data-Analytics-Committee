"""Normalize the danceconvention.net JSON cache into one tidy results CSV.

Reads every cached event under "01_raw/danceconvention"
(written by dc_scrape.py) and writes:

  dc_results.csv         one row per competitor per round
  dc_event_editions.csv  one row per distinct event instance (grouped by
                         the numeric eventId embedded in every source_url)
                         -- same idea as wsdc_event_editions.csv, one level
                         up: this is "every time this event ran," per this
                         platform.

No judge marks are extracted here -- this page never carries them (only a
separate per-round PDF scoresheet does, on a different endpoint), so
judge_marks ships empty for every row rather than partially/incorrectly
filled in. See ../../DECISIONS.md for why that PDF layer was not built.

`callback` (DECISIONS.md [59]) is a plain advanced-or-not flag derived
from the own_round/carried_forward split above -- "Y" if this row was
carried forward (they advanced out of this round), "N" if it's their own
elimination round, blank for the final (no "next round" to advance out
of). Never the real Y/A1/A2/A3/N vocabulary the other three sources get
from actual judge marks -- there are none here to derive it from.

How rounds map to a field, verified by hand on a couple of events:
  - A contest's `rounds` list is ordered LAST round first (final, semi,
    prelims). Each non-final round's `rankings` hold only the competitors
    ELIMINATED in that round, carrying their overall final standing rank.
  - So the field for round k = everyone eliminated at k or later. We emit
    one row per participant per round danced. A competitor's OWN
    elimination round gets their real overall standing rank as `place`
    (genuine site data). Every EARLIER round they also danced (i.e. they
    advanced past it) gets `place=1` instead of that same standing rank
    (DECISIONS.md [51], per Todd's direction) -- the raw data never gives
    a real per-round rank for these rows, only "did they advance," so
    reusing the eventual standing number implied precision this source
    never actually has; everyone who advanced out of a given round is
    equally the best that round could show for them, so they're all tied
    for 1st in THAT round's row, not spread across their final placement.

Every divisionType is captured, not just RANDOM_PARTNER (Jack & Jill) --
per Todd's direction (DECISIONS.md [38]), this page's own OPEN_COUPLE
(Strictly), PROAM_*, RANDOM_COUPLE, PERM_COUPLE, SWITCH_JNJ and TEAM
contests are all real results too; scoping to WCS-pointed J&J happens
downstream (extract_level()/EXCLUSION_TERMS, and ultimately the
"wsdc_pointed_*" competition_bucket values in
03_primary/merge/calculated_fields.py), not here. Each row carries its
contest's own `division_type` (DC's divisionType, verbatim) so that
downstream scoping can key on the platform's structural J&J fact
(RANDOM_PARTNER) rather than on division-name text alone -- the name
alone can't tell "AM Intermediate" (PROAM_JNJ) from a real Intermediate
J&J (DECISIONS.md [73]).

A ranking entry carries `partnerName` whenever its pairing for THAT round
is a stable, meaningful fact -- always true for RANDOM_PARTNER's own final
round (a couple, even though every other round of that format rotates
partners each heat and isn't captured with one), and true for every round
of the fixed-couple formats (OPEN_COUPLE/PERM_COUPLE/RANDOM_COUPLE/...) --
verified against the whole cache: of 1,106 non-RANDOM_PARTNER rounds, only
7 (all Pro-Am) mix partnered and unpartnered entries within one round, so
checking `partnerName` per entry is both correct and safe. An entry newly
introduced AT its own round (round_idx == elim_round_idx) becomes a
"couple" row when partnered, an individual "leaders"/"followers" row
otherwise; an entry merely CARRIED FORWARD into a later (broader) round's
cumulative field is always emitted as an individual row regardless of
partner info -- same rule RANDOM_PARTNER's finalists always followed, now
applied uniformly instead of hardcoded to round_idx == 0 only.

Usage: py dc_clean.py
"""
import csv
import datetime
import html
import json
import os
import re
import sys
from collections import Counter, OrderedDict

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".."))
import config  # noqa: E402

CACHE = config.dest_dir("01_raw", "danceconvention")
DEST = config.dest_dir("02_intermediate", "danceconvention")
OUT = os.path.join(DEST, "dc_results.csv")
REJECTS = os.path.join(DEST, "dc_rejections.csv")
EDITIONS_OUT = os.path.join(DEST, "dc_event_editions.csv")

ROLE_WORD = {"LEADER": "leaders", "FOLLOWER": "followers"}


def parse_date(mdyy):
    try:
        return datetime.datetime.strptime(mdyy, "%m/%d/%y").strftime("%Y-%m-%d")
    except (ValueError, TypeError):
        return None


def norm_division_name(name):
    """'Novice JnJ' -> 'novice jack and jill' (spell out J&J consistently)."""
    s = str(name).lower()
    s = re.sub(r"j\s*[&n]\s*j\b", "jack and jill", s)
    s = re.sub(r"jack\s*&\s*jill", "jack and jill", s)
    return re.sub(r"\s+", " ", s).strip()


def round_labels(n):
    """Labels for a rounds list of length n, ordered final-first."""
    if n == 1:
        return ["final"]
    labels = ["final"] + ["semis", "quarters"][:n - 2] + ["prelims"]
    while len(labels) < n:
        labels.insert(-1, "prelims")
    return labels


def is_redacted(name):
    return bool(re.match(r"^[*\s]+$", str(name)))


def event_name_date(rec):
    arch = rec["archive_row"]
    # the API's own JSON carries HTML-entity-escaped text in the name field
    # ("Swing &amp; Snow") even though it's not markup -- found via a crosswalk
    # miss, confirmed by inspecting the raw field directly
    event_name = html.unescape(str(arch.get("name", "")).strip())
    event_date = parse_date(arch.get("startDate"))
    if event_date and event_date[:4] not in event_name:
        event_name = "%s %s" % (event_name, event_date[:4])
    return event_name, event_date


def process_contest(event_name, event_date, url, contest, rows_out, rej):
    """Emit every row for one contest (any divisionType) -- see module
    docstring for the partner-per-entry / carry-forward-is-always-
    individual rule."""
    cname = contest.get("contestName", "")
    base_div = norm_division_name(cname)
    div_type = contest.get("divisionType", "")
    # "Switch"/"Switchly"/"Switch Roles"/"Switch It Up" contests (DECISIONS.md
    # [48]): leader/follower swaps dynamically within the dance, so DC's own
    # `competitorRole` is meaningless for these -- confirmed live, EVERY
    # ranking row across every round of a real switch contest reads "LEADER",
    # never "FOLLOWER", meaning our own mirror-entry logic below was already
    # fabricating a "FOLLOWER" label from nothing. `role` is set to "switch"
    # for every row of one of these contests instead, individual per person
    # (no couple-merging, since leader/follower isn't a real distinction to
    # pair on here).
    is_switch = "switch" in cname.lower()
    rounds = [r for r in (contest.get("rounds") or []) if r.get("rankings")]
    if not rounds:
        rej[(event_name, cname, "contest has no rankings", url)] += 1
        return
    labels = round_labels(len(rounds))

    standing = []  # (elim_round_idx, role, name, rank, partner_or_None)
    for idx, rnd in enumerate(rounds):
        for rk in rnd["rankings"]:
            role = rk.get("competitorRole")
            name = str(rk.get("competitorName", "")).strip()
            rank = rk.get("rank")
            if rank is None or role not in ROLE_WORD or not name:
                rej[(event_name, cname, "ranking row missing rank/role/name", url)] += 1
                continue
            partner = str(rk.get("partnerName", "")).strip() or None
            standing.append((idx, role, name, rank, partner))
            if partner:
                # mirror entry, same elim round/rank, from the partner's own
                # side -- without this, a partnered entry only ever carries
                # ITS OWN name forward into later (broader) cumulative
                # rounds, silently losing the partner's row there. Verified
                # against the whole cache before shipping: with this mirror,
                # RANDOM_PARTNER's own row count is byte-for-byte identical
                # (63,789) to the pre-generalization algorithm.
                other_role = "FOLLOWER" if role == "LEADER" else "LEADER"
                standing.append((idx, other_role, partner, rank, name))

    for round_idx, label in enumerate(labels):
        own_round = [s for s in standing if s[0] == round_idx]
        carried_forward = [s for s in standing if s[0] < round_idx]

        # Keyed on (elim, rank, frozenset({name, partner})), i.e. couple
        # IDENTITY, not just rank -- a couple's own two mirror entries
        # (one recorded from each partner's side) share this key and the
        # second is correctly skipped, but two DIFFERENT couples who
        # genuinely tie at the same rank have different name-sets and are
        # NOT confused with each other. A previous version of this code
        # deduped on bare `rank`, which silently dropped every couple
        # beyond the first whenever more than one couple tied (verified
        # live: event 6270420 "All American Jack & Jill" prelims has a
        # real 9-couple tie at rank 30 that was collapsing to 1 row).
        # See DECISIONS.md [54].
        # No per-round scores exist here at all (module docstring), so this
        # can never be the real Y/A1/A2/A3/N vocabulary the other three
        # sources' `callback` gets from actual judge marks -- only ever a
        # plain advanced-or-not flag. Blank for the final (round_idx == 0):
        # there's no "next round" to advance out of, same convention the
        # other three sources use for their own finals. DECISIONS.md [59].
        own_callback = "" if round_idx == 0 else "N"
        seen_couples = set()
        for elim, role, name, rank, partner in own_round:
            if is_switch:
                rows_out.append({
                    "event": event_name, "event_date": event_date,
                    "division": base_div, "division_type": div_type, "round": label,
                    "role": "switch", "place": rank, "competitors": name,
                    "callback": own_callback,
                    "judge_marks": "", "source_url": url,
                })
            elif partner:
                couple_key = (elim, rank, frozenset((name, partner)))
                if couple_key in seen_couples:
                    continue
                seen_couples.add(couple_key)
                leader = name if role == "LEADER" else partner
                follower = partner if role == "LEADER" else name
                rows_out.append({
                    "event": event_name, "event_date": event_date,
                    "division": base_div, "division_type": div_type, "round": label, "role": "couple",
                    "place": rank, "competitors": "%s and %s" % (leader, follower),
                    "callback": own_callback,
                    "judge_marks": "", "source_url": url,
                })
            else:
                rows_out.append({
                    "event": event_name, "event_date": event_date,
                    "division": base_div, "division_type": div_type, "round": label,
                    "role": ROLE_WORD[role], "place": rank, "competitors": name,
                    "callback": own_callback,
                    "judge_marks": "", "source_url": url,
                })

        for elim, role, name, rank, partner in carried_forward:
            # `place=1`, not this person's eventual overall standing rank
            # (DECISIONS.md [51]) -- for a round they advanced OUT of, all
            # we actually know is that they advanced; the raw data has no
            # real per-round rank for them here, only for whoever was
            # eliminated in the round itself. Every competitor who advanced
            # past this round is equally tied for 1st in it.
            #
            # Their partner IS known (it's carried over from their own
            # elimination round), so pair them into one "couple" row here
            # too instead of emitting two disconnected individual rows
            # (DECISIONS.md [54]).
            if is_switch:
                rows_out.append({
                    "event": event_name, "event_date": event_date,
                    "division": base_div, "division_type": div_type, "round": label,
                    "role": "switch", "place": 1, "competitors": name,
                    "callback": "Y",
                    "judge_marks": "", "source_url": url,
                })
            elif partner:
                couple_key = (elim, rank, frozenset((name, partner)))
                if couple_key in seen_couples:
                    continue
                seen_couples.add(couple_key)
                leader = name if role == "LEADER" else partner
                follower = partner if role == "LEADER" else name
                rows_out.append({
                    "event": event_name, "event_date": event_date,
                    "division": base_div, "division_type": div_type, "round": label, "role": "couple",
                    "place": 1, "competitors": "%s and %s" % (leader, follower),
                    "callback": "Y",
                    "judge_marks": "", "source_url": url,
                })
            else:
                rows_out.append({
                    "event": event_name, "event_date": event_date,
                    "division": base_div, "division_type": div_type, "round": label,
                    "role": ROLE_WORD[role], "place": 1, "competitors": name,
                    "callback": "Y",
                    "judge_marks": "", "source_url": url,
                })


def main():
    if not os.path.isdir(CACHE):
        raise SystemExit("no cache at %s -- run dc_scrape.py first" % CACHE)
    files = [f for f in os.listdir(CACHE) if re.match(r"^\d+\.json$", f)]
    print("cache files: %d" % len(files))

    rows_out = []
    rej = Counter()
    events_no_date = 0

    for fn in sorted(files, key=lambda s: int(s.split(".")[0])):
        rec = json.load(open(os.path.join(CACHE, fn), encoding="utf-8"))
        url = rec.get("fetched_url", "")
        event_name, event_date = event_name_date(rec)
        if not event_date:
            events_no_date += 1
            rej[(event_name, "-", "unrecoverable event date", url)] += 1
            continue

        results = None
        for d in rec.get("data") or []:
            if isinstance(d, dict) and "renderData" in d and \
                    isinstance(d["renderData"], dict) and d["renderData"].get("results"):
                results = d["renderData"]["results"]
        if not results:
            rej[(event_name, "-", "no results payload on page", url)] += 1
            continue

        for contest in results:
            process_contest(event_name, event_date, url, contest, rows_out, rej)

    os.makedirs(DEST, exist_ok=True)
    with open(REJECTS, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["event", "division", "reason", "source_url", "count"])
        for (ev, div, why, u), c in sorted(rej.items()):
            w.writerow([ev, div, why, u, c])

    fieldnames = ["event", "event_date", "division", "division_type", "round", "role", "place",
                  "competitors", "callback", "judge_marks", "source_url"]
    with open(OUT, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=fieldnames)
        w.writeheader()
        w.writerows(rows_out)

    # one row per distinct event instance (native id = the numeric eventId)
    editions = OrderedDict()
    for r in rows_out:
        m = re.search(r"/eventpage/(\d+)/", r["source_url"])
        native_id = m.group(1) if m else r["source_url"]
        ed = editions.get(native_id)
        if ed is None:
            editions[native_id] = {
                "native_event_id": native_id,
                "event": r["event"],
                "event_date": r["event_date"],
                "n_rows": 1,
                "competitors": {r["competitors"]},
                "divisions": {r["division"]},
                "source_url": r["source_url"],
            }
        else:
            ed["n_rows"] += 1
            ed["competitors"].add(r["competitors"])
            ed["divisions"].add(r["division"])
    editions_out = []
    for ed in editions.values():
        editions_out.append({
            "native_event_id": ed["native_event_id"],
            "event": ed["event"],
            "event_date": ed["event_date"],
            "n_rows": ed["n_rows"],
            "n_competitors": len(ed["competitors"]),
            "divisions": "|".join(sorted(ed["divisions"])),
            "competitor_names": "|".join(sorted(ed["competitors"])),
            "source_url": ed["source_url"],
        })
    with open(EDITIONS_OUT, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=[
            "native_event_id", "event", "event_date", "n_rows",
            "n_competitors", "divisions", "competitor_names", "source_url"])
        w.writeheader()
        w.writerows(editions_out)

    dropped = sum(rej.values())
    print("rows kept: %d, tables rejected: %d, events with no date: %d" % (
        len(rows_out), dropped, events_no_date))
    print("wrote %s" % OUT)
    print("event editions: %d -> %s" % (len(editions_out), EDITIONS_OUT))


if __name__ == "__main__":
    main()
