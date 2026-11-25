"""
The data catalog: every dataset this pipeline writes from 02_intermediate
onward, where it lives, and the type of every column -- one source of truth,
in the spirit of Kedro's catalog.yml (DECISIONS.md [82]).

Kedro's layer convention, as applied here:
  01_raw           exactly what the source gave us (HTML/JSON/SQL caches) --
                   never typed, never edited.
  02_intermediate  cleaned AND TYPED: every value is cast to its proper type
                   here, once, by save() below. Nothing downstream casts again.
  03_primary       built from typed 02 data: one clean table per thing (a dancer, an event edition,
                   a result, a competition); also saved typed. Where a 05 table extends one, the 03
                   table is named primary_<name> and the 05 table takes the plain name ([219]).
  04_feature       tables derived from 03 for analysis (e.g. level_spells, regions); also saved typed.
  05_model_input   the tables people use: a 03 table with its 04 features joined on, under the plain
                   name (dancers, event_editions, results, competitions); the export copies these ([219]).

Each dataset is written twice: <name>.parquet, the real, typed output every
script reads, and <name>.csv, a plain-text copy for eyeballing only (lists
are pipe-joined, dates ISO, missing values blank). Never read the CSV copy
in code -- it loses the types.

Usage:
    import catalog
    catalog.save("eepro_results", rows)      # list of dicts; cast + validated
    rows = catalog.load("eepro_results")     # list of dicts, typed values
    df = catalog.load_df("competitions")     # pandas DataFrame

save() casts each value to its column's declared type -- "" and None become
null; "12" -> 12; "June 2024" or "2024-06-01" -> date(2024, 6, 1);
"a|b" -> ["a", "b"]; "True" -> True -- and raises, naming the dataset,
column and offending values, if anything can't be cast or a column is
missing or unexpected. A bad value fails the stage that produced it.

Identifiers (wscid, event ids, native ids) are deliberately STRING: they're
labels, not quantities, and several mix numbers with text (identity can be a
wscid, "n:<name>" or "redacted").
"""
import datetime
import os
import re

import pyarrow as pa
import pyarrow.compute as pc
import pyarrow.csv as pacsv
import pyarrow.parquet as pq

import sys
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))  # config.py, at the repo root
import config  # noqa: E402

STR = pa.string()
INT = pa.int64()
FLOAT = pa.float64()
BOOL = pa.bool_()
DATE = pa.date32()
LIST = pa.list_(pa.string())

REJECTIONS = {"event": STR, "division": STR, "reason": STR, "source_url": STR, "count": INT}
EDITIONS_BY_YEAR = {"native_event_id": STR, "event": STR, "event_year": INT, "n_rows": INT,
                    "n_competitors": INT, "divisions": LIST, "competitor_names": LIST, "source_url": STR}
EDITIONS_BY_DATE = {"native_event_id": STR, "event": STR, "event_date": DATE, "n_rows": INT,
                    "n_competitors": INT, "divisions": LIST, "competitor_names": LIST, "source_url": STR}
MERGED_RESULTS = {
    "event_edition_id": STR, "wsdc_event_id": STR, "wsdc_event_date": DATE, "event": STR,
    "raw_division": STR, "division": STR, "wsdc_division": STR, "round": STR, "role": STR,
    "total_competitors": INT,
    "place": STR,  # a number, or WSDC's "F" (finalist, unranked) when that's all that's known -- kept as text by choice
    "wsdc_result": STR, "callback": STR, "points": INT, "identity": STR, "raw_name": STR,
    "scoresheet_place": STR,  # the scraped row's own place, as text ([153]); blank on WSDC-only rows
    "row_info": STR,  # JSON (DECISIONS.md [133]/[145]); see Data Modelling/03_primary/merge/identity_info.py
    "partner_identity": STR, "partner_name": STR, "judge_marks": STR, "source": STR, "source_url": STR,
    "result_from_wsdc": BOOL, "result_from_other_source": BOOL,
    "proam_side": STR,
    "couple_key": STR,  # shared by a couple's two rows (DECISIONS.md [134])
}

