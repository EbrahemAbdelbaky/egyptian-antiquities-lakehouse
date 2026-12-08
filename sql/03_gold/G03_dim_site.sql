/* G03 - GOLD STEP 3: gold.dim_site          database: EgyptianLakehouse_v2
   This file is step G3 of G_ALL_gold.sql, word for word, with the lines around it that let it run alone: the check that Silver is built,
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
   G03  GOLD STEP 3: gold.dim_site
   Purpose  : one row per distinct site text recorded by the museums (Met Subregion, Cleveland find spot, Louvre place name),
              together with what Silver knows about it: the linked Wikidata site, its coordinates and how the match was made.
   Input    : silver.artifact_unified (core rows with a site text), silver.met_site_link, silver.site_text_link
   Output   : gold.dim_site  (row 0 = "no site recorded", then one row per distinct site text)
   Notes    : - Silver links the Met site names (met_site_link) and the Louvre place names and Cleveland find spots (site_text_link, step 7b) to Wikidata.
                A text that is also a Met Subregion takes the Met link when the Met link found a site; every other text (and a Met text the Met link could not match) takes its link from site_text_link.
              - A site text longer than 450 characters would not fit the key column; the second check of this step (every artifact finds its row) would show it.
   Rerunnable: the table is dropped and rebuilt
   ===================================================================================================== */

/* ===== 1. TABLE =====
   site_key is a surrogate key (row 0 is reserved for "no site recorded").
   in_met / in_cleveland / in_louvre tell which museums use this exact text. */
-- the fact table and the model dataset point to this table, so they are dropped first (they are rebuilt in steps G5 and G7)
IF OBJECT_ID(N'gold.ml_dataset',    N'U') IS NOT NULL DROP TABLE gold.ml_dataset;
IF OBJECT_ID(N'gold.fact_artifact', N'U') IS NOT NULL DROP TABLE gold.fact_artifact;
IF OBJECT_ID(N'gold.dim_site', N'U') IS NOT NULL DROP TABLE gold.dim_site;
GO
CREATE TABLE gold.dim_site (
    site_key         INT            NOT NULL CONSTRAINT PK_dim_site PRIMARY KEY,
    site_text        NVARCHAR(450)  NOT NULL CONSTRAINT UQ_dim_site_text UNIQUE,
    wikidata_qid     NVARCHAR(20)   NULL,
    wikidata_label   NVARCHAR(400)  NULL,
    latitude         FLOAT          NULL,
    longitude        FLOAT          NULL,
    match_type       NVARCHAR(80)   NOT NULL,
    is_linked        BIT            NOT NULL,
    has_coordinates  BIT            NOT NULL,
    in_met           BIT            NOT NULL,
    in_cleveland     BIT            NOT NULL,
    in_louvre        BIT            NOT NULL
);
GO

/* ===== 2. THE "NO SITE" ROW ===== artifacts without any site text point here, so the fact table never holds a NULL key */
INSERT INTO gold.dim_site (site_key, site_text, wikidata_qid, wikidata_label, latitude, longitude, match_type, is_linked, has_coordinates, in_met, in_cleveland, in_louvre)
VALUES (0, N'(no site recorded)', NULL, NULL, NULL, NULL, N'no site recorded', 0, 0, 0, 0, 0);
GO

/* ===== 3. ONE ROW PER DISTINCT SITE TEXT =====
   s = the distinct texts of core artifacts, with the museums that use each text;
   l = the Silver link of that text when it is a Met Subregion (silver.met_site_link);
   t = the Silver link of that text when it is a Louvre place name or a Cleveland find spot (silver.site_text_link), used only when the Met link found no site (a text such as "Giza" is a Met Subregion with no Met match, and a Louvre place name with a hand-checked match). */
