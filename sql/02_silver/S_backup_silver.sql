/* S_BACKUP - BACKUP OF THE DATABASE WITH THE SILVER LAYER COMPLETE     (taken after S_ALL_silver.sql and its checks C1-C8)
   Writes a full backup of EgyptianLakehouse_v2 (Bronze + Silver) to  D:\data\backups\  and then verifies the file (RESTORE VERIFYONLY).
   Notes:
   - COMPRESSION is supported in the Developer / Standard / Enterprise editions; the Express edition does not support it.
   - The SQL Server service account needs write permission on the backup folder ("Operating system error 5" = access denied). */
USE master;
GO
SET NOCOUNT ON;

DECLARE @dir  NVARCHAR(300) = N'D:\data\backups\';
DECLARE @file NVARCHAR(400) = @dir + N'EgyptianLakehouse_v2_silver_' + FORMAT(SYSDATETIME(), N'yyyyMMdd_HHmm') + N'.bak';

EXEC master.dbo.xp_create_subdir @dir;

BACKUP DATABASE EgyptianLakehouse_v2
  TO DISK = @file
  WITH INIT, COMPRESSION, CHECKSUM, STATS = 25,
       NAME = N'EgyptianLakehouse_v2 - Silver complete';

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