# name -> (layer, folder, schema). The file is <layer>/<folder>/<name>.parquet (+ .csv copy).
DATASETS = {
    # ---- 02_intermediate: per-source cleaned results
    "eepro_results": ("02_intermediate", "eepro", {
        "event": STR, "event_year": INT,
        "event_date": DATE,  # the event's start date, from eepro's per-year listing pages
        "division": STR, "place": INT, "competitors": STR,
        "callback": STR, "judge_marks": STR, "source_url": STR,
        "page_competitors": STR}),  # the page's text when a tier label was stripped from it ([138]/[148]), else blank
    "eepro_event_editions": ("02_intermediate", "eepro", {
        "native_event_id": STR, "event": STR, "event_year": INT, "event_date": DATE, "n_rows": INT,
        "n_competitors": INT, "divisions": LIST, "competitor_names": LIST, "source_url": STR}),
    "eepro_rejections": ("02_intermediate", "eepro", REJECTIONS),

    "dc_results": ("02_intermediate", "danceconvention", {
        "event": STR, "event_date": DATE, "division": STR, "division_type": STR, "round": STR, "role": STR,
        "place": INT, "competitors": STR, "callback": STR, "judge_marks": STR, "source_url": STR,
        "proam_amateur": STR,  # couple rows of PROAM_* contests: "leader"/"follower", the amateur's side
        "alt_competitors": STR,  # the round scoresheet's spelling, where it differs ([121]); same form as competitors
        "origin": STR,  # where the row comes from when it isn't simply page and sheet ([148]/[149]); blank when it is
        "bib": INT,                # the round scoresheet's bib (a couple final's: one partner's) ([149])
        "sheet_competitors": STR,  # the scoresheet's name(s), where they differ from the page's ([149])
        "page_place": INT,         # the page's place, where the scoresheet's differs ([149])
        "page_callback": STR,      # the page's callback, where the scoresheet's differs ([149])
        "place_range": STR,        # a final's tie as the scoresheet prints it ("5-6"; place is 5) ([151])
        "place_basis": STR}),      # a prelim/semi place ranked from the scoresheet: "sum" / "score" (vector norm) / "marks" ([164])
    "dc_event_editions": ("02_intermediate", "danceconvention", EDITIONS_BY_DATE),
    # each named dancer's home as danceconvention's results page gives it (one row per event, name and
    # location; hidden names left out) ([228]). Personal data: city level, kept out of shared outputs.
    "dc_dancer_locations": ("02_intermediate", "danceconvention", {
        "native_event_id": STR, "event": STR, "event_date": DATE, "name": STR,
        "city_state": STR,  # as registered: "Moskva", "Moscow, Moscow", "Austin"
        "country": STR,     # ISO 3166 alpha-2 as given ("RU", "US")
        "n_own_entries": INT,      # the dancer's own ranking entries (any round) that gave this location
        "n_partner_entries": INT,  # entries listing them as a partner that gave it (can be stale or misspelled)
        "source_url": STR}),
    "dc_rejections": ("02_intermediate", "danceconvention", REJECTIONS),

    "sd_results": ("02_intermediate", "scoringdance", {
        "event": STR, "event_date": DATE, "division": STR, "place": INT, "competitors": STR,
        "wsdc_ids": LIST,  # positional: [leader id, follower id] for a couple row; a missing side is null
        "callback": STR, "judge_marks": STR, "role": STR, "source_url": STR,
        "role_source": STR}),  # how `role` was inferred when the page doesn't say (DECISIONS.md [145]); blank if it does
    "sd_event_editions": ("02_intermediate", "scoringdance", dict(EDITIONS_BY_DATE, wsdc_ids_seen=LIST)),
    "sd_rejections": ("02_intermediate", "scoringdance", REJECTIONS),

    "wdr_results": ("02_intermediate", "worlddanceregistry", {
        "event": STR, "event_year": INT, "division": STR, "place": INT, "competitors": STR,
        "callback": STR, "judge_marks": STR, "source_url": STR,
        "proam_labelled": BOOL}),  # name columns headed "Am"(/"Pro"): first name is the amateur
    "wdr_event_editions": ("02_intermediate", "worlddanceregistry", EDITIONS_BY_YEAR),
    "wdr_rejections": ("02_intermediate", "worlddanceregistry", {
        "event": STR, "round": STR, "reason": STR, "source_url": STR, "count": INT}),

    "wsdc_dancers": ("02_intermediate", "wsdc_registry", {
        "wscid": STR, "first_name": STR, "last_name": STR, "dominate_role": STR, "non_dominate_role": STR,
        "dominate_required": STR, "dominate_allowed": STR, "dominate_role_highest_level": STR,
        "non_dominate_role_highest_level": STR, "is_pro": BOOL, "recent_year": INT}),
    # danceconvention scoresheet PDFs, parsed (02_intermediate/dc_scores_clean.py, DECISIONS.md [121])
    "dc_score_sections": ("02_intermediate", "danceconvention_scores", {
        "pdf_id": INT, "section_index": INT, "event_id": STR, "contest_id": STR, "contest_name": STR,
        "division_type": STR, "round_id": STR, "round_name": STR, "is_final": BOOL,
        "section_title": STR, "event_name": STR, "score_legend": STR, "judge_count": INT,
        "judges": STR, "n_competitors": INT, "n_pages": INT, "omits_no_marks": BOOL,
        "judge_names_listed": BOOL,  # False: the sheet prints judges' initials only ([122])
        "parse_status": STR, "fail_reason": STR}),
    "dc_score_failures": ("02_intermediate", "danceconvention_scores", {  # review list ([122])
        "pdf_id": INT, "section_index": INT, "event_id": STR, "event_name": STR, "contest_name": STR,
        "round_name": STR, "division_type": STR, "problem": STR, "pdf_url": STR, "results_url": STR}),
    "dc_score_competitors": ("02_intermediate", "danceconvention_scores", {
        "pdf_id": INT, "section_index": INT, "event_id": STR, "round_id": STR, "bib": INT,
        "name": STR,           # finals: "leader|follower"
        "leader_name": STR, "follower_name": STR,
        "sum": STR,            # prelim mark total, as printed
        "result_raw": STR,
        "result": STR,         # finals: the place; prelims: callback / alt / none
        "matrix": STR,         # finals: the relative-placement tally, pipe-joined
        "field_size": INT}),
    "dc_score_marks": ("02_intermediate", "danceconvention_scores", {
        "pdf_id": INT, "section_index": INT, "event_id": STR, "round_id": STR, "bib": INT,
        "judge_initials": STR, "judge_name": STR, "mark_raw": STR, "mark_num": FLOAT}),
    "wsdc_placements": ("02_intermediate", "wsdc_registry", {
        "wscid": STR, "role": STR, "dance_style": STR, "division_abbr": STR, "division_name": STR,
        "event_id": STR, "event_name": STR, "event_location": STR,
        "event_date": DATE,  # WSDC only gives a month ("June 2024") -- stored as the 1st of that month
        "points": INT, "result": STR, "event_url": STR,
        "record_source": STR}),  # backup | scrape: WSDC's MySQL backup, or the public lookup for an edition the
                                 # backup doesn't have yet ([206])
    "wsdc_event_editions": ("02_intermediate", "wsdc_registry", {
        "event_id": STR, "event_name": STR, "event_date": DATE, "event_location": STR, "event_url": STR,
        "n_placements": INT, "divisions_awarded": LIST}),
    "wsdc_source_differences": ("02_intermediate", "wsdc_registry", {  # review list ([206])
        "check": STR,                 # only_in_backup | only_in_scrape | points | result
        "wscid": STR, "role": STR, "division_abbr": STR, "event_id": STR, "event_date": DATE,
        "scrape_value": STR, "backup_value": STR,  # points / result: each source's value
        "event_name": STR,
        "after_backup": BOOL}),       # the event month is newer than the backup's newest
    "wsdc_rejections": ("02_intermediate", "wsdc_registry", {
        "wscid": STR, "dance_style": STR, "reason": STR, "source_url": STR, "count": INT}),

    "scoring_software": ("02_intermediate", "wsdc_results_forms", {
        "filename": STR,              # the form; one per WSDC edition, the latest saved (DECISIONS.md [105])
        "wsdc_event_id": STR,
        "wsdc_event_date": DATE,      # the matched WSDC edition (DECISIONS.md [103])
        "matched_by": STR,            # "finalist ids" or "event name"
        "scoring_software": STR,      # one name per system (DECISIONS.md [100])
        "scoring_software_raw": STR,  # exactly as the form wrote it
        "scoring_software_from": STR}),  # "label", or "form completed by" (DECISIONS.md [101])
    "results_form_officials": ("02_intermediate", "wsdc_results_forms", {  # one row per WSDC edition ([200])
        "filename": STR, "wsdc_event_id": STR, "wsdc_event_date": DATE,
        "chief_judge": STR, "scoreperson": STR,
        "judges": LIST,               # the judging panel, most rounds judged first where the form counts them
        "judge_rounds": LIST}),       # rounds each of `judges` judged (same order); blank where not given
    "results_form_divisions": ("02_intermediate", "wsdc_results_forms", {  # per division held and role ([211])
        "filename": STR, "wsdc_event_id": STR, "wsdc_event_date": DATE,
        "division": STR,              # WSDC's name: Newcomer ... Champions, Masters, Juniors, Sophisticated
        "role": STR,                  # leader | follower
        "entrants": INT,              # the contestants recap's count, else the division tab's
        "entrants_from": STR,         # recap | division tab
        "entrants_tab": INT,          # the division tab's own count, for checking against the recap
        "tier_declared": INT,         # the tier the division tab says the event scored the role in
        "prelims": BOOL, "quarters": BOOL, "semis": BOOL,  # the recap's contest format
        "finals_couples": INT}),
    "scoring_software_unmatched": ("02_intermediate", "wsdc_results_forms", {
        "filename": STR, "event_name": STR, "scoring_software": STR, "reason": STR}),
    "results_form_competitors": ("02_intermediate", "wsdc_results_forms", {  # the forms' Competitors List ([225])
        "filename": STR, "wsdc_event_id": STR, "wsdc_event_date": DATE,
        "layout": STR,                # names only | header
        "name_style": STR,            # the form's: full names | initials | first names only
        "raw_name": STR,              # as the form has it ("Last, First" turned round)
        "wsdc_id_given": STR,         # the WSDC id the form gives beside the name, if any (unchecked)
        "divisions": LIST}),          # the contests the form lists for the dancer, if any

    # ---- 03_primary: crosswalks
    "event_crosswalk": ("03_primary", "crosswalks", {
        "source": STR, "native_event_id": STR, "scraped_event_name": STR,
        "scraped_date": STR,  # mixed precision by source: a full date (YYYY-MM-DD) or just a year
        "matched_wsdc_event_id": STR, "matched_wsdc_event_name": STR, "matched_wsdc_event_date": DATE,
        "match_method": STR, "recall": FLOAT, "confidence": STR, "n_scraped_competitors": INT,
        "n_wsdc_roster": INT, "source_url": STR}),
    "event_crosswalk_unmatched": ("03_primary", "crosswalks", {
        "source": STR, "native_event_id": STR, "scraped_event_name": STR, "scraped_date": STR,
        "n_scraped_competitors": INT, "source_url": STR, "reason": STR}),
    "event_crosswalk_rescued": ("03_primary", "crosswalks", {  # DECISIONS.md [91]
        "source": STR, "native_event_id": STR, "scraped_event_name": STR, "scraped_date": STR,
        "matched_wsdc_event_id": STR, "matched_wsdc_event_name": STR, "matched_wsdc_event_date": DATE,
        "recall": FLOAT, "n_shared": INT, "n_wsdc_roster": INT}),
    "dancer_aliases": ("03_primary", "crosswalks", {
        "scraped_name": STR, "wscid": STR, "method": STR, "n_votes": INT, "evidence": STR}),
    "dancer_aliases_conflicts": ("03_primary", "crosswalks", {  # most contested first
        "scraped_name": STR, "n_votes": INT, "wscid_votes": STR, "evidence": STR,
        "candidate_wscids": LIST,  # most votes first
        "conflict_type": STR,  # see dancer_identity.classify_conflict() (DECISIONS.md [109])
        "likely_duplicate_registration": STR}),  # why it looks like one person twice, else blank (DECISIONS.md [109])
    "identity_votes": ("03_primary", "crosswalks", {  # DECISIONS.md [133]: every identity vote cast
        "scraped_name": STR, "wscid": STR,
        "method": STR,     # scraped_id, placement_triangulation, name_match, loose_end
        "source": STR, "native_id": STR,  # the event the vote came from ("name_match" for plain name matches)
        "note": STR,
        "outcome": STR}),  # kept / outvoted / contested / dropped: <why> (the name check, [127])
    "judge_identity": ("03_primary", "crosswalks", {  # DECISIONS.md [207]: judges' names -> WSDC ids
        "event_edition_id": STR,
        "judge_name": STR,            # as the results form or the scoresheet writes it
        "where_named": STR,           # results form | scoresheet
        "wscid": STR,                 # blank where no id could be settled
        "method": STR,                # how (judge_identity.py); blank with no id
        "n_marks": INT}),             # scoresheet: rows of judge_marks naming this judge at the edition
    "judge_identity_review": ("03_primary", "crosswalks", {  # names left without an id, most first
        "judge_name": STR, "reason": STR,
        "n": INT,                     # marks (scoresheets) or editions (results forms)
        "candidates": LIST}),         # "<wscid> <name>" where several dancers fit
    "wsdc_aliases": ("03_primary", "crosswalks", {  # DECISIONS.md [135]: names a WSDC dancer goes by
        "wscid": STR, "wsdc_name": STR, "alias": STR,
        "relation": STR,       # dancer_identity.name_relation() of the alias to the WSDC name
        "n_events": INT, "n_wsdc_backed": INT, "n_printed": INT,  # independent events; WSDC-slot / printed-id ones
        "first_year": INT, "last_year": INT,  # years the alias appears in scraped results
        "status": STR,         # alias / lost tie-break: <why> / rejected: <why>
        "evidence": STR}),

    # ---- 03_primary: merge
    "normalized_results": ("03_primary", "merge", {
        "event_edition_id": STR, "wsdc_event_id": STR, "wsdc_event_date": DATE, "event": STR,
        "raw_division": STR, "division": STR, "is_recognized": BOOL, "round": STR, "role": STR,
        "total_competitors": INT, "place": INT, "callback": STR, "identity": STR, "raw_name": STR,
        "scoresheet_place": STR,  # the place as the scoring source gives it -- a danceconvention final's tie as printed, "5-6" ([153])
        "row_info": STR,  # JSON: how the row's identity, result, role and round were settled (DECISIONS.md [133]/[145])
        "partner_identity": STR, "partner_name": STR, "judge_marks": STR, "source": STR, "source_url": STR,
        "proam_side": STR,
        "couple_key": STR}),  # shared by the two rows of one couple entry (DECISIONS.md [134])
    "merged_results": ("03_primary", "merge", MERGED_RESULTS),
    "identity_review": ("03_primary", "merge", {  # DECISIONS.md [136]: rows whose identity_info names other ids
        "identity": STR, "competitor_name": STR, "event_edition_id": STR, "event": STR, "event_date": DATE,
        "raw_division": STR, "wsdc_division": STR, "round": STR, "role": STR, "place": STR,
        "method": STR, "basis": STR,  # how identity was chosen (identity_info)
        "alternatives": STR,   # "<id>: <reason> (<detail>); ... | <id>: ..."
        "source": STR, "source_url": STR,
        "identity_rows": INT}),  # rows of this identity in the list -- sorted by it, most first
    # export.py's completeness check ([191]): what the new export would lose against the
    # copy already on the shared Drive. Written only when something would be lost.
    "export_losses": ("analytical_datasets", "competition_results", {
        "check": STR,          # missing_event | missing_pages | fewer_rows | fewer_wsdc_ids
        "source": STR, "year": INT, "event_edition_id": STR, "event_edition_name": STR,
        "event_edition_date": DATE,
        "source_url": STR,     # the (first) missing page
        "detail": STR,         # e.g. "2 of 7 pages"
        "on_drive": INT,       # rows (or ids) in the Drive copy that are missing
        "in_new_export": INT}),
    "merge_conflicts": ("03_primary", "merge", {
        "conflict_type": STR, "event_edition_id": STR, "wsdc_event_id": STR, "event_date": DATE,
        "raw_division": STR, "wsdc_division": STR, "role": STR, "place": INT, "identities": LIST,
        "sources": LIST, "raw_names": LIST, "wsdc_id": STR, "competitor_name": STR, "wsdc_place": INT,
        "other_place": INT, "other_source": STR, "other_source_url": STR}),
    # ---- 03_primary: editions
    # One row per time an event ran or is scheduled to (03_primary/editions/event_editions.py, [194]).
    # Every results row's event_edition_id is here; results takes its name and date from it.
    "primary_event_editions": ("03_primary", "editions", {
        "event_edition_id": STR,      # as in results: wsdc:<event_id>:<Month YYYY>, else <source>:<native id>
        "wsdc_event_id": STR,         # WSDC's event id, as WSDC gives it; blank for events outside WSDC
        "event_series_id": STR,       # one id across an event's legacy/duplicate WSDC ids (Manual Inputs/event_series.csv)
        "wsdc_competitionevent_ids": LIST,  # the edition's row(s) in WSDC's MySQL backup (competitionevents.id)
        "source_event_ids": LIST,     # scraped pages of this edition: "<source>:<native id>"
        "event_edition_name": STR,    # the edition's own name, status notes like "(Unconfirmed)" removed
        "event_series_name": STR,     # the series' name at its latest edition, the same on every edition
        "series_created_at": DATE,    # the day WSDC first entered the series (backup events.created_at); [223]
        "wsdc_event_name": STR,       # WSDC's name for the edition, untouched
        "start_date": DATE, "end_date": DATE,
        "date_source": STR,           # wsdc_backup | scraped_page | wsdc_month
        "date_precision": STR,        # day | month (start_date is then the 1st, end_date blank)
        "city": STR, "state_province": STR, "country": STR,  # US states as 2-letter codes
        "latitude": FLOAT, "longitude": FLOAT,
        "coordinates_source": STR,    # wsdc_backup (checked against geonames) | geonames; blank if none
        "coordinates_precision": STR, # venue (WSDC's point for the edition's own venue) | city; blank if none
        "location_raw": STR,          # WSDC's location text, untouched (the registry's is the event's CURRENT location)
        "location_source": STR,       # wsdc_backup | nearest_edition | event_current
        "metro": STR,                 # the city grouped with neighbours within 40 km, named after the busiest ([202])
        "venue_name": STR,            # where it was held, from the edition's own backup row (about 2016 on)
        "venue_address": STR, "venue_type": STR,  # venue_type: Hotel | Conference Center | Studio | Other
        "venue_url": STR,
        "accommodation_hotel": STR,   # the hotel dancers stay at, where WSDC records one (2024 on)
        "edition_status": STR,        # occurred | scheduled | unconfirmed | cancelled | hiatus | no_results
        "registry_status": STR,       # registry | trial | non_registry | member_activity | not_wsdc; blank if unknown
        "cancelled_covid": BOOL,
        "has_wsdc_results": BOOL,     # WSDC published placements for it
        "scraped_sources": LIST,      # platforms with results for it
        "scoring_software": STR,      # from the WSDC results form ([100])
        "url": STR,
        "chief_judge": STR, "scoreperson": STR,  # from the WSDC results form, 2023 on ([200])
        "judges": LIST,               # the judging panel on the form, most rounds judged first where counted
        "judge_rounds": LIST,         # rounds each of `judges` judged (same order); blank where not given
        "judge_wsdc_ids": LIST,       # each of `judges`' WSDC id (same order); blank where not matched ([207])
        "chief_judge_wsdc_id": STR,
        "row_info": STR}),            # JSON: how dates, names and ids were settled ([194])
    # One row per competition per role at every edition: WSDC divisions and every scraped contest, its
    # rounds joined (03_primary/editions/competitions.py, [211]). How each value was settled: row_info.
    "primary_competitions": ("03_primary", "editions", {
        "event_edition_id": STR, "wsdc_event_id": STR, "event_edition_name": STR, "event_edition_date": DATE,
        "competition_id": STR,        # <event_edition_id>|<competition key>; "#2" on a second contest of one name
        "competition": STR,           # the scraped name without round and role words, else "<division> Jack & Jill"
        "wsdc_division": STR,         # blank for a competition outside WSDC's divisions
        "competition_type": STR,      # Jack & Jill | Strictly | Pro-Am | Routine / Classic / Showcase | Other
        "competition_bucket": STR,    # as in results
        "wsdc_pointed": BOOL,         # WSDC recorded it (placements, a count, or a form)
        "role": STR,                  # leader | follower | switch; a couples contest has both, same counts
        "entrants": INT,              # WSDC's count (backup, else results form), else the page's largest round
        "finalists": INT,             # finals couples: backup, form, the scraped final, else WSDC's placements
        "rounds": LIST,               # e.g. [prelim, semi, final]: the form's contest format, else the scrape's
        "tier": INT,                  # WSDC-pointed only: scored (winner's points), else implied, else declared
        "points_total": INT, "winner_points": INT,  # WSDC's placements in the role
        "source": STR,                # the scraped source; blank for a WSDC record alone
        "source_divisions": LIST,     # the scraped divisions (results.raw_division) joined into it
        "sources": LIST,              # wsdc_backup | results_form | wsdc_registry | the scraped source
        "row_info": STR}),            # JSON: each value's source, and other sources' values where they differ
    # Which competition each results division belongs to: one row per (edition, source, raw division,
    # WSDC division) in primary_results (03_primary/editions/competitions.py, [219]). results and
    # dancer_entries take competition_id from it.
    "competition_divisions": ("03_primary", "editions", {
        "event_edition_id": STR, "source": STR, "raw_division": STR, "wsdc_division": STR,
        "competition_id": STR,
        "matched_by": STR}),          # scraped (its source division) | wsdc (its WSDC division) | fallback (neither)
    "competitions_review": ("03_primary", "editions", {  # where the sources disagree ([211])
        "check": STR, "event_edition_id": STR, "competition": STR, "role": STR,
        "value": STR, "compared_with": STR, "detail": STR}),
    "event_editions_review": ("03_primary", "editions", {  # review list ([194])
        "check": STR, "event_edition_id": STR, "event_edition_name": STR, "start_date": DATE,
        "detail": STR}),
    # ---- 03_primary: dancers
    # One row per person: every identity in results, and every WSDC id in the registry, placements or
    # judge_identity (03_primary/dancers/dancers.py, [218]).
    "primary_dancers": ("03_primary", "dancers", {
        "identity": STR,              # as in results: a WSDC id, n:<name> (name only) or ambiguous:<name>
        "wscid": STR,                 # blank for name-only and ambiguous identities
        "name": STR,                  # WSDC's registered name, else the name their results rows use most
        "other_names": LIST,          # accepted wsdc_aliases, then other spellings in their rows, most used first
        "identity_type": STR,         # wsdc_id | name_only | ambiguous
        "dominant_role": STR,         # leader | follower: WSDC's registry
        "leader_level": STR, "follower_level": STR,  # the registry's highest level in each role (Newcomer ... Champions)
        "required_level": STR, "allowed_level": STR,  # the registry's, for the dominant role
        "is_pro": BOOL,
        "first_wsdc_date": DATE, "last_wsdc_date": DATE,   # first / last WSDC placement (West Coast Swing)
        "first_seen_date": DATE, "last_seen_date": DATE,   # first / last appearance: WSDC's or any scraped round
        "roles": LIST,                # roles competed in (results): leader / follower / switch
        "events": INT,                # event editions competed at (results)
        "events_judged": INT,         # event editions judged (judge_identity)
        "row_info": STR}),            # JSON: where the name came from; results rows by identity method
    "dancers_review": ("03_primary", "dancers", {  # identities worth a look ([218])
        "check": STR, "identity": STR, "name": STR, "detail": STR}),

    # merged_results with competition_bucket added, columns renamed and reordered for readers,
    # `division` dropped (DECISIONS.md [83]); 05's `results` adds competition_id ([219]).
    "primary_results": ("03_primary", "merge", {
        "event_edition_id": STR, "wsdc_event_id": STR,
        "event_edition_date": DATE,  # the event's actual start date where a scraped source has it, else
                                     # the 1st of WSDC's event month; blank when neither exists
        "event_edition_name": STR,   # one name per edition: most scraped rows' name, else WSDC's ([114])
        "raw_division": STR, "wsdc_division": STR, "round": STR, "role": STR, "total_competitors": INT,
        "scoresheet_place": STR,  # the scraped source's place: a danceconvention final's scoresheet (a tie as
                                  # printed, "5-6"), else the results page's -- many prelim/semi places are the
                                  # pipeline's rank; where each comes from: row_info.result.place_source ([155]/[157])
        "wsdc_place": STR,  # WSDC's record of this placing: a number or "F"; blank where WSDC has none ([153])
        "callback": STR, "points": INT,
        "identity": STR, "competitor_name": STR,
        "row_info": STR,  # JSON: identity, result, role, round -- how each was settled ([133]/[145])
        "couple_key": STR,  # shared by a couple's two rows; the partner is the other row with this key ([134]/[157])
        "proam_side": STR,  # Pro-Am only: "amateur"/"pro", blank if unknown (DECISIONS.md [94])
        "judge_marks": STR,
        "judge_wsdc_ids": STR,  # JSON {judge name as in judge_marks: WSDC id}, the judges matched ([207])
        "source": STR, "source_url": STR,
        "result_from_wsdc": BOOL, "result_from_other_source": BOOL, "competition_bucket": STR}),

    # ---- 04_feature: derived for analysis
    # One row per dancer, role and point-ladder level: their time there, from the first pointed
    # result to the first record at any higher level, or censored (04_feature/level_spells.py, [171])
    "level_spells": ("04_feature", "progression", {
        "wscid": STR, "role": STR, "level": STR,  # level: WSDC's abbreviation (NEW/NOV/INT/ADV/ALS/CHMP)
        "first_point_date": DATE,     # the spell's start: the first record with points at the level
        "entered_from": STR,          # the highest level below with a record before the start; blank = started here
        "came_down": BOOL,            # had a record ABOVE the level before the start (moved back down)
        "advanced": BOOL,
        "advanced_to": STR,           # the level of the first record above, on or after the start
        "advanced_date": DATE,
        "censored_at": DATE,          # not advanced: the later of last_seen_wsdc and last_seen_scraped
        "months": INT,                # first_point_date to advanced_date, or to censored_at
        "pointed_results": INT,       # results with points at the level, up to the move up (same month included)
        "points": INT,                # points at the level over the same span
        "points_all_time": INT,       # every point at the level, including after moving up or back down
        "last_result_date": DATE,     # the last record at the level within the span
        "last_seen_wsdc": DATE,       # the dancer's last WSDC record in that role, any division
        "last_seen_scraped": DATE,    # their last scraped round (prelims too) in that role; blank if none
        "rule_period": STR, "rule_allowed": INT, "rule_required": INT, "rule_window_months": INT,
                                      # wsdc_rules.advancement_rule() on first_point_date
        "rule_changed_during": BOOL,  # that rule ended before the spell did
        "data_end": DATE,             # the latest WSDC record month: the data's horizon
        # when the dancer became eligible to move on ([218]); blank for Champions
        "allowed_date": DATE,         # first month their points reached the allowed mark in force
        "allowed_by": STR,            # points | rule_change
        "allowed_mark": INT,
        "allowed_advisory": BOOL,     # the mark was a recommendation (most levels before 2015)
        "required_date": DATE, "required_by": STR}),
    # One row per dancer, role and competition entered at an edition, with the points held at the level
    # going in and whether the rules then let / made them move up (04_feature/dancer_entries.py, [218])
    "dancer_entries": ("04_feature", "progression", {
        "identity": STR, "wscid": STR, "role": STR,
        "event_edition_id": STR, "event_edition_name": STR, "event_edition_date": DATE, "year": INT,
        "competition_id": STR,        # as in competitions; a WSDC record goes with its division's
        "competition": STR, "wsdc_division": STR,
        "level": STR, "level_rank": INT,  # ladder divisions only: NEW ... CHMP, 1 ... 6
        "competition_bucket": STR,
        "furthest_round": STR,        # prelim | quarter | semi | final
        "reached_final": BOOL,
        "final_place": INT,           # the final's place: the scoresheet's, else WSDC's
        "wsdc_place": STR,            # WSDC's record: a number or "F"
        "points": INT,                # WSDC's points (0 if none)
        "in_wsdc": BOOL,              # WSDC recorded it
        "scraped": BOOL,              # a scraped page shows the dancer in it
        "division_scraped": BOOL,     # the competition was scraped in this role at all
        "entrants": INT, "tier": INT, # the competition's, in this role (competitions)
        "division_scraped_complete": BOOL,  # division_fields.scraped_complete
        "points_at_level_before": INT,     # WSDC points at the level from earlier editions (ladder, WSDC ids)
        "points_36_months_before": INT,    # the same within 36 active months (pandemic pause excluded)
        "next_level_points_before": INT,   # WSDC points one level up, earlier
        "rule_period": STR, "rule_allowed": INT, "rule_required": INT, "rule_window_months": INT,
        "rule_advisory": BOOL,        # the mark was a recommendation (before 2015 at most levels)
        "points_counted": INT,        # the window total where the rule has one, else all-time
        "allowed_to_move": BOOL, "required_to_move": BOOL,  # going in; blank for Champions
        "allowed_after_entry": BOOL}),  # the entry's own points reach the allowed mark
    # One row per scraped WSDC-pointed leveled division, per role: entrants, finalists and points
    # (04_feature/division_fields.py, [173])
    "division_fields": ("04_feature", "progression", {
        "event_edition_id": STR, "wsdc_event_id": STR, "event_edition_name": STR, "event_edition_date": DATE,
        "wsdc_division": STR, "role": STR,
        "scraped_rounds": INT,        # rounds of this division we scraped, in this role (0: not scraped)
        "entrants": INT,              # WSDC's count (backup / results form), else the scraped largest round ([213])
        "entrants_wsdc": BOOL,        # the count is WSDC's own
        "entrants_scraped": INT,      # the scraped page's largest round (distinct dancers); blank if not scraped
        "scraped_complete": BOOL,     # scraped, within 2 (or 10%) of WSDC's count: every entrant can be ranked
        "finalists": INT,             # couples in the final: WSDC's count, else the scraped final, else its placements
        "pointed": INT,               # finalists WSDC recorded with points
        "points": INT,                # WSDC's points for the division, in this role
        "winner_points": INT,         # WSDC's points for 1st place
        "tier_wsdc": INT,             # wsdc_rules.tier_from_winner(): the tier WSDC scored it in
        "tier_entrants": INT,         # wsdc_rules.tier_for(entrants): the tier the count implies
        "usable": BOOL,               # WSDC's own count, in WSDC's tier, from 2009
        "table_points": INT}),        # wsdc_rules.division_points(entrants, finalists): the table's total
    # How closely each judge's marks in a round agree with the rest of the panel's: head-to-head
    # agreement, leave one out (04_feature/judge_alignment.py, [210]). One row per judge per panel.
    "judge_alignment": ("04_feature", "judging", {
        "event_edition_id": STR, "source": STR,
        "division": STR,              # results.raw_division: the scoresheet's own division name
        "wsdc_division": STR, "round": STR,
        "panel": STR,                 # leader | follower (a Jack & Jill round), or couple (both partners' rows share marks)
        "judge_name": STR,            # as in results.judge_marks
        "judge_wsdc_id": STR,         # from results.judge_wsdc_ids; blank where not matched ([207])
        "mark_type": STR,             # callback (Y/A1-A3/N) | rank | score
        "judges": INT,                # judges scored in the panel
        "competitors": INT,           # competitors the judge marked (usable marks)
        "pairs": INT,                 # pairs both the judge and the others' consensus put in an order
        "agreed": INT,                # of those, ordered the same way
        "alignment": FLOAT,           # agreed / pairs: 0.5 a coin toss, 1.0 complete agreement
        "panel_alignment": FLOAT,     # the mean alignment of the panel's other judges
        "relative": FLOAT,            # alignment - panel_alignment
        "method_version": STR}),
    # Estimated unique competitors per year in the ladder divisions: overall, by role, by division, and
    # by division and role (04_feature/competitor_counts.py, [193]). Slices overlap, so rows don't add up.
    "competitor_counts": ("04_feature", "participation", {
        "year": INT,
        "breakdown": STR,             # overall | role | division | division_role
        "division": STR,              # Newcomer ... Champions, or "All divisions"
        "role": STR,                  # leader | follower, or "both" (overall and division rows)
        "pointed": INT,               # dancers WSDC recorded with a point in the slice: complete, the floor
        "seen": INT,                  # dancers our scrapes saw in the slice
        "seen_pointed": INT,
        "seen_unpointed": INT,
        "capture_rate": FLOAT,        # seen_pointed / pointed
        "wsdc_entries": INT,          # WSDC's recorded entries in the slice (competitions.entrants, [211]/[212])
        "seen_entries": INT,          # the entries our scrapes saw
        "entry_capture": FLOAT,       # seen_entries / wsdc_entries: the coverage the estimate reads its curve at ([212])
        "event_coverage": FLOAT,      # share of WSDC's event editions with the division we scraped
        "estimate": INT,              # estimated unique competitors (a row exists only when the test passed)
        "entries_per_dancer": FLOAT,  # wsdc_entries / estimate: entries per competitor the estimate implies
        "selection_adjustment_pct": FLOAT,  # the selection-bias correction applied to the estimate, % ([214]); 0 for 2025-26
        "low": INT, "high": INT,      # the test errors' 10th-90th percentile range, floored at pointed + seen_unpointed
        "quality": STR,               # high | medium | low: the share of the slice's pointed dancers we saw
        "test_runs": INT,             # hide-the-data test runs at this year's capture rate
        "test_within_10pct": FLOAT,   # share of them within 10%: published when >= 0.9
        "partial_year": BOOL,         # the current year, still under way
        "data_to": DATE,              # the year's last WSDC event date
        "method_version": STR,
        "built_on": DATE}),
    "competitor_count_tests": ("04_feature", "participation", {
        "check": STR,                 # holdout | full_coverage | consistency
        "division": STR, "role": STR, "year": INT,
        "runs": INT,
        "within_10pct": FLOAT,
        "mean_error_pct": FLOAT, "p10_error_pct": FLOAT, "p90_error_pct": FLOAT, "worst_error_pct": FLOAT,
        "passed": BOOL}),
}

