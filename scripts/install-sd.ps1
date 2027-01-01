# Run with Windows PowerShell 5.1. No administrator access or Python required.
[CmdletBinding()]
param([string]$ExpectedActiveDigest)
$ErrorActionPreference = 'Stop'
$slot = $null
$prior = $null
function Show-SetupHeading([string]$Text, [ConsoleColor]$Color = 'Cyan') {
    if (![Console]::IsOutputRedirected -and ![Environment]::GetEnvironmentVariables().Contains('NO_COLOR') -and $env:TERM -ne 'dumb') {
        Write-Host '> ' -NoNewline -ForegroundColor $Color
    }
    Write-Host $Text
}
$created = $false
$lock = [Threading.Mutex]::new($false, 'Local\SongDownloader-Maintenance', [ref]$created)
try {
    if (!$created) { throw 'Another setup or maintenance operation is in progress.' }
    $root = Join-Path $env:LOCALAPPDATA 'SongDownloader'
    if ($env:OS -ne 'Windows_NT' -or [Environment]::OSVersion.Version.Major -lt 10 -or
        ($env:PROCESSOR_ARCHITEW6432 + $env:PROCESSOR_ARCHITECTURE) -notmatch 'AMD64' -or
        ($env:PROCESSOR_ARCHITEW6432 + $env:PROCESSOR_ARCHITECTURE) -match 'ARM') {
        throw 'This installer currently requires Windows 10/11 x64. ARM64 is not accepted.'
    }
    if (Test-Path -LiteralPath (Join-Path $root 'bin/bundle.json')) { throw 'Use the standalone Setup executable to update or uninstall this installation first.' }
    if ([Console]::IsInputRedirected) { throw 'Setup requires an interactive console; piped input cannot approve installation.' }
    if (($env:PATHEXT -split ';') -notcontains '.EXE') { throw 'PATHEXT must contain .EXE for extensionless sd discovery. No system setting was changed.' }
    $source = Split-Path -Parent $PSScriptRoot
    $root = Join-Path $env:LOCALAPPDATA 'SongDownloader'
    $config = Join-Path $env:APPDATA 'SongDownloader'
    $slot = Join-Path $root ('versions/' + [Guid]::NewGuid().ToString('N'))
    $manifest = Get-Content -LiteralPath (Join-Path $source 'install/manifest.json') -Raw | ConvertFrom-Json
    $bin = Join-Path $root 'bin'
    foreach ($path in @($root, $bin, (Join-Path $root 'versions'), (Join-Path $root 'cache/downloads'), (Join-Path $root 'python'), $config)) {
        $cursor = $path
        while ($cursor) {
            if ((Test-Path -LiteralPath $cursor) -and ((Get-Item -LiteralPath $cursor -Force).Attributes -band [IO.FileAttributes]::ReparsePoint)) { throw "Linked installation path: $cursor" }
            $cursor = Split-Path -Parent $cursor
        }
    }
    $conflicts = @(Get-Command sd -All -ErrorAction SilentlyContinue | Where-Object { $_.Source -ne (Join-Path $bin 'sd.exe') })
    if ($conflicts.Count) { throw ('Another sd command exists. Resolve it before setup: ' + ($conflicts | Out-String)) }
    if (Test-Path -LiteralPath $root) {
        $owner = Join-Path $root 'owner.json'
        if (!(Test-Path -LiteralPath $owner) -or ((Get-Content -LiteralPath $owner -Raw | ConvertFrom-Json).owner -ne 'SongDownloader')) {
            throw "Existing unowned destination will not be modified: $root"
        }
    }
    function Read-ProjectVersion([string]$project) {
        $line = Get-Content -LiteralPath (Join-Path $project 'pyproject.toml') -Raw
        if ($line -notmatch '(?m)^version\s*=\s*"(\d+\.\d+\.\d+)"') { throw "Unknown version in $project" }
        return [version]$Matches[1]
    }
    $incoming = Read-ProjectVersion $source
    $pointer = Join-Path $root 'active.txt'
    if ($ExpectedActiveDigest -and (!(Test-Path -LiteralPath $pointer -PathType Leaf) -or
            (Get-FileHash -LiteralPath $pointer -Algorithm SHA256).Hash -ne $ExpectedActiveDigest)) {
        throw 'Active source installation changed after update review.'
    }
    if (Test-Path -LiteralPath $pointer) {
        $prior = [IO.Path]::GetFullPath((Get-Content -LiteralPath $pointer -Raw -Encoding UTF8).Trim())
        if ((Split-Path -Parent $prior) -ne (Join-Path $root 'versions')) { throw 'Invalid prior installation path.' }
        $current = Read-ProjectVersion (Join-Path $prior 'app')
        if ($incoming -lt $current) { throw 'Downgrade refused. Use a current source archive.' }
    }
    if ($prior) {
        Show-SetupHeading "Update SongDownloader $current -> $incoming"
        Write-Host "  Retain previous version: $prior"
    } else {
        Show-SetupHeading "Install SongDownloader $incoming"
    }
    Write-Host "  Runtime, cache and diagnostics root: $root"
    Write-Host "  New version: $slot"
    Write-Host "  Launcher: $(Join-Path $bin 'sd.exe')"
    Write-Host "  Keep or add to user PATH: $bin"
    Write-Host "  Settings (preserved): $(Join-Path $config 'songdl.local.json')"
    Write-Host '  Downloads: pinned uv, Python, locked packages, yt-dlp with EJS, Deno and FFmpeg (GPL).'
    Write-Host '  Requires 2 GB free. Existing settings require separate import. Music stays in place.'
    if ((Read-Host 'Install/update at these exact destinations? [y/N]') -cnotin @('y', 'yes', 'j', 'ja')) { exit 1 }
    $running = @(Get-CimInstance Win32_Process | Where-Object { $_.ExecutablePath -and $_.ExecutablePath.StartsWith($root + '\', [StringComparison]::OrdinalIgnoreCase) })
    if ($running.Count) { throw 'Close SongDownloader and its managed tools before updating.' }
    $drive = New-Object IO.DriveInfo ([IO.Path]::GetPathRoot($root))
    if ($drive.AvailableFreeSpace -lt 2GB) { throw 'At least 2 GB free disk space is required.' }
    Show-SetupHeading 'Prepare the private runtime'
    New-Item -ItemType Directory -Force -Path $root | Out-Null
    $ownerPath = Join-Path $root 'owner.json'
    if (!(Test-Path -LiteralPath $ownerPath)) { '{"owner":"SongDownloader","schema":1}' | Set-Content -LiteralPath $ownerPath -Encoding UTF8 }
    New-Item -ItemType Directory -Path (Join-Path $slot 'tools') -Force | Out-Null
    # Record which private paths already existed. Only new paths and verified
    # previously inventoried paths can become eligible for full uninstall.
    function Get-PrivatePaths([string]$directory) {
        if (!(Test-Path -LiteralPath $directory)) { return }
        foreach ($item in Get-ChildItem -LiteralPath $directory -Force) {
            $item.FullName.Substring($root.Length + 1).Replace('\', '/')
            if ($item.PSIsContainer -and !($item.Attributes -band [IO.FileAttributes]::ReparsePoint)) {
                Get-PrivatePaths $item.FullName
            }
        }
    }
    $privateBefore = @((Get-PrivatePaths (Join-Path $root 'python')); (Get-PrivatePaths (Join-Path $root 'cache')))
    ConvertTo-Json -InputObject $privateBefore -Compress | Set-Content -LiteralPath (Join-Path $slot 'private-before.json') -Encoding UTF8
    $uvInfo = $manifest.tools.uv
    $cache = Join-Path $root 'cache/downloads'
    New-Item -ItemType Directory -Path $cache -Force | Out-Null
    if ($uvInfo.sha256 -cnotmatch '^[a-f0-9]{64}$' -or $uvInfo.url -notmatch '^https://') { throw 'Invalid uv manifest entry.' }
    $archive = Join-Path $cache $uvInfo.sha256
    if ((Test-Path -LiteralPath $archive) -and ((Get-Item -LiteralPath $archive -Force).Attributes -band [IO.FileAttributes]::ReparsePoint)) { throw "Linked archive: $archive" }
    [Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12
    $ProgressPreference = 'SilentlyContinue'
    if (!(Test-Path -LiteralPath $archive)) {
        $partial = Join-Path $slot 'uv.zip.part'
        Invoke-WebRequest -UseBasicParsing -TimeoutSec 60 -Uri $uvInfo.url -OutFile $partial
        if ((Get-FileHash -LiteralPath $partial -Algorithm SHA256).Hash -ne $uvInfo.sha256) { throw "uv checksum mismatch; retained at $partial" }
        Move-Item -LiteralPath $partial -Destination $archive
    }
    if ((Get-FileHash -LiteralPath $archive -Algorithm SHA256).Hash -ne $uvInfo.sha256) { throw "uv checksum mismatch; retained at $archive" }
    Add-Type -AssemblyName System.IO.Compression.FileSystem
    $zip = [IO.Compression.ZipFile]::OpenRead($archive)
    try {
        foreach ($item in $zip.Entries) {
            if ($item.FullName -match '(^[/\\]|(^|[/\\])\.\.([/\\]|$)|:)' -or (($item.ExternalAttributes -shr 16) -band 61440) -eq 40960) { throw "Unsafe uv archive member: $($item.FullName)" }
        }
        $entry = $zip.GetEntry('uv.exe')
        if (!$entry) { throw 'uv.exe missing from verified archive.' }
        [IO.Compression.ZipFileExtensions]::ExtractToFile($entry, (Join-Path $slot 'tools/uv.exe'), $false)
    } finally { $zip.Dispose() }
    Get-ChildItem Env:UV_* | Remove-Item
    Remove-Item Env:VIRTUAL_ENV -ErrorAction SilentlyContinue
    $env:UV_PYTHON_INSTALL_DIR = Join-Path $root 'python'
    $env:UV_CACHE_DIR = Join-Path $root 'cache'
    $pin = (Get-Content -LiteralPath (Join-Path $source '.python-version') -Raw).Trim()
    & (Join-Path $slot 'tools/uv.exe') --quiet run --directory $source --no-project --no-config --managed-python --python $pin -- python -m songdownloader.setup_windows install $root $slot $source $config
    $status = $LASTEXITCODE
    if ($status -ne 0) {
        [Console]::Error.WriteLine("Setup stopped (exit code $status). Check retained files at: $slot")
        if ($prior) { [Console]::Error.WriteLine("  Previous installation retained: $prior") }
    }
    exit $status
} catch {
    [Console]::Error.WriteLine("Setup failed: $_")
    if ($slot) { [Console]::Error.WriteLine("  Check any incomplete files at: $slot") }
    if ($prior) { [Console]::Error.WriteLine("  Previous installation retained: $prior") }
    exit 1
} finally { $lock.Dispose() }
