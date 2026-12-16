[CmdletBinding()]
param()
$ErrorActionPreference = 'Stop'
$created = $false
$lock = [Threading.Mutex]::new($false, 'Local\SongDownloader-Maintenance', [ref]$created)
try {
    if (!$created) { throw 'Another setup or maintenance operation is in progress.' }
    $root = Join-Path $env:LOCALAPPDATA 'SongDownloader'
    if (!(Test-Path -LiteralPath $root)) { Write-Host 'SongDownloader is already uninstalled.'; exit 0 }
    foreach ($path in @($root, (Join-Path $root 'bin'), (Join-Path $root 'versions'))) {
        $cursor = $path
        while ($cursor) {
            if ((Test-Path -LiteralPath $cursor) -and ((Get-Item -LiteralPath $cursor -Force).Attributes -band [IO.FileAttributes]::ReparsePoint)) { throw "Linked installation path: $cursor" }
            $cursor = Split-Path -Parent $cursor
        }
    }
    if ((Get-Content -LiteralPath (Join-Path $root 'owner.json') -Raw | ConvertFrom-Json).owner -ne 'SongDownloader') { throw 'Unowned installation directory.' }
    if (!(Test-Path -LiteralPath (Join-Path $root 'active.txt')) -and !(Test-Path -LiteralPath (Join-Path $root 'registration.json')) -and !(Test-Path -LiteralPath (Join-Path $root 'bin/sd.exe'))) { Write-Host 'No active installation. Retained settings/cache and incomplete files are unchanged.'; exit 0 }
    if (Test-Path -LiteralPath (Join-Path $root 'bin/bundle.json')) { throw 'Use the standalone Setup executable to update or uninstall this installation first.' }
    if ([Console]::IsInputRedirected) { throw 'Uninstall requires an interactive console.' }
    $versions = [IO.Path]::GetFullPath((Join-Path $root 'versions')) + [IO.Path]::DirectorySeparatorChar
    function Get-CheckedHash([string]$file) {
        $cursor = $file
        while ($cursor) {
            if ([IO.File]::GetAttributes($cursor) -band [IO.FileAttributes]::ReparsePoint) { throw "Linked path: $cursor" }
            $cursor = [IO.Path]::GetDirectoryName($cursor)
        }
        return (Get-FileHash -LiteralPath $file -Algorithm SHA256).Hash
    }
    $hashes = @{}
    $files = New-Object 'System.Collections.Generic.List[string]'
    foreach ($slot in @(Get-ChildItem -LiteralPath (Join-Path $root 'versions') -Directory -ErrorAction SilentlyContinue)) {
        if ($slot.Attributes -band [IO.FileAttributes]::ReparsePoint) { throw "Linked directory: $($slot.FullName)" }
        $inventory = Join-Path $slot.FullName 'owned.json'
        if (!(Test-Path -LiteralPath $inventory)) { Write-Host "Retaining incomplete/unowned directory: $($slot.FullName)"; continue }
        $catalog = Join-Path $slot.FullName 'checksums.json'
        $expected = @{}
        $hashes[$inventory] = Get-CheckedHash $inventory
        if (Test-Path -LiteralPath $catalog) {
            $hashes[$catalog] = Get-CheckedHash $catalog
            $record = Get-Content -LiteralPath $catalog -Raw -Encoding UTF8 | ConvertFrom-Json
            if ($record.owner.owner -ne 'SongDownloader' -or $record.owner.schema -ne 1) { throw "Invalid ownership: $catalog" }
            foreach ($item in $record.files.PSObject.Properties) { $expected[$item.Name] = $item.Value }
            if ($expected['owned.json'] -ne $hashes[$inventory]) { throw "Changed inventory: $inventory" }
        }
        foreach ($relative in (Get-Content -LiteralPath $inventory -Raw -Encoding UTF8 | ConvertFrom-Json)) {
            $path = [IO.Path]::GetFullPath((Join-Path $slot.FullName $relative))
            if (!$path.StartsWith(($slot.FullName + '\'), [StringComparison]::OrdinalIgnoreCase)) { throw 'Invalid ownership inventory path.' }
            if (!(Test-Path -LiteralPath $path)) { continue }
            $hashes[$path] = Get-CheckedHash $path
            if ($expected.Count -and $path -ne $catalog -and $hashes[$path] -ne $expected[$relative]) {
                throw "Changed file retained: $path"
            }
            $files.Add($path)
        }
        $files.Add($inventory)
    }
    $bin = Join-Path $root 'bin'
    $launcher = Join-Path $bin 'sd.exe'
    if ((Test-Path -LiteralPath $launcher) -and ((Get-FileHash -LiteralPath $launcher -Algorithm SHA256).Hash -ne (Get-Content -LiteralPath (Join-Path $root 'launcher.sha256') -Raw).Trim())) { throw 'Launcher ownership checksum mismatch; it will not be removed.' }
    foreach ($file in @($launcher, (Join-Path $root 'launcher.sha256'), (Join-Path $root 'active.txt'), (Join-Path $root 'registration.json'))) {
        if (Test-Path -LiteralPath $file) {
            $hashes[$file] = Get-CheckedHash $file
            $files.Add($file)
        }
    }
    Write-Host "Remove $($files.Count) inventoried files under $versions and integration files including $bin/sd.exe."
    Write-Host "Remove only the USER PATH entry added by setup. Preserve settings, music, logs, managed Python/cache and unknown files under $root."
    if ((Read-Host 'Uninstall these files and PATH entry? [y/N]') -cnotin @('y','yes','j','ja')) { exit 1 }
    $running = @(Get-CimInstance Win32_Process | Where-Object { $_.ExecutablePath -and $_.ExecutablePath.StartsWith($root + '\', [StringComparison]::OrdinalIgnoreCase) })
    if ($running.Count) { throw 'SongDownloader or a managed tool is running. Close it and retry.' }
    foreach ($file in $files) {
        if ((Get-CheckedHash $file) -ne $hashes[$file]) { throw "Changed during preview: $file" }
    }
    $registration = Join-Path $root 'registration.json'
    if ((Test-Path -LiteralPath $registration) -and (Get-Content -LiteralPath $registration -Raw | ConvertFrom-Json).path_added) {
        $key = [Microsoft.Win32.Registry]::CurrentUser.OpenSubKey('Environment', $true)
        try {
            $raw = $key.GetValue('Path', '', [Microsoft.Win32.RegistryValueOptions]::DoNotExpandEnvironmentNames)
            $kind = [Microsoft.Win32.RegistryValueKind]::ExpandString
            if ($key.GetValueNames() -contains 'Path') { $kind = $key.GetValueKind('Path') }
            $kept = [Collections.Generic.List[string]]::new([string[]]($raw -split ';'))
            $index = $kept.LastIndexOf($bin)
            if ($index -ge 0) {
                $kept.RemoveAt($index)
                $key.SetValue('Path', ($kept -join ';'), $kind)
            }
        } finally { $key.Dispose() }
    }
    foreach ($file in $files) {
        if ((Get-CheckedHash $file) -ne $hashes[$file]) { throw "Changed file retained: $file" }
        Remove-Item -LiteralPath $file -Force
    }
    Write-Host 'Uninstalled. Retained settings, logs, Python/cache, unknown files and empty version directories. Restart your terminal/host.'
} catch { Write-Error "Uninstall incomplete: $_. Remaining files are retained; retry after resolving the cause." -ErrorAction Continue; exit 1 } finally { $lock.Dispose() }
