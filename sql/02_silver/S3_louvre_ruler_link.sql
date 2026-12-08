/* S3 - LINK THE LOUVRE RULERS TO WIKIDATA          database: EgyptianLakehouse_v2
   This file is step 8b of S_ALL_silver.sql (the French text helpers, the link table silver.louvre_ruler_link, and the checks C9), word for word, with the lines around it that let it run alone.
   To build the whole Silver layer in one go, run S_ALL_silver.sql. This file is for reading, or for rebuilding this one step: it needs the rest of Silver (S_ALL_silver.sql) built first
   (silver.louvre_objects, silver.wikidata_rulers, silver.ruler_alias, silver.met_ruler_link and the functions silver.fn_norm and silver.fn_norm_ruler).
   If you rebuild the link with this file, run step 9 of S_ALL_silver.sql (silver.artifact_unified) and the whole of G_ALL_gold.sql again: they read silver.louvre_ruler_link.

   The idea: the Louvre has no ruler field; the ruler is written inside the date text, in French, after the years ("-1479 / -1425  (Thoutmosis III)").
   The value is split on ";" and every item is matched to the Wikidata ruler names (silver.ruler_alias) by a spelling-tolerant key (accents removed, French spelling turned into the English one);
   hand-checked corrections cover the cases where Wikidata is misleading (silver.louvre_ruler_fix by match key, silver.louvre_ruler_text_fix by the exact text).
   Tables: silver.louvre_ruler_item, silver.louvre_ruler_link, silver.louvre_ruler_fix, silver.louvre_ruler_text_fix. Rerunnable (the tables are rebuilt). */
USE EgyptianLakehouse_v2;
GO
SET NOCOUNT ON;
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
