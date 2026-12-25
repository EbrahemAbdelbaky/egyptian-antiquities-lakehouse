/* G08 - Flattened Gold dataset            database: EgyptianLakehouse_v2
   Builds ONE view, gold.v_flat_artifact: one row per core artifact (69,250 rows), with the museum, period, ruler and site
   already joined in, so the whole Gold star schema can be read as a single flat table (no joins needed).
   It only creates this view. It does not change any Gold table. Safe to run again.
   Run it once (F5) after G_ALL_gold.sql. The last grid shows 8 checks: all must say OK. */
USE EgyptianLakehouse_v2;
GO
SET NOCOUNT ON;
GO

IF OBJECT_ID(N'gold.fact_artifact', N'U') IS NULL
BEGIN
    RAISERROR(N'STOP: gold.fact_artifact does not exist. Run G_ALL_gold.sql first, then open a NEW query window.', 16, 1);
    SET NOEXEC ON;
END
GO

IF OBJECT_ID(N'gold.v_flat_artifact', N'V') IS NOT NULL DROP VIEW gold.v_flat_artifact;
GO

CREATE VIEW gold.v_flat_artifact AS
SELECT
    -- the artifact
    f.artifact_key,
    f.source_key,
    f.object_number,
    f.source_url,
    -- museum (from gold.dim_museum)
    m.museum_name,
    m.country                AS museum_country,
    -- period (from gold.dim_era, reached through the ruler)
    e.era_name,
    e.era_group,
    e.year_from              AS era_year_from,
    e.year_to                AS era_year_to,
    -- ruler (from gold.dim_ruler)
    r.ruler_name,
    r.wikidata_qid           AS ruler_wikidata_qid,
    r.wikidata_label         AS ruler_wikidata_label,
    r.is_linked              AS ruler_is_linked,
    r.is_unspecified         AS ruler_is_unspecified,
    -- site (from gold.dim_site)
    s.site_text,
    s.wikidata_qid           AS site_wikidata_qid,
    s.wikidata_label         AS site_wikidata_label,
    s.latitude,
    s.longitude,
    s.match_type             AS site_match_type,
    s.is_linked              AS site_is_linked,
    -- dates
    f.begin_year,
    f.end_year,
    f.mid_year,
    f.accession_year,
    -- documentation flags and score
    f.has_site,
    f.has_date,
    f.has_period_text,
    f.has_region,
    f.has_excavation,
    f.has_ruler,
    f.fields_applicable,
    f.fields_documented,
    f.documentation_score,
    f.has_open_image,
    -- descriptive text exactly as in gold.fact_artifact
    f.title,
    f.object_name,
    f.classification,
    f.object_type,
    f.culture,
    f.medium,
    f.period_text,
    f.dynasty_text,
    f.reign_text,
    f.date_text,
    f.region_text,
    f.locale_text,
    f.locus_text,
    f.excavation_text,
    f.place_type
FROM gold.fact_artifact f
JOIN gold.dim_museum m ON m.museum_key = f.museum_key
JOIN gold.dim_ruler  r ON r.ruler_key  = f.ruler_key
JOIN gold.dim_era    e ON e.era_key    = r.era_key
JOIN gold.dim_site   s ON s.site_key   = f.site_key;
GO

/* ---------------- checks (one grid) ---------------- */
SELECT c.seq, c.check_name, c.expected, c.actual,
       CASE WHEN c.expected = c.actual THEN N'OK' ELSE N'CHECK' END AS status
FROM (
    SELECT 1 AS seq, N'rows in the flat view = rows in gold.fact_artifact' AS check_name,
           CAST((SELECT COUNT(*) FROM gold.fact_artifact) AS BIGINT) AS expected,
           CAST((SELECT COUNT(*) FROM gold.v_flat_artifact) AS BIGINT) AS actual
    UNION ALL SELECT 2, N'one row per artifact (distinct artifact_key = rows)',
           (SELECT COUNT(*) FROM gold.v_flat_artifact),
           (SELECT COUNT(DISTINCT artifact_key) FROM gold.v_flat_artifact)
    UNION ALL SELECT 3, N'Met rows = Met rows in the fact table',
           (SELECT COUNT(*) FROM gold.fact_artifact f JOIN gold.dim_museum m ON m.museum_key = f.museum_key WHERE m.museum_name = N'Met'),
           (SELECT COUNT(*) FROM gold.v_flat_artifact WHERE museum_name = N'Met')
    UNION ALL SELECT 4, N'Louvre rows = Louvre rows in the fact table',
           (SELECT COUNT(*) FROM gold.fact_artifact f JOIN gold.dim_museum m ON m.museum_key = f.museum_key WHERE m.museum_name = N'Louvre'),
           (SELECT COUNT(*) FROM gold.v_flat_artifact WHERE museum_name = N'Louvre')
    UNION ALL SELECT 5, N'Cleveland rows = Cleveland rows in the fact table',
           (SELECT COUNT(*) FROM gold.fact_artifact f JOIN gold.dim_museum m ON m.museum_key = f.museum_key WHERE m.museum_name = N'Cleveland'),
           (SELECT COUNT(*) FROM gold.v_flat_artifact WHERE museum_name = N'Cleveland')
    UNION ALL SELECT 6, N'rows without a museum, period, ruler or site name (must be 0)',
           0,
           (SELECT COUNT(*) FROM gold.v_flat_artifact
            WHERE museum_name IS NULL OR era_name IS NULL OR ruler_name IS NULL OR site_text IS NULL)
    UNION ALL SELECT 7, N'artifacts on a site linked to Wikidata: flat view = a direct look-up in gold.dim_site',
           (SELECT COUNT(*) FROM gold.fact_artifact f
            WHERE EXISTS (SELECT 1 FROM gold.dim_site s WHERE s.site_key = f.site_key AND s.is_linked = 1)),
           (SELECT COUNT(*) FROM gold.v_flat_artifact WHERE site_is_linked = 1)
    UNION ALL SELECT 8, N'sum of documentation_score (x1000) is the same as in the fact table',
           CAST((SELECT ROUND(SUM(CAST(documentation_score AS FLOAT)) * 1000, 0) FROM gold.fact_artifact) AS BIGINT),
           CAST((SELECT ROUND(SUM(CAST(documentation_score AS FLOAT)) * 1000, 0) FROM gold.v_flat_artifact) AS BIGINT)
) c
ORDER BY c.seq;
GO
SET NOEXEC OFF;
GO
