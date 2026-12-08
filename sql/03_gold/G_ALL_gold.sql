/* G_ALL - GOLD LAYER, THE WHOLE MODEL IN ONE RUN (hierarchy: period -> ruler -> artifact)          database: EgyptianLakehouse_v2
   Gold = the layer that answers the project question. It reads ONLY from Silver (silver.artifact_unified and the Wikidata links)
   and builds the model around a hierarchy: a PERIOD holds its RULERS, a RULER holds the ARTIFACTS of his reign. The fact table has no period
   key of its own: an artifact reaches its period through its ruler. Artifacts without a ruler sit under a "(no ruler recorded)" row
   of their own period, so no artifact is lost. Then come the views and the dataset for the model.
   Nothing in Bronze or Silver is changed. Every Gold table is dropped and rebuilt, so the script can be run again at any time.

   Objects built (schema gold):
     dim_museum, dim_site                                                who holds it, where it was found
     dim_era (top level), dim_ruler (+ ruler_name_variant, map_reign_to_ruler) (middle)
                                                                         the periods, and the rulers of each period (+ one "no ruler recorded" row per period);
                                                                         rulers come from Met, Louvre and Cleveland, each museum keeps its own spelling of the name
     fact_artifact                                                       the bottom level: 69,250 core artifacts with their keys, flags and score
     v_documentation_gap, v_gap_by_museum, v_era_ruler, v_gap_by_era,
     v_gap_by_accession_year, v_gap_by_object_type, v_site_map            seven views (v_era_ruler = the hierarchy itself, one line per ruler)
     ml_dataset                                                          the table the site-prediction model reads (labeled / to_predict rows, two splits)

   Order of the steps: G1 museum, G2 era, G3 site, G4 ruler, G5 fact, G6 views, G7 ml_dataset (each step uses the ones before it).
   Every section is its own batch (GO). Each step ends with its checks; every check writes one line into the temp table #checks,
   and the last section shows all of them in one result (24 checks, all must be OK).
   The display queries (content of the tables, samples, answers) are in the lab scripts D5, D6 and D7, not in this script.
   Needs the Silver links (silver.louvre_ruler_link, silver.cleveland_ruler_link and silver.site_text_link, all built by S_ALL_silver.sql): without them the script stops before it changes anything. */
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



/* #####################################################################################################
   STEP G1: gold.dim_museum
   ##################################################################################################### */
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


/* #####################################################################################################
   STEP G2: gold.dim_era
   ##################################################################################################### */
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


/* #####################################################################################################
   STEP G3: gold.dim_site
   ##################################################################################################### */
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


/* #####################################################################################################
   STEP G4: gold.dim_ruler, gold.ruler_name_variant and gold.map_reign_to_ruler
   ##################################################################################################### */
