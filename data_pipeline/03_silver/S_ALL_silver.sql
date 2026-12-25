/* S_ALL - SILVER LAYER, ALL SOURCES IN ONE RUN          database: EgyptianLakehouse_v2
   Silver = clean + typed + linked. Bronze is NOT touched: every Silver table is built FROM Bronze and can be rebuilt any time.
   Nothing is deleted from the data: rows that are out of scope are FLAGGED (in_scope_core), not removed.

   Tables built (schema silver):
     met_objects, cleveland_objects, louvre_objects        one clean table per museum
     wikidata_rulers, ruler_alias, wikidata_sites, site_alias, pleiades_places     reference data
     met_site_link, met_ruler_link                          links museum text -> Wikidata (with match type and match rate; ruler link also gives ruler_name_clean)
     met_ruler_fix                                          the hand-checked corrections of the Met ruler link (text -> Wikidata Q number, with the reason; found with D8 and D9)
     site_text_link, site_text_fix                          the Louvre place names (French) and Cleveland find spots -> Wikidata sites (step 7b; the fix table holds the
                                                            hand-checked English spelling of the names that do not match as they are, found with D12)
     cleveland_ruler_link, cleveland_ruler_name_fix         the ruler written inside the Cleveland Culture text ("..., reign of Amenhotep III (...)") -> Wikidata (step 8a; the fix table
                                                            holds the corrected spelling of a few names, found with D10)
     louvre_ruler_item, louvre_ruler_link, louvre_ruler_fix, louvre_ruler_text_fix
                                                            the rulers written inside the Louvre date text (French) -> Wikidata (same match types; two kinds of hand-checked
                                                            corrections: by match key = louvre_ruler_fix, by the exact text = louvre_ruler_text_fix; step 8b = file S3_louvre_ruler_link.sql)
     artifact_unified                                       the 3 museums in ONE common shape (feeds Gold)

   Every section is its own batch (GO): if one section fails, the following sections still run.
   The checks C1-C9 at the end compare Silver with Bronze and report the link match rates (C6 / C7 / C9: overall rate, then the split by match type). */
USE EgyptianLakehouse_v2;
GO
SET NOCOUNT ON;
GO

/* ===== 0. helper: normalise a name for matching (lower case, trim, remove (...) parts) ===== */
CREATE OR ALTER FUNCTION silver.fn_norm (@s NVARCHAR(4000))
RETURNS NVARCHAR(4000)
AS
BEGIN
    IF @s IS NULL RETURN NULL;
    DECLARE @r NVARCHAR(4000) = LOWER(LTRIM(RTRIM(@s)));
    DECLARE @a INT = CHARINDEX(N'(', @r), @b INT;
    WHILE @a > 0
    BEGIN
        SET @b = CHARINDEX(N')', @r, @a);
        IF @b = 0 BREAK;
        SET @r = LTRIM(RTRIM(STUFF(@r, @a, @b - @a + 1, N'')));
        SET @a = CHARINDEX(N'(', @r);
    END
    RETURN NULLIF(@r, N'');
END
GO

/* ===== 0b. helpers for linking: spelling-tolerant keys for ruler names and site names, and the ruler name inside a reign text ===== */
CREATE OR ALTER FUNCTION silver.fn_norm_ruler (@s NVARCHAR(4000))
RETURNS NVARCHAR(4000)
AS
BEGIN
    DECLARE @r NVARCHAR(4000) = silver.fn_norm(@s);
    IF @r IS NULL RETURN NULL;
    SET @r = REPLACE(@r, N'senwosret', N'senusret');
    SET @r = REPLACE(@r, N'sesostris', N'senusret');
    SET @r = REPLACE(@r, N'montuhotep', N'mentuhotep');
    SET @r = REPLACE(@r, N'amenemhet', N'amenemhat');
    SET @r = REPLACE(@r, N'psammetichus', N'psamtik');
    SET @r = REPLACE(@r, N'psammetichos', N'psamtik');
    SET @r = REPLACE(@r, N'psamtek', N'psamtik');
    SET @r = REPLACE(@r, N'rameses', N'ramesses');
    SET @r = REPLACE(@r, N'ramses', N'ramesses');
    SET @r = REPLACE(@r, N'tuthmosis', N'thutmose');
    SET @r = REPLACE(@r, N'thutmosis', N'thutmose');
    SET @r = REPLACE(@r, N'thothmes', N'thutmose');
    SET @r = REPLACE(@r, N'sheshonq', N'shoshenq');
    SET @r = REPLACE(@r, N'sheshonk', N'shoshenq');
    SET @r = REPLACE(@r, N'shabaqo', N'shabaka');
    SET @r = REPLACE(@r, N'haremhab', N'horemheb');
    SET @r = REPLACE(@r, N'pepy', N'pepi');
    SET @r = REPLACE(@r, N'painedjem', N'pinedjem');
    SET @r = REPLACE(@r, N'khasekhemui', N'khasekhemwy');
    SET @r = REPLACE(@r, N'taharqo', N'taharqa');
    SET @r = REPLACE(@r, N'sebekhotep', N'sobekhotep');
    SET @r = REPLACE(@r, N'niuserre', N'nyuserre');
    SET @r = REPLACE(@r, N'tuthmose', N'thutmose');
    WHILE CHARINDEX(N'  ', @r) > 0 SET @r = REPLACE(@r, N'  ', N' ');
    RETURN NULLIF(LTRIM(RTRIM(@r)), N'');
END
GO

CREATE OR ALTER FUNCTION silver.fn_norm_site (@s NVARCHAR(4000))
RETURNS NVARCHAR(4000)
AS
BEGIN
    DECLARE @r NVARCHAR(4000) = silver.fn_norm(@s);
    IF @r IS NULL RETURN NULL;
    SET @r = REPLACE(@r, N'-', N' ');
    SET @r = REPLACE(@r, N'bahri', N'bahari');
    SET @r = REPLACE(@r, N'malqata', N'malkata');
    SET @r = REPLACE(@r, N'asasif', N'assasif');
    WHILE CHARINDEX(N'  ', @r) > 0 SET @r = REPLACE(@r, N'  ', N' ');
    SET @r = LTRIM(RTRIM(@r));
    IF @r LIKE N'el %' SET @r = LTRIM(SUBSTRING(@r, 4, 4000));
    RETURN NULLIF(@r, N'');
END
GO

-- the (first) ruler named in a Met reign text: "Joint reign of Hatshepsut and Thutmose III" -> "Hatshepsut", "reign of Amenemhat I, early" -> "Amenemhat I"
CREATE OR ALTER FUNCTION silver.fn_ruler_name (@s NVARCHAR(400))
RETURNS NVARCHAR(400)
AS
BEGIN
    IF @s IS NULL RETURN NULL;
    DECLARE @t NVARCHAR(400) = LTRIM(RTRIM(@s));
    DECLARE @i INT = 0, @p NVARCHAR(40);
    WHILE @i < 3
    BEGIN
        SET @i += 1;
        SET @p = CASE WHEN LOWER(@t) LIKE N'joint reign of %' THEN N'joint reign of '
                      WHEN LOWER(@t) LIKE N'early reign of %'  THEN N'early reign of '
                      WHEN LOWER(@t) LIKE N'later reign of %'  THEN N'later reign of '
                      WHEN LOWER(@t) LIKE N'late reign of %'   THEN N'late reign of '
                      WHEN LOWER(@t) LIKE N'mid-reign of %'    THEN N'mid-reign of '
                      WHEN LOWER(@t) LIKE N'mid-reign %'       THEN N'mid-reign '
                      WHEN LOWER(@t) LIKE N'reigns of %'       THEN N'reigns of '
                      WHEN LOWER(@t) LIKE N'likely reign of %' THEN N'likely reign of '
                      WHEN LOWER(@t) LIKE N'before the reign of %' THEN N'before the reign of '
                      WHEN LOWER(@t) LIKE N'high priest of amun %' THEN N'high priest of amun '
                      WHEN LOWER(@t) LIKE N'high priesthood of %'  THEN N'high priesthood of '
                      WHEN LOWER(@t) LIKE N'high priest %'     THEN N'high priest '
                      WHEN LOWER(@t) LIKE N'reign of %'        THEN N'reign of '
                      WHEN LOWER(@t) LIKE N'pontificate/reign of %' THEN N'pontificate/reign of '
                      WHEN LOWER(@t) LIKE N'pontification of %' THEN N'pontification of '
                      WHEN LOWER(@t) LIKE N'pontificate of %'  THEN N'pontificate of '
                      WHEN LOWER(@t) LIKE N'possibly %'        THEN N'possibly '
                      WHEN LOWER(@t) LIKE N'probably %'        THEN N'probably ' END;
        IF @p IS NULL BREAK;
        SET @t = LTRIM(SUBSTRING(@t, LEN(@p + N'.'), 400));
    END
    DECLARE @cut INT = (SELECT MIN(v.p) FROM (VALUES (CHARINDEX(NCHAR(8211), @t)), (CHARINDEX(N' and ', @t)), (CHARINDEX(N' to ', @t)),
                                                     (CHARINDEX(N' or ', @t)), (CHARINDEX(N',', @t)), (CHARINDEX(N'?', @t)),
                                                     (CHARINDEX(N' (', @t)), (CHARINDEX(N' probably', @t)), (CHARINDEX(N' possibly', @t)),
                                                     (CHARINDEX(N' at earliest', @t)), (CHARINDEX(N' oe ', @t)), (CHARINDEX(N' through ', @t)),
                                                     (CHARINDEX(N' - ', @t)), (CHARINDEX(N' -', @t)), (CHARINDEX(N'(', @t)),
                                                     (CHARINDEX(N'/', @t))) v (p) WHERE v.p > 0);
    IF @cut IS NOT NULL SET @t = LEFT(@t, @cut - 1);
    RETURN NULLIF(LTRIM(RTRIM(@t)), N'');
END
GO

/* ===== 1. MET ===== (all 28,498 Bronze rows; is_egyptian_art_dept tells the 28,159 core rows from the 339 kept by culture) */
IF OBJECT_ID(N'silver.met_objects', N'U') IS NOT NULL DROP TABLE silver.met_objects;
GO
WITH c AS (
    SELECT
        TRY_CAST(NULLIF(LTRIM(RTRIM([Object ID])), N'') AS INT)          AS object_id,
        NULLIF(LTRIM(RTRIM([Object Number])), N'')                       AS object_number,
        TRY_CAST(NULLIF(LTRIM(RTRIM([AccessionYear])), N'') AS INT)      AS accession_year,
        NULLIF(LTRIM(RTRIM([Department])), N'')                          AS department,
        -- the Met sometimes ends an object name with a line break or a tab ("Pendant" + CR LF): LTRIM/RTRIM do not remove those, so the same type became two types
        NULLIF(LTRIM(RTRIM(REPLACE(REPLACE(REPLACE([Object Name], NCHAR(13), N' '), NCHAR(10), N' '), NCHAR(9), N' '))), N'') AS object_name,
        NULLIF(LTRIM(RTRIM([Title])), N'')                               AS title,
        NULLIF(LTRIM(RTRIM([Culture])), N'')                             AS culture,
        NULLIF(LTRIM(RTRIM([Period])), N'')                              AS period_raw,
        NULLIF(LTRIM(RTRIM([Dynasty])), N'')                             AS dynasty_raw,
        NULLIF(LTRIM(RTRIM([Reign])), N'')                               AS reign_raw,
        NULLIF(LTRIM(RTRIM([Object Date])), N'')                         AS object_date_text,
        TRY_CAST(NULLIF(LTRIM(RTRIM([Object Begin Date])), N'') AS INT)  AS object_begin_year,
        TRY_CAST(NULLIF(LTRIM(RTRIM([Object End Date])), N'') AS INT)    AS object_end_year,
        NULLIF(LTRIM(RTRIM([Medium])), N'')                              AS medium,
        NULLIF(LTRIM(RTRIM([Dimensions])), N'')                          AS dimensions,
        NULLIF(LTRIM(RTRIM([Credit Line])), N'')                         AS credit_line,
        NULLIF(LTRIM(RTRIM([Classification])), N'')                      AS classification,
        NULLIF(LTRIM(RTRIM([Country])), N'')                             AS country_raw,
        NULLIF(LTRIM(RTRIM([Region])), N'')                              AS region_raw,
        NULLIF(LTRIM(RTRIM([Subregion])), N'')                           AS subregion_raw,
        NULLIF(LTRIM(RTRIM([Locale])), N'')                              AS locale_raw,
        NULLIF(LTRIM(RTRIM([Locus])), N'')                               AS locus_raw,
        NULLIF(LTRIM(RTRIM([Excavation])), N'')                          AS excavation_raw,
        CASE [Is Public Domain] WHEN N'True' THEN CAST(1 AS BIT) WHEN N'False' THEN CAST(0 AS BIT) END AS is_public_domain,
        CASE [Is Highlight]     WHEN N'True' THEN CAST(1 AS BIT) WHEN N'False' THEN CAST(0 AS BIT) END AS is_highlight,
        NULLIF(LTRIM(RTRIM([Object Wikidata URL])), N'')                 AS object_wikidata_url
    FROM bronze.met_objects_raw
), m AS (
    SELECT c.*,
        -- some Met cells hold two values separated by '|': keep the FIRST as the main value, remember that there were several
        NULLIF(LTRIM(RTRIM(CASE WHEN CHARINDEX(N'|', region_raw)    > 0 THEN LEFT(region_raw,    CHARINDEX(N'|', region_raw)    - 1) ELSE region_raw    END)), N'') AS region_main,
        NULLIF(LTRIM(RTRIM(CASE WHEN CHARINDEX(N'|', subregion_raw) > 0 THEN LEFT(subregion_raw, CHARINDEX(N'|', subregion_raw) - 1) ELSE subregion_raw END)), N'') AS subregion_main,
        NULLIF(LTRIM(RTRIM(CASE WHEN CHARINDEX(N'|', locale_raw)    > 0 THEN LEFT(locale_raw,    CHARINDEX(N'|', locale_raw)    - 1) ELSE locale_raw    END)), N'') AS locale_main,
        NULLIF(LTRIM(RTRIM(CASE WHEN CHARINDEX(N'|', locus_raw)     > 0 THEN LEFT(locus_raw,     CHARINDEX(N'|', locus_raw)     - 1) ELSE locus_raw     END)), N'') AS locus_main,
        CAST(CASE WHEN CHARINDEX(N'|', COALESCE(region_raw, N'') + COALESCE(subregion_raw, N'') + COALESCE(locale_raw, N'') + COALESCE(locus_raw, N'')) > 0 THEN 1 ELSE 0 END AS BIT) AS has_multi_value_geography
    FROM c
)
SELECT m.*,
    CAST(CASE WHEN m.department = N'Egyptian Art' THEN 1 ELSE 0 END AS BIT) AS is_egyptian_art_dept,
    CAST(CASE WHEN m.region_raw     IS NOT NULL THEN 1 ELSE 0 END AS BIT)   AS has_region,
    CAST(CASE WHEN m.subregion_raw  IS NOT NULL THEN 1 ELSE 0 END AS BIT)   AS has_subregion,
    CAST(CASE WHEN m.locale_raw     IS NOT NULL THEN 1 ELSE 0 END AS BIT)   AS has_locale,
    CAST(CASE WHEN m.locus_raw      IS NOT NULL THEN 1 ELSE 0 END AS BIT)   AS has_locus,
    CAST(CASE WHEN m.excavation_raw IS NOT NULL THEN 1 ELSE 0 END AS BIT)   AS has_excavation,
    CAST(CASE WHEN m.region_raw IS NOT NULL OR m.subregion_raw IS NOT NULL OR m.locale_raw IS NOT NULL
                OR m.locus_raw IS NOT NULL OR m.excavation_raw IS NOT NULL THEN 1 ELSE 0 END AS BIT) AS has_any_geography
