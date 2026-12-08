/* G06 - GOLD STEP 6: the seven views          database: EgyptianLakehouse_v2
   This file is step G6 of G_ALL_gold.sql, word for word, with the lines around it that let it run alone: the check that Silver is built,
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
   G06  GOLD STEP 6: views that answer the documentation-gap questions
   Purpose  : a view is a saved query: it stores no data, it reads gold.fact_artifact and the dimensions each time it is used,
              so the answers always agree with the fact table. These seven views are what a report or a chart reads.
   Input    : gold.fact_artifact, gold.dim_museum, gold.dim_era, gold.dim_ruler, gold.dim_site
   Output   : gold.v_documentation_gap     missing and documented rows per museum and per field   (sub-question 1)
              gold.v_gap_by_museum         one summary line per museum
              gold.v_era_ruler             the hierarchy itself: period -> rulers of that period -> artifacts of each ruler
              gold.v_gap_by_era            documentation per period and museum (the period is read through the ruler)
              gold.v_gap_by_accession_year documentation per year in which the museum acquired the artifact   (time series, sub-question 5)
              gold.v_gap_by_object_type    documentation per object type (object_type as built in step G5)
              gold.v_site_map              artifacts per site with Wikidata coordinates (for maps)
   Rules    : a field a museum does not have (flag NULL) is not counted, so Cleveland has no "excavation" line.
              The period of an artifact is the period of its ruler (fact -> dim_ruler -> dim_era); artifacts without a ruler sit under the
              "(no ruler recorded)" row of their own period, so every artifact is counted exactly once.
              Percentages are rounded to one decimal place.
   Rerunnable: CREATE OR ALTER replaces each view
   ===================================================================================================== */

/* ===== 1. v_documentation_gap: one line per museum and field ===== */
CREATE OR ALTER VIEW gold.v_documentation_gap AS
SELECT d.museum_key, d.museum_name, x.field_name,
       SUM(CASE WHEN x.flag IS NULL THEN 0 ELSE 1 END)  AS applicable_rows,
       SUM(CASE WHEN x.flag = 1 THEN 1 ELSE 0 END)      AS documented_rows,
       SUM(CASE WHEN x.flag = 0 THEN 1 ELSE 0 END)      AS missing_rows,
       CAST(100.0 * SUM(CASE WHEN x.flag = 0 THEN 1 ELSE 0 END)
                  / NULLIF(SUM(CASE WHEN x.flag IS NULL THEN 0 ELSE 1 END), 0) AS DECIMAL(5,1)) AS missing_pct
FROM gold.fact_artifact f
JOIN gold.dim_museum d ON d.museum_key = f.museum_key
CROSS APPLY (VALUES (N'site',       CAST(f.has_site AS INT)),
                    (N'date',       CAST(f.has_date AS INT)),
                    (N'period',     CAST(f.has_period_text AS INT)),
                    (N'region',     CAST(f.has_region AS INT)),
                    (N'excavation', CAST(f.has_excavation AS INT)),
                    (N'ruler',      CAST(f.has_ruler AS INT))) x (field_name, flag)
GROUP BY d.museum_key, d.museum_name, x.field_name
HAVING SUM(CASE WHEN x.flag IS NULL THEN 0 ELSE 1 END) > 0;
GO

/* ===== 2. v_gap_by_museum: one summary line per museum ===== */
CREATE OR ALTER VIEW gold.v_gap_by_museum AS
SELECT d.museum_key, d.museum_name,
       COUNT(*)                                                                    AS artifacts,
       MAX(f.fields_applicable)                                                    AS fields_applicable,
       CAST(AVG(f.documentation_score) AS DECIMAL(4,3))                            AS average_score,
       SUM(CASE WHEN f.documentation_score = 1 THEN 1 ELSE 0 END)                  AS fully_documented,
       SUM(CASE WHEN f.documentation_score = 0 THEN 1 ELSE 0 END)                  AS nothing_documented,
       CAST(100.0 * SUM(CASE WHEN f.documentation_score = 1 THEN 1 ELSE 0 END) / COUNT(*) AS DECIMAL(5,1)) AS fully_documented_pct,
       CAST(100.0 * SUM(CASE WHEN f.documentation_score = 0 THEN 1 ELSE 0 END) / COUNT(*) AS DECIMAL(5,1)) AS nothing_documented_pct,
       SUM(CAST(f.has_open_image AS INT))                                          AS with_open_image
FROM gold.fact_artifact f
JOIN gold.dim_museum d ON d.museum_key = f.museum_key
GROUP BY d.museum_key, d.museum_name;
GO