/* =====================================================================================================
   G04  GOLD STEP 4: gold.dim_ruler, gold.ruler_name_variant and gold.map_reign_to_ruler
   Purpose  : the middle level of the hierarchy  period -> ruler -> artifact.
              One row per ruler, and every ruler belongs to ONE period (era_key): "the rulers of the New Kingdom" is a simple filter,
              and "all artifacts of Thutmose III" is one row here, even if the museums write the king in several different ways.
              The rulers come from THREE museums: Met (its reign field), Louvre (the ruler named inside the date text, linked in Silver step 8b)
              and Cleveland (the ruler named inside the Culture text, "..., reign of Amenhotep III", linked in Silver step 8a).
              The small map table translates every museum text into the ruler_key (the fact table uses it in step G5).
   Input    : gold.dim_museum, gold.dim_era (step G2), silver.met_ruler_link, silver.louvre_ruler_link, silver.cleveland_ruler_link,
              silver.wikidata_rulers, silver.artifact_unified
   Output   : gold.dim_ruler = 14 "no ruler recorded" rows (one per period, ruler_key = era_key) + one row per named ruler (keys from 100)
              gold.ruler_name_variant = the name of every ruler AS EACH MUSEUM WROTE IT
              gold.map_reign_to_ruler = every museum text (Met reign text, Louvre ruler-or-period text, Cleveland Culture text) -> ruler_key
   Period of a ruler: the Wikidata export has no reign dates, so the period comes from the ruler's own artifacts (Met, Louvre and Cleveland together):
              the band (step G2) in which most of the ruler's dated artifacts fall (a tie goes to the earlier band).
              era_share_pct = the percent of those artifacts that fall in that band, dated_artifacts = how many artifacts it is based on.
   "No ruler recorded" rows: most Cleveland and Louvre artifacts name no ruler and many Met artifacts have no reign text. So that these
              artifacts stay in the hierarchy, every period has one placeholder ruler "(no ruler recorded)". Step G5 gives an artifact without a ruler
              the placeholder of its own period (decided by its dates), or of Undated when it has no year.
   Names    : the ruler is identified by ruler_id (the Wikidata Q number when linked), NOT by its name. Each museum keeps its own spelling:
              Met "Thutmose III" / Louvre "Thoutmosis III" are two names of ONE row. The names are kept as the museum wrote them
              (Met: the first name in the reign text, without "Reign of", "Joint reign of"...; Louvre: the item of the date text, without "[?]").
              The Wikidata name is NOT put in their place: it stays apart in wikidata_label.
              ruler_name (the name shown in reports) = the Met spelling when Met has the ruler, otherwise the Louvre spelling, otherwise the Cleveland one;
              every spelling of every museum is in gold.ruler_name_variant, so nothing is lost.
              The full original text stays on every artifact (fact_artifact.reign_text for Met and Cleveland, period_text for Louvre) and in map_reign_to_ruler.reign_text.
   Louvre   : only Louvre values that Silver linked to a Wikidata ruler are used (periods such as "Nouvel Empire" are not rulers and stay in period_text).
              A Louvre ruler that Met does not have gets a new row, with the Louvre spelling as its name.
   Cleveland: only Culture texts that Silver linked to a Wikidata ruler are used (the Fatimid caliphs and other names that are not pharaohs stay without a ruler).
   Notes    : - Cleveland has no ruler field: its ruler is read from the Culture text, so only about one piece in ten has one.
              - A text that names several rulers ("A and B", "A ; B") is linked to the first ruler; the map table keeps the is_multi_ruler flag.
              - Silver sometimes had several Wikidata rulers with the same name and took the lowest Q number ("ambiguous (first taken)");
                the map table keeps that match_type, so those links stay visible.
   Rerunnable: the three tables are dropped and rebuilt.  Needs the Silver ruler links (silver.louvre_ruler_link, silver.cleveland_ruler_link): without them the script stops at the start.
   ===================================================================================================== */

-- stop here (and say why) when the Silver ruler links have not been built: nothing is dropped or built
IF OBJECT_ID(N'silver.louvre_ruler_link', N'U') IS NULL OR OBJECT_ID(N'silver.cleveland_ruler_link', N'U') IS NULL
BEGIN
    RAISERROR(N'STOP: silver.louvre_ruler_link or silver.cleveland_ruler_link does not exist. Run 02_silver\S_ALL_silver.sql first, then open a NEW query window and run this script again.', 16, 1);
    SET NOEXEC ON;
END
GO

/* ===== 1. TABLES =====
   ruler_id is the business key: the Wikidata Q number when linked, otherwise 'name:' + the lower-case name, otherwise 'none:' + period key.
   It is unique, so two different texts (and two museums) that name the same ruler end up on the same row.
   era_key is the period the ruler belongs to (foreign key to dim_era); is_unspecified = 1 marks the 14 placeholder rows.
   map_reign_to_ruler: the text is unique inside a museum (museum_key + reign_text).
   ruler_name_variant: one row per ruler, museum and spelling; artifacts = how many core artifacts of that museum use this spelling. */
