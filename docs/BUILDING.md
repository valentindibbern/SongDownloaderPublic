# Reproduce a Windows development build

**Using an existing package?** Start with [artifact types](#choose-the-right-artifact), then [verify the package](#verify-the-package-in-powershell) and [test the program](#inspect-and-exercise-the-result). You can skip the build environment entirely.

**Building from source?** Follow [local reproduction](#reproduce-locally) or [GitHub Actions](#github-actions). Use the [verification checklist](#record-a-reproduction) to record exactly which commit and outputs you tested.

## Choose the right artifact

For an authorized public release intended for `sd --update`, upload verified assets using `SongDownloader-VERSION-source.zip` for source setup and `SongDownloader-VERSION-windows-x86_64-Setup.exe` for standalone. Replace `VERSION` with the numeric application version and use the matching `vVERSION` release tag. The updater reads the asset size and SHA-256 digest from the release API. Verify each route and the release asset metadata before advertising it. See [GitHub release assets](https://docs.github.com/en/rest/releases/assets).

- A GitHub source ZIP supports source setup and development. Its starter launches a private Python environment.
- The standalone ZIP contains a console application, Python runtime, native libraries, media tools and guides. Extract the entire folder before starting its real `sd.exe`. Keep the adjacent files together.
- A single `*-Setup.exe` contains that same verified folder. It unpacks temporary files on startup and installs offline after interactive review. It is unsigned. A separate portable single-file application is outside this build.

Recipients need Windows x64, a writable user profile, temporary disk space and an interactive console. They need no compiler or developer PATH. Media and catalogue operations still need internet. See [usage](USAGE.md) for installation, updates, configuration, cleanup and uninstall. Keep recognition limits separate from build results.

## Verify the package in PowerShell

Open the directory containing `SHA256SUMS.txt`. If you downloaded an Actions artifact, extract the outer archive first. Keep the inner ZIP intact for this check. Work in a fresh directory, without files from earlier builds.

1. Confirm the repository, workflow run, attempt and expected source commit with the person or system that built it. For local builds use the exact Git SHA recorded before building. A pull request run may build a temporary merge commit. The workflow's artifact name includes that run's SHA.
2. Obtain the checksum list from the trusted build. If you received only files of unknown origin, stop. A replacement package can include a replacement list. An outer archive digest and the inner ZIP digest cover different files.
3. Run the following block. It requires the three expected entries, checks the names and compares every SHA-256. It reads files without launching either executable.

```powershell
$rows = @(Get-Content -LiteralPath .\SHA256SUMS.txt -Encoding ASCII -ErrorAction Stop)
if ($rows.Count -ne 3) { throw "Expected three checksum entries" }
$checked = @{}
foreach ($row in $rows) {
    if ($row -cnotmatch '^([0-9a-fA-F]{64})  (build\.json|SongDownloader-[0-9A-Za-z._-]+(?:-Setup\.exe|\.zip))$') {
        throw "Unexpected checksum entry"
    }
    $expected = $Matches[1]
    $name = $Matches[2]
    if ($checked.ContainsKey($name)) { throw "Duplicate entry for $name" }
    $hash = Get-FileHash -LiteralPath $name -Algorithm SHA256 -ErrorAction Stop
    if ($hash.Hash -ne $expected) { throw "Checksum mismatch for $name" }
    $checked[$name] = $true
}
if (!$checked.ContainsKey('build.json')) { throw "Missing build metadata" }
$build = Get-Content -LiteralPath .\build.json -Raw -Encoding UTF8 | ConvertFrom-Json -ErrorAction Stop
if ($build.source -cnotmatch '^[a-f0-9]{40}$' -or $build.target -ne 'windows-x86_64') {
    throw "Unexpected source or target"
}
$base = "SongDownloader-$($build.version)-unreleased-$($build.source.Substring(0,12))-$($build.target)"
if (!$checked.ContainsKey("$base.zip") -or !$checked.ContainsKey("$base-Setup.exe")) {
    throw "Package names disagree with build metadata"
}
$build | Select-Object source, version, target, python, pyinstaller, tests, signing
```

4. Compare the **full** `source` value with the expected commit. Check the version, `windows-x86_64` target, test count and `unsigned` state. If the block reports an error or the identity differs, stop before extraction or launch. Acquire a complete matching package and check again. Never regenerate the list just to make a mismatch pass.
5. If you are installing an existing build, continue with [offline checks](#inspect-and-exercise-the-result) and the [installation guide](USAGE.md#offline-setup-or-standalone-folder). The following build steps are for developers.

## Reproduce locally

Use a short writable path on Windows 10/11 x64, a 64-bit PowerShell, Git, several GB of free space, and internet for the initial tools, Python and locked packages. A build requires an authorized Git checkout with the requested commit, including Git metadata. Use a fresh clone if your normal checkout has edits. Never discard those edits to satisfy the clean-tree check.

### Select a clean commit

If you already have a clean checkout at the intended commit, open PowerShell there and skip the clone. Otherwise, replace the example path with a new directory and `COMMIT_SHA` with the full source commit. Stop on any error and confirm the printed commit before continuing.

```powershell
git clone https://github.com/valentindibbern/SongDownloaderPublic.git C:\src\SongDownloader
Set-Location -LiteralPath C:\src\SongDownloader
git switch --detach COMMIT_SHA
git rev-parse HEAD
git status --porcelain
```

The status output should be empty. If you only have a branch name, first establish which commit you intend to reproduce. A release tag that predates the build pipeline does not contain the build script.

### Check the build shell

From the root of the intended checkout, inspect the prerequisites.

```powershell
[Environment]::Is64BitProcess
$env:PROCESSOR_ARCHITECTURE
$manifest = Get-Content -LiteralPath .\install\manifest.json -Raw | ConvertFrom-Json
$manifest.tools.uv | Select-Object version, url, sha256
Get-Content -LiteralPath .\.python-version
Get-Command uv.exe -CommandType Application -All
uv.exe --version
```

Expect `True`, `AMD64` and the exact manifest uv version. If uv is missing or the version differs, obtain the Windows x64 ZIP from the manifest URL. Compare its SHA-256 with the pinned value using `Get-FileHash -Algorithm SHA256` before extracting uv.exe to a new directory on your build shell's PATH. Repeat the last two commands and check which copy the shell selects. The script checks the version before exporting source. It provisions its own Python even if a developer environment exists.

### Run the build

```powershell
& '.\scripts\build-windows.ps1'
```

The script exports only the commit to a new directory under build, runs `uv sync --locked --group build --managed-python --no-config --python $pin` in the snapshot and invokes the builder with `uv run --locked --group build --no-config --python $pin` using the explicit .python-version pin. It restores the caller's working directory. It does not reuse the checkout's .venv. Ordinary runtime sync does not require PyInstaller. A first build has empty caches. Subsequent builds recheck the media downloads under build/downloads. The snapshot, its private uv cache and intermediate outputs stay in build for inspection. Use a fresh clone for a cold rerun.

Read the exit status and console log. A stale lock, missing inputs, failed or skipped tests, folder or installer verification failure stops the build. Results appear only after all automated gates pass. Start from a fresh destination for a second build of the same commit. Never overwrite a previously checked output.

### Recognize the build stages

| Last successful step | What to inspect if the next step fails |
| --- | --- |
| Prerequisite checks | Verify the clean commit, shell architecture and pinned uv. An archive without Git metadata cannot supply the build identity |
| Git export under `build/<id>/source` | Check the Python pin, download access, available space and lock compatibility in the exported snapshot |
| Tool provisioning | Compare the exact manifest entry and cached digest. A related source installation or PATH executable cannot stand in for a pinned input |
| Unit tests | Find the first failure, error or skip in the suite output. Run the relevant [focused module](DEVELOPMENT.md#choose-a-test-by-task) from a checkout of the same commit |
| Standalone folder verification | Inspect the setup packaging and native console checks. A working `sd.exe` alone does not establish a working installer |
| Setup verification | Look for a console check failure, changed folder, archive mismatch or existing destination. Keep the previously verified output intact |
| `Verified development outputs` | Locate the exact printed folder under `dist`. [Check the package](#verify-the-package-in-powershell) before using it |

## Inspect and exercise the result

Under `dist/SongDownloader-<version>-unreleased-<first 12 SHA characters>-windows-x86_64/` find a matching ZIP, a matching `-Setup.exe`, `build.json` and `SHA256SUMS.txt`. The JSON records the full source SHA, target, version, tool pins, Python and PyInstaller versions, test count, signing state and input digests. The ZIP includes `install/NOTICE.md`, a `notices` directory and Python package license metadata under `_internal`. Complete the [checksum and identity check](#verify-the-package-in-powershell) first. In that same directory, choose a new extraction location and run each command separately. Stop at the first error.

```powershell
Expand-Archive -LiteralPath .\NAME.zip -DestinationPath .\review
.\review\SongDownloader\sd.exe --version
.\review\SongDownloader\sd.exe --check-bundle
.\NAME-Setup.exe --verify
```

Replace NAME with the exact basename. The offline checks use temporary synthetic audio. The setup check verifies the embedded inventory, starts that copy and prints `Offline bundle verified` on success. The self-test also uses yt-dlp on the generated local MP3 to verify bundled EJS and Deno discovery. The ZIP contents are hashed against the same file inventory as the installer. Neither operation performs an installation. From the checkout you can also repeat the minimal-PATH checks using `uv run --locked -- python -m scripts.verify_dist FULL_PATH_TO_EXE` separately on each executable.

The version should match `build.json`. The self-test should print `Offline bundle check passed.` and return 0. Look for the expected EJS/Deno report before the success message. The setup verification should also exit 0 without an installation prompt. An unexpected installation question means you should decline and recheck the executable and arguments.

### Record a reproduction

Use a separate record for each build or test environment. Do not copy raw profile paths, registry contents or private URLs into a shared report.

```text
Source SHA and branch or PR test merge
Build method and Actions run/attempt when applicable
Windows edition and architecture, fresh account or existing developer profile
Cold or reused tool downloads
Version, target, Python, PyInstaller and tool pins from build.json
Test count, skips, first failure or unusual warnings
Checksum comparison and expected source match
Extracted program startup and offline self-test
Installer verification and install refusal
Approved installation, shell restart, command resolution and settings
Update, refusal while running, cleanup and repeat uninstall
Unrelated files and settings preserved
Unverified steps and retained evidence
```

For a second build, compare `source`, `inputs`, `tools`, runtime versions, target and functional checks first. Verify each package with its own checksum list. If archive hashes differ, compare the relative file lists and identify the changed files before drawing conclusions. Equal test counts alone cannot establish identical contents.

For acceptance, repeat these steps on fresh Windows 10 and 11 x64 accounts without developer tools. Run setup from an unrelated directory, reject first, then explicitly approve the correct preview. Remove the downloaded copy from the test location, restart the terminal host, verify command resolution in cmd and PowerShell, check saved settings, then exercise update, running-process rejection, cleanup and repeated uninstall with unrelated sentinel files present. Reacquire the checked installer for maintenance if needed. Record SHA, OS, account conditions and outcomes separately. A bounded public-track run is optional and requires its own two decisions. Stop on HTTP 429. CI does not establish fresh-system, live-service or independent reproduction acceptance.

## GitHub Actions

The hosted pipeline runs in the primary repository. Public source snapshots include the local build procedure and omit the workflow that uploads internal binaries.

The **Windows standalone** workflow runs on PRs targeting main. For manual runs it must first exist on the default branch. With repository write access, open Actions, select the workflow, choose Run workflow, select the branch and run it. No secret, signing key or release input is needed. A Windows Server 2025 x64 runner bootstraps pinned uv and invokes the same script. The workflow token has read-only contents access. A local build checks native console rejection or verifies that an existing registered command blocks installation without writes. Only the disposable GitHub-hosted workflow opts into a real user PATH change. It checks native console rejection, installs the packaged executable in a temporary profile, launches fresh cmd and PowerShell processes using the registered value, checks a repeated install and uninstalls twice. It checks restoration of the runner's user PATH and preservation of unrelated files and settings. This does not simulate restarting a desktop terminal host after sign-in.

Inspect the job steps and failing command in the run log. After success download the artifact labelled with the checked SHA and attempt number within seven days. Unpack the outer Actions archive, compare build.json to the run commit (a PR can use a test merge commit), and verify the hashes above. Only the checked dist outputs are uploaded. A CI artifact is a development build. No release, tag, version or repository setting changes.

## Diagnose and maintain

- Check free space on the temporary and destination drives, write access, x64 architecture, command conflicts and authorized proxy access. Use a short checkout path for deeply nested Windows dependencies. Respect execution policy and security controls.
- The Windows PyInstaller hook requests optional `tzdata`. The locked application does not use named IANA time zones. Reassess this warning before adding time-zone lookups.
- For a missing import or native DLL, inspect the PyInstaller warning report under the snapshot's build directory and run the offline check again. Review the spec's imports, data and native libraries against the pinned wheels. Keep `_internal` adjacent to the application. A broken setup extraction or failed hash check requires a fresh verified input.
- Never substitute an unverified executable or relax a hash check. Preserve suspect files, compare the pinned upstream artifact and rebuild in a fresh directory. For installed recovery follow [troubleshooting](TROUBLESHOOTING.md).
- Change build tools only by agreement. Pin the build group with uv, regenerate uv.lock with uv, review the dependency diff and rerun all gates. Review immutable action commits and upstream licenses, checksums, source availability and notices whenever inputs change. Update the manifest, checks and guide together.
- This procedure aims at equivalent tested behaviour. Timestamps and toolchain differences can change bytes. Distribution beyond development requires a separate review of the exact binary notices and corresponding sources. For an explicitly authorized release, review the tested main SHA, version and immutable annotated tag, reproduce from that exact source, verify the selected artifacts and follow [delivery rules](DEVELOPMENT.md#deliver-and-reproduce). Building alone never authorizes publication or signing.
