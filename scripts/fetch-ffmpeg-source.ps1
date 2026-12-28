# Download the FFmpeg source archive for the bundled build and check it by SHA-256.
# Both values must come from the official FFmpeg release: FFMPEG_SOURCE_URL and FFMPEG_SOURCE_SHA256.
# Neither is pinned in the repository yet, so this script refuses to run without them.
param([string]$Destination = "release")

$url = $env:FFMPEG_SOURCE_URL
$sha = $env:FFMPEG_SOURCE_SHA256
if (-not $url -or -not $sha) {
  Write-Error "Set FFMPEG_SOURCE_URL and FFMPEG_SOURCE_SHA256 to the official FFmpeg 9.1 source archive and its published SHA-256. They are not pinned yet (see Docs/FFMPEG_SOURCE_GAP.md)."
  exit 1
}

New-Item -ItemType Directory -Force -Path $Destination | Out-Null
$name = [System.IO.Path]::GetFileName(([System.Uri]$url).AbsolutePath)
$out = Join-Path $Destination $name
Invoke-WebRequest -Uri $url -OutFile $out
$actual = (Get-FileHash -Path $out -Algorithm SHA256).Hash
if ($actual -ne $sha.ToUpperInvariant()) {
  Remove-Item $out -Force
  throw "Source archive SHA-256 is $actual, expected $sha"
}
Write-Host "FFmpeg source archive $name verified: $actual"
