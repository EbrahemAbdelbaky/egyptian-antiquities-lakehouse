/* G05 - GOLD STEP 5: gold.fact_artifact          database: EgyptianLakehouse_v2
   This file is step G5 of G_ALL_gold.sql, word for word, with the lines around it that let it run alone: the check that Silver is built,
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
   G05  GOLD STEP 5: gold.fact_artifact   (the bottom of the hierarchy  period -> ruler -> artifact)
   Purpose  : one row per core artifact (Met Egyptian Art department, Cleveland rows whose culture mentions Egypt, all Louvre rows).
              Each row holds the keys of its museum, site and ruler (steps G1-G4), the years, the documentation flags and score,
              and the descriptive texts needed later (the machine-learning dataset, step G7, is cut from this table).
              There is NO period key in this table: an artifact reaches its period through its ruler (fact -> dim_ruler -> dim_era),
              which is the hierarchy the doctor asked for: the period holds the rulers of that period, the ruler holds the artifacts of that reign.
   Input    : silver.artifact_unified, gold.dim_museum, gold.dim_era, gold.dim_site, gold.dim_ruler, gold.map_reign_to_ruler
   Output   : gold.fact_artifact
   Documentation flags (BIT):  1 = the field is filled, 0 = the field is empty, NULL = the museum has no such field, so it is not counted.
              has_site         all museums (Met Subregion, Cleveland find spot, Louvre place name)
              has_date         all museums (a begin year or an end year exists)
              has_period_text  Met and Louvre (Cleveland has no period field)
              has_region, has_excavation, has_ruler   Met only
              (has_ruler stays Met only on purpose: a Louvre artifact can get a named ruler_key from the ruler written inside its date text,
              but the Louvre has no ruler FIELD, so that is not counted in its documentation score and the score stays comparable.)
   documentation_score = fields_documented / fields_applicable  (Met out of 6, Louvre out of 3, Cleveland out of 2),
              so a museum is never penalised for a field it does not have; compare museums field by field (step G6), not by the raw score.
   Keys     : site_key = 0 means "no site recorded".
              ruler_key: an artifact whose museum text names a ruler gets the key of that ruler (map_reign_to_ruler, step G4):
              Met = the reign text, Louvre = the ruler written in the date text (period_text), when Silver linked it to Wikidata;
              an artifact without a ruler gets the "(no ruler recorded)" row of ITS OWN period (decided by its dates, the rule of step G2),
              or the one of Undated (key 0) when it has no year. So no artifact is lost and every artifact reaches one period through its ruler.
              mid_year = (begin_year + end_year) / 2 when both exist, otherwise the one that exists (same rule as step G2).
              begin_year / end_year / mid_year stay in the table, so the exact dates are never lost.
   object_type = the object name cut before its first comma and before " of " (e.g. "Statue, guardian figure" -> "Statue",
              "Shabti of Heka" -> "Shabti"); a simple rule that gives a clean object type for all three museums, not a source field
              (the Met classification column is empty for the whole Egyptian Art department).
   Rerunnable: the table is dropped and rebuilt
   ===================================================================================================== */

/* ===== 1. TABLE ===== */
IF OBJECT_ID(N'gold.fact_artifact', N'U') IS NOT NULL DROP TABLE gold.fact_artifact;
GO
CREATE TABLE gold.fact_artifact (
    artifact_key         INT            NOT NULL CONSTRAINT PK_fact_artifact PRIMARY KEY,
    museum_key           TINYINT        NOT NULL CONSTRAINT FK_fact_museum REFERENCES gold.dim_museum (museum_key),
    source_key           NVARCHAR(50)   NOT NULL,
    object_number        NVARCHAR(500)  NULL,
    site_key             INT            NOT NULL CONSTRAINT FK_fact_site   REFERENCES gold.dim_site (site_key),
    ruler_key            INT            NOT NULL CONSTRAINT FK_fact_ruler  REFERENCES gold.dim_ruler (ruler_key),
    begin_year           INT            NULL,
    end_year             INT            NULL,
    mid_year             INT            NULL,
    accession_year       INT            NULL,
    has_site             BIT            NOT NULL,
    has_date             BIT            NOT NULL,
    has_period_text      BIT            NULL,
    has_region           BIT            NULL,
    has_excavation       BIT            NULL,
    has_ruler            BIT            NULL,
    fields_applicable    TINYINT        NOT NULL,
    fields_documented    TINYINT        NOT NULL,
    documentation_score  DECIMAL(4,3)   NOT NULL,
    has_open_image       BIT            NOT NULL,
    title                NVARCHAR(MAX)  NULL,
    object_name          NVARCHAR(MAX)  NULL,
    classification       NVARCHAR(MAX)  NULL,
    object_type          NVARCHAR(100)  NULL,
    culture              NVARCHAR(MAX)  NULL,
    medium               NVARCHAR(MAX)  NULL,
    period_text          NVARCHAR(MAX)  NULL,
    dynasty_text         NVARCHAR(MAX)  NULL,
    reign_text           NVARCHAR(MAX)  NULL,
    date_text            NVARCHAR(MAX)  NULL,
    region_text          NVARCHAR(MAX)  NULL,
    locale_text          NVARCHAR(MAX)  NULL,
    locus_text           NVARCHAR(MAX)  NULL,
    excavation_text      NVARCHAR(MAX)  NULL,
    place_type           NVARCHAR(MAX)  NULL,
    source_url           NVARCHAR(MAX)  NULL,
    CONSTRAINT UQ_fact_museum_source UNIQUE (museum_key, source_key)
);
GO