IF OBJECT_ID(N'gold.ml_dataset',          N'U') IS NOT NULL DROP TABLE gold.ml_dataset;
IF OBJECT_ID(N'gold.fact_artifact',       N'U') IS NOT NULL DROP TABLE gold.fact_artifact;
IF OBJECT_ID(N'gold.ruler_name_variant',  N'U') IS NOT NULL DROP TABLE gold.ruler_name_variant;
IF OBJECT_ID(N'gold.map_reign_to_ruler',  N'U') IS NOT NULL DROP TABLE gold.map_reign_to_ruler;
IF OBJECT_ID(N'gold.dim_ruler',           N'U') IS NOT NULL DROP TABLE gold.dim_ruler;
GO
CREATE TABLE gold.dim_ruler (
    ruler_key             INT            NOT NULL CONSTRAINT PK_dim_ruler PRIMARY KEY,
    ruler_id              NVARCHAR(320)  NOT NULL CONSTRAINT UQ_dim_ruler_id UNIQUE,
    ruler_name            NVARCHAR(300)  NOT NULL,
    era_key               TINYINT        NOT NULL CONSTRAINT FK_ruler_era REFERENCES gold.dim_era (era_key),
    era_share_pct         DECIMAL(5,1)   NULL,
    dated_artifacts       INT            NULL,
    wikidata_qid          NVARCHAR(20)   NULL,
    wikidata_label        NVARCHAR(300)  NULL,
    wikidata_description  NVARCHAR(1000) NULL,
    is_linked             BIT            NOT NULL,
    is_unspecified        BIT            NOT NULL
);
GO
CREATE TABLE gold.map_reign_to_ruler (
    museum_key      TINYINT        NOT NULL CONSTRAINT FK_map_museum REFERENCES gold.dim_museum (museum_key),
    reign_text      NVARCHAR(450)  NOT NULL,
    ruler_key       INT            NOT NULL CONSTRAINT FK_map_ruler  REFERENCES gold.dim_ruler (ruler_key),
    match_type      NVARCHAR(80)   NOT NULL,
    is_multi_ruler  BIT            NOT NULL,
    CONSTRAINT PK_map_reign_to_ruler PRIMARY KEY NONCLUSTERED (museum_key, reign_text)
);
GO
CREATE TABLE gold.ruler_name_variant (
    ruler_key   INT            NOT NULL CONSTRAINT FK_variant_ruler  REFERENCES gold.dim_ruler (ruler_key),
    museum_key  TINYINT        NOT NULL CONSTRAINT FK_variant_museum REFERENCES gold.dim_museum (museum_key),
    name_text   NVARCHAR(400)  NOT NULL,
    artifacts   INT            NOT NULL,
    CONSTRAINT PK_ruler_name_variant PRIMARY KEY (ruler_key, museum_key, name_text)
);
GO

/* ===== 2. WORK TABLE: the texts of the museums that name a ruler =====
   One row per text: reign_raw = the text as it stands in silver.artifact_unified (Met: ruler_text, Louvre: period_text);
   museum_name = the ruler name as written by the museum (Met: first name of the reign text, falling back to the whole text when no name could be
   extracted; Louvre: the item of the date text that names the ruler);
   wikidata_label = the Wikidata name of the ruler (only when linked), kept for reference and never replacing museum_name;
   n_core = how many core artifacts of the museum carry this text (used to choose the most common spelling).
   Met rows: every reign text of core artifacts (linked or not).  Louvre and Cleveland rows: only the texts linked to a Wikidata ruler
   (Cleveland: reign_raw = the whole Culture text, museum_name = the ruler name cut out of it). */
IF OBJECT_ID(N'tempdb..#reign') IS NOT NULL DROP TABLE #reign;
GO
CREATE TABLE #reign (
    museum_key      TINYINT        NOT NULL,
    reign_raw       NVARCHAR(450)  NOT NULL,
    museum_name     NVARCHAR(400)  NOT NULL,
    wikidata_qid    NVARCHAR(20)   NULL,
    wikidata_label  NVARCHAR(300)  NULL,
    match_type      NVARCHAR(80)   NOT NULL,
    is_multi_ruler  BIT            NOT NULL,
    n_core          INT            NOT NULL,
    ruler_id        NVARCHAR(320)  NOT NULL
);
GO
INSERT INTO #reign (museum_key, reign_raw, museum_name, wikidata_qid, wikidata_label, match_type, is_multi_ruler, n_core, ruler_id)
SELECT dm.museum_key, l.reign_raw, COALESCE(l.ruler_text, l.reign_raw), l.wikidata_qid, l.wikidata_label, l.match_type, l.is_multi_ruler, c.n_core,
       COALESCE(l.wikidata_qid, N'name:' + LOWER(COALESCE(l.ruler_text, l.reign_raw)))
