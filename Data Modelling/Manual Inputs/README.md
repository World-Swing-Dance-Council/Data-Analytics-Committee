# Manual Inputs

Files the pipeline reads that people maintain by hand. They're versioned here
with the code, so every change is reviewed and committed like code. Everything
else the pipeline reads is scraped or generated into the data folder
(`DATA_ROOT` in `config.py`).

| File | Read by | What to edit |
|---|---|---|
| `confirmed_name_changes.csv` | `03_primary/crosswalks/dancer_identity.py`, `03_primary/merge/calculated_fields.py` | Decisions on whether a scraped name is a WSDC dancer: fill in `decision` with `same person` or `different people`, and a `note` saying who decided and why (DECISIONS.md [143]/[166]). `calculated_fields.py` appends new name/id pairs worth a decision with `decision` blank -- ids a row's evidence names ([143]) and near-miss aliases the alias rule rejected ([168]) -- review the diff, decide, commit. A blank decision does nothing. |
| `event_series.csv` | `03_primary/editions/event_editions.py` | WSDC event ids that are the same event as another id (legacy, duplicate or renamed ids): `wsdc_event_id`, the `event_series_id` it belongs to, and a `note` on why. Started from Denis Balakin's `MERGE_EVENT_ID_MAP` in wsdc-data-pipeline (commit be79bd5); some are judgement calls (Paris Swing Classic with Paris Westie Fest, Global Grand Prix across its move to Paris) (DECISIONS.md [194]). |
| `subregion_names.csv` | `04_feature/regions.py` | The names of the WCS regions and sub-regions the clustering finds (DECISIONS.md [219]). `level` `subregion`: a place (a US state code, else a country) and the name of the sub-region whose series are mostly there; `level` `region`: a country and its region's name. A group takes the name of its place with the most series. If the review (`Data Quality Checks/04_feature_regions_subregion_map_review.csv`) lists a group no name fits or two groups with one name, add or change a row here. |
| `known_uuids.txt` | `01_raw/wdr_discover.py` | worlddanceregistry event UUIDs the automatic discovery can't find: one per line, with a `#` comment naming the event and where the UUID came from (DECISIONS.md [61]). |

After editing, rerun the pipeline from the stage that reads the file.
