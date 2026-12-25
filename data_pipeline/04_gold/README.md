# Gold
- SQL\ : G01 to G06 and G08 (one script per table or view) and G_ALL_gold.sql (all of them in order), G_backup_gold.sql
- export_gold_csv.ps1 : writes the Gold tables and the flattened dataset to CSV
- Gold CSV\ : dim_museum, dim_era, dim_site, dim_ruler, map_reign_to_ruler, ruler_name_variant, fact_artifact (7 tables, 71,689 rows)
The flattened dataset (view gold.v_flat_artifact) is in the folder Flatten Gold Dataset.