FROM silver.met_ruler_link l
JOIN gold.dim_museum dm ON dm.museum_name = N'Met'
JOIN (SELECT ruler_text, COUNT(*) AS n_core
      FROM silver.artifact_unified
      WHERE museum = N'Met' AND in_scope_core = 1 AND ruler_text IS NOT NULL
      GROUP BY ruler_text) c ON c.ruler_text = l.reign_raw;
GO
INSERT INTO #reign (museum_key, reign_raw, museum_name, wikidata_qid, wikidata_label, match_type, is_multi_ruler, n_core, ruler_id)
SELECT dm.museum_key, l.period_or_ruler_raw, l.ruler_text, l.wikidata_qid, l.wikidata_label, l.match_type, l.is_multi_ruler, c.n_core, l.wikidata_qid
FROM silver.louvre_ruler_link l
JOIN gold.dim_museum dm ON dm.museum_name = N'Louvre'
JOIN (SELECT period_text, COUNT(*) AS n_core
      FROM silver.artifact_unified
      WHERE museum = N'Louvre' AND in_scope_core = 1 AND period_text IS NOT NULL
      GROUP BY period_text) c ON c.period_text = l.period_or_ruler_raw
WHERE l.wikidata_qid IS NOT NULL AND l.ruler_text IS NOT NULL AND LEN(l.period_or_ruler_raw) <= 450;
GO
-- Cleveland: the Culture texts that say "reign of ..." and that Silver linked to a Wikidata ruler (the text stands in silver.artifact_unified.ruler_text)
INSERT INTO #reign (museum_key, reign_raw, museum_name, wikidata_qid, wikidata_label, match_type, is_multi_ruler, n_core, ruler_id)
SELECT dm.museum_key, l.reign_raw, l.ruler_text, l.wikidata_qid, l.wikidata_label, l.match_type, l.is_multi_ruler, c.n_core, l.wikidata_qid
FROM silver.cleveland_ruler_link l
JOIN gold.dim_museum dm ON dm.museum_name = N'Cleveland'
JOIN (SELECT ruler_text, COUNT(*) AS n_core
      FROM silver.artifact_unified
      WHERE museum = N'Cleveland' AND in_scope_core = 1 AND ruler_text IS NOT NULL
      GROUP BY ruler_text) c ON c.ruler_text = l.reign_raw
WHERE l.wikidata_qid IS NOT NULL AND l.ruler_text IS NOT NULL AND LEN(l.reign_raw) <= 450;
GO

/* ===== 3. WORK TABLE: the period of every named ruler =====
   c  = for each ruler, how many of its dated artifacts (Met, Louvre and Cleveland) fall in each band (mid_year as in step G2);
   r  = ranks the bands of a ruler: the band with the most artifacts is first (a tie goes to the earlier band);
   the result keeps the first band of every ruler, the share of the ruler's artifacts in it, and the number of artifacts used. */
IF OBJECT_ID(N'tempdb..#ruler_era') IS NOT NULL DROP TABLE #ruler_era;
GO
WITH c AS (
    SELECT rt.ruler_id, e.era_key, COUNT(*) AS n
    FROM silver.artifact_unified u
    JOIN gold.dim_museum dm ON dm.museum_name = u.museum
    JOIN #reign rt ON rt.museum_key = dm.museum_key
                  AND rt.reign_raw = CAST(CASE WHEN u.museum = N'Louvre' THEN u.period_text ELSE u.ruler_text END AS NVARCHAR(450))
    CROSS APPLY (SELECT CASE WHEN u.begin_year IS NOT NULL AND u.end_year IS NOT NULL THEN (u.begin_year + u.end_year) / 2
                             ELSE COALESCE(u.begin_year, u.end_year) END AS mid_year) y
    JOIN gold.dim_era e ON e.era_key > 0 AND y.mid_year >= e.year_from AND y.mid_year < e.year_to
    WHERE u.museum IN (N'Met', N'Louvre', N'Cleveland') AND u.in_scope_core = 1
    GROUP BY rt.ruler_id, e.era_key
), r AS (
    SELECT ruler_id, era_key, n,
           ROW_NUMBER() OVER (PARTITION BY ruler_id ORDER BY n DESC, era_key) AS rn,
           SUM(n)       OVER (PARTITION BY ruler_id)                          AS total_n
    FROM c
)
SELECT ruler_id, era_key, CAST(100.0 * n / total_n AS DECIMAL(5,1)) AS era_share_pct, total_n AS dated_artifacts
INTO #ruler_era
FROM r
WHERE rn = 1;
GO

