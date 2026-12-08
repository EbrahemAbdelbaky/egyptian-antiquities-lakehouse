/* G01 - GOLD STEP 1: gold.dim_museum          database: EgyptianLakehouse_v2
   This file is step G1 of G_ALL_gold.sql, word for word, with the lines around it that let it run alone: the check that Silver is built,
   the drops of the tables that point to others (clean start), the temp table #checks that collects the checks of the step, and the display of that table at the end.
   To build the whole Gold layer in one go, run G_ALL_gold.sql (this file is for reading, or for rebuilding one step: the steps before it must be built, and the steps after it must be run again, because this step drops the tables that point to its own).
   The display queries (content of the tables, samples, answers) are in the lab scripts D5, D6 and D7. */
USE EgyptianLakehouse_v2;
GO
SET NOCOUNT ON;
GO

-- stop here (and say why) when the Silver links have not been built: nothing is dropped or built
IF OBJECT_ID(N'silver.louvre_ruler_link', N'U') IS NULL OR OBJECT_ID(N'silver.cleveland_ruler_link', N'U') IS NULL OR OBJECT_ID(N'silver.site_text_link', N'U') IS NULL
BEGIN
    RAISERROR(N'STOP: silver.louvre_ruler_link, silver.cleveland_ruler_link or silver.site_text_link does not exist. Run 02_silver\S_ALL_silver.sql first, then open a NEW query window and run this script again.', 16, 1);
    SET NOEXEC ON;
END
GO

/* ===== 0. CLEAN START =====
   The fact table points to museum, site and ruler, a ruler points to its period, the two ruler helper tables point to museum and ruler (foreign keys), and ml_dataset is cut from the fact table,
   so these tables are dropped first, from the bottom of the hierarchy up; the other tables are dropped by their own step. */
IF OBJECT_ID(N'gold.ml_dataset',         N'U') IS NOT NULL DROP TABLE gold.ml_dataset;
IF OBJECT_ID(N'gold.fact_artifact',      N'U') IS NOT NULL DROP TABLE gold.fact_artifact;
IF OBJECT_ID(N'gold.ruler_name_variant', N'U') IS NOT NULL DROP TABLE gold.ruler_name_variant;
IF OBJECT_ID(N'gold.map_reign_to_ruler', N'U') IS NOT NULL DROP TABLE gold.map_reign_to_ruler;
IF OBJECT_ID(N'gold.dim_ruler',          N'U') IS NOT NULL DROP TABLE gold.dim_ruler;
GO
/* #checks collects the result of every check of every step (one line per check) */
IF OBJECT_ID(N'tempdb..#checks') IS NOT NULL DROP TABLE #checks;
GO
CREATE TABLE #checks (
    seq         INT IDENTITY(1,1) NOT NULL PRIMARY KEY,
    step        NVARCHAR(10)   NOT NULL,
    check_name  NVARCHAR(200)  NOT NULL,
    detail      NVARCHAR(1000) NULL,
    result      NVARCHAR(10)   NOT NULL
);
GO

/* =====================================================================================================
   G01  GOLD STEP 1: gold.dim_museum
   Purpose  : first dimension table of Gold; one row per museum (3 rows).
              It describes the museum (country, data license, image license); the artifacts themselves live in the fact table (step G5).
   Input    : silver.artifact_unified (used only to check that every museum value has a row here)
   Output   : gold.dim_museum
   Rerunnable: the table is dropped and rebuilt
   ===================================================================================================== */

/* ===== 1. SCHEMA ===== */
IF SCHEMA_ID(N'gold') IS NULL EXEC (N'CREATE SCHEMA gold');
GO

/* ===== 2. TABLE =====
   museum_key is a surrogate key: a small fixed number that the fact table will point to (1 Met, 2 Cleveland, 3 Louvre).
   museum_name keeps the exact text used in silver.artifact_unified.museum, so the two layers join on it. */
-- the fact table, the model dataset and the two ruler tables (ruler_name_variant, map_reign_to_ruler) point to this table, so they are dropped first (rebuilt in steps G4, G5 and G7)
IF OBJECT_ID(N'gold.ml_dataset',    N'U') IS NOT NULL DROP TABLE gold.ml_dataset;
IF OBJECT_ID(N'gold.fact_artifact', N'U') IS NOT NULL DROP TABLE gold.fact_artifact;
IF OBJECT_ID(N'gold.ruler_name_variant', N'U') IS NOT NULL DROP TABLE gold.ruler_name_variant;
IF OBJECT_ID(N'gold.map_reign_to_ruler', N'U') IS NOT NULL DROP TABLE gold.map_reign_to_ruler;
IF OBJECT_ID(N'gold.dim_museum', N'U') IS NOT NULL DROP TABLE gold.dim_museum;
GO
CREATE TABLE gold.dim_museum (
    museum_key         TINYINT        NOT NULL CONSTRAINT PK_dim_museum PRIMARY KEY,
    museum_name        NVARCHAR(20)   NOT NULL CONSTRAINT UQ_dim_museum_name UNIQUE,
    museum_full_name   NVARCHAR(100)  NOT NULL,
    country            NVARCHAR(50)   NOT NULL,
    data_license       NVARCHAR(100)  NOT NULL,
    image_license      NVARCHAR(100)  NOT NULL,
    images_downloaded  BIT            NOT NULL,
    source_url         NVARCHAR(200)  NOT NULL
);
GO

/* ===== 3. ROWS =====
   Licenses as reviewed on the source pages: Met and Cleveland are CC0 (data and images); Louvre data is Etalab Open Licence and its images are restricted, so none were downloaded. */
INSERT INTO gold.dim_museum (museum_key, museum_name, museum_full_name, country, data_license, image_license, images_downloaded, source_url)
VALUES
    (1, N'Met',       N'The Metropolitan Museum of Art', N'United States', N'CC0 1.0',                                  N'Public Domain (CC0)',        1, N'https://github.com/metmuseum/openaccess'),
    (2, N'Cleveland', N'Cleveland Museum of Art',        N'United States', N'CC0 1.0',                                  N'CC0',                        1, N'https://github.com/ClevelandMuseumArt/openaccess'),
    (3, N'Louvre',    N'Louvre Museum',                  N'France',        N'Etalab Open Licence (credit the source)',  N'Restricted (not downloaded)', 0, N'https://collections.louvre.fr');
GO

-- checks of step G1 (one line each in #checks)
INSERT INTO #checks (step, check_name, detail, result)
SELECT N'G1', N'dim_museum has 3 rows',
       CONCAT(COUNT(*), N' rows, expected 3'),
       CASE WHEN COUNT(*) = 3 THEN N'OK' ELSE N'CHECK' END
FROM gold.dim_museum;
GO
INSERT INTO #checks (step, check_name, detail, result)
SELECT N'G1', N'every Silver row finds its museum',
       CONCAT(COUNT(*), N' Silver rows, ', SUM(CASE WHEN d.museum_key IS NULL THEN 1 ELSE 0 END), N' without a museum'),
       CASE WHEN SUM(CASE WHEN d.museum_key IS NULL THEN 1 ELSE 0 END) = 0 THEN N'OK' ELSE N'CHECK' END
FROM silver.artifact_unified u
LEFT JOIN gold.dim_museum d ON d.museum_name = u.museum;
GO

-- the checks of this step
SELECT seq, step, check_name, detail, result FROM #checks ORDER BY seq;
GO
DROP TABLE #checks;
GO