INTO silver.met_objects
FROM m;
GO

/* ===== 2. CLEVELAND ===== (1,554 rows; is_egypt_culture = the Culture text itself mentions Egypt) */
IF OBJECT_ID(N'silver.cleveland_objects', N'U') IS NOT NULL DROP TABLE silver.cleveland_objects;
GO
SELECT
    TRY_CAST(NULLIF(LTRIM(RTRIM([id])), N'') AS INT)                        AS object_id,
    NULLIF(LTRIM(RTRIM([accession_number])), N'')                           AS accession_number,
    CASE WHEN LTRIM(RTRIM([accession_number])) LIKE N'[12][0-9][0-9][0-9].%'
         THEN TRY_CAST(LEFT(LTRIM(RTRIM([accession_number])), 4) AS INT) END AS accession_year,
    NULLIF(LTRIM(RTRIM([share_license_status])), N'')                       AS license_status,
    NULLIF(LTRIM(RTRIM([title])), N'')                                      AS title,
    NULLIF(LTRIM(RTRIM([type])), N'')                                       AS object_type,
    NULLIF(LTRIM(RTRIM([department])), N'')                                 AS department,
    NULLIF(LTRIM(RTRIM([culture])), N'')                                    AS culture,
    NULLIF(LTRIM(RTRIM([creation_date])), N'')                              AS date_text,
    TRY_CAST(TRY_CAST(NULLIF(LTRIM(RTRIM([creation_date_earliest])), N'') AS DECIMAL(12,2)) AS INT) AS begin_year,
    TRY_CAST(TRY_CAST(NULLIF(LTRIM(RTRIM([creation_date_latest])),   N'') AS DECIMAL(12,2)) AS INT) AS end_year,
    NULLIF(LTRIM(RTRIM([technique])), N'')                                  AS technique,
    NULLIF(LTRIM(RTRIM([support_materials])), N'')                          AS support_materials,
    NULLIF(LTRIM(RTRIM([measurements])), N'')                               AS measurements,
    NULLIF(LTRIM(RTRIM([provenance])), N'')                                 AS provenance,
    NULLIF(LTRIM(RTRIM([find_spot])), N'')                                  AS find_spot,
    NULLIF(LTRIM(RTRIM([creditline])), N'')                                 AS credit_line,
    NULLIF(LTRIM(RTRIM([url])), N'')                                        AS source_url,
    NULLIF(LTRIM(RTRIM([image_web])), N'')                                  AS image_web_url,
    CAST(CASE WHEN [culture] LIKE N'%Egypt%' THEN 1 ELSE 0 END AS BIT)      AS is_egypt_culture,
    CAST(CASE WHEN NULLIF(LTRIM(RTRIM([find_spot])), N'') IS NOT NULL THEN 1 ELSE 0 END AS BIT) AS has_find_spot,
    CAST(CASE WHEN NULLIF(LTRIM(RTRIM([provenance])), N'') IS NOT NULL THEN 1 ELSE 0 END AS BIT) AS has_provenance_text,
    CAST(CASE WHEN [share_license_status] = N'CC0' AND NULLIF(LTRIM(RTRIM([image_web])), N'') IS NOT NULL THEN 1 ELSE 0 END AS BIT) AS has_open_image
INTO silver.cleveland_objects
FROM bronze.cleveland_objects_raw;
GO

/* ===== 3. LOUVRE ===== (39,710 rows; French text is kept as it is; dates and places are split into typed parts) */
IF OBJECT_ID(N'silver.louvre_objects', N'U') IS NOT NULL DROP TABLE silver.louvre_objects;
GO
WITH c AS (
    SELECT
        NULLIF(LTRIM(RTRIM([ARK])), N'')                                AS ark,
        NULLIF(LTRIM(RTRIM([Object name/Title])), N'')                  AS object_name,
        NULLIF(LTRIM(RTRIM([Date])), N'')                               AS date_text,
        NULLIF(LTRIM(RTRIM([Inventory number])), N'')                   AS inventory_number,
        NULLIF(LTRIM(RTRIM([Collection])), N'')                         AS collection,
        NULLIF(LTRIM(RTRIM([Geographic references / Places])), N'')     AS places_raw,
        NULLIF(LTRIM(RTRIM([Location])), N'')                           AS location_raw
    FROM bronze.louvre_objects_raw
), d AS (
    -- date_text looks like  "-1279 / -1212  (Ramsès II)"  or  "395 / 641 (?)  (époque byzantine [?])"
    SELECT c.*,
        CASE WHEN CHARINDEX(N'/', c.date_text) > 0 THEN LTRIM(SUBSTRING(c.date_text, CHARINDEX(N'/', c.date_text) + 1, 200)) END AS after_slash,
        CASE WHEN CHARINDEX(N'(', c.date_text) > 0 THEN LEN(c.date_text) - CHARINDEX(N'(', REVERSE(c.date_text)) + 1 END       AS last_paren_pos
    FROM c
)
SELECT
    d.ark, d.object_name, d.date_text, d.inventory_number, d.collection, d.places_raw, d.location_raw,
    TRY_CAST(LTRIM(RTRIM(CASE WHEN CHARINDEX(N'/', d.date_text) > 0 THEN LEFT(d.date_text, CHARINDEX(N'/', d.date_text) - 1) END)) AS INT) AS begin_year,
    TRY_CAST(CASE WHEN d.after_slash IS NOT NULL THEN LEFT(d.after_slash, CHARINDEX(N' ', d.after_slash + N' ') - 1) END AS INT)             AS end_year,
    CAST(CASE WHEN d.date_text LIKE N'%?%' THEN 1 ELSE 0 END AS BIT)                                                                       AS date_is_uncertain,
    CASE WHEN d.last_paren_pos IS NOT NULL AND RIGHT(d.date_text, 1) = N')' AND d.last_paren_pos < LEN(d.date_text)
         THEN CASE WHEN SUBSTRING(d.date_text, d.last_paren_pos + 1, LEN(d.date_text) - d.last_paren_pos - 1) <> N'?'
                   THEN NULLIF(LTRIM(RTRIM(REPLACE(SUBSTRING(d.date_text, d.last_paren_pos + 1, LEN(d.date_text) - d.last_paren_pos - 1), N' [?]', N''))), N'') END
         END AS period_or_ruler_raw,
    CASE WHEN d.places_raw LIKE N'Place of discovery%' THEN N'discovery'
         WHEN d.places_raw LIKE N'Place of origin%'    THEN N'origin'
         WHEN d.places_raw IS NOT NULL                 THEN N'other' END                                                                    AS place_type,
    NULLIF(LTRIM(RTRIM(CASE WHEN CHARINDEX(N':', d.places_raw) > 0 THEN SUBSTRING(d.places_raw, CHARINDEX(N':', d.places_raw) + 1, 400) END)), N'') AS place_name,
    CAST(CASE WHEN d.location_raw IS NULL THEN NULL WHEN d.location_raw LIKE N'non expos%' THEN 0 ELSE 1 END AS BIT)                      AS is_on_display,
    N'https://collections.louvre.fr/ark:/53355/' + d.ark                                                                                    AS source_url
INTO silver.louvre_objects
FROM d;
GO

/* ===== 4. WIKIDATA PHARAOHS ===== (the export repeats some rulers on two rows with the same Q number: silver keeps ONE row per Q number) */
IF OBJECT_ID(N'silver.wikidata_rulers', N'U') IS NOT NULL DROP TABLE silver.wikidata_rulers;
IF OBJECT_ID(N'silver.ruler_alias',     N'U') IS NOT NULL DROP TABLE silver.ruler_alias;
GO
WITH r AS (
    SELECT
        CASE WHEN CHARINDEX(N'/', [item]) > 0 THEN RIGHT(LTRIM(RTRIM([item])), CHARINDEX(N'/', REVERSE(LTRIM(RTRIM([item])))) - 1)
             ELSE LTRIM(RTRIM([item])) END           AS qid,
        NULLIF(LTRIM(RTRIM([itemLabel])), N'')       AS label,
        NULLIF(LTRIM(RTRIM([itemDescription])), N'') AS description,
        NULLIF(LTRIM(RTRIM([itemAltLabel])), N'')    AS alt_labels,
        CAST(CASE WHEN [itemLabel] LIKE N'Q[0-9]%' THEN 1 ELSE 0 END AS BIT) AS is_unlabeled
    FROM bronze.wikidata_pharaohs_raw
), o AS (
    SELECT r.qid, r.label, r.description, r.alt_labels, r.is_unlabeled,
           ROW_NUMBER() OVER (PARTITION BY r.qid
                              ORDER BY CASE WHEN r.label IS NULL THEN 1 ELSE 0 END, LEN(COALESCE(r.alt_labels, N'')) DESC) AS rn
    FROM r
)
SELECT qid, label, description, alt_labels, is_unlabeled
INTO silver.wikidata_rulers
FROM o WHERE rn = 1;
GO
-- one row per name a ruler is known by (main label + every alternative label), with a spelling-tolerant key
SELECT DISTINCT x.qid, x.alias, silver.fn_norm_ruler(x.alias) AS alias_norm
INTO silver.ruler_alias
FROM (
    SELECT r.qid, r.label AS alias FROM silver.wikidata_rulers r WHERE r.label IS NOT NULL AND r.is_unlabeled = 0
    UNION
    SELECT r.qid, LTRIM(RTRIM(s.value)) FROM silver.wikidata_rulers r
           CROSS APPLY STRING_SPLIT(r.alt_labels, N',') s WHERE r.alt_labels IS NOT NULL
) x
WHERE x.alias IS NOT NULL AND x.alias <> N'';
GO

/* ===== 5. WIKIDATA SITES ===== (coordinates arrive as  Point(lon lat) ) */
IF OBJECT_ID(N'silver.wikidata_sites', N'U') IS NOT NULL DROP TABLE silver.wikidata_sites;
IF OBJECT_ID(N'silver.site_alias',     N'U') IS NOT NULL DROP TABLE silver.site_alias;
GO
DECLARE @item_expr NVARCHAR(300) =
    CASE WHEN COL_LENGTH(N'bronze.wikidata_sites_raw', N'item') IS NOT NULL
         THEN N'CASE WHEN CHARINDEX(N''/'', [item]) > 0 THEN RIGHT(LTRIM(RTRIM([item])), CHARINDEX(N''/'', REVERSE(LTRIM(RTRIM([item])))) - 1) ELSE LTRIM(RTRIM([item])) END'
         ELSE N'CAST(NULL AS NVARCHAR(100))' END;