# ---- 04_feature: regions ([219]) -- 04_feature/regions.py
DATASETS.update({
    # One row per WSDC event series: its region and sub-region. Series held in the map's window are
    # grouped by their crowd (the dancers they share); the rest by their place, else the nearest.
    "subregion_map": ("04_feature", "regions", {
        "event_series_id": STR, "series_name": STR,
        "place": STR,                 # where it's held now: US state code, else country
        "country": STR, "latitude": FLOAT, "longitude": FLOAT,
        "region": STR,                # North America | Europe | Asia-Pacific | Russia (names: Manual Inputs/subregion_names.csv)
        "subregion": STR,             # e.g. US Northeast, Canada, Nordic & Baltic
        "placed_by": STR,             # crowd | place | nearest
        "dancers": INT,               # distinct dancers in the map's window (crowd-placed series)
        "map_from": DATE, "map_to": DATE}),
    # One row per WSDC event edition: its sub-region, from its own entrants' other events in the 24
    # months before it (a vote among subregion_map's sub-regions)
    "edition_competitors": ("04_feature", "edition_competitors", {  # the results + the forms' lists ([225])
        "event_edition_id": STR, "identity": STR, "competitor_name": STR,
        "in_results": BOOL,           # any result at the edition
        "in_jj_results": BOOL,        # a WSDC Jack & Jill result (what the form's list covers)
        "in_form_list": BOOL,         # on the results form's Competitors List
        "form_match": STR,            # id_given | edition | edition_close | alias | registry_name | registry_ambiguous | results_name | nearby_name | series_name |
                                      # edition_initial | series_initial | edition_pair | unmatched
        "form_name": STR, "wsdc_id_given": STR}),
    "edition_competitor_lists": ("04_feature", "edition_competitors", {  # one row per edition
        "event_edition_id": STR,
        "form_name_style": STR,       # the form's: full names | initials | first names only; blank: no form list
        "results_coverage": FLOAT,    # share of WSDC's entrant counts the results hold; blank: no counts
        "attendance_grade": STR,      # A results hold the field | B full-names form | C initials | D first names | E neither
        "competitors": INT, "in_results": INT, "in_jj_results": INT,
        "in_form_list": INT, "form_only": INT, "jj_results_not_on_form": INT, "form_unmatched": INT}),
    # every name key merge_name_variants() folded into another identity ([234]), for review: a wrong one
    # is undone in confirmed_name_changes.csv (scraped_name = the name, wscid = merged_into, different people)
    "name_variant_merges": ("03_primary", "merge", {
        "name_key": STR, "names": STR, "merged_into": STR, "merged_into_names": STR, "rows": INT,
        "years": STR, "how": STR}),
    # one row per person on a results form's competitor list at an edition where they have no result
    # ([235]); 05's dancers counts these editions too, and adds the people with no result anywhere
    "dancer_list_events": ("04_feature", "edition_competitors", {
        "identity": STR,
        "name": STR,                  # the name the lists give them most
        "list_events": INT,           # editions only the lists place them at
        "first_list_date": DATE, "last_list_date": DATE}),
    "edition_competitors_review": ("04_feature", "edition_competitors", {  # one dancer, two WSDC ids? ([225])
        "event_edition_id": STR, "form_name": STR, "form_wscid": STR, "results_name": STR, "results_wscid": STR,
        "detail": STR}),
    # where dancers say they live: danceconvention's reported hometowns, one row per dancer, edition and
    # place ([229]). Personal data: city level, kept out of shared outputs.
    "dancer_reported_locations": ("04_feature", "dancer_locations", {
        "identity": STR, "event_edition_id": STR, "event_date": DATE,
        "city": STR, "state": STR, "country": STR,   # GeoNames' name for the place; state/province name; ISO alpha-2
        "latitude": FLOAT, "longitude": FLOAT, "geonames_id": STR,  # the place's point (blank: not placed)
        "place_method": STR,   # region | largest | region_only | close | country_fixed | unplaced
        "name_match": STR,     # page | page_id | page_close
        "reported_city_state": STR, "reported_country": STR,  # as the dancer typed them
        "n_own_entries": INT, "n_partner_entries": INT}),
    # one row per dancer: their latest reported place and every spell as JSON ([230]); joined onto dancers
    "dancer_reported_homes": ("04_feature", "dancer_locations", {
        "identity": STR, "reported_home_city": STR, "reported_home_state": STR, "reported_home_country": STR,
        "reported_locations": STR}),  # JSON list of spells, oldest first
    "dancer_reported_locations_review": ("04_feature", "dancer_locations", {
        "issue": STR, "event": STR, "event_date": DATE, "name": STR, "city_state": STR, "country": STR,
        "candidates": LIST}),
    "event_edition_regions": ("04_feature", "regions", {
        "event_edition_id": STR, "event_series_id": STR, "start_date": DATE, "place": STR,
        "region": STR, "subregion": STR,
        "assigned_by": STR,           # map | vote | previous_edition | place | series
        "vote_subregion": STR,        # the vote's winner, taken or not
        "vote_share": FLOAT,          # its share of the votes
        "voters": INT}),              # entrants with an entry at another series in the 24 months before
    # One row per dancer with entries: their home sub-region
    "dancer_regions": ("04_feature", "regions", {
        "identity": STR,
        "home_region": STR, "home_subregion": STR,  # most entries over all their years ([231])
        "home_share": FLOAT,          # the share of their entries in it
        "entries": INT}),             # their entries (editions) with a sub-region
    "subregion_map_review": ("04_feature", "regions", {
        "check": STR, "event_series_id": STR, "series_name": STR, "detail": STR}),
    # One row per competition per role: who was in the field, on the ladder ([219]) -- 04_feature/competition_eligibility.py
    "competition_eligibility": ("04_feature", "progression", {
        "competition_id": STR, "role": STR,
        "ladder_entrants": INT,       # entrants with a WSDC id on a ladder level below Champions (dancer_entries)
        "entrants_allowed_to_move": INT,   # of them, allowed to move up going in
        "entrants_required_to_move": INT,  # of them, required to move up going in
        "winner_identity": STR,       # 1st in the final (dancer_entries.final_place = 1); blank if none or a tie
        "winner_allowed_to_move": BOOL, "winner_required_to_move": BOOL,
        "winner_points_at_level_before": INT, "winner_points_counted": INT}),
})