/* ===== 2. LOAD =====
   f   = the core rows of Silver with the museum key, mid_year and the six flags as 1 / 0 / NULL;
   c   = counts the flags that are not NULL (applicable) and the flags equal to 1 (documented) for each row;
   e   = the period of the artifact's own dates (used only for artifacts that have no ruler);
   the last three joins find that period, the site and the ruler of each artifact:
   site: no match gives key 0;  ruler: the ruler named by the museum text (Met reign text, Louvre date-text ruler, Cleveland culture text; the map has one row per museum and text),
   else the "(no ruler recorded)" row of the artifact's own period (key 0 = Undated). */
WITH f AS (
    SELECT m.museum_key, u.*, y.mid_year,
           NULLIF(LTRIM(RTRIM(LEFT(b2.before_of, 100))), N'')                                                         AS object_type,
           CASE WHEN u.has_site = 1 THEN 1 ELSE 0 END                                                                  AS f_site,
           CASE WHEN u.begin_year IS NOT NULL OR u.end_year IS NOT NULL THEN 1 ELSE 0 END                              AS f_date,
           CASE WHEN u.museum IN (N'Met', N'Louvre') THEN CASE WHEN u.period_text    IS NOT NULL THEN 1 ELSE 0 END END AS f_period,
           CASE WHEN u.museum = N'Met'               THEN CASE WHEN u.region_text    IS NOT NULL THEN 1 ELSE 0 END END AS f_region,
           CASE WHEN u.museum = N'Met'               THEN CASE WHEN u.excavation_text IS NOT NULL THEN 1 ELSE 0 END END AS f_excavation,
           CASE WHEN u.museum = N'Met'               THEN CASE WHEN u.ruler_text     IS NOT NULL THEN 1 ELSE 0 END END AS f_ruler
    FROM silver.artifact_unified u
    JOIN gold.dim_museum m ON m.museum_name = u.museum
    CROSS APPLY (SELECT CASE WHEN u.begin_year IS NOT NULL AND u.end_year IS NOT NULL THEN (u.begin_year + u.end_year) / 2
                             ELSE COALESCE(u.begin_year, u.end_year) END AS mid_year) y
    CROSS APPLY (SELECT LEFT(u.object_name, CHARINDEX(N',', u.object_name + N',') - 1) AS before_comma) b1
    CROSS APPLY (SELECT LEFT(b1.before_comma, CHARINDEX(N' of ', b1.before_comma + N' of ') - 1) AS before_of) b2
    WHERE u.in_scope_core = 1
)
INSERT INTO gold.fact_artifact (
    artifact_key, museum_key, source_key, object_number, site_key, ruler_key,
    begin_year, end_year, mid_year, accession_year,
    has_site, has_date, has_period_text, has_region, has_excavation, has_ruler,
    fields_applicable, fields_documented, documentation_score, has_open_image,
    title, object_name, classification, object_type, culture, medium, period_text, dynasty_text, reign_text, date_text,
    region_text, locale_text, locus_text, excavation_text, place_type, source_url)
