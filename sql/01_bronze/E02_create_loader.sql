/* E02 - THE LOADER WITH THE EGYPT FILTER  (run once; safe to run again)
   bronze.usp_load_csv_filtered does, for one CSV file:
     1. checks SQL Server can see the file
     2. reads the FIRST LINE (column names) and builds a stage table with the same names, same order
     3. BULK INSERT ... FORMAT = 'CSV' into the stage table, MAXERRORS = 0 (any bad row stops the load)
     4. copies ONLY the rows that match @where_clause into <name>__loading   (values are never changed)
     5. drops the stage table; swaps <name>__loading in as bronze.<name>
        (an existing bronze table is kept as <name>_old_<timestamp>)
     6. writes one row to bronze.load_log: rows in the file, rows kept, the filter rule, status
   If anything fails, the stage and loading tables are dropped and a FAILED row is logged.      */
USE EgyptianLakehouse_v2;
GO

CREATE OR ALTER PROCEDURE bronze.usp_load_csv_filtered
    @file_path    NVARCHAR(500),
    @table_name   SYSNAME,
    @where_clause NVARCHAR(MAX) = N'1 = 1',
    @max_errors   INT = 0,
    @rows_in_file BIGINT = NULL OUTPUT,
    @rows_kept    BIGINT = NULL OUTPUT