# ---- 05_model_input: the tables people use ([219]) -- 05_model_input/model_input.py
DATASETS.update({
    "event_editions": ("05_model_input", "analytical", dict(DATASETS["primary_event_editions"][2], **{
        # event_edition_regions: the WCS region and sub-region; how it was decided is in row_info.subregion.source
        "region": STR, "subregion": STR,
        # edition_competitor_lists ([235]): the whole field, results and the results form's competitor
        # list together, and how complete it is (A-E, [225])
        "competitors": INT, "attendance_grade": STR})),
    "dancers": ("05_model_input", "analytical", dict(DATASETS["primary_dancers"][2], **{
        "home_region": STR, "home_subregion": STR,  # dancer_regions
        "reported_home_city": STR, "reported_home_state": STR, "reported_home_country": STR,
        "reported_locations": STR})),  # dancer_reported_homes ([230]): private, see PRIVATE_COLUMNS
    "results": ("05_model_input", "analytical", dict(DATASETS["primary_results"][2], **{
        "competition_id": STR})),     # competition_divisions
    "competitions": ("05_model_input", "analytical", dict(DATASETS["primary_competitions"][2], **{
        k: v for k, v in DATASETS["competition_eligibility"][2].items() if k not in ("competition_id", "role")})),
    # the names on the WSDC results forms' competitor lists, each matched to a dancer ([235]):
    # edition_competitors' form rows
    "results_form_competitor_lists": ("05_model_input", "analytical", {
        "event_edition_id": STR,
        "identity": STR,              # as in results and dancers; n:<name>@<edition> for a first-name-only form
        "competitor_name": STR,       # the dancer's name (WSDC's registered name, else the form's)
        "form_name": STR,             # the name as the form prints it
        "wsdc_id_given": STR,         # the WSDC id the form prints beside it, if any
        "form_match": STR,            # how the name was matched (edition_competitors.form_match)
        "in_results": BOOL,           # they have a result at this edition
        "in_jj_results": BOOL}),      # ... a WSDC Jack & Jill result
})


