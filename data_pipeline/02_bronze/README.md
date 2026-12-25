# Bronze
SQL scripts that create the database and the Bronze layer (E00 to E08, I01, I02) and load the raw files from the Raw Datasets folder.
To export the Bronze tables as CSV: `powershell -ExecutionPolicy Bypass -File .\export_layer_csv.ps1` (creates csv_export\ with one CSV per table and manifest.csv).