AS
BEGIN
    SET NOCOUNT ON;

    DECLARE @sql NVARCHAR(MAX), @line NVARCHAR(MAX), @cols NVARCHAR(MAX),
            @crlf BIT, @ncols INT, @err NVARCHAR(2000), @old_name SYSNAME,
            @n_stage BIGINT, @n_kept BIGINT,
            @final_obj SYSNAME, @load_obj SYSNAME, @stage_obj SYSNAME,
            @load_q NVARCHAR(300), @stage_q NVARCHAR(300), @path_lit NVARCHAR(1200);

    IF @table_name LIKE N'%[^A-Za-z0-9_]%'
        THROW 50001, N'Table name may contain only letters, digits and underscore.', 1;

    SET @path_lit  = REPLACE(@file_path, N'''', N'''''');
    SET @final_obj = N'bronze.' + @table_name;
    SET @load_obj  = N'bronze.' + @table_name + N'__loading';
    SET @stage_obj = N'stage.'  + @table_name;
    SET @load_q    = N'bronze.' + QUOTENAME(@table_name + N'__loading');
    SET @stage_q   = N'stage.'  + QUOTENAME(@table_name);
    SET @rows_in_file = NULL;
    SET @rows_kept    = NULL;

    BEGIN TRY
        /* 1. can SQL Server see the file? */
        DECLARE @x TABLE (file_exists INT, is_directory INT, parent_exists INT);
        INSERT INTO @x EXEC master.dbo.xp_fileexist @file_path;
        IF NOT EXISTS (SELECT 1 FROM @x WHERE file_exists = 1)
            THROW 50002, N'SQL Server cannot see this file. Check the EXACT file name (Windows can hide a .txt extension) and that the SQL Server service account can read the folder.', 1;

        /* 2. read the header line = column names */
        CREATE TABLE #hdr (line NVARCHAR(MAX) NULL);
        SET @sql = N'BULK INSERT #hdr FROM ''' + @path_lit
                 + N''' WITH (LASTROW = 1, ROWTERMINATOR = ''0x0a'', CODEPAGE = ''65001'');';
        EXEC sys.sp_executesql @sql;

        SELECT TOP (1) @line = line FROM #hdr;
        IF @line IS NULL
            THROW 50003, N'Could not read the first line of the file.', 1;

        SET @crlf = CASE WHEN RIGHT(@line, 1) = NCHAR(13) THEN 1 ELSE 0 END;
        SET @line = REPLACE(REPLACE(REPLACE(@line, NCHAR(65279), N''), NCHAR(13), N''), N'"', N'');

        IF EXISTS (SELECT 1 FROM STRING_SPLIT(@line, N',')
                   WHERE LEN(LTRIM(RTRIM(value))) = 0 OR LEN(LTRIM(RTRIM(value))) > 128)
            THROW 50004, N'The header has an empty or too-long column name.', 1;
        IF EXISTS (SELECT 1 FROM STRING_SPLIT(@line, N',') GROUP BY LTRIM(RTRIM(value)) HAVING COUNT(*) > 1)
            THROW 50005, N'The header has duplicate column names.', 1;

        SET @ncols = (SELECT COUNT(*) FROM STRING_SPLIT(@line, N','));
        SELECT @cols = STRING_AGG(CAST(QUOTENAME(LTRIM(RTRIM(value))) + N' NVARCHAR(MAX) NULL' AS NVARCHAR(MAX)), N', ')
                       WITHIN GROUP (ORDER BY ordinal)
        FROM STRING_SPLIT(@line, N',', 1);

        /* 3. load the WHOLE file into the stage table */
        IF OBJECT_ID(@stage_obj, N'U') IS NOT NULL
        BEGIN
            SET @sql = N'DROP TABLE ' + @stage_q;
            EXEC sys.sp_executesql @sql;
        END
        IF OBJECT_ID(@load_obj, N'U') IS NOT NULL
        BEGIN
            SET @sql = N'DROP TABLE ' + @load_q;
            EXEC sys.sp_executesql @sql;
        END

        SET @sql = N'CREATE TABLE ' + @stage_q + N' (' + @cols + N');';
        EXEC sys.sp_executesql @sql;

        SET @sql = N'BULK INSERT ' + @stage_q + N' FROM ''' + @path_lit + N''' WITH ('
                 + N'FORMAT = ''CSV'', FIELDQUOTE = ''"'', FIRSTROW = 2, CODEPAGE = ''65001'', '
                 + N'MAXERRORS = ' + CAST(@max_errors AS NVARCHAR(10)) + N', TABLOCK'
                 + CASE WHEN @crlf = 1 THEN N'' ELSE N', ROWTERMINATOR = ''0x0a''' END
                 + N');';
        EXEC sys.sp_executesql @sql;

        SET @sql = N'SELECT @n = COUNT_BIG(*) FROM ' + @stage_q;
        EXEC sys.sp_executesql @sql, N'@n BIGINT OUTPUT', @n = @n_stage OUTPUT;
        IF @n_stage = 0
            THROW 50006, N'The file loaded 0 rows.', 1;

        /* 4. keep ONLY the rows that match the Egypt rule (values are copied as they are) */
        SET @sql = N'SELECT * INTO ' + @load_q + N' FROM ' + @stage_q + N' WHERE ' + @where_clause + N';';
        EXEC sys.sp_executesql @sql;

        SET @sql = N'SELECT @n = COUNT_BIG(*) FROM ' + @load_q;
        EXEC sys.sp_executesql @sql, N'@n BIGINT OUTPUT', @n = @n_kept OUTPUT;
        IF @n_kept = 0
            THROW 50007, N'The filter kept 0 rows. Check the rule and the column names.', 1;

        /* 5. drop the stage; keep any existing table as evidence; swap the new one in */
        SET @sql = N'DROP TABLE ' + @stage_q;
        EXEC sys.sp_executesql @sql;

        IF OBJECT_ID(@final_obj, N'U') IS NOT NULL
        BEGIN
            SET @old_name = @table_name + N'_old_' + FORMAT(SYSDATETIME(), N'yyyyMMdd_HHmmss');
            EXEC sys.sp_rename @final_obj, @old_name;
        END
        EXEC sys.sp_rename @load_obj, @table_name;

        /* 6. log */
        INSERT INTO bronze.load_log (source_name, source_detail, rows_in_file, rows_loaded, filter_rule, status)
        VALUES (@table_name, @file_path, @n_stage, @n_kept, LEFT(@where_clause, 2000), N'SUCCESS');

        SET @rows_in_file = @n_stage;
        SET @rows_kept    = @n_kept;
        PRINT CONCAT(N'OK  ', @table_name, N'   columns=', @ncols, N'   rows in file=', @n_stage,
                     N'   kept=', @n_kept, N'   line endings=', CASE WHEN @crlf = 1 THEN N'CRLF' ELSE N'LF' END);
    END TRY
    BEGIN CATCH
        SET @err = LEFT(CONCAT(N'Error ', ERROR_NUMBER(), N': ', ERROR_MESSAGE()), 2000);
        IF OBJECT_ID(@stage_obj, N'U') IS NOT NULL
        BEGIN
            SET @sql = N'DROP TABLE ' + @stage_q;
            EXEC sys.sp_executesql @sql;
        END
        IF OBJECT_ID(@load_obj, N'U') IS NOT NULL
        BEGIN
            SET @sql = N'DROP TABLE ' + @load_q;
            EXEC sys.sp_executesql @sql;
        END
        INSERT INTO bronze.load_log (source_name, source_detail, rows_in_file, rows_loaded, filter_rule, status, message)
        VALUES (@table_name, @file_path, NULL, NULL, LEFT(@where_clause, 2000), N'FAILED', @err);
        THROW;
    END CATCH
END
GO
