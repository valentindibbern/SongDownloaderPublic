# Develop and check a change

Use this workflow for the source checkout on Windows x64. A checkout needs development prerequisites and uses its own optional configuration. See [AGENTS.md](../AGENTS.md) for repository working rules.

Start with [checkout setup](#prepare-a-checkout), [exercise a change in isolation](#exercise-a-change-in-isolation) and [choose a test by task](#choose-a-test-by-task). For delivery, [check the documentation](#check-the-documented-workflow) and [record the result](#deliver-and-reproduce). The [online probe](#bounded-online-recognition-acceptance) is a separate, optional activity.

## Prepare a checkout

1. Obtain an authorized clone or source archive. An archive is enough to run/check code; contributing Git commits requires a Git checkout. Open PowerShell in the project root. Do not replace an existing environment or discard unrelated changes to get started.
2. Install [uv](https://docs.astral.sh/uv/getting-started/installation/) and make it available to the terminal. Development media runs also need yt-dlp (with the required EJS components), FFmpeg/FFprobe and, for YouTube, Deno on PATH or explicitly configured. The Picard backend/plugin and fingerprint-helper discovery have been removed; do not install Picard/fpcalc for this workflow. Follow [tool source/licensing notes](../install/NOTICE.md); do not upgrade unrelated tools as part of a focused change.
3. Synchronize the project:

   ```powershell
   uv sync --locked
   ```

   uv selects the Python version in `.python-version` and dependencies in `uv.lock`; initial setup may need internet to obtain them. Keep `package = false`, the project metadata and generated lock consistent. No venv activation or package build is needed. If the lock is stale, investigate the intended change rather than deleting or hand-editing it.
4. Verify the actual CLI before any media operation:

   ```powershell
   uv run --locked -- python songdl.py --help
   uv run --locked -- python songdl.py --version
   .\songdl.cmd --version
   ```

   Expect exit 0, documented argument help and a matching application version. These commands create no application diagnostic logs or media. The launcher preserves the caller's cwd and locates its own checkout. For an authorized real URL later, follow [the usage workflow](USAGE.md); help/version checks alone do not verify online services.

### Confirm the working environment

From a Git checkout, run these read-only checks before editing. Keep any personal paths in the output local.

```powershell
git status --short --branch
git worktree list
git log -1 --oneline
uv lock --check
uv run --locked -- python -c "import sys, songdownloader; print(sys.executable); print(songdownloader.__file__)"
uv run --locked -- python -m songdownloader config show
```

Check that the loaded module belongs to the intended checkout and the configuration belongs to that mode. If it points elsewhere, verify your current directory and launcher before investigating a code defect. An installed `sd` command does not pick up local source edits automatically. For a source archive skip the Git steps.

## Make a focused change

Keep application code in `songdownloader/`, tests in `tests/`, workflow guides in `docs/` and plans/reports in `plans/`. README is the short entry point, not a module reference. Review [current limits](USAGE.md#interpret-recognition-limits) before changing migration compatibility or claiming platform support.

Keep fixture output and downloads separate from personal music. Local settings, `.venv`, `.test-data`, logs and media must stay out of Git.

Prefer `--config` with an isolated settings file or temporary `--output`/`--downloads` overrides for controlled runs, rather than changing unrelated local settings. `config show --json`, `help TOPIC`, `--manual` and `--examples` can be checked without media tools or external libraries; help does not read a broken configuration. The [CLI reference](cli-reference.md) defines public keys, precedence and write consent/recovery. Keep `.songdl-config-*` backups/work files local and ignored.

Documentation should grow with the product: when a change affects a user/contributor task, extend the corresponding guide, help/examples and changelog in the same task. Prefer steps, expected outcomes and safe recovery. Add internal implementation detail only when the reader needs it to perform the task.

For CLI changes, edit parsing in `songdownloader/arguments.py` and keep execution/exit handling in `cli.py`; information commands must still work without media dependencies. Configuration changes have separate value preparation, an immutable displayed proposal and consent-gated publication. For installer changes, retain the order of tool provisioning, runtime verification, launcher preparation and activation. Use the CLI/configuration and installation tests below to check these boundaries, including failures before activation; use temporary destinations and controlled artifacts rather than running setup against an existing installation.

## Exercise a change in isolation

Here is a repeatable way to check a settings or path change without a URL. Use PowerShell in the checkout root and a real interactive console. These commands generate a new destination name under the ignored `.test-data` directory. They leave the normal configuration alone.

```powershell
$caseRoot = Join-Path (Get-Location).Path ('.test-data\Guide check ' + [guid]::NewGuid().ToString('N'))
$caseFile = Join-Path $caseRoot 'settings.json'
$library = Join-Path $caseRoot 'Test Music'
.\songdl.cmd --config "$caseFile" config set output "$library"
```

1. At the first preview, confirm that only the new settings destination, its parent and a work file are proposed. Check the effective download fallback. Press Enter. Expect status 1 and `Test-Path -LiteralPath $caseRoot` to return `False`.
2. Repeat the last command and approve only if the displayed paths are correct. Expect status 0. Inspect the saved result and confirm that creating the configuration did not create the library.

   ```powershell
   .\songdl.cmd --config "$caseFile" config show --json
   Test-Path -LiteralPath $caseFile -PathType Leaf
   Test-Path -LiteralPath $library
   ```

3. Repeat the identical `config set` once more. Expect a no-change message and status 0 without another prompt or backup. For a separate change, inspect the preview below. This time a backup should be proposed because the file already exists.

   ```powershell
   .\songdl.cmd --config "$caseFile" config set layout artist
   Get-ChildItem -LiteralPath $caseRoot -Force
   ```

4. Compare the result with the approved or rejected decision. The unchanged output path should still be present. Check `git status --short`. Preserve only the local fixture evidence needed for diagnosis. Never commit a personal configuration, test capture or backup.

When turning a defect into a regression test, keep the smallest input that demonstrates it. Specify the original state, simulated user decision, expected status, resulting file contents and files that must remain absent. For an interrupted write, also check the reported recovery paths. Use controlled provider replies and synthetic audio for ordinary media tests.

## Choose and run checks

### Choose a test by task

Run from the checkout root. The names in the middle column are unittest modules. Multiple names can follow `python -m unittest` in the same command.

| Change under review | Focused modules | Observe |
| --- | --- | --- |
| Arguments, help, saved values or import | `tests.test_cli_config`, `tests.test_configuration_import` | Offline information, path bases, decline and no-op cases, backups, concurrent edits |
| Direct YouTube transfer recovery | `tests.test_download_retry` | Local HTTP reset and read timeout, exact remaining range and reconstructed bytes, real WebM-to-MP3 conversion, malformed responses, retry limits and cancellation |
| Installed maintenance | `tests.test_installed_maintenance` | Offline release fixtures, asset verification, source archive validation, full removal and preservation of unrelated data |
| URL handling and provider choices | `tests.test_progress_and_urls`, `tests.test_soundcloud`, `tests.test_spotify` | One selected item, refusal and expiry, no media before approval, and successful download-only conversion without post-download lookups |
| Recommendations, templates and tags | `tests.test_selection`, `tests.test_configurable_filing`, `tests.test_workflow` | Displayed paths, optional fields, refusal, collision and retained file state |
| Terminal and log output | `tests.test_terminal_output`, `tests.test_diagnostics` | Real terminal constraints, separate streams, opt-in logging and sanitization |
| Recognition probe | `tests.test_recognition_probe` | Controlled failures, input limits and unchanged recordings |
| Launcher, dependencies and setup | `tests.test_script`, `tests.test_uv_launcher`, `tests.test_installation`, `tests.test_standalone` | Wrong environment, copied files, consent, rollback, preserving settings and unrelated files |

For example, check both configuration modules together.

```powershell
uv run --locked -- python -m unittest tests.test_cli_config tests.test_configuration_import -v
```

### Media and platform prerequisites

The provider tests use controlled responses. Some tests in `tests.test_soundcloud`, `tests.test_spotify` and `tests.test_configurable_filing` serve a synthetic fixture over local HTTP and run real yt-dlp and FFmpeg conversion. Permit loopback for those checks. No Spotify account or API credentials are needed. For actual YouTube media, also check Deno and the required EJS components. Keep live tests separate and stop on HTTP 429.

Windows-only tests exercise native console input, redirected input, launcher startup and temporary installation directories. Use an isolated fixture for launcher or registry changes. Check that a rejected prompt leaves no new files, a failed activation keeps the preceding installation usable and a repeated uninstall preserves unrelated files. The [build workflow](BUILDING.md#github-actions) reserves a real user PATH change for the disposable hosted runner.

For a narrow selection change, run the specific module first.

```powershell
uv run --locked -- python -m unittest tests.test_selection -v
```

### Check the complete change

Before delivering broader code changes, run the appropriate suite and checks.

```powershell
uv run --locked -- python -m unittest discover -v
uv lock --check
git diff --check
```

Tests use controlled replies and temporary/synthetic files; the suite is not an online-recognition test. Native Windows console and launcher checks require their platform prerequisites, and some media/file checks need FFmpeg. Read skips and missing-prerequisite failures rather than calling every invocation a pass. Initial uv synchronization may need network even when the tests themselves are offline. Do not add real service calls to routine tests just to validate prose.

For documentation-only changes, review commands/defaults against current help and configuration, check relative links and `git diff --check`, and repeat relevant non-writing examples. Run controlled file/consent checks when the prose makes claims about them; unnecessary full media/network testing is not required.

### Inspect a terminal capture

The terminal-output investigation plan was removed at the user's request on 14 December 2026. Its known display issue is not declared fixed, and the existing fixture is retained for optional diagnosis/regression checks rather than an active implementation task. For that optional check, run in a real Windows terminal:

```powershell
uv run --locked -- python tests/terminal_console.py --panel
```

This requires FFmpeg. It creates synthetic audio only under `.test-data/terminal-panel/<run>/`, shows the production choice UI and prints the capture path. Resize during the bar and after the table. Enter `n` to retain the source (expected status 1); explicit approval applies only to the displayed fixture. Add `--debug` to the helper for fixture-local logs. Its production input guard stays active; screen/clipboard behaviour and recorded stream events are separate evidence. No personal configuration, music or online services are used.

The capture directory contains `result.json` (call counts, file state, console snapshots and ordered writes), plus UTF-8 `stdout.txt`, `stderr.txt` and `combined.txt`. Text files preserve application writes, including progress carriage returns and repeated values, without newline conversion or deduplication. They exclude native input prompts/echo, host rendering and the final capture-path message. Use the static `Songvorschläge` section for comparison with the panel/clipboard; opening a progress transcript in an editor does not reproduce the terminal's cursor behaviour. The automated native-console tests verify these files against the recorded events.

## Bounded online recognition acceptance

Only when an online acceptance attempt is useful and authorized, reuse existing recordings rather than downloading them again. From the checkout, run the separate development helper with 1–4 distinct local MP3 paths:

```powershell
uv run --locked -- python tests/recognition_probe.py "D:/Fixtures/orchestra.mp3" "D:/Fixtures/problem-1.mp3" "D:/Fixtures/problem-2.mp3" "D:/Fixtures/comparison.mp3"
```

These paths are placeholders. Put the long recording first to check its offline deferral before an outage can stop later cases. The helper sends up to three twelve-second excerpts per eligible recording to Shazam; only a stable identity can trigger the existing bounded iTunes release lookup. It stops the entire batch at a technical failure (including HTTP 429), interruption or observed source change. No retries, alternate endpoints or silent new services. Use `--ffmpeg` for an existing explicit executable if PATH discovery is unsuitable.

The helper does not tag/move/download originals or create application logs. It checks their bytes before/after and prints bounded JSON with basename, duration, actual identity/catalogue fields, uncertainty/release status, integrity and skipped-case count. Metadata/filenames can still be personal; review stdout before retaining/sharing it. Store any explicitly chosen report capture in an ignored test directory, not Git. Help is available with `tests/recognition_probe.py --help` through the same uv/Python prefix.

Status 0 means the probe completed, not that a song is correctly recognized or approved for filing. Status 1 means incomplete/stopped, 2 invalid input/prerequisite and 130 cancellation. No-match, conflict and long-recording deferral remain meaningful results. Controlled tests mock all service calls; routine unittest discovery does not execute the online helper.

The 14 December acceptance attempt still has a conflicting original recording and HTTP 429. The CLI uses ShazamIO, optional iTunes metadata and Mutagen. Existing settings, profiles and unmanaged tags stay intact. Acceptance for the original recordings remains open independently of the Picard removal.

## Check the documented workflow

1. Reproduce the smallest example from a fresh terminal in the stated directory. Distinguish a repository checkout, a copied source installation and a standalone build. Substitute only the marked placeholders. For write examples choose a disposable destination and check rejection before acceptance.
2. Compare flags, settings and examples with the command output below. Check that documented defaults match a clean configuration. A personal override can change `config show`.

   ```powershell
   .\songdl.cmd --help
   .\songdl.cmd --manual
   .\songdl.cmd --examples
   .\songdl.cmd config --help
   .\songdl.cmd config show --json
   ```

3. Follow relative links and section anchors from the README and affected guides. Repeat from a copied installation if links cross directory boundaries. Links to reports that only exist in the repository should identify the need for repository access.
4. Check the documentation included with each distribution. Source setup copies named files through `copy_application` in `songdownloader/setup_windows.py`. Standalone packaging copies named guides through `notices` in `scripts/build_windows.py`. When adding a guide, update both lists and verify the packaged links. Never copy the whole working tree into the distribution.
5. Review `git diff --stat` and `git diff --check`. After staging only the intended paths, inspect `git diff --cached` and `git diff --cached --check`. Separate verified results, expected behaviour and outstanding acceptance in the change notes.

### Record a useful test result

Record the tested commit, command, execution mode, test count and any skips. Describe the decision and filesystem result for manual checks. If a test fails, preserve the first failure and rerun its module in isolation. For a missing prerequisite, record what was unavailable. If a retry succeeds, record both runs and what changed. Keep private paths and service replies out of the report.

A focused test checks a particular behaviour. A local suite also checks interactions across modules. A [verified Windows build](BUILDING.md#record-a-reproduction) additionally exercises the frozen runtime. Fresh-account acceptance and live recognition require their own evidence.

## Deliver and reproduce

Inspect branch/upstream/worktree and current remote main first. Preserve unrelated work. Large changes use a descriptive `codex/` branch and a draft PR; small/documentation delivery follows the current rules in AGENTS. Include checks, tested source SHA and limitations. Own commits include `Co-authored-by: Codex <noreply@openai.com>`. A PR remains unmerged until separately approved; this guide does not authorize a merge or publication.

Record enough to repeat a failure or check without posting private settings or raw logs. Use [the diagnosis checklist](TROUBLESHOOTING.md#report-a-problem) for observable facts and retained-file outcomes.

Follow [the Windows build guide](BUILDING.md) to reproduce the unsigned folder ZIP and single-file Setup executable locally or in GitHub Actions. `scripts/build-launcher.ps1` builds only the source setup starter. The build group is isolated from ordinary runtime sync. A local build, CI artifact, approved merge, immutable tag and published release are separate stages.
