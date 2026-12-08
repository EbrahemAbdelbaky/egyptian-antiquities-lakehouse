/* E08 - BACKUP OF THE BRONZE DATABASE     (run after E07 STEP 2 and after the last E06 check)
   Writes a full backup of EgyptianLakehouse_v2 to  D:\data\backups\  and then VERIFIES the file.
   - COMPRESSION works in Developer / Standard / Enterprise. If SQL Server says compression is not supported
     (Express edition), delete the word COMPRESSION from the BACKUP line.
   - If you get "Operating system error 5 (Access is denied)": the SQL Server service account cannot write to the folder.
     Give it write permission on D:\data\backups, or change @dir to a folder it can write to.
   HOW TO RUN: new query window (Ctrl+N), Ctrl+T, F5, then copy the output and paste it here. */
USE master;
GO
SET NOCOUNT ON;

DECLARE @dir  NVARCHAR(300) = N'D:\data\backups\';
DECLARE @file NVARCHAR(400) = @dir + N'EgyptianLakehouse_v2_bronze_' + FORMAT(SYSDATETIME(), N'yyyyMMdd_HHmm') + N'.bak';

EXEC master.dbo.xp_create_subdir @dir;

BACKUP DATABASE EgyptianLakehouse_v2
  TO DISK = @file
  WITH INIT, COMPRESSION, CHECKSUM, STATS = 25,
       NAME = N'EgyptianLakehouse_v2 - Bronze complete';

RESTORE VERIFYONLY FROM DISK = @file WITH CHECKSUM;

PRINT CONCAT(N'Backup written and verified: ', @file);
GO

-- The last backup of this database (size in MB)
SELECT TOP 1 database_name, backup_finish_date,
       CAST(backup_size / 1048576.0 AS DECIMAL(12, 1))            AS size_mb,
       CAST(compressed_backup_size / 1048576.0 AS DECIMAL(12, 1)) AS compressed_mb
FROM msdb.dbo.backupset
WHERE database_name = N'EgyptianLakehouse_v2' AND type = 'D'
ORDER BY backup_finish_date DESC;
GO