/* ===== 4. THE "NO RULER RECORDED" ROWS: one per period, the key equals the period key (0 = Undated, 1 to 13 = the periods) ===== */
INSERT INTO gold.dim_ruler (ruler_key, ruler_id, ruler_name, era_key, era_share_pct, dated_artifacts,
                            wikidata_qid, wikidata_label, wikidata_description, is_linked, is_unspecified)
SELECT e.era_key, CONCAT(N'none:', e.era_key), N'(no ruler recorded)', e.era_key, NULL, NULL, NULL, NULL, NULL, 0, 1
FROM gold.dim_era e;
GO

/* ===== 5. ONE ROW PER NAMED RULER (keys from 100), with the period found in step 3 =====
   x ranks the museum spellings of one ruler_id: the Met spelling comes first, then the Louvre one, then the Cleveland one (pref), then the one used by the most artifacts,
   then the alphabetical order; g keeps that first spelling as ruler_name, and the Wikidata name (when linked) as wikidata_label. */
INSERT INTO gold.dim_ruler (ruler_key, ruler_id, ruler_name, era_key, era_share_pct, dated_artifacts,
                            wikidata_qid, wikidata_label, wikidata_description, is_linked, is_unspecified)
SELECT 99 + ROW_NUMBER() OVER (ORDER BY g.ruler_name, g.ruler_id),
       g.ruler_id, g.ruler_name, COALESCE(re.era_key, 0), re.era_share_pct, re.dated_artifacts,
       g.wikidata_qid, g.wikidata_label, r.description,
       CAST(CASE WHEN g.wikidata_qid IS NOT NULL THEN 1 ELSE 0 END AS BIT), 0