# Columns kept out of everything shared (the export to the shared drive, and so the lookup app it
# carries): personal data Todd hasn't decided to share ([230])
PRIVATE_COLUMNS = {
    "dancers": ["reported_home_city", "reported_home_state", "reported_home_country", "reported_locations"],
}


def schema(name):
    return DATASETS[name][2]


# Data quality outputs -- rejections, unmatched lists, conflicts -- all live in
# one folder for review instead of beside their stage's data, each named with
# its provenance: <layer>_<folder>_<name>, e.g.
# "Data Quality Checks/03_primary_merge_merge_conflicts.csv" (Todd's request).
REVIEW_DIR = "Data Quality Checks"
REVIEW_DATASETS = {
    "eepro_rejections", "dc_rejections", "sd_rejections", "wdr_rejections", "wsdc_rejections",
    "scoring_software_unmatched", "event_crosswalk_unmatched", "dancer_aliases_conflicts",
    "merge_conflicts", "dc_score_failures", "identity_review", "wsdc_aliases",
    "export_losses", "event_editions_review", "competitions_review", "wsdc_source_differences", "judge_identity_review",
    "dancers_review", "subregion_map_review", "edition_competitors_review", "dancer_reported_locations_review",
    "name_variant_merges",
}


def path(name, fmt=None):
    """Full path to a dataset's file (fmt "parquet" or "csv"; by default the dataset's own
    format -- CSV for the review datasets, which are written as CSV only), creating its folder."""
    layer, folder, _ = DATASETS[name]
    fmt = fmt or ("csv" if name in REVIEW_DATASETS else "parquet")
    if name in REVIEW_DATASETS:
        return os.path.join(config.dest_dir(REVIEW_DIR), "%s_%s_%s.%s" % (layer, folder, name, fmt))
    return os.path.join(config.dest_dir(layer, folder), "%s.%s" % (name, fmt))


