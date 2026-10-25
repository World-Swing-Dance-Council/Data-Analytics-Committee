"""row_info: how a row's identity, result, role and round were settled
(DECISIONS.md [133]/[145]). One JSON object per row:

    {"identity": {...},   # always -- described below
     "result": {...},     # when the place, points or field size came from WSDC
                          # or disagrees with it: wsdc_place, place_source,
                          # page_place, total_competitors_source, page_count;
                          # danceconvention's page_place / page_callback where
                          # the round's scoresheet differs ([149])
     "role": {...},       # when the role was inferred, not read off the page
     "round": {...}}      # when the round was inferred, not read off the page

Sections other than identity appear only when something was inferred or
overridden; each has a "method" and usually a "detail". The identity section
(first kept as its own column, identity_info, [133]) is:

A row keeps ONE identity -- what totals, points and histories use -- and
identity_info records the rest instead of dropping it: data entry errors
(a mistyped printed id, a couple listed the wrong way round, a dancer under a
married name) make some evidence disagree, and a lookup should be able to
show a dancer every row that might be theirs. Stored as JSON text:

    {"method": "placement_triangulation",   # how `identity` was chosen
     "basis": "inferred",                    # explicit_wsdc | explicit_page | inferred | none
     "detail": "3 votes",
     "alternatives": [{"wscid": "20361",
                       "reasons": [{"reason": "wsdc_record_same_slot",
                                    "detail": "WSDC: Helene Horowitz, follower F"}]}]}

One entry per alternative id, with every reason the evidence gives for it.

`method`: ambiguous (the name belongs to 2+ registered WSDC dancers and nothing
tells which; identity `ambiguous:<name>`, the candidates its alternatives, [159]),
wsdc_record (WSDC's own placement: a WSDC-only row, or [134] a
WSDC record merged into the page's row in the same final slot), printed_id
(the id the page printed on this row), wsdc_placing (a contested name's row
taking the one WSDC dancer in its final placing, [111]), same_competition (an
earlier round's row of a name WSDC's record settles in that competition's final,
[165]), hidden_finalist
([120]), loose_end ([129]), or the dancer_aliases method the row's name
resolved by (scraped_id, placement_triangulation, name_match, supermajority,
name_verified, loose_end, spelling_variant, confirmed -- Todd confirmed the name
is this dancer, [162]); unresolved / hidden_name when there's no wscid.

`basis`: explicit_wsdc -- WSDC's own record of this result names this id
(a WSDC-only row, or a scraped row that took its WSDC placement);
explicit_page -- the page printed this id on this row; inferred -- resolved
from the name and other events; none -- no wscid.

`reason` (alternatives): printed_id_differs, printed_id_contradicted
(WSDC's placings at this event contradict the printed id, [96]) -- their detail
names whose id the page printed and why the row shows another or none ([163]),
name_check_dropped (a vote [127]'s name check dropped -- detail says why),
outvoted (a minority vote at this event), contested_name (one of a contested
name's candidates, [109]), wsdc_record_same_slot (WSDC records someone else
unmatched in this final placing), scraped_row_same_slot (on a WSDC-only row:
the page's row in that placing), loose_end_skipped ([129]'s rule saw the
pair but didn't merge -- detail says why), page_resolved_id (on a row WSDC's
record was merged into, [134]: the id the page's name had resolved to),
spelling_variant (the name is one letter from this dancer's registered name
but [140]'s guards held it back -- detail says why), page_name_differs (the
page named someone else in this slot; its scoresheet's dancer, backed by the
contest's earlier sheets or WSDC, was taken instead, [141]).
"""
import json
import re

# identity values ([159]): a WSDC id (digits), "n:<name>" (no WSDC dancer has the
# name), "ambiguous:<name>" (2+ WSDC dancers do -- it isn't known which), "redacted"
UNRESOLVED_PREFIXES = ("n:", "ambiguous:")


def is_wscid(identity):
    """A real WSDC id -- not n:, ambiguous: or redacted."""
    return bool(identity) and str(identity).isdigit()


