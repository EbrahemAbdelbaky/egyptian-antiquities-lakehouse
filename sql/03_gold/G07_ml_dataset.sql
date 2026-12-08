/* G07 - GOLD STEP 7: gold.ml_dataset          database: EgyptianLakehouse_v2
   This file is step G7 of G_ALL_gold.sql, word for word, with the lines around it that let it run alone: the check that Silver is built,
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
   G07  GOLD STEP 7: gold.ml_dataset   (the table the site-prediction model reads)
   Purpose  : one row per core Met artifact, cut from gold.fact_artifact, ready for a classification model.
              Target   : target_site = the Met Subregion text when it is one of the 12 most frequent ones, otherwise 'Other'.
              Features : period, years, object name and object type, medium, dynasty, period text, ruler, acquisition year.
                         (the Met classification and culture columns are empty for the whole department, so they are not used)
   Row roles: labeled     = the Met artifact has a site text (it has a target and can train / test the model)
              to_predict  = the Met artifact has no site text (the rows the model will later predict; no target, no split)
   Leakage rule: the geography fields (region, locale, locus, excavation) are NOT features, because they would give the answer away.
   Splits (labeled rows only; both are reproducible, no random state):
              split_random          80% train / 20% test, decided by a hash of the artifact id
              split_by_acquisition  the artifacts acquired in the last 20% of years (the cutoff year is the 80th percentile of the accession year)
                                    are the test set, so the model is tested on "newer" artifacts it has not seen (the future-artifact scenario);
                                    rows without a plausible accession year (1800-2026) get NULL.
              The period (era_name) is read through the ruler, as in the hierarchy period -> ruler -> artifact (step G5): it is the period of the
              artifact's ruler, or the period of its own dates when it has no ruler; ruler_name stays empty for "(no ruler recorded)".
   Input    : gold.fact_artifact, gold.dim_site, gold.dim_ruler, gold.dim_era
   Output   : gold.ml_dataset
   Rerunnable: the table is dropped and rebuilt
   ===================================================================================================== */

/* ===== 1. TABLE ===== long free-text features are cut at 450 / 500 characters */
IF OBJECT_ID(N'gold.ml_dataset', N'U') IS NOT NULL DROP TABLE gold.ml_dataset;
GO
CREATE TABLE gold.ml_dataset (
    artifact_key          INT            NOT NULL CONSTRAINT PK_ml_dataset PRIMARY KEY,
    row_role              NVARCHAR(10)   NOT NULL,
    label_site_text       NVARCHAR(450)  NULL,
    target_site           NVARCHAR(450)  NULL,
    split_random          NVARCHAR(5)    NULL,
    split_by_acquisition  NVARCHAR(5)    NULL,
    era_name              NVARCHAR(50)   NOT NULL,
    begin_year            INT            NULL,
    end_year              INT            NULL,
    mid_year              INT            NULL,
    accession_year        INT            NULL,
    object_name           NVARCHAR(450)  NULL,
    object_type           NVARCHAR(100)  NULL,
    medium                NVARCHAR(500)  NULL,
    dynasty_text          NVARCHAR(450)  NULL,
    period_text           NVARCHAR(450)  NULL,
    ruler_name            NVARCHAR(300)  NULL
);
GO

/* ===== 2. WORK TABLES =====
   #top_sites : the 12 most frequent Subregion texts among labeled Met artifacts (ties broken by name);
   #cutoff    : the first acquisition year that belongs to the "newer" test set. */
IF OBJECT_ID(N'tempdb..#top_sites') IS NOT NULL DROP TABLE #top_sites;
IF OBJECT_ID(N'tempdb..#cutoff')    IS NOT NULL DROP TABLE #cutoff;
GO
DECLARE @top_n INT = 12;
SELECT TOP (@top_n) s.site_text, COUNT(*) AS artifacts
INTO #top_sites
FROM gold.fact_artifact f
JOIN gold.dim_site s ON s.site_key = f.site_key
WHERE f.museum_key = 1 AND f.site_key > 0
GROUP BY s.site_text
ORDER BY COUNT(*) DESC, s.site_text;
GO
SELECT TOP (1) PERCENTILE_DISC(0.8) WITHIN GROUP (ORDER BY f.accession_year) OVER () AS cutoff_year
INTO #cutoff
FROM gold.fact_artifact f
WHERE f.museum_key = 1 AND f.site_key > 0 AND f.accession_year BETWEEN 1800 AND 2026;
GO