def exists(name):
    return os.path.exists(path(name))


# ------------------------------------------------------------------ casting
_INT_RE = re.compile(r"^-?\d+(\.0+)?$")
_MONTH_YEAR_RE = re.compile(r"^([A-Za-z]+) (\d{4})$")


def _is_blank(v):
    return v is None or (isinstance(v, str) and v.strip() == "")


def _to_int(v):
    if isinstance(v, bool):
        raise ValueError
    if isinstance(v, int):
        return v
    if isinstance(v, float) and v.is_integer():
        return int(v)
    if isinstance(v, str) and _INT_RE.match(v.strip()):
        return int(float(v.strip()))
    raise ValueError


def _to_float(v):
    if isinstance(v, bool):
        raise ValueError
    return float(v)


def _to_bool(v):
    if isinstance(v, bool):
        return v
    s = str(v).strip().lower()
    if s in ("true", "1", "yes"):
        return True
    if s in ("false", "0", "no"):
        return False
    raise ValueError


def _to_date(v):
    if isinstance(v, datetime.datetime):
        return v.date()
    if isinstance(v, datetime.date):
        return v
    s = str(v).strip()
    m = _MONTH_YEAR_RE.match(s)
    if m:
        return datetime.datetime.strptime("1 %s %s" % m.groups(), "%d %B %Y").date()
    return datetime.date.fromisoformat(s[:10])


