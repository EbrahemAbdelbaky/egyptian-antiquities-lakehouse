/* G02 - GOLD STEP 2: gold.dim_era          database: EgyptianLakehouse_v2
   This file is step G2 of G_ALL_gold.sql, word for word, with the lines around it that let it run alone: the check that Silver is built,
   the temp table #checks that collects the checks of the step, and the display of that table at the end.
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
   G02  GOLD STEP 2: gold.dim_era
   Purpose  : one shared time axis for the 3 museums. The museums describe dates differently (Met: period name, Cleveland: years only,
              Louvre: French text), but Silver already turned all of them into begin_year / end_year (negative = BCE).
              This table cuts the timeline into the conventional Egyptian periods. A period is the TOP level of the Gold hierarchy
              period -> ruler -> artifact: every ruler belongs to one period (step G4) and every artifact belongs to a ruler (step G5),
              so an artifact reaches its period through its ruler.
   Input    : silver.artifact_unified (used only by the checks)
   Output   : gold.dim_era (14 rows: 13 periods + 1 "Undated" row)
   Rule used later (G4 and G5):
              mid_year = (begin_year + end_year) / 2 when both exist, otherwise whichever exists, otherwise NULL (-> Undated)
              the band of an artifact = the band with year_from <= mid_year < year_to
              G4 gives every named ruler the band in which most of the ruler's artifacts fall;
              G5 gives an artifact without a ruler the "no ruler recorded" row of its own band (Undated when it has no year).
   The period boundaries are the conventional approximate dates; they are an analysis choice, not source data.
   Rerunnable: the table is dropped and rebuilt
   ===================================================================================================== */

/* ===== 1. TABLE =====
   year_from is inclusive and year_to is exclusive, so consecutive bands touch without overlapping.
   The Undated row (era_key 0) has no years: it receives the artifacts that have no begin_year and no end_year. */
/* dim_ruler points to dim_era and the fact table points to dim_ruler, so the tables that depend on dim_era are dropped first */
IF OBJECT_ID(N'gold.ml_dataset',         N'U') IS NOT NULL DROP TABLE gold.ml_dataset;
IF OBJECT_ID(N'gold.fact_artifact',      N'U') IS NOT NULL DROP TABLE gold.fact_artifact;
IF OBJECT_ID(N'gold.ruler_name_variant', N'U') IS NOT NULL DROP TABLE gold.ruler_name_variant;
IF OBJECT_ID(N'gold.map_reign_to_ruler', N'U') IS NOT NULL DROP TABLE gold.map_reign_to_ruler;
IF OBJECT_ID(N'gold.dim_ruler',          N'U') IS NOT NULL DROP TABLE gold.dim_ruler;
IF OBJECT_ID(N'gold.dim_era',            N'U') IS NOT NULL DROP TABLE gold.dim_era;
GO
CREATE TABLE gold.dim_era (
    era_key     TINYINT       NOT NULL CONSTRAINT PK_dim_era PRIMARY KEY,
    era_name    NVARCHAR(50)  NOT NULL CONSTRAINT UQ_dim_era_name UNIQUE,
    era_group   NVARCHAR(30)  NOT NULL,
    year_from   INT           NULL,
    year_to     INT           NULL,
    sort_order  TINYINT       NOT NULL
);
GO

/* ===== 2. ROWS =====
   The first and last bands are open-ended (-1,000,000,000 and 1,000,000,000), so every possible year falls in exactly one band.
   The first band covers everything before the First Dynasty, including the Paleolithic hand axes that the three museums date
   between 400,000 and 30,000 BCE (113 core artifacts); it is a separate group (Prehistoric) because those pieces are not Pharaonic.
   Names follow the usual museum wording (e.g. "Old Kingdom", "Third Intermediate Period"). */
