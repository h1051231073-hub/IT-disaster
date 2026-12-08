<#
.SYNOPSIS
  Skrip Backup 3-2-1 PostgreSQL/PostGIS untuk Windows Lokal (R3).
  Membuat dump biner (.dump), SQL plain (.sql), checksum SHA256, dan salinan sekunder.
#>

$ErrorActionPreference = "Stop"

if (-not (Get-Command pg_dump -ErrorAction SilentlyContinue)) {
    $PgBin = Get-ChildItem "C:\Program Files\PostgreSQL\*\bin" -Directory -ErrorAction SilentlyContinue |
        Sort-Object FullName -Descending | Select-Object -First 1
    if ($PgBin) {
        $env:Path = "$($PgBin.FullName);$env:Path"
    }
}

$RootDir = Split-Path -Parent $PSScriptRoot
$EnvFile = Join-Path $RootDir ".env"

if (Test-Path $EnvFile) {
    Get-Content $EnvFile | ForEach-Object {
        $line = $_.Trim()
        if ($line -and -not $line.StartsWith("#") -and $line.Contains("=")) {
            $parts = $line.Split("=", 2)
            [System.Environment]::SetEnvironmentVariable($parts[0].Trim(), $parts[1].Trim(), "Process")
        }
    }
}

$DbHost = if ($env:FOG_DB_HOST) { $env:FOG_DB_HOST } else { "localhost" }
$DbPort = if ($env:FOG_DB_PORT) { $env:FOG_DB_PORT } else { "5432" }
$DbName = if ($env:FOG_DB_NAME) { $env:FOG_DB_NAME } else { "kapuas_fog" }
$DbUser = if ($env:FOG_DB_USER) { $env:FOG_DB_USER } else { "ews_user" }

if ($env:FOG_DB_PASSWORD) {
    $env:PGPASSWORD = $env:FOG_DB_PASSWORD
}

$PrimaryBackupDir = Join-Path $RootDir "backup\archives"
$SecondaryBackupDir = Join-Path $RootDir "backup\mirror_local"
New-Item -ItemType Directory -Force -Path $PrimaryBackupDir, $SecondaryBackupDir | Out-Null

$Stamp = (Get-Date).ToUniversalTime().ToString("yyyyMMdd_HHmmssZ")
$DumpPath = Join-Path $PrimaryBackupDir "${DbName}_${Stamp}.dump"
$SqlPath  = Join-Path $PrimaryBackupDir "${DbName}_${Stamp}.sql"
$HashPath = "${DumpPath}.sha256"

Write-Host "[BACKUP] Menjalankan pg_dump untuk database '$DbName' ($Stamp)..."
& pg_dump -h $DbHost -p $DbPort -U $DbUser -Fc -f $DumpPath $DbName
if ($LASTEXITCODE -ne 0) { throw "pg_dump format custom gagal." }

& pg_dump -h $DbHost -p $DbPort -U $DbUser --clean --if-exists -f $SqlPath $DbName
if ($LASTEXITCODE -ne 0) { throw "pg_dump format SQL gagal." }

$DumpHash = (Get-FileHash -Algorithm SHA256 -Path $DumpPath).Hash
$SqlHash  = (Get-FileHash -Algorithm SHA256 -Path $SqlPath).Hash
@(
    "$DumpHash  $(Split-Path -Leaf $DumpPath)"
    "$SqlHash  $(Split-Path -Leaf $SqlPath)"
) | Set-Content -Encoding UTF8 $HashPath

Copy-Item -Force $DumpPath, $HashPath -Destination $SecondaryBackupDir

Write-Host "[BACKUP] Selesai:"
Write-Host "  - Salinan #2 (Primary dump) : $DumpPath"
Write-Host "  - Salinan #2b (SQL plain)   : $SqlPath"
Write-Host "  - Salinan media sekunder    : $SecondaryBackupDir"
Write-Host "  - Untuk salinan #3 (Offline), salin file .dump ke flashdisk / media terpisah."