FROM (SELECT x.ruler_id,
             MIN(CASE WHEN x.rn = 1 THEN x.museum_name END) AS ruler_name,
             MIN(x.wikidata_qid)                            AS wikidata_qid,
             MIN(x.wikidata_label)                          AS wikidata_label
      FROM (SELECT t.*, ROW_NUMBER() OVER (PARTITION BY t.ruler_id ORDER BY t.pref, t.n_core DESC, t.museum_name) AS rn
            FROM (SELECT r0.*, CASE WHEN dm.museum_name = N'Cleveland' THEN 9 ELSE dm.museum_key END AS pref
                  FROM #reign r0 JOIN gold.dim_museum dm ON dm.museum_key = r0.museum_key) t) x
      GROUP BY x.ruler_id) g
LEFT JOIN silver.wikidata_rulers r ON r.qid = g.wikidata_qid
LEFT JOIN #ruler_era re ON re.ruler_id = g.ruler_id;
GO

/* ===== 6. THE NAMES: every spelling of every ruler, as each museum wrote it ===== */
INSERT INTO gold.ruler_name_variant (ruler_key, museum_key, name_text, artifacts)
SELECT d.ruler_key, t.museum_key, t.museum_name, SUM(t.n_core)
FROM #reign t
JOIN gold.dim_ruler d ON d.ruler_id = t.ruler_id
GROUP BY d.ruler_key, t.museum_key, t.museum_name;
GO

/* ===== 7. MAP: every museum text -> its ruler ===== */
INSERT INTO gold.map_reign_to_ruler (museum_key, reign_text, ruler_key, match_type, is_multi_ruler)
SELECT r.museum_key, r.reign_raw, d.ruler_key, r.match_type, r.is_multi_ruler
FROM #reign r
JOIN gold.dim_ruler d ON d.ruler_id = r.ruler_id;
GO

/* ===== 8. WORK TABLE for the checks: the core artifacts that find a ruler through the map (one row per artifact) ===== */
IF OBJECT_ID(N'tempdb..#hit') IS NOT NULL DROP TABLE #hit;
GO
SELECT u.museum, m.ruler_key
INTO #hit
FROM silver.artifact_unified u
JOIN gold.dim_museum dm ON dm.museum_name = u.museum
JOIN gold.map_reign_to_ruler m ON m.museum_key = dm.museum_key
                              AND m.reign_text = CAST(CASE WHEN u.museum = N'Louvre' THEN u.period_text ELSE u.ruler_text END AS NVARCHAR(450))
WHERE u.in_scope_core = 1;
GO

-- checks of step G4 (one line each in #checks)
DECLARE @actual   INT = (SELECT COUNT(*) FROM gold.dim_ruler);
DECLARE @expected INT = (SELECT COUNT(*) FROM gold.dim_era) + (SELECT COUNT(DISTINCT ruler_id) FROM #reign);
INSERT INTO #checks (step, check_name, detail, result)
VALUES (N'G4', N'dim_ruler has one row per distinct ruler + one "no ruler recorded" row per period',
        CONCAT(@actual, N' rows, expected ', @expected),
        CASE WHEN @actual = @expected THEN N'OK' ELSE N'CHECK' END);
GO
DECLARE @actual   INT = (SELECT COUNT(*) FROM gold.map_reign_to_ruler);
DECLARE @expected INT = (SELECT COUNT(*) FROM #reign);
INSERT INTO #checks (step, check_name, detail, result)
VALUES (N'G4', N'map_reign_to_ruler has one row per museum text that names a ruler (Met reign texts + Louvre date-text rulers + Cleveland culture texts)',
        CONCAT(@actual, N' rows, expected ', @expected),
        CASE WHEN @actual = @expected THEN N'OK' ELSE N'CHECK' END);
GO
INSERT INTO #checks (step, check_name, detail, result)
SELECT N'G4', N'every artifact that names a ruler (Met reign text, Louvre date-text ruler, Cleveland culture text) finds its ruler',
       CONCAT(SUM(k.names_a_ruler), N' artifacts naming a ruler, ',
              SUM(CASE WHEN k.names_a_ruler = 1 AND m.ruler_key IS NULL THEN 1 ELSE 0 END), N' without a map row'),
       CASE WHEN SUM(CASE WHEN k.names_a_ruler = 1 AND m.ruler_key IS NULL THEN 1 ELSE 0 END) = 0 THEN N'OK' ELSE N'CHECK' END
FROM silver.artifact_unified u
JOIN gold.dim_museum dm ON dm.museum_name = u.museum
LEFT JOIN silver.louvre_ruler_link l ON u.museum = N'Louvre' AND l.period_or_ruler_raw = u.period_text AND l.wikidata_qid IS NOT NULL
LEFT JOIN silver.cleveland_ruler_link cl ON u.museum = N'Cleveland' AND cl.reign_raw = u.ruler_text AND cl.wikidata_qid IS NOT NULL
CROSS APPLY (SELECT CAST(CASE WHEN u.museum = N'Met'       AND u.ruler_text IS NOT NULL THEN 1
                              WHEN u.museum = N'Louvre'    AND l.wikidata_qid IS NOT NULL THEN 1
                              WHEN u.museum = N'Cleveland' AND cl.wikidata_qid IS NOT NULL THEN 1 ELSE 0 END AS INT) AS names_a_ruler,
                    CAST(CASE WHEN u.museum = N'Louvre' THEN u.period_text ELSE u.ruler_text END AS NVARCHAR(450)) AS reign_key) k
LEFT JOIN gold.map_reign_to_ruler m ON m.museum_key = dm.museum_key AND m.reign_text = k.reign_key
WHERE u.in_scope_core = 1;
GO
INSERT INTO #checks (step, check_name, detail, result)
SELECT N'G4', N'every period has one "no ruler recorded" row, and its key equals the period key',
       CONCAT(COUNT(*), N' rows for ', (SELECT COUNT(*) FROM gold.dim_era), N' periods, ',
              SUM(CASE WHEN ruler_key = era_key THEN 1 ELSE 0 END), N' with key = period key'),
       CASE WHEN COUNT(*) = (SELECT COUNT(*) FROM gold.dim_era) AND SUM(CASE WHEN ruler_key = era_key THEN 1 ELSE 0 END) = COUNT(*)
            THEN N'OK' ELSE N'CHECK' END
FROM gold.dim_ruler
WHERE is_unspecified = 1;
GO
INSERT INTO #checks (step, check_name, detail, result)
SELECT N'G4', N'every named ruler has its spelling(s) in ruler_name_variant, and its shown name is one of them',
       CONCAT((SELECT COUNT(*) FROM gold.dim_ruler WHERE is_unspecified = 0), N' named rulers, ',
              (SELECT COUNT(DISTINCT ruler_key) FROM gold.ruler_name_variant), N' with a spelling, ',
              (SELECT COUNT(*) FROM gold.dim_ruler d
               WHERE d.is_unspecified = 0
                 AND NOT EXISTS (SELECT 1 FROM gold.ruler_name_variant v WHERE v.ruler_key = d.ruler_key AND v.name_text = d.ruler_name)), N' whose name is not among the spellings'),
       CASE WHEN (SELECT COUNT(*) FROM gold.dim_ruler WHERE is_unspecified = 0) = (SELECT COUNT(DISTINCT ruler_key) FROM gold.ruler_name_variant)
             AND NOT EXISTS (SELECT 1 FROM gold.dim_ruler d
                             WHERE d.is_unspecified = 0
                               AND NOT EXISTS (SELECT 1 FROM gold.ruler_name_variant v WHERE v.ruler_key = d.ruler_key AND v.name_text = d.ruler_name))
            THEN N'OK' ELSE N'CHECK' END;
GO
DROP TABLE #hit;
DROP TABLE #ruler_era;
DROP TABLE #reign;
GO


/* #####################################################################################################
   STEP G5: gold.fact_artifact
   ##################################################################################################### */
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


/* #####################################################################################################
   STEP G6: the seven views
   ##################################################################################################### */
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


/* #####################################################################################################
   STEP G7: gold.ml_dataset
   ##################################################################################################### */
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


/* #####################################################################################################
   FINAL RESULTS: the checks of all steps, the verdict and the size of every Gold table
   ##################################################################################################### */

-- The result of the checks is also kept in the database (gold.build_checks, with the time the run finished), so the export for the app
-- (G_export_json.sql) can read it from there and nobody has to copy the lines by hand. It is rebuilt at every run of this script.
IF OBJECT_ID(N'gold.build_checks', N'U') IS NOT NULL DROP TABLE gold.build_checks;
GO
SELECT seq, step, check_name, detail, result, SYSDATETIMEOFFSET() AS run_finished
INTO gold.build_checks
FROM #checks;
GO

-- RESULT 1: every check, one line each
SELECT seq, step, check_name, detail, result
FROM #checks
ORDER BY seq;
GO

-- RESULT 2: the verdict (24 checks must run and all 24 must be OK)
SELECT N'GOLD_ALL' AS label, COUNT(*) AS checks_run, 24 AS checks_expected,
       SUM(CASE WHEN result = N'OK' THEN 1 ELSE 0 END) AS checks_ok,
       CASE WHEN COUNT(*) = 24 AND SUM(CASE WHEN result = N'OK' THEN 1 ELSE 0 END) = 24 THEN N'ALL OK' ELSE N'CHECK' END AS result
FROM #checks;
GO

-- RESULT 3: the rows of every Gold table
SELECT 1 AS seq, N'dim_museum' AS gold_table, COUNT(*) AS rows_n, N'one row per museum' AS one_row_is FROM gold.dim_museum
UNION ALL SELECT 2, N'dim_era',            COUNT(*), N'one row per Egyptian period (+ Undated), the top of the hierarchy' FROM gold.dim_era
UNION ALL SELECT 3, N'dim_site',           COUNT(*), N'one row per distinct site text (+ no site)'       FROM gold.dim_site
UNION ALL SELECT 4, N'dim_ruler',          COUNT(*), N'one row per ruler (+ one no-ruler-recorded row per period)' FROM gold.dim_ruler
UNION ALL SELECT 5, N'map_reign_to_ruler', COUNT(*), N'one row per museum text that names a ruler (Met reign text, Louvre date-text ruler, Cleveland culture text)' FROM gold.map_reign_to_ruler
UNION ALL SELECT 6, N'ruler_name_variant', COUNT(*), N'one row per ruler, museum and spelling (the name as each museum wrote it)' FROM gold.ruler_name_variant
UNION ALL SELECT 7, N'fact_artifact',      COUNT(*), N'one row per core artifact (reaches its period through its ruler)' FROM gold.fact_artifact
UNION ALL SELECT 8, N'ml_dataset',         COUNT(*), N'one row per core Met artifact'                    FROM gold.ml_dataset
ORDER BY seq;
GO

DROP TABLE #checks;
GO