SELECT ROW_NUMBER() OVER (ORDER BY f.museum_key, f.source_key),
       f.museum_key, f.source_key, f.object_number,
       COALESCE(s.site_key, 0), COALESCE(mr.ruler_key, COALESCE(e.era_key, 0)),
       f.begin_year, f.end_year, f.mid_year, f.accession_year,
       CAST(f.f_site AS BIT), CAST(f.f_date AS BIT), CAST(f.f_period AS BIT),
       CAST(f.f_region AS BIT), CAST(f.f_excavation AS BIT), CAST(f.f_ruler AS BIT),
       c.fields_applicable, c.fields_documented, CAST(c.fields_documented * 1.0 / c.fields_applicable AS DECIMAL(4,3)), f.has_open_image,
       f.title, f.object_name, f.classification, f.object_type, f.culture, f.medium, f.period_text, f.dynasty_text, f.ruler_text, f.date_text,
       f.region_text, f.locale_text, f.locus_text, f.excavation_text, f.place_type, f.source_url
FROM f
CROSS APPLY (SELECT SUM(CASE WHEN v.flag IS NULL THEN 0 ELSE 1 END) AS fields_applicable,
                    SUM(ISNULL(v.flag, 0))                           AS fields_documented
             FROM (VALUES (f.f_site), (f.f_date), (f.f_period), (f.f_region), (f.f_excavation), (f.f_ruler)) v (flag)) c
LEFT JOIN gold.dim_era e              ON e.era_key > 0 AND f.mid_year >= e.year_from AND f.mid_year < e.year_to
LEFT JOIN gold.dim_site s             ON s.site_text = CAST(f.site_text AS NVARCHAR(450))
LEFT JOIN gold.map_reign_to_ruler mr  ON mr.museum_key = f.museum_key
                                     AND mr.reign_text = CAST(CASE WHEN f.museum = N'Louvre' THEN f.period_text ELSE f.ruler_text END AS NVARCHAR(450));
GO

