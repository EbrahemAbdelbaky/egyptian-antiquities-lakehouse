/* I01 - THE LIST OF IMAGES TO DOWNLOAD  (new query window: Ctrl+N, choose database EgyptianLakehouse_v2)
   Rules:  Met       = only objects flagged Is Public Domain = True  (only those have open CC0 images)
           Cleveland = only license CC0 AND an image_web link

   BEFORE YOU SAVE: in SSMS open  Tools > Options > Query Results > SQL Server > Results to Grid
                    and tick  "Include column headers when copying or saving the results", then restart SSMS.
                    (Without it the CSV has no first line of column names.)
   STEP A: run query A (a quick count).
   STEP B: run query B (the list). Then RIGHT-CLICK the result grid -> "Save Results As..." -> CSV
           and save it as  D:\data\bronze\image_jobs.csv   (open it once: the first line must be
           museum,object_key,object_id,image_url). */
USE EgyptianLakehouse_v2;
GO

-- A. How many images are we talking about?
SELECT N'met' AS museum, COUNT(*) AS jobs
FROM bronze.met_objects_raw WHERE [Is Public Domain] = N'True'
UNION ALL
SELECT N'cleveland', COUNT(*)
FROM bronze.cleveland_objects_raw
WHERE [share_license_status] = N'CC0' AND NULLIF(LTRIM(RTRIM([image_web])), '') IS NOT NULL;
GO

-- B. The job list (Met rows have an empty image_url: the downloader asks the Met API for the link)
SELECT N'cleveland' AS museum, [id] AS object_key, [id] AS object_id, [image_web] AS image_url
FROM bronze.cleveland_objects_raw
WHERE [share_license_status] = N'CC0' AND NULLIF(LTRIM(RTRIM([image_web])), '') IS NOT NULL
UNION ALL
SELECT N'met', [Object ID], [Object ID], CAST(N'' AS NVARCHAR(10))
FROM bronze.met_objects_raw
WHERE [Is Public Domain] = N'True';
GO
