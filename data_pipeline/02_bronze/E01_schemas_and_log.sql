/* E01 - THE LAYERS + THE LOAD LOG
   bronze / silver / gold = the three layers.   stage = temporary landing area (emptied after every load).
   Expected: 4 schema rows and 1 table row (load_log). */
USE EgyptianLakehouse_v2;
GO
IF SCHEMA_ID(N'bronze') IS NULL EXEC(N'CREATE SCHEMA bronze');
IF SCHEMA_ID(N'silver') IS NULL EXEC(N'CREATE SCHEMA silver');
IF SCHEMA_ID(N'gold')   IS NULL EXEC(N'CREATE SCHEMA gold');
IF SCHEMA_ID(N'stage')  IS NULL EXEC(N'CREATE SCHEMA stage');
GO
IF OBJECT_ID(N'bronze.load_log', N'U') IS NULL
CREATE TABLE bronze.load_log (
    load_id       INT IDENTITY(1,1) PRIMARY KEY,
    source_name   NVARCHAR(100)  NOT NULL,
    source_detail NVARCHAR(400)  NULL,
    rows_in_file  BIGINT         NULL,      -- rows found in the original file
    rows_loaded   BIGINT         NULL,      -- rows kept in Bronze after the Egypt filter
    filter_rule   NVARCHAR(2000) NULL,      -- the exact rule used to keep a row
    status        NVARCHAR(20)   NOT NULL DEFAULT N'SUCCESS',
    message       NVARCHAR(2000) NULL,
    loaded_at     DATETIME2(0)   NOT NULL DEFAULT SYSDATETIME()
);
GO
SELECT name AS schema_name FROM sys.schemas WHERE name IN (N'bronze', N'silver', N'gold', N'stage') ORDER BY name;
SELECT name AS table_name FROM sys.tables WHERE schema_id = SCHEMA_ID(N'bronze');
GO
