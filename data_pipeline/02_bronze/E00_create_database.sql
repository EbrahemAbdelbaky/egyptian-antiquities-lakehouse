/* E00 - NEW DATABASE for the Egypt-only Bronze   (run in SSMS)
   Name: EgyptianLakehouse_v2.  The old database EgyptianLakehouse is NOT touched or deleted.
   RECOVERY SIMPLE keeps the transaction log small during the big loads.
   Free disk space: about 3 GB (the Met file is staged first, then filtered, then the stage is dropped). */
USE master;
GO
IF DB_ID(N'EgyptianLakehouse_v2') IS NULL
    CREATE DATABASE EgyptianLakehouse_v2;
GO
ALTER DATABASE EgyptianLakehouse_v2 SET RECOVERY SIMPLE;
GO
SELECT name, recovery_model_desc FROM sys.databases WHERE name = N'EgyptianLakehouse_v2';
GO