/* ===== 3. v_era_ruler: the hierarchy  period -> ruler -> artifacts (one line per ruler, with the counts of its artifacts)
   Each line is a ready unit of analysis: later steps (mining) can work on a whole reign or, by grouping the lines, on a whole period,
   instead of artifact by artifact. pct_with_region / pct_with_excavation are Met fields only (NULL when the line has no Met artifact).
   Every ruler of dim_ruler is listed, also a "(no ruler recorded)" row (is_unspecified = 1) which holds the artifacts of that period
   that name no ruler (no Met reign text, no ruler in the Louvre date text, all of Cleveland). LEFT JOINs keep a ruler or a period with no artifacts visible with 0. */
CREATE OR ALTER VIEW gold.v_era_ruler AS
SELECT e.sort_order, e.era_key, e.era_name, e.era_group,
       r.ruler_key, r.ruler_name, r.is_unspecified, r.wikidata_qid, r.era_share_pct,
       COUNT(f.artifact_key)                                                                              AS artifacts,
       SUM(CASE WHEN f.museum_key = 1 THEN 1 ELSE 0 END)                                                  AS met_artifacts,
       SUM(CASE WHEN f.museum_key = 2 THEN 1 ELSE 0 END)                                                  AS cleveland_artifacts,
       SUM(CASE WHEN f.museum_key = 3 THEN 1 ELSE 0 END)                                                  AS louvre_artifacts,
       CAST(100.0 * SUM(CAST(f.has_site AS INT)) / NULLIF(COUNT(f.artifact_key), 0) AS DECIMAL(5,1))      AS pct_with_site,
       CAST(100.0 * SUM(CAST(ISNULL(f.has_region, 0) AS INT))
                  / NULLIF(SUM(CASE WHEN f.has_region IS NULL THEN 0 ELSE 1 END), 0) AS DECIMAL(5,1))     AS pct_with_region,
       CAST(100.0 * SUM(CAST(ISNULL(f.has_excavation, 0) AS INT))
                  / NULLIF(SUM(CASE WHEN f.has_excavation IS NULL THEN 0 ELSE 1 END), 0) AS DECIMAL(5,1)) AS pct_with_excavation,
       CAST(AVG(f.documentation_score) AS DECIMAL(4,3))                                                   AS average_score
FROM gold.dim_era e
JOIN gold.dim_ruler r           ON r.era_key = e.era_key
LEFT JOIN gold.fact_artifact f  ON f.ruler_key = r.ruler_key
GROUP BY e.sort_order, e.era_key, e.era_name, e.era_group,
         r.ruler_key, r.ruler_name, r.is_unspecified, r.wikidata_qid, r.era_share_pct;
GO

/* ===== 4. v_gap_by_era: documentation per period and museum
   The period of an artifact is the period of its ruler. The Undated period holds the artifacts without any year and no ruler,
   plus the rulers whose artifacts have no year. */
CREATE OR ALTER VIEW gold.v_gap_by_era AS
SELECT e.sort_order, e.era_name, e.era_group, d.museum_name,
       COUNT(*)                                                                                   AS artifacts,
       CAST(100.0 * SUM(CAST(f.has_site AS INT)) / COUNT(*) AS DECIMAL(5,1))                      AS pct_with_site,
       CAST(AVG(f.documentation_score) AS DECIMAL(4,3))                                           AS average_score
FROM gold.fact_artifact f
JOIN gold.dim_ruler r  ON r.ruler_key = f.ruler_key
JOIN gold.dim_era e    ON e.era_key = r.era_key
JOIN gold.dim_museum d ON d.museum_key = f.museum_key
GROUP BY e.sort_order, e.era_name, e.era_group, d.museum_name;
GO

/* ===== 5. v_gap_by_accession_year: documentation by acquisition year (Met and Cleveland; Louvre has no accession year)
   Years outside 1800-2026 are left out as implausible values. */
CREATE OR ALTER VIEW gold.v_gap_by_accession_year AS
SELECT d.museum_name, f.accession_year,
       COUNT(*)                                                                    AS artifacts,
       CAST(100.0 * SUM(CAST(f.has_site AS INT)) / COUNT(*) AS DECIMAL(5,1))       AS pct_with_site,
       CAST(AVG(f.documentation_score) AS DECIMAL(4,3))                            AS average_score
FROM gold.fact_artifact f
JOIN gold.dim_museum d ON d.museum_key = f.museum_key
WHERE f.accession_year BETWEEN 1800 AND 2026
GROUP BY d.museum_name, f.accession_year;
GO

/* ===== 6. v_gap_by_object_type: documentation per object type, for all three museums
   (an earlier version used the classification column; it is empty for Met, so it was replaced by object_type) ===== */
