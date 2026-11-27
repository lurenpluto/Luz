param(
    [string]$PhotoRoot,
    [Parameter(Mandatory = $true)][string]$Owner,
    [Parameter(Mandatory = $true)][string]$ZoneHost,
    [string]$BuckyOSRoot = $env:BUCKYOS_ROOT,
    [string]$Python = 'python',
    [string]$ExifTool = $env:LUZ_EXIFTOOL,
    [int]$Port = 47831
)
$ErrorActionPreference = 'Stop'
if (-not $BuckyOSRoot) { $BuckyOSRoot = 'C:\buckyos' }
$converter = Join-Path $BuckyOSRoot 'tools\store\ext-core\conda\Library\bin\ffmpeg.exe'
if (-not (Test-Path -LiteralPath $converter -PathType Leaf)) { throw "Missing FFmpeg: $converter" }
$sourceArgs = @()
if ($PhotoRoot) { $sourceArgs = @('--root', $PhotoRoot) }
if ($ExifTool) { $sourceArgs += @('--exiftool', $ExifTool) }
& $Python (Join-Path $PSScriptRoot 'server.py') @sourceArgs --data-dir (Join-Path $PSScriptRoot '.local') --ffmpeg $converter --owner $Owner --zone-host $ZoneHost --port $Port
exit $LASTEXITCODE
