param([Parameter(Mandatory=$true)][string]$Stage, [Parameter(Mandatory=$true)][string]$RequestDigest)
$ErrorActionPreference = 'Stop'
$status = 1
$validated = $false
try {
    $Stage = [IO.Path]::GetFullPath($Stage)
    if ((Split-Path -Leaf $Stage) -cnotmatch '^SongDownloader-maintenance-[a-f0-9]{32}$' -or
        ($PSScriptRoot -ne $Stage -and $PSScriptRoot -ne (Join-Path $Stage 'runtime\_internal'))) {
        throw 'Invalid maintenance staging directory.'
    }
    for ($parent = $Stage; $parent; $parent = Split-Path -Parent $parent) {
        if ((Get-Item -LiteralPath $parent -Force).Attributes -band [IO.FileAttributes]::ReparsePoint) {
            throw "Linked maintenance directory: $parent"
        }
    }
    $validated = $true
    if (Test-Path -LiteralPath (Join-Path $Stage 'runtime\sd.exe')) {
        & (Join-Path $Stage 'runtime\sd.exe') --maintenance-worker $Stage $RequestDigest
    } else {
        $entry = "import sys; sys.path.insert(0, sys.argv[1]); from songdownloader.installed_maintenance import worker; sys.exit(worker(*sys.argv[1:]))"
        & (Join-Path $Stage 'runtime\python.exe') -I -B -c $entry $Stage $RequestDigest
    }
    $status = $LASTEXITCODE
} catch {
    Write-Host "Maintenance incomplete: $_"
} finally {
    if ($validated) {
        try {
            # Remove children individually. A new entry or link blocks cleanup.
            function Clear-Stage([string]$Directory) {
                foreach ($item in Get-ChildItem -LiteralPath $Directory -Force) {
                    if ($item.Attributes -band [IO.FileAttributes]::ReparsePoint) { throw "Linked entry: $($item.FullName)" }
                    if ($item.PSIsContainer) { Clear-Stage $item.FullName }
                    else { Remove-Item -LiteralPath $item.FullName -Force }
                }
                if (Get-ChildItem -LiteralPath $Directory -Force) { throw "Directory changed: $Directory" }
                [IO.Directory]::Delete($Directory, $false)
            }
            Clear-Stage $Stage
        } catch {
            Write-Host "Could not remove maintenance files at $Stage. $_"
            $status = 1
        }
    }
    Write-Host "Maintenance exit status: $status"
    if (![Console]::IsInputRedirected) { [void](Read-Host 'Press Enter to close this window') }
}
exit $status
