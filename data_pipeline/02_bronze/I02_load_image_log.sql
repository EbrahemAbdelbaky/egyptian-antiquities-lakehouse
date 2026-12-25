/* I02 - LOAD THE DOWNLOAD LOG INTO BRONZE  . */
USE EgyptianLakehouse_v2;
GO

EXEC bronze.usp_load_csv_filtered
     @file_path  = N'D:\data\bronze\image_log.csv',
     @table_name = N'image_files_raw',
     @where_clause = N'1 = 1';
GO

-- How did the downloads go? (Ctrl+T for text results, then copy all and paste it to me)
SELECT [museum], [status], COUNT(*) AS n,
       CAST(SUM(TRY_CAST([bytes] AS bigint)) / 1048576.0 AS decimal(12,1)) AS total_mb
FROM bronze.image_files_raw
GROUP BY [museum], [status]
ORDER BY [museum], [status];
GO

-- Errors, if any (first 20)
SELECT TOP 20 [museum], [object_key], [detail]
FROM bronze.image_files_raw
WHERE [status] = N'error';
GO
