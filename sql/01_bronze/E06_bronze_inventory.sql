/* E06 - BRONZE INVENTORY  (read-only: it only LOOKS, it changes and deletes nothing)   . */
USE EgyptianLakehouse_v2;
GO

-- 1. Every table in schema bronze: rows, size, and whether it is the current table or an old copy
SELECT t.name AS table_name,
       SUM(CASE WHEN p.index_id IN (0, 1) THEN p.row_count ELSE 0 END)  AS row_count,
       CAST(SUM(p.used_page_count) * 8 / 1024.0 AS DECIMAL(12, 1))      AS size_mb,
       CASE WHEN t.name LIKE N'%[_]old[_]%' THEN N'OLD COPY' ELSE N'current' END AS kind
FROM sys.tables t
JOIN sys.dm_db_partition_stats p ON p.object_id = t.object_id
WHERE t.schema_id = SCHEMA_ID(N'bronze')
GROUP BY t.name
ORDER BY CASE WHEN t.name LIKE N'%[_]old[_]%' THEN 1 ELSE 0 END, t.name;
GO

-- 2. The last load of every source (from the load log)
WITH l AS (
    SELECT source_name, rows_in_file, rows_loaded, status, loaded_at,
           ROW_NUMBER() OVER (PARTITION BY source_name ORDER BY load_id DESC) AS rn
    FROM bronze.load_log
)
SELECT source_name, rows_in_file, rows_loaded, status, loaded_at
FROM l
WHERE rn = 1
ORDER BY source_name;
GO
