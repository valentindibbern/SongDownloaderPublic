# Use a clean snapshot and private environment. Leave any developer .venv alone.
[CmdletBinding()]
param()
$ErrorActionPreference = 'Stop'
$repo = Split-Path -Parent $PSScriptRoot
if (!$IsWindows -and $env:OS -ne 'Windows_NT') { throw 'Windows required.' }
if ($env:PROCESSOR_ARCHITECTURE -ne 'AMD64' -or $env:PROCESSOR_ARCHITEW6432) { throw 'Use Windows x64.' }
$sha = git -C $repo rev-parse --verify HEAD
if ($LASTEXITCODE -or $sha -notmatch '^[a-f0-9]{40}$') { throw 'A Git checkout is required.' }
$changes = git -C $repo status --porcelain
if ($LASTEXITCODE -or $changes) { throw 'Use a clean checkout. Only committed files are built.' }
$manifest = Get-Content -LiteralPath (Join-Path $repo 'install/manifest.json') -Raw | ConvertFrom-Json
$uv = Get-Command uv.exe -CommandType Application | Select-Object -First 1
$version = & $uv.Source --version
if ($LASTEXITCODE -or ($version -split ' ')[1] -ne $manifest.tools.uv.version) { throw "Expected uv $($manifest.tools.uv.version)" }
$work = Join-Path $repo ('build/' + [guid]::NewGuid().ToString('N').Substring(0,8))
$source = Join-Path $work 'source'
$archive = Join-Path $work 'source.zip'
New-Item -ItemType Directory -Path $work | Out-Null
git -C $repo -c core.autocrlf=false archive --format=zip --output=$archive $sha
if ($LASTEXITCODE) { throw 'Could not export Git snapshot.' }
Add-Type -AssemblyName System.IO.Compression.FileSystem
[IO.Compression.ZipFile]::ExtractToDirectory($archive, $source)
$original = Get-ChildItem Env: | Where-Object { $_.Name -match '^(UV_.*|VIRTUAL_ENV|PYTHONPATH|PYTHONHOME)$' }
Push-Location -LiteralPath $source
try {
    foreach ($entry in $original) { Remove-Item -LiteralPath ("Env:" + $entry.Name) }
    $env:UV_CACHE_DIR = Join-Path $work 'uv-cache'
    $env:UV_PYTHON_INSTALL_DIR = Join-Path $work 'python'
    $pin = (Get-Content -LiteralPath .python-version -Raw).Trim()
    & $uv.Source sync --locked --group build --managed-python --no-config --python $pin
    if ($LASTEXITCODE) { throw 'Locked build sync failed.' }
    & $uv.Source run --locked --group build --no-config --python $pin -- python -X utf8 -m scripts.build_windows $sha (Join-Path $repo 'dist') (Join-Path $repo 'build/downloads')
    if ($LASTEXITCODE) { throw "Build failed. Inspect $work" }
} finally {
    Pop-Location
    Remove-Item Env:UV_CACHE_DIR,Env:UV_PYTHON_INSTALL_DIR -ErrorAction SilentlyContinue
    foreach ($entry in $original) { Set-Item -LiteralPath ("Env:" + $entry.Name) -Value $entry.Value }
}
