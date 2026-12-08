/* E04 - VALIDATE THE NEW BRONZE  (new query window: Ctrl+N; Ctrl+T for text results; F5; copy ALL and paste here)
   Every block is its own batch: one error does not stop the rest. */
USE EgyptianLakehouse_v2;
GO

-- V0. Rows in each table vs rows kept in the log (check_result must be OK)
WITH last_load AS (
    SELECT source_name, rows_in_file, rows_loaded, status,
           ROW_NUMBER() OVER (PARTITION BY source_name ORDER BY load_id DESC) AS rn
    FROM bronze.load_log
), cnt AS (
    SELECT t.name AS table_name, SUM(p.row_count) AS row_count
    FROM sys.tables t
    JOIN sys.dm_db_partition_stats p ON p.object_id = t.object_id AND p.index_id IN (0, 1)
    WHERE t.schema_id = SCHEMA_ID(N'bronze') AND t.name <> N'load_log'
    GROUP BY t.name
)
SELECT c.table_name, c.row_count AS rows_in_table, l.rows_in_file, l.rows_loaded AS rows_kept_in_log,
       l.status AS last_status,
       CASE WHEN c.row_count = l.rows_loaded THEN N'OK' ELSE N'MISMATCH' END AS check_result
FROM cnt c LEFT JOIN last_load l ON l.source_name = c.table_name AND l.rn = 1
ORDER BY c.table_name;
GO

-- V1. MET. Expected: rows_total 28498 (28159 Egyptian Art + 339 by culture), non_numeric_object_id 0,
--     culture_is_number 0, bad_public_domain_flag 0
SELECT COUNT(*) AS rows_total,
  SUM(CASE WHEN [Department] = N'Egyptian Art' THEN 1 ELSE 0 END)                     AS egyptian_art_dept,
  SUM(CASE WHEN [Department] <> N'Egyptian Art' THEN 1 ELSE 0 END)                    AS kept_by_culture_only,
  SUM(CASE WHEN TRY_CAST([Object ID] AS int) IS NULL THEN 1 ELSE 0 END)               AS non_numeric_object_id,
  SUM(CASE WHEN TRY_CAST([Culture] AS int) IS NOT NULL THEN 1 ELSE 0 END)             AS culture_is_number,
  SUM(CASE WHEN [Is Public Domain] NOT IN (N'True', N'False') THEN 1 ELSE 0 END)      AS bad_public_domain_flag,
  SUM(CASE WHEN [Is Public Domain] = N'True' THEN 1 ELSE 0 END)                       AS public_domain_cc0
FROM bronze.met_objects_raw;
GO

SELECT TOP 10 [Department], COUNT(*) AS n
FROM bronze.met_objects_raw GROUP BY [Department] ORDER BY n DESC;
GO

-- V2. CLEVELAND. Expected rows: 1554
SELECT COUNT(*) AS rows_total,
  SUM(CASE WHEN NULLIF(LTRIM(RTRIM([image_web])), '') IS NOT NULL THEN 1 ELSE 0 END) AS has_image_web,
  SUM(CASE WHEN NULLIF(LTRIM(RTRIM([find_spot])), '') IS NOT NULL THEN 1 ELSE 0 END) AS has_find_spot
FROM bronze.cleveland_objects_raw;
GO

SELECT TOP 10 [share_license_status] AS license, COUNT(*) AS n
FROM bronze.cleveland_objects_raw GROUP BY [share_license_status] ORDER BY n DESC;
GO

-- V3. WIKIDATA. Expected: pharaohs 517 rows, sites 918 rows
SELECT N'pharaohs' AS tbl, COUNT(*) AS rows_total,
  SUM(CASE WHEN [item] LIKE N'http://www.wikidata.org/entity/Q%' THEN 1 ELSE 0 END) AS item_is_wikidata_uri,
  SUM(CASE WHEN [itemDescription] LIKE N'"%' THEN 1 ELSE 0 END) AS description_starts_with_quote
FROM bronze.wikidata_pharaohs_raw;
GO

SELECT N'sites' AS tbl, COUNT(*) AS rows_total,
  SUM(CASE WHEN NULLIF([coordinates], '') IS NOT NULL THEN 1 ELSE 0 END) AS with_coordinates
FROM bronze.wikidata_sites_raw;
GO

-- V4. PLEIADES: how many places fell inside the Egypt box?
SELECT COUNT(*) AS rows_kept,
  SUM(CASE WHEN TRY_CAST([id] AS bigint) IS NOT NULL THEN 1 ELSE 0 END) AS id_is_numeric
FROM bronze.pleiades_places_raw;
GO

-- V5. THE LOAD LOG
SELECT load_id, source_name, rows_in_file, rows_loaded, status, message, filter_rule
FROM bronze.load_log ORDER BY load_id;
GO
