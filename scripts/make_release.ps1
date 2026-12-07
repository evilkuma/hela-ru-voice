# Assembles the release zip in the game's folder layout.
#
# Needs: mod/out/zzz_HelaRU_P.* and zzz_HelaRUDlg_P.* (see docs/BUILD.md),
#        and an unpacked UE4SS v4.0.0 release (folder with dwmapi.dll and ue4ss\).
# Usage: powershell -File scripts\make_release.ps1 -UE4SS <folder> [-Containers mod\out] [-Version 1.0.0]
param(
    [Parameter(Mandatory = $true)][string]$UE4SS,
    [string]$Containers = "",
    [string]$Version = "1.0.0"
)
$ErrorActionPreference = "Stop"
$root = Split-Path $PSScriptRoot -Parent
if (-not $Containers) { $Containers = Join-Path $root "mod\out" }
$dist = Join-Path $root "dist"
$stage = Join-Path $dist "Hela_RU_Voice-$Version"
$zip = "$stage.zip"
if ((Test-Path $stage) -or (Test-Path $zip)) { throw "$stage (or its zip) already exists; remove it or use another -Version" }

$paks = Join-Path $stage "Hela\Content\Paks"
$bin = Join-Path $stage "Hela\Binaries\Win64"
New-Item -ItemType Directory -Force $paks, $bin | Out-Null

foreach ($name in "zzz_HelaRU_P", "zzz_HelaRUDlg_P") {
    foreach ($ext in "pak", "utoc", "ucas") { Copy-Item (Join-Path $Containers "$name.$ext") $paks }
}
Copy-Item (Join-Path $UE4SS "dwmapi.dll") $bin
Copy-Item (Join-Path $UE4SS "ue4ss") $bin -Recurse
$mods = Join-Path $bin "ue4ss\Mods"
Copy-Item (Join-Path $root "tools\ue4ss\HelaRUDialogue") $mods -Recurse
Copy-Item (Join-Path $root "tools\ue4ss\mods.txt") $mods -Force
Copy-Item (Join-Path $root "README.md"), (Join-Path $root "THIRD_PARTY.md") $stage

# Windows' own tar writes zips with portable path separators (Compress-Archive in PS 5.1 does not).
& "$env:SystemRoot\System32\tar.exe" -a -c -f $zip -C $stage Hela README.md THIRD_PARTY.md
if ($LASTEXITCODE -ne 0) { throw "tar failed" }
"{0}  {1:N1} MB" -f $zip, ((Get-Item $zip).Length / 1MB)
"SHA256 " + (Get-FileHash $zip -Algorithm SHA256).Hash
