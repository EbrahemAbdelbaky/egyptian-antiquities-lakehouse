/* E07 - CLEAN UP THE OLD COPIES IN BRONZE   */
USE EgyptianLakehouse_v2;
GO
SET NOCOUNT ON;

DECLARE @do_drop BIT =1;          -- 0 = list only,  1 = really drop

DECLARE @old TABLE (old_name SYSNAME, base_name SYSNAME, current_table_exists BIT, row_count BIGINT);

INSERT INTO @old (old_name, base_name, current_table_exists, row_count)
SELECT t.name,
       LEFT(t.name, CHARINDEX(N'_old_', t.name) - 1),
       CASE WHEN OBJECT_ID(N'bronze.' + LEFT(t.name, CHARINDEX(N'_old_', t.name) - 1), N'U') IS NOT NULL THEN 1 ELSE 0 END,
       SUM(CASE WHEN p.index_id IN (0, 1) THEN p.row_count ELSE 0 END)
FROM sys.tables t
JOIN sys.dm_db_partition_stats p ON p.object_id = t.object_id
WHERE t.schema_id = SCHEMA_ID(N'bronze')
  AND t.name LIKE N'%[_]old[_][0-9][0-9][0-9][0-9][0-9][0-9][0-9][0-9][_][0-9][0-9][0-9][0-9][0-9][0-9]'
GROUP BY t.name;

SELECT old_name, base_name, current_table_exists, row_count,
       CASE WHEN current_table_exists = 1 THEN N'will be dropped' ELSE N'KEPT (no current table with this name)' END AS action
FROM @old
ORDER BY base_name, old_name;

IF @do_drop = 1
BEGIN
    DECLARE @n SYSNAME, @sql NVARCHAR(500), @dropped INT = 0;
    DECLARE c CURSOR LOCAL FAST_FORWARD FOR
        SELECT old_name FROM @old WHERE current_table_exists = 1;
    OPEN c;
    FETCH NEXT FROM c INTO @n;
    WHILE @@FETCH_STATUS = 0
    BEGIN
        SET @sql = N'DROP TABLE bronze.' + QUOTENAME(@n);
        EXEC sys.sp_executesql @sql;
        SET @dropped += 1;
        FETCH NEXT FROM c INTO @n;
    END
    CLOSE c; DEALLOCATE c;
    PRINT CONCAT(N'Dropped ', @dropped, N' old table(s).');
END
ELSE
    PRINT N'List only. Nothing was dropped. To drop: set @do_drop = 1 and run again.';
GO

-- What is left in bronze (should be only current tables + load_log)
SELECT t.name AS table_name,
       SUM(CASE WHEN p.index_id IN (0, 1) THEN p.row_count ELSE 0 END) AS row_count
FROM sys.tables t
JOIN sys.dm_db_partition_stats p ON p.object_id = t.object_id
WHERE t.schema_id = SCHEMA_ID(N'bronze')
GROUP BY t.name
ORDER BY t.name;
GO

-- Leftovers of a failed load: this must return 0 rows
SELECT s.name AS schema_name, t.name AS table_name
FROM sys.tables t JOIN sys.schemas s ON s.schema_id = t.schema_id
WHERE s.name = N'stage' OR t.name LIKE N'%[_][_]loading';
GO
