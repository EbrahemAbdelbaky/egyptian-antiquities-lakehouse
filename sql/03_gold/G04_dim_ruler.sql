/* G04 - GOLD STEP 4: gold.dim_ruler, gold.ruler_name_variant and gold.map_reign_to_ruler          database: EgyptianLakehouse_v2
   This file is step G4 of G_ALL_gold.sql, word for word, with the lines around it that let it run alone: the check that Silver is built,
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

-- the checks of this step
SELECT seq, step, check_name, detail, result FROM #checks ORDER BY seq;
GO
DROP TABLE #checks;
GO
