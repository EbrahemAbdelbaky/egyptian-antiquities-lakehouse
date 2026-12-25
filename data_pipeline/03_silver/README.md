# Silver
SQL scripts of the Silver layer: S_ALL_silver.sql (all steps), S2_link_diagnostics.sql, S3_louvre_ruler_link.sql, S_backup_silver.sql.
csv_export\ holds the 7 main Silver tables as CSV, with manifest.csv: artifact_unified (69,762 rows), met_objects, louvre_objects, cleveland_objects, wikidata_rulers, wikidata_sites, pleiades_places. The small correction (fix) tables that S_ALL_silver.sql builds are not exported.
To export again: `powershell -ExecutionPolicy Bypass -File .\export_layer_csv.ps1 -Only artifact_unified,met_objects,louvre_objects,cleveland_objects,wikidata_rulers,wikidata_sites,pleiades_places` (without -Only it exports every Silver table).