def unresolved(identity):
    """n:<name> or ambiguous:<name> -- a name not settled to one WSDC dancer."""
    return str(identity or "").startswith(UNRESOLVED_PREFIXES)

REASONS = ("printed_id_differs", "printed_id_contradicted", "name_check_dropped", "outvoted",
           "contested_name", "wsdc_record_same_slot", "scraped_row_same_slot", "loose_end_skipped",
           "page_resolved_id", "spelling_variant", "page_name_differs")


def new(method, basis, detail=""):
    info = {"method": method, "basis": basis}
    if detail:
        info["detail"] = detail
    return info


def add_alternative(info, wscid, reason, detail="", identity=None):
    """Adds a reason for an alternative id, unless the id is the row's own
    identity or already has that reason."""
    assert reason in REASONS, reason
    if not wscid or wscid == identity:
        return
    alts = info.setdefault("alternatives", [])
    alt = next((a for a in alts if a["wscid"] == wscid), None)
    if alt is None:
        alt = {"wscid": wscid, "reasons": []}
        alts.append(alt)
    if any(x["reason"] == reason for x in alt["reasons"]):
        return
    alt["reasons"].append({"reason": reason, "detail": detail} if detail else {"reason": reason})


def printed_id_note(printed, identity, names, holder=None, wsdc_confirms=False):
    """The detail of a printed_id_contradicted / printed_id_differs alternative
    ([163]): the id the page printed, whose it is, and why the row shows another
    id or none. `names`: wscid -> WSDC's name for them; `holder`: the WSDC dancer
    WSDC's record of the event places where the page has this one."""
    def who(w):
        return "%s (%s)" % (w, names[w]) if names.get(w) else "%s, which isn't in WSDC's registry," % w
    page = "The page printed WSDC id %s" % who(printed)
    if holder:
        return ("%s for this dancer. WSDC's record of this event places %s here, and doesn't place %s here, "
                "so the page's id is wrong." % (page, who(holder), printed)).replace(",,", ",").replace(",.", ".")
    if wsdc_confirms:
        text = "%s. WSDC's own record of this result names %s, which is used." % (page, who(identity))
    elif not is_wscid(identity):
        text = ("%s so the id wasn't used." % page if not names.get(printed) else
                "%s, but the name on the page isn't that dancer's, so the id wasn't used." % page)
    elif not names.get(printed):  # an id no one holds -- a typo, not a doubt
        text = ("%s so it can't be this dancer's. The row uses %s, matched from this name across other events."
                % (page, who(identity)))
    else:
        text = ("%s. The row uses %s, matched from this name across other events. "
                "Nothing at this event settles which is right." % (page, who(identity)))
    return text.replace(",,", ",").replace(",.", ".")


def carry_alternatives(old, new_info, identity):
    """Copies `old`'s alternatives onto `new_info` (dropping any that are now
    the identity)."""
    for alt in old.get("alternatives", ()):
        for x in alt["reasons"]:
            add_alternative(new_info, alt["wscid"], x["reason"], x.get("detail", ""), identity)


def section(row, name, **fields):
    """Sets fields in one row_info section of a row dict (row["row_info"]),
    creating it; returns the section."""
    sec = row["row_info"].setdefault(name, {})
    sec.update({k: v for k, v in fields.items() if v is not None and v != ""})
    return sec


def loads(text):
    return json.loads(text) if text else {}


# a DECISIONS.md reference in a note -- " ([129])", " ([43]/[44])" -- is for the code's
# readers; the notes the data carries read without them ([160])
_REF = re.compile(r"\s*\(\[\d+\](?:[/-]\[\d+\])*\)")


def _plain(v):
    if isinstance(v, str):
        return _REF.sub("", v)
    if isinstance(v, dict):
        return {k: _plain(x) for k, x in v.items()}
    if isinstance(v, list):
        return [_plain(x) for x in v]
    return v


def dumps(info):
    return json.dumps(_plain(info), ensure_ascii=False, separators=(",", ":")) if info else ""