def _to_list(v):
    items = v.split("|") if isinstance(v, str) else list(v)
    return [None if _is_blank(x) else str(x) for x in items]


_CASTS = {STR: str, INT: _to_int, FLOAT: _to_float, BOOL: _to_bool, DATE: _to_date, LIST: _to_list}


def _fast_array(typ, values):
    """Fast path: hand the whole column to pyarrow when its values already have the right Python
    type (the usual case from 03_primary on). Returns None when that fails -- e.g. text that still
    needs casting -- so the caller falls back to casting value by value."""
    if typ == LIST:
        return None
    try:
        arr = pa.array(values, type=typ)
    except (pa.ArrowInvalid, pa.ArrowTypeError, TypeError, ValueError, OverflowError):
        return None
    if typ == STR:  # blank or whitespace-only text is null, same as the slow path
        blank = pc.equal(pc.utf8_trim_whitespace(arr), "")
        arr = pc.if_else(pc.fill_null(blank, False), pa.scalar(None, type=STR), arr)
    return arr


def _cast_column(name, col, typ, values):
    fast = _fast_array(typ, values)
    if fast is not None:
        return fast
    cast = _CASTS[typ]
    out, bad = [], []
    for i, v in enumerate(values):
        if typ == LIST and (v is None or (isinstance(v, str) and v == "")):
            out.append([])
            continue
        if _is_blank(v):
            out.append(None)
            continue
        try:
            out.append(cast(v))
        except (ValueError, TypeError):
            bad.append((i, v))
            out.append(None)
    if bad:
        raise ValueError("%s.%s: %d value(s) can't be cast to %s, e.g. %s"
                         % (name, col, len(bad), typ, ", ".join("row %d: %r" % b for b in bad[:5])))
    return out


