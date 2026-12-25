# EDA of the Gold layer

Code: `eda.py` (reads `gold_flat_artifact.csv`; run `python eda.py <folder with the CSV file> <output folder>`).
Every number below is printed by the code and is in `eda_numbers.txt`; the tables are in `EDA_tables.xlsx`; the charts are the `eda_*.png` files.

## Findings
- The flat file has 69,250 objects: Met 28,159, Louvre 39,710, Cleveland 1,381. There are no duplicate rows and no duplicate keys.
- A site is recorded for 33,128 objects (47.8%): Met 67.6%, Louvre 35.4%, Cleveland 0.4%.
- The mean documentation score is 0.73 for the Met, 0.64 for the Louvre and 0.50 for Cleveland (0.675 over all objects).
- 138 objects have a begin year later than the end year (reversed years).
- Largest periods: New Kingdom 21,427, Late Period 10,057, Undated 8,593, Middle Kingdom 7,562, Roman Period 7,077.
- Met objects: 28,159, of which 19,047 have a recorded site and 9,112 do not.

## Files
- `eda_site_and_score_by_museum.png`, `eda_objects_per_period.png`, `eda_fields_by_museum.png`: charts
- `EDA_tables.xlsx`, `eda_numbers.txt`: tables and the printed numbers