DECLARE @sql NVARCHAR(MAX) = N'
SELECT ' + @item_expr + N' AS qid,
    NULLIF(LTRIM(RTRIM([itemLabel])), N'''')    AS label,
    NULLIF(LTRIM(RTRIM([itemAltLabel])), N'''') AS alt_labels,
    TRY_CAST(CASE WHEN [coordinates] LIKE N''Point(% %)'' THEN SUBSTRING([coordinates], 7, CHARINDEX(N'' '', [coordinates]) - 7) END AS FLOAT) AS lon,
    TRY_CAST(CASE WHEN [coordinates] LIKE N''Point(% %)'' THEN SUBSTRING([coordinates], CHARINDEX(N'' '', [coordinates]) + 1, LEN([coordinates]) - CHARINDEX(N'' '', [coordinates]) - 1) END AS FLOAT) AS lat
INTO silver.wikidata_sites
FROM bronze.wikidata_sites_raw;';
EXEC sys.sp_executesql @sql;
GO
SELECT DISTINCT x.label, x.alias, silver.fn_norm_site(x.alias) AS alias_norm, x.lat, x.lon, x.qid
INTO silver.site_alias
FROM (
    SELECT s.qid, s.label, s.label AS alias, s.lat, s.lon FROM silver.wikidata_sites s WHERE s.label IS NOT NULL
    UNION
    SELECT s.qid, s.label, LTRIM(RTRIM(a.value)), s.lat, s.lon FROM silver.wikidata_sites s
           CROSS APPLY STRING_SPLIT(s.alt_labels, N',') a WHERE s.alt_labels IS NOT NULL AND s.label IS NOT NULL
) x
WHERE x.alias IS NOT NULL AND x.alias <> N'';
GO

/* ===== 6. PLEIADES ===== (box around Egypt is wide: in_egypt_core marks the points clearly inside Egypt;
                           the rest is the edge strip (Sinai / Israel border / Sudan / Libya) kept but flagged) */
IF OBJECT_ID(N'silver.pleiades_places', N'U') IS NOT NULL DROP TABLE silver.pleiades_places;
GO
SELECT
    TRY_CAST(NULLIF(LTRIM(RTRIM([id])), N'') AS BIGINT)                                   AS pleiades_id,
    NULLIF(LTRIM(RTRIM([title])), N'')                                                    AS title,
    NULLIF(LTRIM(RTRIM([description])), N'')                                              AS description,
    NULLIF(LTRIM(RTRIM([featureTypes])), N'')                                             AS feature_types,
    NULLIF(LTRIM(RTRIM([timePeriods])), N'')                                              AS time_periods,
    NULLIF(LTRIM(RTRIM([locationPrecision])), N'')                                        AS location_precision,
    TRY_CAST(NULLIF(LTRIM(RTRIM([reprLat])), N'') AS FLOAT)                               AS lat,
    TRY_CAST(NULLIF(LTRIM(RTRIM([reprLong])), N'') AS FLOAT)                              AS lon,
    TRY_CAST(TRY_CAST(NULLIF(LTRIM(RTRIM([minDate])), N'') AS DECIMAL(12,2)) AS INT)      AS min_year,
    TRY_CAST(TRY_CAST(NULLIF(LTRIM(RTRIM([maxDate])), N'') AS DECIMAL(12,2)) AS INT)      AS max_year,
    CAST(CASE WHEN TRY_CAST([reprLat] AS FLOAT) BETWEEN 22.0 AND 31.7
               AND TRY_CAST([reprLong] AS FLOAT) BETWEEN 24.7 AND 34.3 THEN 1 ELSE 0 END AS BIT) AS in_egypt_core,
    N'https://pleiades.stoa.org/places/' + NULLIF(LTRIM(RTRIM([id])), N'')                AS source_url
INTO silver.pleiades_places
FROM bronze.pleiades_places_raw;
GO

/* ===== 7. LINK: Met site name -> Wikidata site =====
   The Met subregion text and every Wikidata site name / alias are compared after normalising both sides (silver.fn_norm_site).
   Match tiers, best first:  0 manual list (two names checked by hand)  1 whole name  2 name without trailing north / south
                             3 the part before the first comma  4 the name inside parentheses                        */
IF OBJECT_ID(N'silver.met_site_link', N'U') IS NOT NULL DROP TABLE silver.met_site_link;
GO
WITH names AS (
    SELECT subregion_main, COUNT(*) AS objects_n
    FROM silver.met_objects
    WHERE subregion_main IS NOT NULL
    GROUP BY subregion_main
), nk AS (
    SELECT n.subregion_main, n.objects_n,
           silver.fn_norm_site(n.subregion_main) AS k1,
           silver.fn_norm_site(CASE WHEN CHARINDEX(N',', n.subregion_main) > 0
                                    THEN LEFT(n.subregion_main, CHARINDEX(N',', n.subregion_main) - 1) END) AS k2,
           silver.fn_norm_site(CASE WHEN CHARINDEX(N'(', n.subregion_main) > 0
                                     AND CHARINDEX(N')', n.subregion_main) > CHARINDEX(N'(', n.subregion_main)
                                    THEN SUBSTRING(n.subregion_main, CHARINDEX(N'(', n.subregion_main) + 1,
                                                   CHARINDEX(N')', n.subregion_main) - CHARINDEX(N'(', n.subregion_main) - 1) END) AS k3
    FROM names n
), nk2 AS (
    SELECT k.subregion_main, k.objects_n, k.k1, k.k2, k.k3,
           CASE WHEN k.k1 LIKE N'% north' OR k.k1 LIKE N'% south' THEN LEFT(k.k1, LEN(k.k1) - 6) END AS k4
    FROM nk k
), cand AS (
    SELECT k.subregion_main, a.qid, a.label, a.lat, a.lon,
           CASE WHEN a.alias_norm = k.k1 THEN 1 WHEN a.alias_norm = k.k4 THEN 2 WHEN a.alias_norm = k.k2 THEN 3 ELSE 4 END AS tier
    FROM nk2 k
    JOIN silver.site_alias a ON a.alias_norm IN (k.k1, k.k2, k.k3, k.k4)
    UNION ALL
    SELECT k.subregion_main, s.qid, s.label, s.lat, s.lon, 0
    FROM nk2 k
    JOIN (VALUES (N'southern assasif', N'Q286631'), (N'nag el deir', N'Q1479631')) m (name_key, qid) ON m.name_key IN (k.k1, k.k2)
    JOIN (SELECT DISTINCT qid, label, lat, lon FROM silver.site_alias) s ON s.qid = m.qid
), ranked AS (
    SELECT c.subregion_main, c.qid, c.label, c.lat, c.lon, c.tier,
           ROW_NUMBER() OVER (PARTITION BY c.subregion_main
                              ORDER BY c.tier, CASE WHEN c.lat IS NULL THEN 1 ELSE 0 END, c.qid) AS rn
    FROM cand c
)
SELECT n.subregion_main, n.objects_n, c.qid AS wikidata_qid, c.label AS wikidata_label, c.lat, c.lon,
       CASE c.tier WHEN 0 THEN N'manual (approximate area)'
                   WHEN 1 THEN N'exact'
                   WHEN 2 THEN N'base name (north/south removed)'
                   WHEN 3 THEN N'before the comma (main site)'
                   WHEN 4 THEN N'name in parentheses'
                   ELSE N'no match' END AS match_type
INTO silver.met_site_link
FROM names n
LEFT JOIN ranked c ON c.subregion_main = n.subregion_main AND c.rn = 1;
GO

/* ===== 7b. LINK: Louvre place name and Cleveland find spot -> Wikidata site =====
   The Louvre writes its place names in French ("Medamoud", "Edfou", "Assiout") and often with a "(?)"; Cleveland has only a few find spots.
   Both sides are compared without accents (silver.fn_ascii after silver.fn_norm_site, which also drops the "(?)").
   A text with several places ("El-Amrah ; Abydos", "Fayoum / Place of origin : Crocodilopolis") is split; the FIRST part that finds a Wikidata site is used (is_multi_place = 1).
   Match types, best first:  manual (spelling corrected by hand) / manual (approximate area) = a hand-checked name from silver.site_text_fix (found with D12; the corrected
                             spelling goes through the same match; "approximate area" = the museum names a place inside or around the Wikidata site, as for the Met);
                             exact (accent-free) = the whole name;  before the comma (main site) = the part before the first comma.
   When several Wikidata sites fit the same name, the one with coordinates and the lowest Q number is taken (the same rule as for the Met); candidates says how many fit.
   Gold takes the link of the Met first (a text that is also a Met Subregion), then this one. */
IF OBJECT_ID(N'silver.site_text_link', N'U') IS NOT NULL DROP TABLE silver.site_text_link;
IF OBJECT_ID(N'silver.site_text_fix',  N'U') IS NOT NULL DROP TABLE silver.site_text_fix;
GO
CREATE TABLE silver.site_text_fix (
    site_key   NVARCHAR(400) NOT NULL PRIMARY KEY,
    site_text  NVARCHAR(400) NOT NULL,
    spelled_as NVARCHAR(400) NOT NULL,
    fix_kind   NVARCHAR(20)  NOT NULL,
    reason     NVARCHAR(400) NOT NULL
);
INSERT INTO silver.site_text_fix (site_key, site_text, spelled_as, fix_kind, reason)
SELECT silver.fn_ascii(silver.fn_norm_site(v.site_text)), v.site_text, v.spelled_as, v.fix_kind, v.reason
FROM (VALUES
    (N'Medamoud',                       N'Medamud',              N'spelling', N'French spelling of Medamud'),
    (N'Elephantine',                    N'Ruins of Elephantine', N'spelling', N'Wikidata has the site of the town as Ruins of Elephantine'),
    (N'Tresor de Tod',                  N'El-Tod',               N'area',     N'the Tod treasure was found at Tod (Wikidata: El-Tod)'),
    (N'Edfou',                          N'Temple of Edfu',       N'area',     N'Wikidata has Edfu only as the temple'),
    (N'Serapeum de Memphis',            N'Saqqara',              N'area',     N'the Serapeum of Memphis lies in the necropolis of Saqqara'),
    (N'Oumm el-Qaab',                   N'Umm el-Qa''ab',        N'spelling', N'French spelling of Umm el-Qa''ab (the royal cemetery of Abydos)'),
    (N'Zaouiyet el-Mayetin',            N'Zawyet el-Maiyitin',   N'spelling', N'French spelling of Zawyet el-Maiyitin'),
    (N'Assiout',                        N'Asyut',                N'spelling', N'French spelling of Asyut'),
    (N'Bab el-Gassous',                 N'Bab el-Gasus',         N'spelling', N'French spelling of Bab el-Gasus'),
    (N'Karnak Nord',                    N'Karnak',               N'area',     N'the north part of Karnak'),
    (N'East Karnak',                    N'Karnak',               N'area',     N'the east part of Karnak (Cleveland)'),
    (N'Thebes Ouest',                   N'Thebes',               N'area',     N'West Thebes is the west bank of Thebes'),
    (N'Gourna',                         N'Sheikh Abd el-Qurna',  N'area',     N'Gourna (Qurna) is the village around the necropolis of Sheikh Abd el-Qurna'),
    (N'Cheikh Abd-el-Gourna',           N'Sheikh Abd el-Qurna',  N'spelling', N'French spelling of Sheikh Abd el-Qurna'),
    (N'Tell el-Amarna',                 N'Amarna',               N'spelling', N'Tell el-Amarna is Amarna'),
    (N'Tell el-Yahoudiyeh',             N'Leontopolis',          N'spelling', N'Tell el-Yahudiya is the ancient Leontopolis (Wikidata keeps both names)'),
    (N'Abou Rawach',                    N'Abu Rawash',           N'spelling', N'French spelling of Abu Rawash'),
    (N'Giza',                           N'Giza Plateau',         N'area',     N'Giza: the plateau with the pyramids (Wikidata has no plain Giza site)'),
    (N'Dahchour',                       N'Dahshur',              N'spelling', N'French spelling of Dahshur'),
    (N'Boubastis',                      N'Bubastis',             N'spelling', N'French spelling of Bubastis'),
    (N'Oxyrhynchos',                    N'Oxyrhynchus',          N'spelling', N'Greek spelling of Oxyrhynchus'),
    (N'Gourob',                         N'Gurob',                N'spelling', N'French spelling of Gurob'),
    (N'Samannoud',                      N'Samannud',             N'spelling', N'French spelling of Samannud'),
    (N'Assassif',                       N'El-Assasif',           N'spelling', N'French spelling of El-Assasif'),
    (N'Medinet Habou',                  N'Medinet Habu',         N'spelling', N'French spelling of Medinet Habu'),
    (N'Licht',                          N'Lisht',                N'spelling', N'French spelling of Lisht'),
    (N'Saft el-Henneh',                 N'Saft el-Hinna',        N'spelling', N'French spelling of Saft el-Hinna'),
    (N'Vallee des Rois',                N'Valley of the Kings',  N'spelling', N'French name of the Valley of the Kings'),
    (N'Ermant',                         N'Hermonthis',           N'spelling', N'Ermant (Armant) is the ancient Hermonthis'),
    (N'Deir el-Bercheh',                N'Deir el-Bersha',       N'spelling', N'French spelling of Deir el-Bersha'),
    (N'Saqqara-Nord',                   N'Saqqara',              N'area',     N'the north part of the Saqqara necropolis'),
    (N'petits souterrains',             N'Saqqara',              N'area',     N'the small vaults of the Serapeum at Saqqara (the same Louvre texts also give Saqqara as place of origin)'),
    (N'grands souterrains',             N'Saqqara',              N'area',     N'the great vaults of the Serapeum at Saqqara'),
    (N'Cachette du temple de Satet',    N'Ruins of Elephantine', N'area',     N'the temple of Satet stands on Elephantine island'),
    (N'temple de Satet',                N'Ruins of Elephantine', N'area',     N'the temple of Satet stands on Elephantine island'),
    (N'KV 17 tombe de Sethi Ier',       N'Valley of the Kings',  N'area',     N'KV = a tomb in the Valley of the Kings'),
    (N'KV 22 tombe d''Amenhotep III',   N'Valley of the Kings',  N'area',     N'KV = a tomb in the Valley of the Kings'),
    (N'Cachette royale TT 320',         N'Deir el-Bahari',       N'area',     N'the royal cache TT 320 was found at Deir el-Bahari'),
    (N'temple d''Hatchepsout',          N'Deir el-Bahari',       N'area',     N'the temple of Hatshepsut is at Deir el-Bahari'),
    (N'tombe de Khasekhemouy',          N'Umm el-Qa''ab',        N'area',     N'the royal tombs of the early dynasties lie at Umm el-Qa''ab (Abydos)'),
    (N'tombe de Djer',                  N'Umm el-Qa''ab',        N'area',     N'the royal tombs of the early dynasties lie at Umm el-Qa''ab (Abydos)'),
    (N'tombe de Peribsen',              N'Umm el-Qa''ab',        N'area',     N'the royal tombs of the early dynasties lie at Umm el-Qa''ab (Abydos)'),
    (N'montagne thebaine',              N'Thebes',               N'area',     N'the Theban mountain is the necropolis of Thebes'),
    (N'region thebaine',                N'Thebes',               N'area',     N'the Theban region'),
    (N'complexe funeraire de Djeser',   N'Saqqara',              N'area',     N'the funerary complex of Djoser is at Saqqara'),
    (N'complexe funeraire de Djedefre', N'Abu Rawash',           N'area',     N'the pyramid complex of Djedefre is at Abu Rawash')
) v (site_text, spelled_as, fix_kind, reason);
GO
IF OBJECT_ID(N'tempdb..#sa',  N'U') IS NOT NULL DROP TABLE #sa;
IF OBJECT_ID(N'tempdb..#st',  N'U') IS NOT NULL DROP TABLE #st;
IF OBJECT_ID(N'tempdb..#pc',  N'U') IS NOT NULL DROP TABLE #pc;
IF OBJECT_ID(N'tempdb..#pk0', N'U') IS NOT NULL DROP TABLE #pk0;
IF OBJECT_ID(N'tempdb..#pk',  N'U') IS NOT NULL DROP TABLE #pk;
GO
-- the Wikidata site names in their accent-free key form, once per alias
SELECT DISTINCT a.qid, a.label, a.lat, a.lon, silver.fn_ascii(a.alias_norm) AS alias_key
INTO #sa
FROM silver.site_alias a
WHERE a.alias_norm IS NOT NULL;
GO
-- the distinct place texts of the two museums (Louvre place name, Cleveland find spot of the core rows), with the number of objects
SELECT x.site_text, SUM(x.objects_n) AS objects_n
INTO #st
FROM (SELECT l.place_name AS site_text, COUNT(*) AS objects_n
      FROM silver.louvre_objects l
      WHERE l.place_name IS NOT NULL AND LEN(l.place_name) <= 450
      GROUP BY l.place_name
      UNION ALL
      SELECT c.find_spot, COUNT(*)
      FROM silver.cleveland_objects c
      WHERE c.is_egypt_culture = 1 AND c.find_spot IS NOT NULL AND LEN(c.find_spot) <= 450
      GROUP BY c.find_spot) x
GROUP BY x.site_text;
GO
-- one row per place of a text (a text with several places is split at ";" and at " / ", up to three places); a "Place of discovery :" prefix is cut off
WITH sp AS (
    SELECT t.site_text, r.s,
           CHARINDEX(N';', r.s)                                    AS a1,
           CHARINDEX(N';', r.s, CHARINDEX(N';', r.s) + 1)          AS a2
    FROM #st t
    CROSS APPLY (SELECT REPLACE(CAST(t.site_text AS NVARCHAR(450)), N' / ', N' ; ') AS s) r
), parts AS (
    SELECT p.site_text, v.part_no, LTRIM(RTRIM(v.part_raw)) AS part_raw
    FROM sp p
    CROSS APPLY (VALUES
        (1, CASE WHEN p.a1 > 0 THEN LEFT(p.s, p.a1 - 1) ELSE p.s END),
        (2, CASE WHEN p.a1 > 0 THEN SUBSTRING(p.s, p.a1 + 1, CASE WHEN p.a2 > 0 THEN p.a2 - p.a1 - 1 ELSE 450 END) END),
        (3, CASE WHEN p.a2 > 0 THEN SUBSTRING(p.s, p.a2 + 1, 450) END)) v (part_no, part_raw)
    WHERE v.part_raw IS NOT NULL
)
SELECT q.site_text, q.part_no,
       LTRIM(RTRIM(CASE WHEN LOWER(q.part_raw) LIKE N'%place of%:%' THEN SUBSTRING(q.part_raw, CHARINDEX(N':', q.part_raw) + 1, 450) ELSE q.part_raw END)) AS part_text
INTO #pc
FROM parts q;
GO
-- the match keys of every place, computed ONCE here (ka = the whole name, kb = the part before the first comma, kf = the hand-checked spelling when there is one)
SELECT c.site_text, c.part_no,
       silver.fn_ascii(silver.fn_norm_site(c.part_text)) AS ka,
       silver.fn_ascii(silver.fn_norm_site(CASE WHEN CHARINDEX(N',', c.part_text) > 0 THEN LEFT(c.part_text, CHARINDEX(N',', c.part_text) - 1) END)) AS kb
INTO #pk0
FROM #pc c;
GO
SELECT k.site_text, k.part_no, k.ka, k.kb,
       silver.fn_ascii(silver.fn_norm_site(f.spelled_as)) AS kf, f.fix_kind
INTO #pk
FROM #pk0 k
LEFT JOIN silver.site_text_fix f ON f.site_key = k.ka;
GO
WITH cand0 AS (
    SELECT k.site_text, k.part_no, k.fix_kind, a.qid, a.label, a.lat, a.lon, 0 AS tier
    FROM #pk k JOIN #sa a ON a.alias_key = k.kf
    UNION ALL
    SELECT k.site_text, k.part_no, k.fix_kind, a.qid, a.label, a.lat, a.lon, 1
    FROM #pk k JOIN #sa a ON a.alias_key = k.ka
    UNION ALL
    SELECT k.site_text, k.part_no, k.fix_kind, a.qid, a.label, a.lat, a.lon, 2
    FROM #pk k JOIN #sa a ON a.alias_key = k.kb
), cand AS (
    SELECT c.site_text, c.part_no, c.fix_kind, c.qid, c.label, c.lat, c.lon, MIN(c.tier) AS tier
    FROM cand0 c
    GROUP BY c.site_text, c.part_no, c.fix_kind, c.qid, c.label, c.lat, c.lon
), ranked AS (
    SELECT c.site_text, c.part_no, c.fix_kind, c.qid, c.label, c.lat, c.lon, c.tier,
           ROW_NUMBER() OVER (PARTITION BY c.site_text
                              ORDER BY c.part_no, c.tier, CASE WHEN c.lat IS NULL THEN 1 ELSE 0 END, TRY_CAST(SUBSTRING(c.qid, 2, 20) AS BIGINT), c.qid) AS rn,
           COUNT(*) OVER (PARTITION BY c.site_text, c.part_no, c.tier) AS candidates
    FROM cand c
), pn AS (
    SELECT site_text, COUNT(*) AS n_parts FROM #pc GROUP BY site_text
)
SELECT CAST(t.site_text AS NVARCHAR(450)) AS site_text, t.objects_n,
       r.qid AS wikidata_qid, r.label AS wikidata_label, r.lat, r.lon,
       CAST(CASE WHEN pn.n_parts > 1 THEN 1 ELSE 0 END AS BIT) AS is_multi_place,
       COALESCE(r.candidates, 0) AS candidates,
       CASE WHEN r.qid IS NULL THEN N'no match'
            WHEN r.tier = 0 AND r.fix_kind = N'area' THEN N'manual (approximate area)'
            WHEN r.tier = 0 THEN N'manual (spelling corrected by hand)'
            WHEN r.tier = 1 THEN N'exact (accent-free)'
            ELSE N'before the comma (main site)' END AS match_type
INTO silver.site_text_link
FROM #st t
JOIN pn ON pn.site_text = t.site_text
LEFT JOIN ranked r ON r.site_text = t.site_text AND r.rn = 1;
GO
DROP TABLE #pk;
DROP TABLE #pk0;
DROP TABLE #pc;
DROP TABLE #st;
DROP TABLE #sa;
GO

/* ===== 8. LINK: Met reign text -> Wikidata ruler =====
   silver.fn_ruler_name extracts the first ruler named in the text; both sides are compared after normalising the spelling (silver.fn_norm_ruler).
   ruler_name_clean = the Wikidata label when linked, otherwise the name as extracted from the Met text (so unlinked rulers keep a usable name).
   Match types:  exact = one Wikidata ruler has this name;  ends with the name = the Wikidata label is a longer name ending with it (e.g. "Djedkare Isesi" for "Isesi");
                 manual correction = a hand-checked Q number from silver.met_ruler_fix (tier 0, it wins over every other match);
                 ambiguous = several different Wikidata rulers carry the name: such a text is NOT linked ("several rulers fit (not linked)", set right after the table is built). */
IF OBJECT_ID(N'silver.met_ruler_link', N'U') IS NOT NULL DROP TABLE silver.met_ruler_link;
IF OBJECT_ID(N'silver.met_ruler_fix',  N'U') IS NOT NULL DROP TABLE silver.met_ruler_fix;
GO
/* Hand-checked corrections (found with D8_improvement_probe.sql and D9_ruler_lookup_and_audit.sql, each Q number read from the Wikidata table).
   ruler_text = the ruler name as silver.fn_ruler_name extracts it from the reign text; the match key is computed from it here, the same way as in the link below.
   A correction is used only where the plain match fails or picks the wrong one: a spelling that Wikidata writes differently, a throne name, a text that names two rulers
   joined by a hyphen (the first one is taken, as in every other two-ruler text), or two Wikidata items that carry the same name.
   Texts that stay unlinked ON PURPOSE (several rulers fit and the text does not say which): Ankhkheperure, Apophis, Artaxerxes, Necho I or II, Sobekemsaf, Merenre or Pepy II,
   Cludius or Nero, Tao I, Menkheperre, Philadelphos, Sehetepibre II, Ramesses and Sobekhotep without a number; and names Wikidata does not have: Horus Khabau, Iaib, Khauserre, Qaa. */
CREATE TABLE silver.met_ruler_fix (
    ruler_key  NVARCHAR(400) NOT NULL PRIMARY KEY,
    ruler_text NVARCHAR(400) NOT NULL,
    qid        NVARCHAR(20)  NOT NULL,
    reason     NVARCHAR(400) NOT NULL
);
INSERT INTO silver.met_ruler_fix (ruler_key, ruler_text, qid, reason)
SELECT silver.fn_norm_ruler(v.ruler_text), v.ruler_text, v.qid, v.reason
FROM (VALUES
    (N'Ahmose',                      N'Q7222',     N'Wikidata also has a queen consort called Ahmose (Q240256); the Met "reign of Ahmose" names the 18th-dynasty king Ahmose I'),
    (N'Sheshi',                      N'Q14318465', N'two Wikidata items are called Sheshi; Q14318465 is the 14th-dynasty king (the same one the Louvre correction uses), Q880139 has no description'),
    (N'Sebekhotep I',                N'Q18980',    N'two Wikidata items carry the name Sobekhotep I; Q18980 has it as its label, the other one (Q561538) only as an alias'),
    (N'Aha',                         N'Q106771',   N'Aha is Hor-Aha'),
    (N'Shebitqo',                    N'Q434547',   N'spelling: Wikidata writes Shebitku (Shabataka)'),
    (N'Tao II',                      N'Q31526',    N'Tao II is Seqenenre Tao'),
    (N'Khafre',                      N'Q199861',   N'spelling: Wikidata writes Khafra'),
    (N'Niuserre',                    N'Q269200',   N'Wikidata writes Nyuserre Ini'),
    (N'Khayan',                      N'Q440496',   N'spelling: Wikidata writes Khyan'),
    (N'Merneferre Aya',              N'Q411850',   N'Wikidata writes Merneferre Ay'),
    (N'Nebirierau I',                N'Q888284',   N'spelling: Wikidata writes Nebiryraw I'),
    (N'Ptolemy II',                  N'Q39576',    N'Wikidata writes Ptolemy II Philadelphus'),
    (N'Ptolemy II Philadelphos',     N'Q39576',    N'spelling: Wikidata writes Ptolemy II Philadelphus'),
    (N'Ptolemy III Euergetes I',     N'Q39602',    N'Wikidata writes Ptolemy III Euergetes'),
    (N'Aye',                         N'Q146029',   N'spelling: Wikidata writes Ay (the Met also writes Aya, which already matches)'),
    (N'Bakenrenef',                  N'Q510515',   N'spelling: Wikidata writes Bakenranef (Bocchoris)'),
    (N'Merenre I',                   N'Q269209',   N'Merenre I is Merenre Nemtyemsaf I'),
    (N'Meribre Khety',               N'Q13140741', N'spelling: Wikidata writes Meryibre Khety'),
    (N'Neferirkare',                 N'Q268576',   N'Neferirkare without a number is Neferirkare Kakai (the other one is Neferirkare II)'),
    (N'Nekau',                       N'Q125102',   N'"Nekau (Necho) II" is Necho II (the name is extracted as Nekau)'),
    (N'Pasebakhenniut',              N'Q380676',   N'Pasebakhenniut is Psusennes I'),
    (N'Psammuthis',                  N'Q879122',   N'Psammuthis is Psammuthes'),
    (N'Ptolemy IV-V Coregency',      N'Q39595',    N'a text that names two rulers joined by a hyphen: the first, Ptolemy IV Philopator, is taken'),
    (N'Radjedef',                    N'Q209397',   N'Radjedef is Djedefre'),
    (N'Senwosret III-Amenemhat III', N'Q19248',    N'a text that names two rulers joined by a hyphen: the first, Senusret III, is taken'),
    (N'Sethnakht',                   N'Q312402',   N'spelling: Wikidata writes Setnakhte'),
    (N'Shoshonq IV',                 N'Q781765',   N'spelling: Wikidata writes Sheshonk IV'),
    (N'Smendes I',                   N'Q336395',   N'Wikidata writes Smendes (the first of the 21st dynasty)'),
    (N'Takeloth II',                 N'Q560026',   N'spelling: Wikidata writes Takelot II'),
    (N'Ramesses IV-VI.',             N'Q1532',     N'a text that names several rulers joined by a hyphen: the first, Ramesses IV, is taken'),
    (N'Thutmose III-Amenhotep II',   N'Q157899',   N'a text that names two rulers joined by a hyphen: the first, Thutmose III, is taken'),
    (N'Amenhotep III-Akhenaten',     N'Q42606',    N'a text that names two rulers joined by a hyphen: the first, Amenhotep III, is taken'),
    (N'Seankhkare Mentuhotep III',   N'Q310278',   N'throne name in front of Mentuhotep III'),
    (N'Tanwetamani',                 N'Q434535',   N'spelling: Wikidata writes Tanutamani'),
    (N'Amenemhat Senbef',            N'Q15150319', N'Wikidata writes Amenemhat Senebef with accents')
) v (ruler_text, qid, reason);
GO
WITH names AS (
    SELECT reign_raw, COUNT(*) AS objects_n,
           silver.fn_ruler_name(reign_raw) AS ruler_text,
           CAST(CASE WHEN reign_raw LIKE N'%' + NCHAR(8211) + N'%' OR reign_raw LIKE N'% and %' OR reign_raw LIKE N'% to %' THEN 1 ELSE 0 END AS BIT) AS is_multi_ruler
    FROM silver.met_objects
    WHERE reign_raw IS NOT NULL
    GROUP BY reign_raw
), nk AS (
    SELECT n.reign_raw, n.objects_n, n.ruler_text, n.is_multi_ruler, silver.fn_norm_ruler(n.ruler_text) AS k1
    FROM names n
), cand AS (
    SELECT k.reign_raw, a.qid, MIN(CASE WHEN a.alias_norm = k.k1 THEN 1 ELSE 2 END) AS tier
    FROM nk k
    JOIN silver.ruler_alias a ON a.alias_norm = k.k1 OR (LEN(k.k1) >= 5 AND a.alias_norm LIKE N'% ' + k.k1)
    GROUP BY k.reign_raw, a.qid
    UNION ALL
    SELECT k.reign_raw, f.qid, 0 AS tier                                   -- tier 0 = hand-checked correction (silver.met_ruler_fix)
    FROM nk k
    JOIN silver.met_ruler_fix f ON f.ruler_key = k.k1
), best AS (
    SELECT c.reign_raw, c.qid, c.tier, MIN(c.tier) OVER (PARTITION BY c.reign_raw) AS best_tier
    FROM cand c
), pick AS (
    SELECT b.reign_raw, b.qid, b.tier,
           COUNT(*) OVER (PARTITION BY b.reign_raw)                            AS candidates,
           ROW_NUMBER() OVER (PARTITION BY b.reign_raw ORDER BY TRY_CAST(SUBSTRING(b.qid, 2, 20) AS BIGINT), b.qid) AS rn
    FROM best b
    WHERE b.tier = b.best_tier
)
SELECT k.reign_raw, k.objects_n, k.ruler_text, k.is_multi_ruler,
       p.qid AS wikidata_qid, r.label AS wikidata_label,
       COALESCE(r.label, k.ruler_text) AS ruler_name_clean,
       COALESCE(p.candidates, 0) AS candidates,
       CASE WHEN p.qid IS NULL THEN N'no match'
            WHEN p.tier = 0 THEN N'manual correction (see silver.met_ruler_fix)'
            WHEN p.candidates > 1 THEN N'ambiguous (first taken)'
            WHEN p.tier = 1 THEN N'exact'
            ELSE N'ends with the name (throne-name prefix)' END AS match_type
INTO silver.met_ruler_link
FROM nk k
LEFT JOIN pick p ON p.reign_raw = k.reign_raw AND p.rn = 1
LEFT JOIN silver.wikidata_rulers r ON r.qid = p.qid;
GO

/* A text that still fits several rulers after the corrections (for example "Ramesses" without a number) is NOT linked: taking the lowest Q number would be a guess.
   It says so in match_type, as the Louvre link does ("several rulers fit (not linked)"), and keeps the name as written. */
UPDATE silver.met_ruler_link
SET wikidata_qid = NULL, wikidata_label = NULL, ruler_name_clean = ruler_text,
    match_type = N'several rulers fit (not linked)'
WHERE match_type = N'ambiguous (first taken)';
GO

/* ===== 8a. LINK: Cleveland Culture text -> Wikidata ruler =====
   Cleveland has no ruler column. About one core piece in ten says it inside the Culture text:
   "Egypt, New Kingdom (1540-1069 BCE), Dynasty 18, reign of Amenhotep III (1390-1352 BCE)".
   The ruler is cut out of the text after "reign of " (silver.fn_ruler_name, the same function as for the Met), then matched exactly as the Met reign text is:
   exact = one Wikidata ruler has this name;  ends with the name = the Wikidata label is a longer name ending with it;
   spelling corrected by hand = the museum spelling is not the Wikidata spelling (the corrected spelling is in silver.cleveland_ruler_name_fix and goes through the same match);
   several rulers fit = NOT linked.  Rulers who are not pharaohs (the Fatimid caliphs, the Tulunid emir) find no Wikidata ruler and stay "no match": those pieces keep no ruler.
   is_multi_ruler = 1 when the text names more than one ruler ("Hatshepsut or Tuthmosis III", "Amenemhat II to Sesostris III"); the first one is taken, as in the Met.
   "or later" and "probably" stay in the original text, which Gold keeps on every artifact. */
IF OBJECT_ID(N'silver.cleveland_ruler_link',     N'U') IS NOT NULL DROP TABLE silver.cleveland_ruler_link;
IF OBJECT_ID(N'silver.cleveland_ruler_name_fix', N'U') IS NOT NULL DROP TABLE silver.cleveland_ruler_name_fix;
GO
CREATE TABLE silver.cleveland_ruler_name_fix (
    ruler_key  NVARCHAR(400) NOT NULL PRIMARY KEY,
    ruler_text NVARCHAR(400) NOT NULL,
    spelled_as NVARCHAR(400) NOT NULL,
    reason     NVARCHAR(400) NOT NULL
);
INSERT INTO silver.cleveland_ruler_name_fix (ruler_key, ruler_text, spelled_as, reason)
SELECT silver.fn_norm_ruler(v.ruler_text), v.ruler_text, v.spelled_as, v.reason
FROM (VALUES
    (N'Nyuserre',                         N'Nyuserre Ini',       N'Wikidata writes the full name Nyuserre Ini'),
    (N'Ptolemy I',                        N'Ptolemy I Soter',    N'Wikidata writes Ptolemy I Soter'),
    (N'Seti 1',                           N'Seti I',             N'the museum writes the number as a digit'),
    (N'Shosheng I',                       N'Shoshenq I',         N'spelling: a typing slip for Shoshenq I'),
    (N'Psammetichus II-Apries',           N'Psamtik II',         N'a text that names two rulers joined by a hyphen: the first, Psamtik II, is taken'),
    (N'Alexander III [The Great}',        N'Alexander the Great', N'the museum writes the epithet in brackets (with a typing slip)')
) v (ruler_text, spelled_as, reason);
GO
WITH names AS (
    SELECT c.culture AS reign_raw, COUNT(*) AS objects_n,
           CAST(SUBSTRING(c.culture, CHARINDEX(N'reign of ', LOWER(c.culture)), 400) AS NVARCHAR(400)) AS reign_part
    FROM silver.cleveland_objects c
    WHERE c.is_egypt_culture = 1 AND c.culture IS NOT NULL AND LOWER(c.culture) LIKE N'%reign of %'
    GROUP BY c.culture
), nk AS (
    SELECT n.reign_raw, n.objects_n, n.reign_part, silver.fn_ruler_name(n.reign_part) AS ruler_text,
           REPLACE(LOWER(n.reign_part), N' or later', N'') AS lp
    FROM names n
), nm AS (
    SELECT k.reign_raw, k.objects_n, k.ruler_text,
           CAST(CASE WHEN k.lp LIKE N'% or %' OR k.lp LIKE N'% to %' OR k.lp LIKE N'% and %'
                       OR CHARINDEX(N'reign of ', k.lp, 10) > 0
                       OR k.ruler_text LIKE N'% [IVX]%-%' THEN 1 ELSE 0 END AS BIT) AS is_multi_ruler,
           CAST(CASE WHEN f.ruler_key IS NULL THEN 0 ELSE 1 END AS BIT) AS is_fixed,
           COALESCE(silver.fn_norm_ruler(f.spelled_as), silver.fn_norm_ruler(k.ruler_text)) AS k1
    FROM nk k
    LEFT JOIN silver.cleveland_ruler_name_fix f ON f.ruler_key = silver.fn_norm_ruler(k.ruler_text)
), cand AS (
    SELECT k.reign_raw, a.qid, MIN(CASE WHEN a.alias_norm = k.k1 THEN 1 ELSE 2 END) AS tier
    FROM nm k
    JOIN silver.ruler_alias a ON a.alias_norm = k.k1 OR (LEN(k.k1) >= 5 AND a.alias_norm LIKE N'% ' + k.k1)
    GROUP BY k.reign_raw, a.qid
), best AS (
    SELECT c.reign_raw, c.qid, c.tier, MIN(c.tier) OVER (PARTITION BY c.reign_raw) AS best_tier
    FROM cand c
), pick AS (
    SELECT b.reign_raw, b.qid, b.tier,
           COUNT(*) OVER (PARTITION BY b.reign_raw)                            AS candidates,
           ROW_NUMBER() OVER (PARTITION BY b.reign_raw ORDER BY TRY_CAST(SUBSTRING(b.qid, 2, 20) AS BIGINT), b.qid) AS rn
    FROM best b
    WHERE b.tier = b.best_tier
)
SELECT k.reign_raw, k.objects_n, k.ruler_text, k.is_multi_ruler,
       p.qid AS wikidata_qid, r.label AS wikidata_label,
       COALESCE(r.label, k.ruler_text) AS ruler_name_clean,
       COALESCE(p.candidates, 0) AS candidates,
       CASE WHEN p.qid IS NULL THEN N'no match'
            WHEN p.candidates > 1 THEN N'ambiguous (first taken)'
            WHEN k.is_fixed = 1 THEN N'spelling corrected by hand (see silver.cleveland_ruler_name_fix)'
            WHEN p.tier = 1 THEN N'exact'
            ELSE N'ends with the name (throne-name prefix)' END AS match_type
INTO silver.cleveland_ruler_link
FROM nm k
LEFT JOIN pick p ON p.reign_raw = k.reign_raw AND p.rn = 1
LEFT JOIN silver.wikidata_rulers r ON r.qid = p.qid;
GO
UPDATE silver.cleveland_ruler_link
SET wikidata_qid = NULL, wikidata_label = NULL, ruler_name_clean = ruler_text,
    match_type = N'several rulers fit (not linked)'
WHERE match_type = N'ambiguous (first taken)';
GO

/* ===== 8b-1. helpers for the French text ===== */

-- lower case and no accents (the letters that appear in French and in the transliterated Egyptian names)
CREATE OR ALTER FUNCTION silver.fn_ascii (@s NVARCHAR(4000))
RETURNS NVARCHAR(4000)
AS
BEGIN
    IF @s IS NULL RETURN NULL;
    DECLARE @r NVARCHAR(4000) = LOWER(@s);
    SET @r = REPLACE(@r, NCHAR(224), N'a');  SET @r = REPLACE(@r, NCHAR(225), N'a');  SET @r = REPLACE(@r, NCHAR(226), N'a');
    SET @r = REPLACE(@r, NCHAR(227), N'a');  SET @r = REPLACE(@r, NCHAR(228), N'a');  SET @r = REPLACE(@r, NCHAR(229), N'a');
    SET @r = REPLACE(@r, NCHAR(257), N'a');
    SET @r = REPLACE(@r, NCHAR(231), N'c');
    SET @r = REPLACE(@r, NCHAR(232), N'e');  SET @r = REPLACE(@r, NCHAR(233), N'e');  SET @r = REPLACE(@r, NCHAR(234), N'e');  SET @r = REPLACE(@r, NCHAR(235), N'e');
    SET @r = REPLACE(@r, NCHAR(236), N'i');  SET @r = REPLACE(@r, NCHAR(237), N'i');  SET @r = REPLACE(@r, NCHAR(238), N'i');  SET @r = REPLACE(@r, NCHAR(239), N'i');
    SET @r = REPLACE(@r, NCHAR(299), N'i');
    SET @r = REPLACE(@r, NCHAR(241), N'n');
    SET @r = REPLACE(@r, NCHAR(242), N'o');  SET @r = REPLACE(@r, NCHAR(243), N'o');  SET @r = REPLACE(@r, NCHAR(244), N'o');  SET @r = REPLACE(@r, NCHAR(245), N'o');  SET @r = REPLACE(@r, NCHAR(246), N'o');
    SET @r = REPLACE(@r, NCHAR(249), N'u');  SET @r = REPLACE(@r, NCHAR(250), N'u');  SET @r = REPLACE(@r, NCHAR(251), N'u');  SET @r = REPLACE(@r, NCHAR(252), N'u');
    SET @r = REPLACE(@r, NCHAR(363), N'u');
    SET @r = REPLACE(@r, NCHAR(255), N'y');
    SET @r = REPLACE(@r, NCHAR(230), N'ae'); SET @r = REPLACE(@r, NCHAR(339), N'oe');
    SET @r = REPLACE(@r, NCHAR(353), N's');  SET @r = REPLACE(@r, NCHAR(7779), N's');
    SET @r = REPLACE(@r, NCHAR(7717), N'h'); SET @r = REPLACE(@r, NCHAR(7723), N'h');
    SET @r = REPLACE(@r, NCHAR(7791), N't'); SET @r = REPLACE(@r, NCHAR(7693), N'd');
    SET @r = REPLACE(@r, NCHAR(8217), N'''');
    RETURN @r;
END
GO

-- French ruler name -> the key used for matching (accents removed, French spelling turned into the English one, then the Met spelling variants)
-- whole words only: every word is padded with spaces, so "claude" never changes a part of another word
CREATE OR ALTER FUNCTION silver.fn_norm_ruler_fr (@s NVARCHAR(4000))
RETURNS NVARCHAR(4000)
AS
BEGIN
    DECLARE @r NVARCHAR(4000) = silver.fn_ascii(silver.fn_norm(@s));
    IF @r IS NULL RETURN NULL;
    SET @r = N' ' + @r + N' ';
    -- phrases first
    SET @r = REPLACE(@r, N' alexandre le grand ', N' alexander the great ');
    SET @r = REPLACE(@r, N' antonin le pieux ',   N' antoninus pius ');
    SET @r = REPLACE(@r, N' marc aurele ',        N' marcus aurelius ');
    SET @r = REPLACE(@r, N' septime severe ',     N' septimius severus ');
    SET @r = REPLACE(@r, N' severe alexandre ',   N' severus alexander ');
    -- Egyptian kings
    SET @r = REPLACE(@r, N' thoutmosis ',   N' thutmose ');
    SET @r = REPLACE(@r, N' thoutmes ',     N' thutmose ');
    SET @r = REPLACE(@r, N' amenophis ',    N' amenhotep ');
    SET @r = REPLACE(@r, N' sethi ',        N' seti ');
    SET @r = REPLACE(@r, N' toutankhamon ', N' tutankhamun ');
    SET @r = REPLACE(@r, N' hatchepsout ',  N' hatshepsut ');
    SET @r = REPLACE(@r, N' akhenaton ',    N' akhenaten ');
    SET @r = REPLACE(@r, N' psammetique ',  N' psamtik ');
    SET @r = REPLACE(@r, N' nekao ',        N' necho ');
    SET @r = REPLACE(@r, N' montouhotep ',  N' mentuhotep ');
    SET @r = REPLACE(@r, N' senousret ',    N' senusret ');
    SET @r = REPLACE(@r, N' chechonq ',     N' shoshenq ');
    SET @r = REPLACE(@r, N' psousennes ',   N' psusennes ');
    SET @r = REPLACE(@r, N' amenmes ',      N' amenmesse ');
    SET @r = REPLACE(@r, N' khasekhemouy ', N' khasekhemwy ');
    SET @r = REPLACE(@r, N' siamon ',       N' siamun ');
    SET @r = REPLACE(@r, N' chabaka ',      N' shabaka ');
    SET @r = REPLACE(@r, N' chechi ',       N' sheshi ');
    SET @r = REPLACE(@r, N' ahmosis ',      N' ahmose i ');
    SET @r = REPLACE(@r, N' snefrou ',      N' sneferu ');
    SET @r = REPLACE(@r, N' ounas ',        N' unas ');
    SET @r = REPLACE(@r, N' cleopatre ',    N' cleopatra ');
    SET @r = REPLACE(@r, N' cambyse ',      N' cambyses ');
    SET @r = REPLACE(@r, N' valentinien ',  N' valentinian ');
    SET @r = REPLACE(@r, N' constance ',    N' constantius ');
    -- Ptolemies, Greek and Roman rulers
    SET @r = REPLACE(@r, N' ptolemee ',     N' ptolemy ');
    SET @r = REPLACE(@r, N' alexandre ',    N' alexander ');
    SET @r = REPLACE(@r, N' evergete ',     N' euergetes ');
    SET @r = REPLACE(@r, N' philadelphe ',  N' philadelphus ');
    SET @r = REPLACE(@r, N' epiphane ',     N' epiphanes ');
    SET @r = REPLACE(@r, N' auguste ',      N' augustus ');
    SET @r = REPLACE(@r, N' tibere ',       N' tiberius ');
    SET @r = REPLACE(@r, N' claude ',       N' claudius ');
    SET @r = REPLACE(@r, N' hadrien ',      N' hadrian ');
    SET @r = REPLACE(@r, N' neron ',        N' nero ');
    SET @r = REPLACE(@r, N' vespasien ',    N' vespasian ');
    SET @r = REPLACE(@r, N' domitien ',     N' domitian ');
    SET @r = REPLACE(@r, N' commode ',      N' commodus ');
    SET @r = REPLACE(@r, N' othon ',        N' otho ');
    SET @r = REPLACE(@r, N' diocletien ',   N' diocletian ');
    SET @r = REPLACE(@r, N' constantin ',   N' constantine ');
    SET @r = REPLACE(@r, N' justinien ',    N' justinian ');
    -- the French "Ier" (first)
    SET @r = REPLACE(@r, N' ier ',          N' i ');
    SET @r = LTRIM(RTRIM(@r));
    RETURN silver.fn_norm_ruler(@r);
END
GO

-- the matching key of ONE item of a Louvre value: "Khenemibre Amasis" -> "amasis",  "Ptolemee III Evergete I" -> "ptolemy iii"
CREATE OR ALTER FUNCTION silver.fn_ruler_key_fr (@s NVARCHAR(400))
RETURNS NVARCHAR(400)
AS
BEGIN
    IF @s IS NULL RETURN NULL;
    DECLARE @t NVARCHAR(400) = REPLACE(REPLACE(@s, N'[?]', N''), N'?', N'');
    WHILE CHARINDEX(N'  ', @t) > 0 SET @t = REPLACE(@t, N'  ', N' ');
    SET @t = LTRIM(RTRIM(@t));
    IF @t = N'' RETURN NULL;
    -- throne-name word in front: it ends with "r" + e-circumflex (Khenemibre, Ouahibre, Kheperkare ...) and other words follow
    DECLARE @sp INT = CHARINDEX(N' ', @t);
    IF @sp > 1 AND RIGHT(LEFT(@t, @sp - 1), 2) COLLATE Latin1_General_100_BIN2 = N'r' + NCHAR(234)
        SET @t = LTRIM(SUBSTRING(@t, @sp + 1, 400));
    -- cut after the first Roman numeral word (the epithet that follows is not used: "Ptolemee III Evergete I" -> "Ptolemee III")
    DECLARE @pad NVARCHAR(402) = N' ' + @t + N' ';
    DECLARE @cut INT = NULL;
    SELECT TOP 1 @cut = x.p + LEN(v.n) - 1
    FROM (VALUES (N'I'), (N'II'), (N'III'), (N'IV'), (N'V'), (N'VI'), (N'VII'), (N'VIII'), (N'IX'), (N'X'),
                 (N'XI'), (N'XII'), (N'XIII'), (N'XIV'), (N'XV'), (N'Ier')) v (n)
    CROSS APPLY (SELECT CHARINDEX(N' ' + v.n + N' ', @pad COLLATE Latin1_General_100_BIN2) AS p) x
    WHERE x.p > 0
    ORDER BY x.p;
    IF @cut IS NOT NULL SET @t = LEFT(@t, @cut);
    RETURN NULLIF(silver.fn_norm_ruler_fr(@t), N'');
END
GO

-- the same key WITHOUT the cut: the whole name with its epithet ("Ptolemee VIII Evergete II" -> "ptolemy viii euergetes ii").
-- A Wikidata alias that equals the whole name is the safest match, so it is tried first.
CREATE OR ALTER FUNCTION silver.fn_ruler_fullkey_fr (@s NVARCHAR(400))
RETURNS NVARCHAR(400)
AS
BEGIN
    IF @s IS NULL RETURN NULL;
    DECLARE @t NVARCHAR(400) = REPLACE(REPLACE(@s, N'[?]', N''), N'?', N'');
    WHILE CHARINDEX(N'  ', @t) > 0 SET @t = REPLACE(@t, N'  ', N' ');
    SET @t = LTRIM(RTRIM(@t));
    IF @t = N'' RETURN NULL;
    DECLARE @sp INT = CHARINDEX(N' ', @t);
    IF @sp > 1 AND RIGHT(LEFT(@t, @sp - 1), 2) COLLATE Latin1_General_100_BIN2 = N'r' + NCHAR(234)
        SET @t = LTRIM(SUBSTRING(@t, @sp + 1, 400));
    RETURN NULLIF(silver.fn_norm_ruler_fr(@t), N'');
END
GO

/* ===== 8b-2. LINK: Louvre date text (period or ruler) -> Wikidata ruler =====
   Step 1 builds silver.louvre_ruler_item: every value of period_or_ruler_raw is split on ";" and each item is matched to silver.ruler_alias.
   tier 0 = manual correction (silver.louvre_ruler_fix by match key, silver.louvre_ruler_text_fix by the exact text);  tier 1 = an alias equals the WHOLE name (with epithet);  tier 2 = an alias equals the cut key;
   tier 3 = the alias ends with the key (needs 5 letters or more);  tier 4 = the alias begins with the key (needs 5 letters or more).
   When several rulers fit the best tier: tiers 1 to 3 take the lowest Q number and say "ambiguous (first taken)" (as in the Met link);
   tier 4 is not accepted (it would be a guess), the item stays unlinked and says "several rulers fit (not linked)". */
IF OBJECT_ID(N'silver.louvre_ruler_link', N'U') IS NOT NULL DROP TABLE silver.louvre_ruler_link;
IF OBJECT_ID(N'silver.louvre_ruler_item', N'U') IS NOT NULL DROP TABLE silver.louvre_ruler_item;
IF OBJECT_ID(N'silver.louvre_ruler_fix',  N'U') IS NOT NULL DROP TABLE silver.louvre_ruler_fix;
IF OBJECT_ID(N'silver.louvre_ruler_text_fix', N'U') IS NOT NULL DROP TABLE silver.louvre_ruler_text_fix;
IF OBJECT_ID(N'tempdb..#al',   N'U') IS NOT NULL DROP TABLE #al;
IF OBJECT_ID(N'tempdb..#it',   N'U') IS NOT NULL DROP TABLE #it;
IF OBJECT_ID(N'tempdb..#key',  N'U') IS NOT NULL DROP TABLE #key;
IF OBJECT_ID(N'tempdb..#pick', N'U') IS NOT NULL DROP TABLE #pick;
GO
-- manual corrections: the match key of a Louvre name -> the right Wikidata ruler. Only where Wikidata itself is misleading (found with S3_probe_aliases.sql).
SELECT v.item_key, v.qid, v.reason
INTO silver.louvre_ruler_fix
FROM (VALUES
    (N'ptolemy xii', N'Q39991',    N'Wikidata gives the alias "Ptolemy XII" to Ptolemy XIII Theos Philopator (Q39938); the Louvre "Ptolemee XII Neos Dionysos" is Ptolemy XII Auletes (Q39991)'),
    (N'sheshi',      N'Q14318465', N'two Wikidata items are called Sheshi; the Louvre writes the throne name in front (Maibre Chechi) and Wikidata has "Maaibre Sheshi" on Q14318465')
) v (item_key, qid, reason);

/* Hand-checked corrections by the EXACT text (found with D8 and D9; each Q number read from the Wikidata table). item_ascii = the Louvre text in lower case without accents
   (silver.fn_ascii), written here without accents so that this file holds plain ASCII only. A correction by match key (above) cannot be used for these: the key of a name with a throne name
   in front is only its last word (for example "sobekhotep"), which would change every Sobekhotep. Each line below is either a spelling that Wikidata writes differently,
   or a first link that was WRONG (found with the audit D9): Merenptah went to Siptah (alias "Merenptah Siptah"), four throne names of Sobekhotep went to Q561538,
   Niouserre Ini went to the ruler called "Ini" (Q325744), Meryibre Khety went to Wahkare Khety I. */
CREATE TABLE silver.louvre_ruler_text_fix (
    item_ascii NVARCHAR(400) NOT NULL PRIMARY KEY,
    qid        NVARCHAR(20)  NOT NULL,
    reason     NVARCHAR(400) NOT NULL
);
INSERT INTO silver.louvre_ruler_text_fix (item_ascii, qid, reason)
SELECT v.item_ascii, v.qid, v.reason
FROM (VALUES
    (N'merenptah',                            N'Q158043',   N'first link was wrong: Merenptah went to Siptah (alias "Merenptah Siptah"); Wikidata writes Merneptah'),
    (N'khaneferre sobekhotep',                N'Q373539',   N'first link was wrong (Q561538): Khaneferre is the throne name of Sobekhotep IV'),
    (N'khaankhre sobekhotep',                 N'Q18980',    N'first link was wrong (Q561538): Wikidata gives Khaankhre as an alias of Q18980 (Sobekhotep I)'),
    (N'khahetepre sobekhotep',                N'Q713796',   N'first link was wrong (Q561538): Khahotepre is the throne name of Sobekhotep V'),
    (N'merkaoure sobekhotep',                 N'Q649566',   N'first link was wrong (Q561538): Wikidata has Merkawre Sobekhotep'),
    (N'niouserre ini',                        N'Q269200',   N'first link was wrong: it went to the ruler called "Ini" (Q325744); this is Nyuserre Ini of the 5th dynasty'),
    (N'meryibre khety',                       N'Q13140741', N'first link was wrong (Wahkare Khety I): Wikidata has Meryibre Khety'),
    (N'djeser = netjerikhet',                 N'Q174367',   N'the Louvre gives two names of one king: Djoser (Djeser) = Netjerikhet'),
    (N'sekhemre-seouadjtaouy sobekhotep',     N'Q459139',   N'Sekhemre Sewadjtawy is the throne name of Sobekhotep III'),
    (N'ouserkare nymaatenkhare khendjer',     N'Q380503',   N'Userkare Khendjer'),
    (N'aha',                                  N'Q106771',   N'Aha is Hor-Aha'),
    (N'maurice ier tiberius',                 N'Q181764',   N'Maurice I Tiberius, Byzantine emperor (Wikidata: Maurice)'),
    (N'sekhemre-khoutaouy amenemhat-sobekhotep', N'Q561538', N'Sekhemre Khutawy Sobekhotep, the same name in Wikidata'),
    (N'cleopatre berenice iii',               N'Q231688',   N'Cleopatra Berenice is an alias of Berenice III in Wikidata'),
    (N'hedjkheperre smendes i',               N'Q336395',   N'Smendes I (Wikidata: Smendes)'),
    (N'merneferre iy',                        N'Q411850',   N'Merneferre Iy is Merneferre Ay'),
    (N'khephren',                             N'Q199861',   N'Khephren is Khafra'),
    (N'ouahankh antef ii',                    N'Q313869',   N'Wahankh Intef II'),
    (N'ptolemee xiii philopator',             N'Q39938',    N'Wikidata gives the alias "Ptolemy XIII" to two rulers; Ptolemy XIII Theos Philopator is Q39938'),
    (N'ousermaatre roudamon',                 N'Q879190',   N'Usermaatre Rudamun'),
    (N'sekhemre-oupmaat antef-aa',            N'Q595022',   N'Sekhemre Wepmaat Intef'),
    (N'taousert',                             N'Q158012',   N'spelling: Wikidata writes Twosret (Tausret, Tawosret)'),
    (N'sobekkare neferousobek',               N'Q228951',   N'Sobekneferu (alias Neferusobek)'),
    (N'sekhemre-ouahkhaou rahotep',           N'Q508466',   N'Sekhemre Wahkhau Rahotep'),
    (N'sekhemre-ouadjkhaou sobekemsaf i',     N'Q563693',   N'Sobekemsaf I'),
    (N'sekhemre-herouhermaat antef',          N'Q12957571', N'Sekhemre Heruhirmaat Intef'),
    (N'sekhemkare amenemhat-senbef',          N'Q15150319', N'Amenemhat Senebef'),
    (N'ouadjkheperre kamosis',                N'Q19327',    N'Kamosis is Kamose'),
    (N'merouserre yakoubhar',                 N'Q888824',   N'Yaqub-Har'),
    (N'menkaouhor akaouhor',                  N'Q269257',   N'Menkauhor Kaiu'),
    (N'bakare tanoutamon',                    N'Q434535',   N'Bakare Tanoutamon is Tanutamani'),
    (N'houni = qahedjet',                     N'Q220240',   N'the Louvre gives two names of one king: Huni = Qahedjet (Wikidata has one item for each; Huni is the king)'),
    (N'elagabal',                             N'Q1762',     N'Elagabal is Elagabalus'),
    (N'maximin daia',                         N'Q189095',   N'Maximin Daia is Maximinus Daza')
) v (item_ascii, qid, reason);

-- the Wikidata names in their accent-free key form (computed ONCE per alias, here, never inside a join)
SELECT a.qid, silver.fn_ascii(a.alias_norm) AS alias_key
INTO #al
FROM silver.ruler_alias a
WHERE a.alias_norm IS NOT NULL;

-- #it = every item of every value (split on ";"), with the Louvre text as written (only the "[?]" marks removed)
WITH v AS (
    SELECT CAST(period_or_ruler_raw AS NVARCHAR(1000)) AS raw_value, COUNT(*) AS objects_n
    FROM silver.louvre_objects
    WHERE period_or_ruler_raw IS NOT NULL
    GROUP BY CAST(period_or_ruler_raw AS NVARCHAR(1000))
), s AS (
    SELECT v.raw_value, v.objects_n, CAST(1 AS INT) AS item_no,
           CAST(CASE WHEN CHARINDEX(N';', v.raw_value) > 0 THEN LEFT(v.raw_value, CHARINDEX(N';', v.raw_value) - 1) ELSE v.raw_value END AS NVARCHAR(1000)) AS item,
           CAST(CASE WHEN CHARINDEX(N';', v.raw_value) > 0 THEN SUBSTRING(v.raw_value, CHARINDEX(N';', v.raw_value) + 1, 1000) END AS NVARCHAR(1000))      AS rest
    FROM v
    UNION ALL
    SELECT s.raw_value, s.objects_n, s.item_no + 1,
           CAST(CASE WHEN CHARINDEX(N';', s.rest) > 0 THEN LEFT(s.rest, CHARINDEX(N';', s.rest) - 1) ELSE s.rest END AS NVARCHAR(1000)),
           CAST(CASE WHEN CHARINDEX(N';', s.rest) > 0 THEN SUBSTRING(s.rest, CHARINDEX(N';', s.rest) + 1, 1000) END AS NVARCHAR(1000))
    FROM s
    WHERE s.rest IS NOT NULL
)
SELECT s.raw_value, s.objects_n, s.item_no,
       NULLIF(LTRIM(RTRIM(REPLACE(REPLACE(s.item, N'[?]', N''), N'?', N''))), N'') AS item_text
INTO #it
FROM s;

DELETE FROM #it WHERE item_text IS NULL;

-- #key = the match key of every DISTINCT item text. The slow text functions run here, once per distinct text, and never inside a join.
SELECT x.item_text, q.t AS item_ascii, silver.fn_ruler_key_fr(x.item_text) AS item_key, silver.fn_ruler_fullkey_fr(x.item_text) AS item_full_key, p.is_period_like
INTO #key
FROM (SELECT DISTINCT item_text FROM #it) x
CROSS APPLY (SELECT silver.fn_ascii(x.item_text) AS t) q
CROSS APPLY (SELECT CAST(CASE WHEN q.t LIKE N'%epoque%' OR q.t LIKE N'%empire%' OR q.t LIKE N'%periode%' OR q.t LIKE N'%dynast%' OR q.t LIKE N'% dyn'
                                OR q.t LIKE N'%lithique%' OR q.t LIKE N'nagada%' OR q.t LIKE N'groupe %' OR q.t LIKE N'debut %' OR q.t LIKE N'fin %'
                                OR q.t LIKE N'milieu %' OR q.t LIKE N'%domination%'
                                OR q.t LIKE N'%meroitique%' OR q.t LIKE N'kerma %' OR q.t LIKE N'culture %' OR q.t LIKE N'%mousterien%' OR q.t = N'prehistoire'
                                OR q.t IN (N'antonins', N'severes', N'julio-claudiens', N'lagides', N'heraclides', N'illyriens') THEN 1 ELSE 0 END AS BIT) AS is_period_like) p;

-- #pick = for every distinct item text, the Wikidata ruler of the best tier (only plain text comparisons here, no functions)
WITH cand AS (
    SELECT k.item_text, a.qid,
           MIN(CASE WHEN a.alias_key = k.item_full_key THEN 1
                    WHEN a.alias_key = k.item_key THEN 2
                    WHEN a.alias_key LIKE N'% ' + k.item_key THEN 3
                    ELSE 4 END) AS tier
    FROM #key k
    JOIN #al a ON a.alias_key = k.item_full_key
               OR a.alias_key = k.item_key
               OR (LEN(k.item_key) >= 5 AND (a.alias_key LIKE N'% ' + k.item_key OR a.alias_key LIKE k.item_key + N' %'))
    WHERE k.item_key IS NOT NULL
    GROUP BY k.item_text, a.qid
    UNION ALL
    SELECT k.item_text, f.qid, 0 AS tier
    FROM #key k
    JOIN silver.louvre_ruler_fix f ON f.item_key = k.item_key
    UNION ALL
    SELECT k.item_text, t.qid, 0 AS tier
    FROM #key k
    JOIN silver.louvre_ruler_text_fix t ON t.item_ascii = k.item_ascii
), best AS (
    SELECT c.item_text, c.qid, c.tier, MIN(c.tier) OVER (PARTITION BY c.item_text) AS best_tier
    FROM cand c
), pk AS (
    SELECT b.item_text, b.qid, b.tier,
           COUNT(*) OVER (PARTITION BY b.item_text) AS candidates,
           ROW_NUMBER() OVER (PARTITION BY b.item_text ORDER BY TRY_CAST(SUBSTRING(b.qid, 2, 20) AS BIGINT), b.qid) AS rn
    FROM best b
    WHERE b.tier = b.best_tier
)
SELECT pk.item_text, pk.qid, pk.tier, pk.candidates
INTO #pick
FROM pk
WHERE pk.rn = 1;

SELECT i.raw_value, i.item_no, i.item_text, k.item_key, k.is_period_like, i.objects_n,
       CASE WHEN p.tier = 4 AND p.candidates > 1 THEN NULL ELSE p.qid END AS wikidata_qid,
       CASE WHEN p.tier = 4 AND p.candidates > 1 THEN NULL ELSE r.label END AS wikidata_label,
       COALESCE(p.candidates, 0) AS candidates,
       CASE WHEN p.qid IS NULL                      THEN N'no match'
            WHEN p.tier = 4 AND p.candidates > 1    THEN N'several rulers fit (not linked)'
            WHEN p.tier = 0                         THEN N'manual correction (see the silver.louvre_ruler_fix tables)'
            WHEN p.tier < 4 AND p.candidates > 1    THEN N'ambiguous (first taken)'
            WHEN p.tier IN (1, 2)                   THEN N'exact'
            WHEN p.tier = 3                         THEN N'ends with the name (throne-name prefix)'
            ELSE N'begins with the name (alias has an epithet)' END AS match_type
INTO silver.louvre_ruler_item
FROM #it i
JOIN #key k ON k.item_text = i.item_text
LEFT JOIN #pick p ON p.item_text = i.item_text
LEFT JOIN silver.wikidata_rulers r ON r.qid = p.qid;

DROP TABLE #pick;
DROP TABLE #key;
DROP TABLE #it;
DROP TABLE #al;
GO

/* Step 2: one row per value. The ruler of a value is its first item that is linked to a Wikidata ruler.
   ruler_text = that item exactly as the Louvre wrote it;  is_multi_ruler = the value names two or more different linked rulers.
   A value without a linked ruler keeps wikidata_qid NULL and says why: only periods ("period only") or a name that Wikidata does not know ("name not linked"). */
SELECT g.raw_value                                         AS period_or_ruler_raw,
       g.objects_n,
       g.items_n,
       f.item_no                                           AS ruler_item_no,
       f.item_text                                         AS ruler_text,
       f.wikidata_qid, f.wikidata_label,
       COALESCE(f.candidates, 0)                           AS candidates,
       CAST(CASE WHEN g.rulers_n > 1 THEN 1 ELSE 0 END AS BIT) AS is_multi_ruler,
       CASE WHEN f.wikidata_qid IS NOT NULL THEN f.match_type
            WHEN g.all_period_like = 1      THEN N'period only (no ruler named)'
            ELSE N'name not linked' END                    AS match_type
INTO silver.louvre_ruler_link
FROM (SELECT i.raw_value, MAX(i.objects_n) AS objects_n, COUNT(*) AS items_n,
             COUNT(DISTINCT i.wikidata_qid) AS rulers_n,
             MIN(CAST(i.is_period_like AS INT)) AS all_period_like
      FROM silver.louvre_ruler_item i
      GROUP BY i.raw_value) g
LEFT JOIN (SELECT i.*, ROW_NUMBER() OVER (PARTITION BY i.raw_value ORDER BY i.item_no) AS rn
           FROM silver.louvre_ruler_item i
           WHERE i.wikidata_qid IS NOT NULL) f ON f.raw_value = g.raw_value AND f.rn = 1;
GO

/* ===== 9. ONE COMMON TABLE FOR THE 3 MUSEUMS ===== (feeds Gold)
   in_scope_core = 1 for the rows we treat as core Egyptian: Met Egyptian Art dept, Cleveland culture mentions Egypt, all Louvre rows */
IF OBJECT_ID(N'silver.artifact_unified', N'U') IS NOT NULL DROP TABLE silver.artifact_unified;
GO
SELECT museum, source_key, object_number, title, object_name, classification, culture, period_text, dynasty_text, ruler_text,
       date_text, begin_year, end_year, medium, accession_year, region_text, site_text, locale_text, locus_text, excavation_text,
       place_type, has_site, has_open_image, in_scope_core, source_url
INTO silver.artifact_unified
FROM (
    SELECT N'Met' AS museum, CAST(m.object_id AS NVARCHAR(50)) AS source_key, m.object_number, m.title, m.object_name, m.classification,
           m.culture, m.period_raw AS period_text, m.dynasty_raw AS dynasty_text, m.reign_raw AS ruler_text,
           m.object_date_text AS date_text, m.object_begin_year AS begin_year, m.object_end_year AS end_year,
           m.medium, m.accession_year, m.region_main AS region_text, m.subregion_main AS site_text, m.locale_main AS locale_text,
           m.locus_main AS locus_text, m.excavation_raw AS excavation_text,
           CASE WHEN m.subregion_main IS NOT NULL THEN N'geography (Subregion)' END AS place_type,
           CAST(CASE WHEN m.subregion_main IS NOT NULL THEN 1 ELSE 0 END AS BIT) AS has_site,
           CAST(CASE WHEN m.is_public_domain = 1 THEN 1 ELSE 0 END AS BIT) AS has_open_image,
           m.is_egyptian_art_dept AS in_scope_core,
           N'https://www.metmuseum.org/art/collection/search/' + CAST(m.object_id AS NVARCHAR(50)) AS source_url
    FROM silver.met_objects m
    UNION ALL
    SELECT N'Cleveland', CAST(k.object_id AS NVARCHAR(50)), k.accession_number, k.title, k.object_type, k.object_type,
           k.culture, CAST(NULL AS NVARCHAR(MAX)), CAST(NULL AS NVARCHAR(MAX)),
           CASE WHEN LOWER(k.culture) LIKE N'%reign of %' THEN k.culture END,     -- the ruler text: the Culture text itself when it says "reign of ..." (linked in step 8a)
           k.date_text, k.begin_year, k.end_year,
           CONCAT_WS(N'; ', k.technique, k.support_materials), k.accession_year,
           CAST(NULL AS NVARCHAR(MAX)), k.find_spot, CAST(NULL AS NVARCHAR(MAX)), CAST(NULL AS NVARCHAR(MAX)), CAST(NULL AS NVARCHAR(MAX)),
           CASE WHEN k.find_spot IS NOT NULL THEN N'find spot' END,
           k.has_find_spot, k.has_open_image, k.is_egypt_culture, k.source_url
    FROM silver.cleveland_objects k
    UNION ALL
    SELECT N'Louvre', l.ark, l.inventory_number, l.object_name, l.object_name, CAST(NULL AS NVARCHAR(MAX)),
           CAST(NULL AS NVARCHAR(MAX)), l.period_or_ruler_raw, CAST(NULL AS NVARCHAR(MAX)), CAST(NULL AS NVARCHAR(MAX)),
           l.date_text, l.begin_year, l.end_year,
           CAST(NULL AS NVARCHAR(MAX)), CAST(NULL AS INT),
           CAST(NULL AS NVARCHAR(MAX)), l.place_name, CAST(NULL AS NVARCHAR(MAX)), CAST(NULL AS NVARCHAR(MAX)), CAST(NULL AS NVARCHAR(MAX)),
           l.place_type,
           CAST(CASE WHEN l.place_name IS NOT NULL THEN 1 ELSE 0 END AS BIT), CAST(0 AS BIT), CAST(1 AS BIT), l.source_url
    FROM silver.louvre_objects l
) u;
GO

/* =====================================================================================================
   CHECKS  (row counts and key figures compared with Bronze; link match rates)
   ===================================================================================================== */

-- C1. Row counts: every Silver table must equal its Bronze table
SELECT N'C1_rows' AS label, t.silver_table, t.silver_rows, t.expected_rows,
       CASE WHEN t.silver_rows = t.expected_rows THEN N'OK' ELSE N'CHECK' END AS result
FROM (
    SELECT N'met_objects' AS silver_table, (SELECT COUNT(*) FROM silver.met_objects) AS silver_rows, (SELECT COUNT(*) FROM bronze.met_objects_raw) AS expected_rows
    UNION ALL SELECT N'cleveland_objects', (SELECT COUNT(*) FROM silver.cleveland_objects), (SELECT COUNT(*) FROM bronze.cleveland_objects_raw)
    UNION ALL SELECT N'louvre_objects',    (SELECT COUNT(*) FROM silver.louvre_objects),    (SELECT COUNT(*) FROM bronze.louvre_objects_raw)
    UNION ALL SELECT N'wikidata_rulers',   (SELECT COUNT(*) FROM silver.wikidata_rulers),   (SELECT COUNT(DISTINCT [item]) FROM bronze.wikidata_pharaohs_raw)
    UNION ALL SELECT N'wikidata_sites',    (SELECT COUNT(*) FROM silver.wikidata_sites),    (SELECT COUNT(*) FROM bronze.wikidata_sites_raw)
    UNION ALL SELECT N'pleiades_places',   (SELECT COUNT(*) FROM silver.pleiades_places),   (SELECT COUNT(*) FROM bronze.pleiades_places_raw)
    UNION ALL SELECT N'artifact_unified',  (SELECT COUNT(*) FROM silver.artifact_unified),
           (SELECT COUNT(*) FROM bronze.met_objects_raw) + (SELECT COUNT(*) FROM bronze.cleveland_objects_raw) + (SELECT COUNT(*) FROM bronze.louvre_objects_raw)
) t;
GO

-- C2. Met: must equal the numbers verified in Bronze (28159 core rows: region 20078, subregion 19047, locale 15884, locus 7526, excavation 16768)
SELECT N'C2_met' AS label, COUNT(*) AS rows_core, SUM(CAST(has_region AS INT)) AS has_region, SUM(CAST(has_subregion AS INT)) AS has_subregion,
       SUM(CAST(has_locale AS INT)) AS has_locale, SUM(CAST(has_locus AS INT)) AS has_locus, SUM(CAST(has_excavation AS INT)) AS has_excavation,
       SUM(CASE WHEN has_any_geography = 0 THEN 1 ELSE 0 END) AS no_geography_at_all,
       SUM(CAST(has_multi_value_geography AS INT)) AS rows_with_two_values
FROM silver.met_objects WHERE is_egyptian_art_dept = 1;
GO

-- C3. Cleveland: how many rows really say Egypt in Culture, and open-image rows
SELECT N'C3_cleveland' AS label, COUNT(*) AS rows_total, SUM(CAST(is_egypt_culture AS INT)) AS culture_mentions_egypt,
       SUM(CAST(has_find_spot AS INT)) AS has_find_spot, SUM(CAST(has_open_image AS INT)) AS has_open_image,
       SUM(CASE WHEN begin_year IS NULL THEN 1 ELSE 0 END) AS null_begin_year
FROM silver.cleveland_objects;
GO

-- C4. Louvre: did the date / place parsing work?
SELECT N'C4_louvre' AS label, COUNT(*) AS rows_total, SUM(CASE WHEN date_text IS NOT NULL THEN 1 ELSE 0 END) AS has_date_text,
       SUM(CASE WHEN begin_year IS NOT NULL THEN 1 ELSE 0 END) AS begin_year_parsed, SUM(CASE WHEN end_year IS NOT NULL THEN 1 ELSE 0 END) AS end_year_parsed,
       SUM(CASE WHEN period_or_ruler_raw IS NOT NULL THEN 1 ELSE 0 END) AS period_or_ruler_parsed,
       SUM(CASE WHEN place_type = N'discovery' THEN 1 ELSE 0 END) AS place_discovery, SUM(CASE WHEN place_type = N'origin' THEN 1 ELSE 0 END) AS place_origin,
       SUM(CASE WHEN place_type = N'other' THEN 1 ELSE 0 END) AS place_other, SUM(CASE WHEN place_name IS NOT NULL THEN 1 ELSE 0 END) AS place_name_parsed
FROM silver.louvre_objects;
GO
SELECT TOP 12 N'C4b_louvre_top_periods' AS label, period_or_ruler_raw, COUNT(*) AS n
FROM silver.louvre_objects WHERE period_or_ruler_raw IS NOT NULL GROUP BY period_or_ruler_raw ORDER BY COUNT(*) DESC;
GO

-- C5. Reference data
SELECT N'C5_reference' AS label,
       (SELECT COUNT(*) FROM silver.wikidata_rulers)                          AS rulers,
       (SELECT SUM(CAST(is_unlabeled AS INT)) FROM silver.wikidata_rulers)    AS rulers_unlabeled,
       (SELECT COUNT(*) FROM silver.ruler_alias)                              AS ruler_aliases,
       (SELECT COUNT(*) FROM silver.wikidata_sites)                           AS sites,
       (SELECT SUM(CASE WHEN lat IS NOT NULL AND lon IS NOT NULL THEN 1 ELSE 0 END) FROM silver.wikidata_sites) AS sites_with_coordinates,
       (SELECT COUNT(*) FROM silver.pleiades_places)                          AS pleiades_places,
       (SELECT SUM(CAST(in_egypt_core AS INT)) FROM silver.pleiades_places)   AS pleiades_inside_core_box;
GO

-- C6. Link Met site names -> Wikidata (match rate, by names and by objects)
SELECT N'C6_site_link' AS label, COUNT(*) AS distinct_site_names, SUM(CASE WHEN match_type <> N'no match' THEN 1 ELSE 0 END) AS names_matched,
       SUM(objects_n) AS objects_with_subregion, SUM(CASE WHEN match_type <> N'no match' THEN objects_n ELSE 0 END) AS objects_matched,
       CAST(100.0 * SUM(CASE WHEN match_type <> N'no match' THEN objects_n ELSE 0 END) / NULLIF(SUM(objects_n), 0) AS DECIMAL(5,1)) AS pct_objects_matched
FROM silver.met_site_link;
GO
SELECT TOP 15 N'C6b_top_unmatched_sites' AS label, subregion_main, objects_n FROM silver.met_site_link WHERE match_type = N'no match' ORDER BY objects_n DESC;
GO
SELECT N'C6c_site_match_types' AS label, match_type, COUNT(*) AS names, SUM(objects_n) AS objects_n FROM silver.met_site_link GROUP BY match_type ORDER BY SUM(objects_n) DESC;
GO

-- C6d. Link Louvre place names and Cleveland find spots -> Wikidata site (step 7b): by match type (objects = rows of the two museums that carry the text)
SELECT N'C6d_site_text_link' AS label, match_type, COUNT(*) AS names, SUM(objects_n) AS objects_n,
       CAST(100.0 * SUM(objects_n) / NULLIF((SELECT SUM(objects_n) FROM silver.site_text_link), 0) AS DECIMAL(5,1)) AS pct_of_objects
FROM silver.site_text_link GROUP BY match_type ORDER BY SUM(objects_n) DESC;
GO
SELECT TOP 20 N'C6e_top_unmatched_place_names' AS label, site_text, objects_n FROM silver.site_text_link WHERE match_type = N'no match' ORDER BY objects_n DESC;
GO

-- C7. Link Met reign text -> Wikidata ruler
SELECT N'C7_ruler_link' AS label, COUNT(*) AS distinct_reign_values, SUM(CASE WHEN match_type <> N'no match' THEN 1 ELSE 0 END) AS values_matched,
       SUM(objects_n) AS objects_with_reign, SUM(CASE WHEN match_type <> N'no match' THEN objects_n ELSE 0 END) AS objects_matched,
       CAST(100.0 * SUM(CASE WHEN match_type <> N'no match' THEN objects_n ELSE 0 END) / NULLIF(SUM(objects_n), 0) AS DECIMAL(5,1)) AS pct_objects_matched
FROM silver.met_ruler_link;
GO
SELECT TOP 15 N'C7b_top_reign_values' AS label, reign_raw, objects_n, ruler_text, match_type, wikidata_label FROM silver.met_ruler_link ORDER BY objects_n DESC;
GO
SELECT N'C7c_ruler_match_types' AS label, match_type, COUNT(*) AS reign_values, SUM(objects_n) AS objects_n FROM silver.met_ruler_link GROUP BY match_type ORDER BY SUM(objects_n) DESC;
GO
SELECT TOP 15 N'C7d_top_unlinked_rulers' AS label, ruler_text, SUM(objects_n) AS objects_n FROM silver.met_ruler_link WHERE match_type = N'no match' GROUP BY ruler_text ORDER BY SUM(objects_n) DESC;
GO

-- C7e. the hand-checked corrections of the Met link that were used (every use is listed, with its reason), and the corrections that matched nothing (empty = none)
SELECT N'C7e_manual_corrections' AS label, f.ruler_text AS correction_for, f.qid, r.label AS wikidata_label, COUNT(l.reign_raw) AS reign_texts, COALESCE(SUM(l.objects_n), 0) AS objects_n, f.reason
FROM silver.met_ruler_fix f
LEFT JOIN silver.wikidata_rulers r ON r.qid = f.qid
LEFT JOIN silver.met_ruler_link l ON l.match_type LIKE N'manual correction%' AND l.wikidata_qid = f.qid AND silver.fn_norm_ruler(l.ruler_text) = f.ruler_key
GROUP BY f.ruler_text, f.qid, r.label, f.reason
ORDER BY COALESCE(SUM(l.objects_n), 0) DESC, f.ruler_text;
GO

-- C7f. every correction must name a Q number that exists in Wikidata (empty = all exist)
SELECT N'C7f_fix_qid_missing' AS label, N'Met' AS museum, f.ruler_text AS text_or_name, f.qid FROM silver.met_ruler_fix f WHERE NOT EXISTS (SELECT 1 FROM silver.wikidata_rulers r WHERE r.qid = f.qid)
UNION ALL
SELECT N'C7f_fix_qid_missing', N'Louvre', f.item_ascii, f.qid FROM silver.louvre_ruler_text_fix f WHERE NOT EXISTS (SELECT 1 FROM silver.wikidata_rulers r WHERE r.qid = f.qid)
UNION ALL
SELECT N'C7f_fix_qid_missing', N'Louvre (by key)', f.item_key, f.qid FROM silver.louvre_ruler_fix f WHERE NOT EXISTS (SELECT 1 FROM silver.wikidata_rulers r WHERE r.qid = f.qid);
GO

-- C7g. Cleveland: the Culture texts that say "reign of ...", and how many of those pieces were linked to a Wikidata ruler (core rows only)
SELECT N'C7g_cleveland_ruler_link' AS label, COUNT(*) AS distinct_texts, SUM(objects_n) AS objects_with_reign_text,
       SUM(CASE WHEN wikidata_qid IS NOT NULL THEN 1 ELSE 0 END) AS texts_linked,
       SUM(CASE WHEN wikidata_qid IS NOT NULL THEN objects_n ELSE 0 END) AS objects_linked,
       CAST(100.0 * SUM(CASE WHEN wikidata_qid IS NOT NULL THEN objects_n ELSE 0 END) / NULLIF(SUM(objects_n), 0) AS DECIMAL(5,1)) AS pct_linked,
       (SELECT COUNT(*) FROM silver.cleveland_objects WHERE is_egypt_culture = 1) AS cleveland_core_rows
FROM silver.cleveland_ruler_link;
GO
-- C7h. every Cleveland ruler name: what was cut out of the text, the Wikidata ruler it was linked to (empty = not linked), and the match type (the audit list: read it)
SELECT N'C7h_cleveland_rulers' AS label, ruler_text, wikidata_label, wikidata_qid, match_type, is_multi_ruler, SUM(objects_n) AS objects_n
FROM silver.cleveland_ruler_link
GROUP BY ruler_text, wikidata_label, wikidata_qid, match_type, is_multi_ruler
ORDER BY SUM(objects_n) DESC, ruler_text;
GO

-- C8. The unified table: rows and how many have a site, per museum
SELECT N'C8_unified' AS label, museum, COUNT(*) AS rows_total, SUM(CAST(in_scope_core AS INT)) AS core_rows,
       SUM(CAST(has_site AS INT)) AS has_site,
       CAST(100.0 * SUM(CAST(has_site AS INT)) / COUNT(*) AS DECIMAL(5,1)) AS pct_has_site,
       SUM(CAST(has_open_image AS INT)) AS has_open_image
FROM silver.artifact_unified GROUP BY museum ORDER BY museum;
GO

/* =====================================================================================================
   CHECKS C9  (match rate of the Louvre ruler link, and what is not linked yet)
   ===================================================================================================== */

-- C9. Louvre ruler link: by value and by object (objects_with_value = the Louvre rows that have a period-or-ruler text)
SELECT N'C9_louvre_ruler_link' AS label, COUNT(*) AS distinct_values,
       SUM(CASE WHEN wikidata_qid IS NOT NULL THEN 1 ELSE 0 END) AS values_with_linked_ruler,
       SUM(objects_n) AS objects_with_value,
       SUM(CASE WHEN wikidata_qid IS NOT NULL THEN objects_n ELSE 0 END) AS objects_linked_to_ruler,
       CAST(100.0 * SUM(CASE WHEN wikidata_qid IS NOT NULL THEN objects_n ELSE 0 END) / NULLIF(SUM(objects_n), 0) AS DECIMAL(5,1)) AS pct_of_objects_with_value,
       COUNT(DISTINCT wikidata_qid) AS distinct_rulers
FROM silver.louvre_ruler_link;
GO

-- C9b. the match types (objects = Louvre rows)
SELECT N'C9b_match_types' AS label, match_type, COUNT(*) AS values_n, SUM(objects_n) AS objects_n
FROM silver.louvre_ruler_link GROUP BY match_type ORDER BY SUM(objects_n) DESC;
GO

-- C9c. the 25 linked rulers with most Louvre objects: the name as the Louvre wrote it, and the Wikidata name it was linked to
SELECT TOP 25 N'C9c_top_linked' AS label, ruler_text AS louvre_name, wikidata_label, wikidata_qid, match_type, SUM(objects_n) AS objects_n
FROM silver.louvre_ruler_link WHERE wikidata_qid IS NOT NULL
GROUP BY ruler_text, wikidata_label, wikidata_qid, match_type ORDER BY SUM(objects_n) DESC;
GO

-- C9d. the 30 items that look like a name (not a period) and are NOT linked: the list to improve the French rules with
SELECT TOP 30 N'C9d_top_unlinked_names' AS label, i.item_text, i.item_key, i.match_type, SUM(i.objects_n) AS objects_n
FROM silver.louvre_ruler_item i
WHERE i.wikidata_qid IS NULL AND i.is_period_like = 0
GROUP BY i.item_text, i.item_key, i.match_type ORDER BY SUM(i.objects_n) DESC;
GO

-- C9e. rulers that appear in both museums (same Q number in the Met link and in the Louvre link) and rulers only the Louvre has
SELECT N'C9e_rulers_met_vs_louvre' AS label, COUNT(*) AS louvre_rulers,
       SUM(CASE WHEN mq.wikidata_qid IS NOT NULL THEN 1 ELSE 0 END) AS also_in_met,
       SUM(CASE WHEN mq.wikidata_qid IS NULL     THEN 1 ELSE 0 END) AS only_in_louvre
FROM (SELECT DISTINCT wikidata_qid FROM silver.louvre_ruler_link WHERE wikidata_qid IS NOT NULL) x
LEFT JOIN (SELECT DISTINCT wikidata_qid FROM silver.met_ruler_link WHERE wikidata_qid IS NOT NULL) mq ON mq.wikidata_qid = x.wikidata_qid;
GO

-- C9f. values that name two or more different rulers (the first one is taken)
SELECT TOP 10 N'C9f_multi_ruler_values' AS label, period_or_ruler_raw, ruler_text, wikidata_label, objects_n
FROM silver.louvre_ruler_link WHERE is_multi_ruler = 1 ORDER BY objects_n DESC;
GO

-- C9g. possible duplicates: a Met ruler that was NOT linked to Wikidata but has the same name key as a Louvre ruler that WAS linked
--      (the same king would then be two rows in Gold: one by name, one by Q number). Empty = no duplicate.
--      (the keys are computed first, once per name, then compared)
IF OBJECT_ID(N'tempdb..#lk', N'U') IS NOT NULL DROP TABLE #lk;
IF OBJECT_ID(N'tempdb..#mk', N'U') IS NOT NULL DROP TABLE #mk;
SELECT x.ruler_text, x.wikidata_label, x.wikidata_qid, silver.fn_ruler_key_fr(x.ruler_text) AS k
INTO #lk
FROM (SELECT DISTINCT ruler_text, wikidata_label, wikidata_qid FROM silver.louvre_ruler_link WHERE wikidata_qid IS NOT NULL) x;
SELECT m.ruler_text, m.objects_n, silver.fn_norm_ruler(m.ruler_text) AS k
INTO #mk
FROM silver.met_ruler_link m
WHERE m.wikidata_qid IS NULL AND m.ruler_text IS NOT NULL;
SELECT TOP 20 N'C9g_possible_duplicates' AS label, m.ruler_text AS met_name_not_linked, l.ruler_text AS louvre_name, l.wikidata_label, l.wikidata_qid, SUM(m.objects_n) AS met_objects
FROM #mk m
JOIN #lk l ON l.k = m.k
GROUP BY m.ruler_text, l.ruler_text, l.wikidata_label, l.wikidata_qid
ORDER BY SUM(m.objects_n) DESC;
DROP TABLE #lk;
DROP TABLE #mk;
GO

-- C9h. the manual corrections that were used (every use is listed here, with its reason)
SELECT N'C9h_manual_corrections' AS label, f.item_key, f.qid, i.item_text AS louvre_name, i.wikidata_label, SUM(i.objects_n) AS objects_n, f.reason
FROM silver.louvre_ruler_fix f
LEFT JOIN silver.louvre_ruler_item i ON i.match_type LIKE N'manual correction%' AND i.item_key = f.item_key
GROUP BY f.item_key, f.qid, i.item_text, i.wikidata_label, f.reason
ORDER BY f.item_key;
GO

-- C9i. the corrections by exact text that were used (every use is listed here, with its reason); a correction that matched nothing shows objects_n = 0
SELECT N'C9i_text_corrections' AS label, f.item_ascii, f.qid, r.label AS wikidata_label, COALESCE(SUM(i.objects_n), 0) AS objects_n, f.reason
FROM silver.louvre_ruler_text_fix f
LEFT JOIN silver.wikidata_rulers r ON r.qid = f.qid
LEFT JOIN silver.louvre_ruler_item i ON i.match_type LIKE N'manual correction%' AND i.wikidata_qid = f.qid
                                     AND silver.fn_ascii(i.item_text) = f.item_ascii
GROUP BY f.item_ascii, f.qid, r.label, f.reason
ORDER BY COALESCE(SUM(i.objects_n), 0) DESC, f.item_ascii;
GO
