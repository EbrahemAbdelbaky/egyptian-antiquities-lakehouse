/* E03 - LOAD THE FILES (Egypt only)   one run, one summary table at the end.
   Files must be in D:\data\bronze\ with EXACTLY these names.
   The ORIGINAL CSV files stay untouched on disk = the true raw archive.
   Bronze keeps only the Egyptian rows (values are never changed).

   EGYPT RULES
     Wikidata pharaohs / sites : already Egypt-only (the SPARQL query), keep everything
     Pleiades                  : places inside a box around Egypt (lat 21.5-31.9, lon 24.5-37.0);
                                 places without coordinates cannot be placed, so they are not kept
     Cleveland                 : department or culture mentions Egypt      (earlier count: 1,554)
     Met                       : Department = Egyptian Art  OR  culture mentions Egypt
                                 (expected 28,159 + 339 = 28,498)
   To reload only one table, set @only (example: N'met_objects_raw').                         */
USE EgyptianLakehouse_v2;
GO
SET NOCOUNT ON;

DECLARE @folder NVARCHAR(300) = N'D:\data\bronze\';
DECLARE @only   SYSNAME       = N'wikidata_pharaohs_raw';

DECLARE @files TABLE (seq INT, file_name NVARCHAR(200), table_name SYSNAME, where_clause NVARCHAR(MAX));
INSERT INTO @files (seq, file_name, table_name, where_clause) VALUES
    (1, N'wikidata_pharaohs.csv', N'wikidata_pharaohs_raw', N'1 = 1'),
    (2, N'wikidata_sites.csv',    N'wikidata_sites_raw',    N'1 = 1'),
    (3, N'pleiades_places.csv',   N'pleiades_places_raw',
        N'TRY_CAST([reprLat] AS float) BETWEEN 21.5 AND 31.9 AND TRY_CAST([reprLong] AS float) BETWEEN 24.5 AND 37.0'),
    (4, N'cleveland_objects.csv', N'cleveland_objects_raw',
        N'[department] LIKE N''%Egypt%'' OR [culture] LIKE N''%Egypt%'''),
    (5, N'met_objects.csv.txt',   N'met_objects_raw',
        N'[Department] = N''Egyptian Art'' OR [Culture] LIKE N''%Egypt%''');
    -- Louvre: add a row here after the Louvre export (filter the Egyptian department on the website first)

CREATE TABLE #results (seq INT, table_name SYSNAME, status NVARCHAR(20),
                       rows_in_file BIGINT NULL, rows_kept BIGINT NULL, message NVARCHAR(2000) NULL);

DECLARE @seq INT = 1, @max INT = (SELECT MAX(seq) FROM @files),
        @fn NVARCHAR(200), @tn SYSNAME, @wc NVARCHAR(MAX), @path NVARCHAR(500),
        @rin BIGINT, @rk BIGINT;

WHILE @seq <= @max
BEGIN
    SELECT @fn = file_name, @tn = table_name, @wc = where_clause FROM @files WHERE seq = @seq;

    IF @only IS NULL OR @only = @tn
    BEGIN
        SET @path = @folder + @fn;
        SET @rin = NULL;
        SET @rk  = NULL;
        BEGIN TRY
            EXEC bronze.usp_load_csv_filtered @file_path = @path, @table_name = @tn, @where_clause = @wc,
                                              @max_errors = 0, @rows_in_file = @rin OUTPUT, @rows_kept = @rk OUTPUT;
            INSERT INTO #results VALUES (@seq, @tn, N'SUCCESS', @rin, @rk, NULL);
        END TRY
        BEGIN CATCH
            INSERT INTO #results VALUES (@seq, @tn, N'FAILED', NULL, NULL,
                   LEFT(CONCAT(N'Error ', ERROR_NUMBER(), N': ', ERROR_MESSAGE()), 2000));
        END CATCH
    END
    SET @seq += 1;
END

SELECT seq, table_name, status, rows_in_file, rows_kept, message FROM #results ORDER BY seq;
DROP TABLE #results;
GO
