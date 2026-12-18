#requires -Version 5.1
$ErrorActionPreference = "Stop"
$root = Resolve-Path (Join-Path $PSScriptRoot "..")
$tar = Join-Path $root "third_party\nodeodm.tar"
# Must match PINNED_CPU_IMAGE in apps/desktop/electron/main.cjs, or the app ignores the archive.
$image = "opendronemap/nodeodm:3.6.2"
Write-Host "Pulling $image (large image)..."
docker pull $image
docker save -o $tar $image
Write-Host "Wrote $tar"
