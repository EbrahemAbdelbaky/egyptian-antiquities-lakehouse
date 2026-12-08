/* S2 - LINK DIAGNOSTICS FOR SILVER     database: EgyptianLakehouse_v2     (read-only: nothing is changed)
   Shows how the Wikidata reference tables look for the names that Silver could not link, so that the matching rules can be improved.
     R1  duplicate rows per Wikidata ruler (same Q number on more than one row)
     R2  the most frequent reign values of Met that are not linked
     R3  Wikidata rulers whose label or alternative labels contain a keyword (spelling variants)
     S1  duplicate rows per Wikidata site
     S2  the most frequent Met subregion names that are not linked
     S3  Wikidata site names and aliases that contain a keyword (spelling variants)                                   */
USE EgyptianLakehouse_v2;
GO
SET NOCOUNT ON;
GO

-- R1. Rows versus distinct rulers
SELECT N'R1_rulers' AS label, COUNT(*) AS rows_total, COUNT(DISTINCT qid) AS distinct_qid,
       COUNT(*) - COUNT(DISTINCT qid) AS extra_rows
FROM silver.wikidata_rulers;
SELECT TOP 10 N'R1b_qid_with_several_rows' AS label, qid, MIN(label) AS ruler_label, COUNT(*) AS n_rows,
       COUNT(DISTINCT COALESCE(alt_labels, N'')) AS distinct_alt_label_values
FROM silver.wikidata_rulers GROUP BY qid HAVING COUNT(*) > 1 ORDER BY COUNT(*) DESC, qid;
GO

-- R2. Met reign values without a Wikidata match
SELECT TOP 40 N'R2_unmatched_reign' AS label, reign_raw, objects_n
FROM silver.met_ruler_link WHERE match_type = N'no match' ORDER BY objects_n DESC;
GO

-- R3. Spelling variants of ruler names in Wikidata
SELECT k.keyword, r.qid, r.label, LEFT(r.alt_labels, 110) AS alt_labels
FROM (VALUES (N'amenemhat'), (N'hatshepsut'), (N'senusret'), (N'senwosret'), (N'sesostris'), (N'mentuhotep'), (N'isesi'),
             (N'unas'), (N'thutmos'), (N'tuthmos'), (N'psamtik'), (N'siptah')) k (keyword)
JOIN (SELECT DISTINCT qid, label, alt_labels FROM silver.wikidata_rulers) r
  ON r.label LIKE N'%' + k.keyword + N'%' OR r.alt_labels LIKE N'%' + k.keyword + N'%'
ORDER BY k.keyword, r.label;
GO

-- S1. Rows versus distinct sites
SELECT N'S1_sites' AS label, COUNT(*) AS rows_total, COUNT(DISTINCT qid) AS distinct_qid, COUNT(*) - COUNT(DISTINCT qid) AS extra_rows
FROM silver.wikidata_sites;
GO

-- S2. Met subregion names without a Wikidata match
SELECT TOP 40 N'S2_unmatched_subregion' AS label, subregion_main, objects_n
FROM silver.met_site_link WHERE match_type = N'no match' ORDER BY objects_n DESC;
GO

-- S3. Spelling variants of site names in Wikidata
SELECT k.keyword, a.qid, a.label, LEFT(a.alias, 60) AS alias, a.lat, a.lon
FROM (VALUES (N'bahari'), (N'bahri'), (N'malkata'), (N'malqata'), (N'asasif'), (N'assasif'), (N'naga'), (N'hierakonpolis'), (N'nekhen'),
             (N'khokha'), (N'bubastis'), (N'basta'), (N'memphis'), (N'rahina'), (N'tarkhan'), (N'merimda'), (N'gabbanat'), (N'lisht')) k (keyword)
JOIN silver.site_alias a ON a.alias LIKE N'%' + k.keyword + N'%'
ORDER BY k.keyword, a.label;
GO
