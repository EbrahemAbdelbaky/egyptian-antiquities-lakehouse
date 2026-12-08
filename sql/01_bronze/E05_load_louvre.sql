/* E05 - LOAD THE LOUVRE FILE INTO BRONZE      (database: EgyptianLakehouse_v2)
   File: D:\data\bronze\louvre_objects.csv   (made by Merge-LouvreExports.ps1)
   Egypt rule: Collection = Département des Antiquités égyptiennes (the filter below uses a LIKE pattern
   so that accents cannot cause trouble). Values are not changed.
   HOW TO RUN: new query window (Ctrl+N), choose database EgyptianLakehouse_v2, paste, Ctrl+T, F5,
               then Ctrl+A / Ctrl+C and paste the output to me. */
USE EgyptianLakehouse_v2;
GO

DECLARE @rin BIGINT, @rk BIGINT;
EXEC bronze.usp_load_csv_filtered
     @file_path    = N'D:\data\bronze\louvre_objects.csv',
     @table_name   = N'louvre_objects_raw',
     @where_clause = N'[Collection] LIKE N''%Antiquit%gyptiennes%''',
     @max_errors   = 0,
     @rows_in_file = @rin OUTPUT,
     @rows_kept    = @rk  OUTPUT;
SELECT N'L0_loader' AS label, @rin AS rows_in_file, @rk AS rows_kept;
GO

-- L1. The load log (last row must say SUCCESS)
SELECT TOP 3 source_name, rows_in_file, rows_loaded, status, message, loaded_at
FROM bronze.load_log
WHERE source_name = N'louvre_objects_raw'
ORDER BY load_id DESC;
GO

-- L2. Column names (must be the 9 Louvre columns, in this order)
SELECT c.column_id, c.name AS column_name
FROM sys.columns c
WHERE c.object_id = OBJECT_ID(N'bronze.louvre_objects_raw')
ORDER BY c.column_id;
GO

-- L3. Alignment: every ARK must look like cl0..., no duplicates, how many have a place
SELECT N'L3_alignment' AS label,
    COUNT(*)                                                                   AS rows_total,
    COUNT(DISTINCT [ARK])                                                      AS distinct_ark,
    SUM(CASE WHEN [ARK] NOT LIKE N'cl0%' THEN 1 ELSE 0 END)                    AS ark_not_cl0,
    SUM(CASE WHEN NULLIF(LTRIM(RTRIM([Geographic references / Places])), N'') IS NOT NULL THEN 1 ELSE 0 END) AS has_place,
    SUM(CASE WHEN NULLIF(LTRIM(RTRIM([Date])), N'') IS NOT NULL THEN 1 ELSE 0 END)                           AS has_date
FROM bronze.louvre_objects_raw;
GO

-- L4. Five rows to eyeball
SELECT TOP 5 [ARK], [Object name/Title], [Date], [Inventory number], [Geographic references / Places], [Location]
FROM bronze.louvre_objects_raw
ORDER BY [ARK];
GO