INSERT INTO gold.dim_site (site_key, site_text, wikidata_qid, wikidata_label, latitude, longitude, match_type, is_linked, has_coordinates, in_met, in_cleveland, in_louvre)
SELECT ROW_NUMBER() OVER (ORDER BY s.site_text),
       s.site_text,
       COALESCE(l.wikidata_qid, t.wikidata_qid), COALESCE(l.wikidata_label, t.wikidata_label),
       COALESCE(l.lat, t.lat), COALESCE(l.lon, t.lon),
       CASE WHEN l.wikidata_qid IS NOT NULL THEN l.match_type
            WHEN t.wikidata_qid IS NOT NULL THEN t.match_type
            WHEN l.subregion_main IS NOT NULL THEN l.match_type
            WHEN t.site_text IS NOT NULL THEN t.match_type
            ELSE N'not linked' END,
       CAST(CASE WHEN COALESCE(l.wikidata_qid, t.wikidata_qid) IS NOT NULL THEN 1 ELSE 0 END AS BIT),
       CAST(CASE WHEN COALESCE(l.lat, t.lat) IS NOT NULL AND COALESCE(l.lon, t.lon) IS NOT NULL THEN 1 ELSE 0 END AS BIT),
       s.in_met, s.in_cleveland, s.in_louvre
FROM (
    SELECT CAST(u.site_text AS NVARCHAR(450)) AS site_text,
           CAST(MAX(CASE WHEN u.museum = N'Met'       THEN 1 ELSE 0 END) AS BIT) AS in_met,
           CAST(MAX(CASE WHEN u.museum = N'Cleveland' THEN 1 ELSE 0 END) AS BIT) AS in_cleveland,
           CAST(MAX(CASE WHEN u.museum = N'Louvre'    THEN 1 ELSE 0 END) AS BIT) AS in_louvre
    FROM silver.artifact_unified u
    WHERE u.in_scope_core = 1 AND u.site_text IS NOT NULL AND LEN(u.site_text) <= 450
    GROUP BY CAST(u.site_text AS NVARCHAR(450))
) s
LEFT JOIN silver.met_site_link l ON l.subregion_main = s.site_text
LEFT JOIN silver.site_text_link t ON t.site_text = s.site_text AND l.wikidata_qid IS NULL;
GO

-- checks of step G3 (one line each in #checks)
DECLARE @actual   INT = (SELECT COUNT(*) FROM gold.dim_site);
DECLARE @expected INT = 1 + (SELECT COUNT(DISTINCT CAST(site_text AS NVARCHAR(450)))
                             FROM silver.artifact_unified
                             WHERE in_scope_core = 1 AND site_text IS NOT NULL AND LEN(site_text) <= 450);
INSERT INTO #checks (step, check_name, detail, result)
VALUES (N'G3', N'dim_site has one row per distinct site text + the "no site" row',
        CONCAT(@actual, N' rows, expected ', @expected),
        CASE WHEN @actual = @expected THEN N'OK' ELSE N'CHECK' END);
GO
INSERT INTO #checks (step, check_name, detail, result)
SELECT N'G3', N'every artifact that has a site text finds its row in dim_site',
       CONCAT(SUM(CASE WHEN u.site_text IS NOT NULL THEN 1 ELSE 0 END), N' artifacts with a site text, ',
              SUM(CASE WHEN u.site_text IS NOT NULL AND d.site_key IS NULL THEN 1 ELSE 0 END), N' without a site row'),
       CASE WHEN SUM(CASE WHEN u.site_text IS NOT NULL AND d.site_key IS NULL THEN 1 ELSE 0 END) = 0 THEN N'OK' ELSE N'CHECK' END
FROM silver.artifact_unified u
LEFT JOIN gold.dim_site d ON d.site_text = CAST(u.site_text AS NVARCHAR(450))
WHERE u.in_scope_core = 1;
GO

-- the checks of this step
SELECT seq, step, check_name, detail, result FROM #checks ORDER BY seq;
GO
DROP TABLE #checks;
GO