IF OBJECT_ID(N'gold.v_gap_by_classification', N'V') IS NOT NULL DROP VIEW gold.v_gap_by_classification;
GO
CREATE OR ALTER VIEW gold.v_gap_by_object_type AS
SELECT d.museum_name, f.object_type,
       COUNT(*)                                                                    AS artifacts,
       CAST(100.0 * SUM(CAST(f.has_site AS INT)) / COUNT(*) AS DECIMAL(5,1))       AS pct_with_site,
       CAST(100.0 * SUM(CAST(ISNULL(f.has_excavation, 0) AS INT))
                  / NULLIF(SUM(CASE WHEN f.has_excavation IS NULL THEN 0 ELSE 1 END), 0) AS DECIMAL(5,1)) AS pct_with_excavation,
       CAST(AVG(f.documentation_score) AS DECIMAL(4,3))                            AS average_score
FROM gold.fact_artifact f
JOIN gold.dim_museum d ON d.museum_key = f.museum_key
WHERE f.object_type IS NOT NULL
GROUP BY d.museum_name, f.object_type;
GO

/* ===== 7. v_site_map: artifacts per site, with the Wikidata coordinates where the site is linked ===== */
CREATE OR ALTER VIEW gold.v_site_map AS
SELECT s.site_key, s.site_text, s.wikidata_qid, s.wikidata_label, s.latitude, s.longitude, s.match_type,
       SUM(CASE WHEN d.museum_name = N'Met'       THEN 1 ELSE 0 END) AS met_artifacts,
       SUM(CASE WHEN d.museum_name = N'Cleveland' THEN 1 ELSE 0 END) AS cleveland_artifacts,
       SUM(CASE WHEN d.museum_name = N'Louvre'    THEN 1 ELSE 0 END) AS louvre_artifacts,
       COUNT(*)                                                      AS artifacts
FROM gold.fact_artifact f
JOIN gold.dim_site s   ON s.site_key = f.site_key
JOIN gold.dim_museum d ON d.museum_key = f.museum_key
WHERE s.site_key > 0
GROUP BY s.site_key, s.site_text, s.wikidata_qid, s.wikidata_label, s.latitude, s.longitude, s.match_type;
GO

-- checks of step G6 (one line each in #checks)
DECLARE @views INT = (SELECT COUNT(*)
                      FROM sys.views v
                      JOIN sys.schemas sc ON sc.schema_id = v.schema_id
                      WHERE sc.name = N'gold' AND v.name IN (N'v_documentation_gap', N'v_gap_by_museum', N'v_era_ruler', N'v_gap_by_era',
                                                             N'v_gap_by_accession_year', N'v_gap_by_object_type', N'v_site_map'));
INSERT INTO #checks (step, check_name, detail, result)
VALUES (N'G6', N'the seven views exist',
        CONCAT(@views, N' views, expected 7'),
        CASE WHEN @views = 7 THEN N'OK' ELSE N'CHECK' END);
GO
INSERT INTO #checks (step, check_name, detail, result)
SELECT N'G6', N'the "site" lines of the gap view equal the artifacts with site_key 0 in the fact table',
       STRING_AGG(CONCAT(g.museum_name, N' ', g.missing_rows), N', ') WITHIN GROUP (ORDER BY g.museum_name),
       CASE WHEN COUNT(*) = 3 AND SUM(CASE WHEN g.missing_rows = z.no_site THEN 0 ELSE 1 END) = 0 THEN N'OK' ELSE N'CHECK' END
FROM gold.v_documentation_gap g
JOIN (SELECT d.museum_name, COUNT(*) AS no_site
      FROM gold.fact_artifact f
      JOIN gold.dim_museum d ON d.museum_key = f.museum_key
      WHERE f.site_key = 0
      GROUP BY d.museum_name) z ON z.museum_name = g.museum_name
WHERE g.field_name = N'site';
GO
DECLARE @fact      INT = (SELECT COUNT(*) FROM gold.fact_artifact);
DECLARE @with_site INT = (SELECT COUNT(*) FROM gold.fact_artifact WHERE site_key > 0);
DECLARE @hier_view INT = (SELECT SUM(artifacts) FROM gold.v_era_ruler);
DECLARE @era_view  INT = (SELECT SUM(artifacts) FROM gold.v_gap_by_era);
DECLARE @mus_view  INT = (SELECT SUM(artifacts) FROM gold.v_gap_by_museum);
DECLARE @map_view  INT = (SELECT SUM(artifacts) FROM gold.v_site_map);
INSERT INTO #checks (step, check_name, detail, result)
VALUES (N'G6', N'the hierarchy, era and museum views cover every artifact, the site map every artifact with a site',
        CONCAT(@hier_view, N' / ', @era_view, N' / ', @mus_view, N' of ', @fact, N' artifacts; map ', @map_view, N' of ', @with_site, N' with a site'),
        CASE WHEN @hier_view = @fact AND @era_view = @fact AND @mus_view = @fact AND @map_view = @with_site THEN N'OK' ELSE N'CHECK' END);
GO

-- the checks of this step
SELECT seq, step, check_name, detail, result FROM #checks ORDER BY seq;
GO
DROP TABLE #checks;
GO