-- checks of step G5 (one line each in #checks)
INSERT INTO #checks (step, check_name, detail, result)
SELECT N'G5', N'rows per museum equal the core rows of Silver',
       STRING_AGG(CONCAT(s.museum, N' ', ISNULL(f.fact_rows, 0)), N', ') WITHIN GROUP (ORDER BY s.museum),
       CASE WHEN SUM(CASE WHEN ISNULL(f.fact_rows, 0) = s.expected_rows THEN 0 ELSE 1 END) = 0 THEN N'OK' ELSE N'CHECK' END
FROM (SELECT museum, COUNT(*) AS expected_rows
      FROM silver.artifact_unified
      WHERE in_scope_core = 1
      GROUP BY museum) s
LEFT JOIN (SELECT m.museum_name, COUNT(*) AS fact_rows
           FROM gold.fact_artifact fa
           JOIN gold.dim_museum m ON m.museum_key = fa.museum_key
           GROUP BY m.museum_name) f ON f.museum_name = s.museum;
GO
DECLARE @actual INT = (SELECT COUNT(*) FROM gold.fact_artifact);
INSERT INTO #checks (step, check_name, detail, result)
VALUES (N'G5', N'total rows = 69250 (Met 28159 + Cleveland 1381 + Louvre 39710)',
        CONCAT(@actual, N' rows, expected 69250'),
        CASE WHEN @actual = 69250 THEN N'OK' ELSE N'CHECK' END);
GO
INSERT INTO #checks (step, check_name, detail, result)
SELECT N'G5', N'the documentation flags equal the numbers verified in Bronze and Silver',
       CONCAT(SUM(CASE WHEN c.documented_rows = x.expected_rows THEN 1 ELSE 0 END), N' of ', COUNT(*), N' counts equal'),
       CASE WHEN COUNT(*) = 10 AND SUM(CASE WHEN c.documented_rows = x.expected_rows THEN 0 ELSE 1 END) = 0 THEN N'OK' ELSE N'CHECK' END
FROM (VALUES (N'Met',       N'has_site',        19047),
             (N'Met',       N'has_region',      20078),
             (N'Met',       N'has_excavation',  16768),
             (N'Met',       N'has_ruler',       11459),
             (N'Met',       N'has_date',        28159),
             (N'Cleveland', N'has_site',            6),
             (N'Cleveland', N'has_date',         1381),
             (N'Louvre',    N'has_site',        14075),
             (N'Louvre',    N'has_date',        31117),
             (N'Louvre',    N'has_period_text', 31117)) x (museum, field_name, expected_rows)
JOIN (SELECT d.museum_name,
             SUM(CAST(f.has_site AS INT))                    AS has_site,
             SUM(CAST(f.has_date AS INT))                    AS has_date,
             SUM(CAST(ISNULL(f.has_period_text, 0) AS INT))  AS has_period_text,
             SUM(CAST(ISNULL(f.has_region, 0) AS INT))       AS has_region,
             SUM(CAST(ISNULL(f.has_excavation, 0) AS INT))   AS has_excavation,
             SUM(CAST(ISNULL(f.has_ruler, 0) AS INT))        AS has_ruler
      FROM gold.fact_artifact f
      JOIN gold.dim_museum d ON d.museum_key = f.museum_key
      GROUP BY d.museum_name) t ON t.museum_name = x.museum
CROSS APPLY (SELECT CASE x.field_name
                        WHEN N'has_site'        THEN t.has_site
                        WHEN N'has_date'        THEN t.has_date
                        WHEN N'has_period_text' THEN t.has_period_text
                        WHEN N'has_region'      THEN t.has_region
                        WHEN N'has_excavation'  THEN t.has_excavation
                        WHEN N'has_ruler'       THEN t.has_ruler END AS documented_rows) c;
GO
INSERT INTO #checks (step, check_name, detail, result)
SELECT N'G5', N'the missing members agree with the flags (no site, no ruler recorded, no ruler and no year)',
       CONCAT(SUM(CASE WHEN f.site_key = 0 THEN 1 ELSE 0 END), N' no site, ',
              SUM(CASE WHEN r.is_unspecified = 1 THEN 1 ELSE 0 END), N' under no ruler recorded, ',
              SUM(CASE WHEN r.is_unspecified = 1 AND r.era_key = 0 THEN 1 ELSE 0 END), N' of them undated'),
       CASE WHEN SUM(CASE WHEN f.site_key = 0 THEN 1 ELSE 0 END) = COUNT(*) - SUM(CAST(f.has_site AS INT))
             AND SUM(CASE WHEN r.is_unspecified = 1 THEN 1 ELSE 0 END) = SUM(CASE WHEN mp.ruler_key IS NULL THEN 1 ELSE 0 END)
             AND SUM(CASE WHEN r.is_unspecified = 1 AND d.museum_name = N'Met' THEN 1 ELSE 0 END)
               = SUM(CASE WHEN d.museum_name = N'Met' THEN 1 ELSE 0 END) - SUM(CAST(ISNULL(f.has_ruler, 0) AS INT))
             AND SUM(CASE WHEN r.is_unspecified = 1 AND r.era_key = 0 THEN 1 ELSE 0 END)
               = SUM(CASE WHEN r.is_unspecified = 1 AND f.has_date = 0 THEN 1 ELSE 0 END)
            THEN N'OK' ELSE N'CHECK' END
FROM gold.fact_artifact f
JOIN gold.dim_museum d ON d.museum_key = f.museum_key
JOIN gold.dim_ruler r ON r.ruler_key = f.ruler_key
LEFT JOIN gold.map_reign_to_ruler mp ON mp.museum_key = f.museum_key
                                    AND mp.reign_text = CAST(CASE WHEN d.museum_name = N'Louvre' THEN f.period_text ELSE f.reign_text END AS NVARCHAR(450));
GO
INSERT INTO #checks (step, check_name, detail, result)
SELECT N'G5', N'every artifact reaches exactly one period through its ruler (fact - ruler - period)',
       CONCAT(COUNT(*), N' of ', (SELECT COUNT(*) FROM gold.fact_artifact), N' artifacts reach a period'),
       CASE WHEN COUNT(*) = (SELECT COUNT(*) FROM gold.fact_artifact) THEN N'OK' ELSE N'CHECK' END
FROM gold.fact_artifact f
JOIN gold.dim_ruler r ON r.ruler_key = f.ruler_key
JOIN gold.dim_era   e ON e.era_key   = r.era_key;
GO
INSERT INTO #checks (step, check_name, detail, result)
SELECT N'G5', N'an artifact without a ruler sits in the period of its own dates (Undated when it has no year)',
       CONCAT(SUM(CASE WHEN r.era_key = COALESCE(oe.era_key, 0) THEN 1 ELSE 0 END), N' of ', COUNT(*), N' artifacts without a ruler'),
       CASE WHEN COUNT(*) = SUM(CASE WHEN r.era_key = COALESCE(oe.era_key, 0) THEN 1 ELSE 0 END) THEN N'OK' ELSE N'CHECK' END
FROM gold.fact_artifact f
JOIN gold.dim_ruler r ON r.ruler_key = f.ruler_key AND r.is_unspecified = 1
LEFT JOIN gold.dim_era oe ON oe.era_key > 0 AND f.mid_year >= oe.year_from AND f.mid_year < oe.year_to;
GO

-- the checks of this step
SELECT seq, step, check_name, detail, result FROM #checks ORDER BY seq;
GO
DROP TABLE #checks;
GO