# ------------------------------------------------------------------ save / load
def to_table(name, rows):
    """Cast a list of dicts to the dataset's declared schema, as a pyarrow Table. Raises on any
    missing/unexpected column or uncastable value."""
    sch = schema(name)
    cols = list(sch)
    if rows:
        seen = set().union(*(r.keys() for r in rows))
        missing, extra = [c for c in cols if c not in seen], sorted(seen - set(cols))
        if missing or extra:
            raise ValueError("%s: missing columns %s, unexpected columns %s" % (name, missing, extra))
    arrays = []
    for c in cols:
        cast = _cast_column(name, c, sch[c], [r.get(c) for r in rows])
        arrays.append(cast if isinstance(cast, pa.Array) else pa.array(cast, type=sch[c]))
    return pa.Table.from_arrays(arrays, schema=pa.schema([(c, sch[c]) for c in cols]))


def _csv_copy(table):
    """The table with list columns pipe-joined (a missing item left blank), for the CSV copy --
    CSV has no list type. Dates are written ISO and nulls blank by pyarrow itself."""
    cols = []
    for field, col in zip(table.schema, table.columns):
        if field.type == LIST:
            col = pa.array([None if v is None else "|".join("" if x is None else x for x in v)
                            for v in col.to_pylist()], type=STR)
        cols.append(col)
    return pa.Table.from_arrays(cols, names=table.column_names)


def save(name, rows):
    """Cast, validate and write a dataset: <name>.parquet (typed) plus a <name>.csv copy for reading.
    A review dataset (REVIEW_DATASETS) is written as the CSV only -- it's for reading, and load()
    re-casts it (Todd's call, DECISIONS.md [113])."""
    table = to_table(name, rows)
    if name not in REVIEW_DATASETS:
        pq.write_table(table, path(name, "parquet"))
    pacsv.write_csv(_csv_copy(table), path(name, "csv"))
    return path(name)


def _read(name):
    """The dataset as a typed pyarrow Table -- from its parquet, or for a review dataset from its
    CSV, read as text and cast to the declared schema (list columns split back on "|")."""
    if name not in REVIEW_DATASETS:
        return pq.read_table(path(name))
    sch = schema(name)
    text = pacsv.read_csv(path(name), convert_options=pacsv.ConvertOptions(
        column_types={c: pa.string() for c in sch}, strings_can_be_null=True)).to_pylist()
    for r in text:
        for c, typ in sch.items():
            if typ == LIST and r.get(c) is not None:
                r[c] = [x or None for x in r[c].split("|")]
    return to_table(name, text)


def load(name):
    """A dataset as a list of dicts with typed values (int, float, bool, datetime.date, list, None)."""
    if not exists(name):
        print("  missing %s -- skipping" % path(name), flush=True)
        return []
    return _read(name).to_pylist()


def load_df(name):
    """A dataset as a pandas DataFrame."""
    return _read(name).to_pandas()