INSERT INTO gold.dim_era (era_key, era_name, era_group, year_from, year_to, sort_order)
VALUES
    (0,  N'Undated',                    N'Undated',               NULL,    NULL,  0),
    (1,  N'Prehistoric and Predynastic', N'Prehistoric',         -1000000000, -3100,  1),
    (2,  N'Early Dynastic Period',      N'Pharaonic',            -3100,   -2686,  2),
    (3,  N'Old Kingdom',                N'Pharaonic',            -2686,   -2181,  3),
    (4,  N'First Intermediate Period',  N'Pharaonic',            -2181,   -2055,  4),
    (5,  N'Middle Kingdom',             N'Pharaonic',            -2055,   -1650,  5),
    (6,  N'Second Intermediate Period', N'Pharaonic',            -1650,   -1550,  6),
    (7,  N'New Kingdom',                N'Pharaonic',            -1550,   -1069,  7),
    (8,  N'Third Intermediate Period',  N'Pharaonic',            -1069,    -664,  8),
    (9,  N'Late Period',                N'Pharaonic',             -664,    -332,  9),
    (10, N'Ptolemaic Period',           N'Greco-Roman',           -332,     -30, 10),
    (11, N'Roman Period',               N'Greco-Roman',            -30,     395, 11),
    (12, N'Byzantine Period',           N'Late Antique and later', 395,     641, 12),
    (13, N'Islamic Period and later',   N'Late Antique and later', 641,  1000000000, 13);
GO

/* ===== 3. WORK TABLE FOR THE CHECKS =====
   One row per core artifact with its mid_year; a temp table, so the checks below read it without repeating the formula. */
IF OBJECT_ID(N'tempdb..#era_year') IS NOT NULL DROP TABLE #era_year;
GO
SELECT u.museum, u.source_key, u.period_text, u.begin_year, u.end_year,
       CASE WHEN u.begin_year IS NOT NULL AND u.end_year IS NOT NULL THEN (u.begin_year + u.end_year) / 2
            ELSE COALESCE(u.begin_year, u.end_year) END AS mid_year
INTO #era_year
FROM silver.artifact_unified u
WHERE u.in_scope_core = 1;
GO

-- checks of step G2 (one line each in #checks)
INSERT INTO #checks (step, check_name, detail, result)
SELECT N'G2', N'dim_era has 14 rows (13 periods + Undated)',
       CONCAT(COUNT(*), N' rows, expected 14'),
       CASE WHEN COUNT(*) = 14 THEN N'OK' ELSE N'CHECK' END
FROM gold.dim_era;
GO
INSERT INTO #checks (step, check_name, detail, result)
SELECT N'G2', N'the period bands touch each other (no gaps, no overlaps)',
       CONCAT(COUNT(*), N' band pairs, ', SUM(CASE WHEN x.year_from <> x.prev_to THEN 1 ELSE 0 END), N' gaps or overlaps'),
       CASE WHEN SUM(CASE WHEN x.year_from <> x.prev_to THEN 1 ELSE 0 END) = 0 THEN N'OK' ELSE N'CHECK' END
FROM (
    SELECT era_key, year_from, LAG(year_to) OVER (ORDER BY era_key) AS prev_to
    FROM gold.dim_era
    WHERE era_key > 0
) x
WHERE x.prev_to IS NOT NULL;
GO
INSERT INTO #checks (step, check_name, detail, result)
SELECT N'G2', N'every core artifact lands in exactly one period, or in Undated when it has no year',
       CONCAT(COUNT(*), N' artifacts: ', SUM(CASE WHEN y.mid_year IS NULL THEN 1 ELSE 0 END), N' undated, ',
              SUM(CASE WHEN e.era_key IS NOT NULL THEN 1 ELSE 0 END), N' placed in a period'),
       CASE WHEN COUNT(*) = (SELECT COUNT(*) FROM #era_year)
             AND SUM(CASE WHEN y.mid_year IS NULL THEN 1 ELSE 0 END) + SUM(CASE WHEN e.era_key IS NOT NULL THEN 1 ELSE 0 END) = COUNT(*)
            THEN N'OK' ELSE N'CHECK' END
FROM #era_year y
LEFT JOIN gold.dim_era e ON e.era_key > 0 AND y.mid_year >= e.year_from AND y.mid_year < e.year_to;
GO
DROP TABLE #era_year;
GO

-- the checks of this step
SELECT seq, step, check_name, detail, result FROM #checks ORDER BY seq;
GO
DROP TABLE #checks;
GO