/* ===== 3. LOAD ===== all core Met artifacts (museum_key 1) */
INSERT INTO gold.ml_dataset (artifact_key, row_role, label_site_text, target_site, split_random, split_by_acquisition,
                             era_name, begin_year, end_year, mid_year, accession_year,
                             object_name, object_type, medium, dynasty_text, period_text, ruler_name)
SELECT f.artifact_key,
       CASE WHEN f.site_key > 0 THEN N'labeled' ELSE N'to_predict' END,
       CASE WHEN f.site_key > 0 THEN s.site_text END,
       CASE WHEN f.site_key = 0 THEN NULL WHEN t.site_text IS NOT NULL THEN s.site_text ELSE N'Other' END,
       CASE WHEN f.site_key = 0 THEN NULL
            WHEN (CHECKSUM(CONCAT(N'split1|', f.source_key)) & 2147483647) % 100 < 80 THEN N'train' ELSE N'test' END,
       CASE WHEN f.site_key = 0 OR f.accession_year IS NULL OR f.accession_year NOT BETWEEN 1800 AND 2026 THEN NULL
            WHEN f.accession_year >= (SELECT cutoff_year FROM #cutoff) THEN N'test' ELSE N'train' END,
       e.era_name, f.begin_year, f.end_year, f.mid_year, f.accession_year,
       CAST(f.object_name    AS NVARCHAR(450)),
       f.object_type,
       CAST(f.medium         AS NVARCHAR(500)),
       CAST(f.dynasty_text   AS NVARCHAR(450)),
       CAST(f.period_text    AS NVARCHAR(450)),
       CASE WHEN r.is_unspecified = 0 THEN r.ruler_name END
FROM gold.fact_artifact f
JOIN gold.dim_site  s ON s.site_key  = f.site_key
JOIN gold.dim_ruler r ON r.ruler_key = f.ruler_key
JOIN gold.dim_era   e ON e.era_key   = r.era_key
LEFT JOIN #top_sites t ON t.site_text = s.site_text
WHERE f.museum_key = 1;
GO

-- checks of step G7 (one line each in #checks)
INSERT INTO #checks (step, check_name, detail, result)
SELECT N'G7', N'ml_dataset holds all core Met artifacts: 19047 labeled + 9112 to_predict',
       CONCAT(COUNT(*), N' rows: ', SUM(CASE WHEN row_role = N'labeled' THEN 1 ELSE 0 END), N' labeled, ',
              SUM(CASE WHEN row_role = N'to_predict' THEN 1 ELSE 0 END), N' to_predict'),
       CASE WHEN COUNT(*) = 28159
             AND SUM(CASE WHEN row_role = N'labeled'    THEN 1 ELSE 0 END) = 19047
             AND SUM(CASE WHEN row_role = N'to_predict' THEN 1 ELSE 0 END) = 9112 THEN N'OK' ELSE N'CHECK' END
FROM gold.ml_dataset;
GO
INSERT INTO #checks (step, check_name, detail, result)
SELECT N'G7', N'the random split is about 80 / 20',
       CONCAT(SUM(CASE WHEN split_random = N'train' THEN 1 ELSE 0 END), N' train, ',
              SUM(CASE WHEN split_random = N'test' THEN 1 ELSE 0 END), N' test (',
              CAST(100.0 * SUM(CASE WHEN split_random = N'train' THEN 1 ELSE 0 END) / COUNT(*) AS DECIMAL(5,1)), N'% train)'),
       CASE WHEN ABS(100.0 * SUM(CASE WHEN split_random = N'train' THEN 1 ELSE 0 END) / COUNT(*) - 80) < 2 THEN N'OK' ELSE N'CHECK' END
FROM gold.ml_dataset
WHERE row_role = N'labeled';
GO
INSERT INTO #checks (step, check_name, detail, result)
SELECT N'G7', N'the rows to predict carry no target and no split',
       CONCAT(COUNT(*), N' rows to predict, ',
              SUM(CASE WHEN target_site IS NOT NULL OR split_random IS NOT NULL OR split_by_acquisition IS NOT NULL THEN 1 ELSE 0 END), N' break the rule'),
       CASE WHEN SUM(CASE WHEN target_site IS NOT NULL OR split_random IS NOT NULL OR split_by_acquisition IS NOT NULL THEN 1 ELSE 0 END) = 0 THEN N'OK' ELSE N'CHECK' END
FROM gold.ml_dataset
WHERE row_role = N'to_predict';
GO
DROP TABLE #top_sites;
DROP TABLE #cutoff;
GO

-- the checks of this step
SELECT seq, step, check_name, detail, result FROM #checks ORDER BY seq;
GO
DROP TABLE #checks;
GO
