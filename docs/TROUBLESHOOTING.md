# Diagnose a problem

Start with the failed phase/message and the printed retained/saved paths. Preserve those files and any existing configuration. Installed use (`sd`) and checkout use (`songdl.cmd`/uv) have different prerequisites and state locations; [the usage guide](USAGE.md#locate-files-and-change-settings) identifies them.

## Start with the last visible step

1. Save the last message and the exit status before running another program. In PowerShell use `$result = $LASTEXITCODE` immediately after `sd`. If PowerShell itself could not find the command, that variable may still contain an earlier program's status.
2. Keep the printed paths and the final decision you made. Record whether the failure happened before or after download approval and before or after choosing a metadata key.
3. Choose the matching check below. Start without `--debug` or another URL invocation. Retrying can contact the same services and create another file.

| Last visible step | Start here |
| --- | --- |
| Shell error, setup error or unexpected version | [Which copy starts](#check-which-copy-starts) · [Setup recovery](#standalone-startup-and-recovery) |
| `Einstellungen` or a failed import | [Configuration recovery](#recover-settings-after-an-interrupted-write) |
| `Voraussetzungen` or a missing program | [Tool lookup](#check-a-tool-without-downloading) |
| `Spotify-Titelvorschau`, `YouTube-Quellenwahl` or `Download prüfen` | [Supported links](cli-reference.md#accepted-link-forms) · [Provider errors](#find-a-safe-next-step) |
| `Download / MP3-Konvertierung`, `Bestätigung` or `Tags / Ablage` | [Find the result](#find-the-result-of-a-run) |
| `Audioerkennung` or `Quellenvergleich` | [Recognition limits](USAGE.md#interpret-recognition-limits) · [Diagnostic events](#read-an-existing-log-locally) |
| Repeated table or progress text | [Offline display check](#reproduce-a-display-issue-offline) |

## Check which copy starts

Open a new PowerShell session after restarting the terminal host. Check resolution before executing an unexpected program.

```powershell
Get-Command sd -All -ErrorAction SilentlyContinue |
    Select-Object CommandType, Name, Source, Definition
$launcher = Join-Path $env:LOCALAPPDATA 'SongDownloader\bin\sd.exe'
Test-Path -LiteralPath $launcher -PathType Leaf
```

- **No result and no file** — check the installation outcome. An extracted program alone never registers `sd`. Use `.\sd.exe` inside its complete folder.
- **The expected file exists but no command resolves** — if you recognize the verified installation, run `& $launcher --version` and `& $launcher --help`. If these work, concentrate on the user PATH change and host restart. A new tab can inherit the old environment from the same host.
- **Multiple matches** — inspect the first result for an alias, function or unrelated program. Compare `where.exe sd` in a new cmd window with PowerShell's results. Keep unrelated programs and PATH entries intact.
- **The version matches but settings differ** — compare `sd config show` with `.\songdl.cmd config show` from the project root. Versions can match across different builds and execution modes. Use the file path and tool origins to identify the configuration.

If a recognized absolute path also fails, capture the error there. A PATH edit cannot replace a missing runtime or fix an incomplete extraction.

## Check a tool without downloading

Run `sd config show` in the affected mode. Check `tools.ffmpeg`, `tools.yt-dlp` and, for YouTube or Spotify input, `tools.deno`. A blank override falls back to a managed copy when one exists. A configured bare name requests PATH lookup.

```powershell
$ffmpeg = sd config get tools.ffmpeg
if ($LASTEXITCODE -ne 0) { throw "Check the selected settings file first" }
if ([System.IO.Path]::IsPathRooted($ffmpeg)) {
    Test-Path -LiteralPath $ffmpeg -PathType Leaf
} else {
    Get-Command -Name $ffmpeg -CommandType Application -All
}
```

This checks location without executing the configured program. A present file may still be damaged or inaccessible. If the origin is `config` and the path points to an obsolete installation, [review a single reset](cli-examples.md#return-to-a-managed-tool). For a standalone runtime, run the separate [bundle check](BUILDING.md#inspect-and-exercise-the-result). It checks the packaged components independently of your custom overrides.

## Standalone startup and recovery

If `sd --update` cannot find a stable release or a matching package, check the public release page and continue using the current installation. A release asset must have the expected name and a GitHub SHA-256 digest. For checksum or connection errors, retry after checking the release and network. If the original `sd` command returns `3`, read the final result in the maintenance console. If that console cannot start, check its reported temporary path and whether your Windows PowerShell policy permits the helper script.

If full removal stops after `sd` has disappeared, close managed processes and run `.\NAME-Setup.exe --uninstall-all` from an independently verified setup package outside the installation. Review the remaining paths before approving the retry. Keep unidentified files until you can establish their ownership. See [maintenance](USAGE.md#update-or-uninstall).

Check the trusted hashes, extract the entire ZIP, and run `.\sd.exe --check-bundle` or `.\NAME-Setup.exe --verify` from a terminal. Keep the adjacent _internal files. Check extraction space, profile and Music folder availability, and security-policy messages. A missing import in a frozen copy requires a verified replacement build. Installing global Python packages does not repair that folder.

If setup reports a concurrent operation, wait for it to finish and rerun the preview. A changed user PATH or staged file can also abort activation. Use [the maintenance procedure](USAGE.md#update-or-uninstall) for your installation type. If an update stops, preserve the displayed stage and retired paths under the installation root. Check the active executable by absolute path and inspect the result before retrying. After a forced shutdown during a directory switch, keep retired copies until you have verified a working installation. Close managed processes, resolve access or disk-space problems and retry with a trusted installer. Never delete a changed file, unknown directory or ownership marker to force success. Inspect any partially removed files before reviewing a new proposal.

## Find the result of a run

Use the paths from **that invocation**. A later `config get downloads` can differ if you passed flags, selected a different file or changed settings afterwards. Check the file names literally, including any `(2)` suffix. Replace the two example paths with the exact `Quelle` and `Ziel`. If there was no proposal, check only the download path.

```powershell
$download = 'D:\Incoming\youtube-VIDEO_ID.mp3'
$target = 'D:\Music\North Pier\Coastline\03- Blue Hour.mp3'
foreach ($file in @($download, $target)) {
    if (Test-Path -LiteralPath $file -PathType Leaf) {
        Get-Item -LiteralPath $file | Select-Object FullName, Length, LastWriteTime
    } else {
        Write-Output "No file found at $file"
    }
}
```

| Observation | What it can mean | Safe next action |
| --- | --- | --- |
| Neither file exists | A pre-download refusal, failed conversion, different paths or an inaccessible drive | Recheck the approved paths and any printed `.songdl-*` directory. Keep partial files |
| Only the download exists | Successful `--download-only` run, final refusal, no usable proposal or failure before filing | Check the final message. `MP3 gespeichert` gives the exact path for download-only mode. For other outcomes, keep the retained MP3 while investigating |
| Only the target exists | Expected after successful filing | Check the approved filename, tags and playback. An existing file alone cannot prove this run created it |
| Both exist | Source removal failed, or a different file occupied the target during filing | Read the exact error. Preserve both copies. Check the selected metadata and playback before deciding whether any manual cleanup is appropriate |

For a **saved target plus retained source**, the target can contain new tags and therefore have a different size and SHA-256 even with the same audio. A whole-file hash mismatch alone cannot diagnose audio damage. For a **destination already exists** error, do not assume that file belongs to this run. Cleanup in the installer does not reconcile music files or resume a failed download.

## Recover settings after an interrupted write

1. Close concurrent editors without overwriting newer work. Identify the displayed target, work file and backup. A newly created configuration has no earlier file to back up. The presence of a backup alone does not establish which file is active.
2. Check the current target and the exact backup independently. Substitute their real paths. Run the two reads separately and retain each status. If a file does not exist, skip that read.

   ```powershell
   sd --config "D:/Settings/player.json" config show
   sd --config "D:/Settings/.songdl-config-backup-ID.json" config show
   ```

3. Compare the expected values, tool origins and resolved folders. `config show` omits private and unknown fields. Keep the original bytes of every recovery file until you have checked those fields locally too. A work copy may be incomplete.
4. If the current file is valid and one public value is wrong, use a targeted `config set` or `config reset` against that same target. Check the preview and verify with `config show` afterwards. An import merges explicit values and cannot recreate every omission from an old file.
5. If the current file is unreadable, preserve it separately before manually recovering a reviewed, known-good copy. Confirm that a newer edit will not be lost. Validate the restored file with the original `--config` path before any URL run. Moving a file to a different directory can change relative paths.

## Find a safe next step

SoundCloud accepts only direct public single-track URLs. Short links, unknown parameters, private tokens, sets/profiles, previews and DRM/paid access are outside scope. A public page does not guarantee accessible full audio; do not add credentials or bypass restrictions as a repair. A read-only source rejection creates no media folder.

Download approval is separate from final tags/filing. If an approved media URL expires or conversion fails, preserve the printed `.songdl-*` staging directory and MP3 target. A new invocation obtains fresh metadata and requires fresh approval; there is no silent source/format fallback, target overwrite or resume from unrelated files.

| Symptom | Check and next action | File state to inspect |
| --- | --- | --- |
| `sd` is not found or opens something else | Restart the terminal/host after setup; try the absolute launcher printed by setup. In PowerShell, `Get-Command sd -All` shows conflicting commands. Resolve the conflict before claiming PATH integration works. | Existing installation/configuration; do not delete them to refresh PATH |
| Checkout reports missing uv/Python libraries | Confirm the intended checkout, make uv available, then run `uv sync --locked` there. Installed mode uses private components; do not install random packages into its venv. | Keep existing environments and settings; note the actual setup failure |
| Missing yt-dlp, FFmpeg or Deno | In checkout mode check PATH or absolute `tools` settings. In installed mode review custom overrides; empty entries use managed tools. Read the setup cause if provisioning failed. | Keep the previous active installation and incomplete version directory |
| Setup refuses architecture, ownership, policy, space or command conflict | Check the named condition and exact destination. Windows ARM64/other OSes are not accepted by this installer. Use an organization-approved procedure if policy blocks it; do not weaken protections blindly. | Prior installation, unpacked source and incomplete files remain |
| Settings cannot be read | Review JSON syntax and value types at the configuration path for your mode. `output`/`downloads` and executable paths must be strings; `tools` is an object. Relative folders use the config directory. Preserve the file before editing. | Existing config and media; do not reset them as a generic repair |
| New CLI option or setting is rejected | Use `--help` or `help config`; `--config` must come first. Quality is text `0`–`9` or a listed bitrate, and presets/templates cannot be combined. An explicit missing file is not a fallback; create it through a reviewed `config set` if needed. | No media work for rejected syntax/values; inspect any separately printed diagnostic path |
| Configuration import fails or paths differ | Read the selected source/target. Source-relative folders/tool paths become absolute; bare tool names keep PATH lookup. Source must be a different valid JSON file of at most 1 MiB, without linked paths. Repair neither file automatically; inspect missing/invalid values or concurrent edits. Unknown/private source fields are deliberately skipped. | Source remains unchanged; preserve target, backup and work paths if publication failed. No media/tools are copied. |
| Configuration writing fails or was interrupted | Check the exact config, `.songdl-config-work-*` and `.songdl-config-backup-*` paths. Resolve permissions/linked-path problems and concurrent edits before retrying. Preserve recovery files; a failure after publication does not prove old settings are still active. | Current file, original-byte backup and any retained work copy; unrelated fields are preserved |
| Arguments or noninteractive input are rejected | Read `--help`; quote one actual YouTube video URL. Run in a real terminal. Piping `yes`, Enter/EOF or Windows NUL never supplies approval. | No approved tag/file operation; examine whether any download was actually started |
| Spotify title preview fails or no YouTube choices remain | Use a direct public HTTPS `/track/ID` URL, with only optional `si` tracking. Read the Spotify/YouTube phase; reject uncertain artist/version matches. No account/key/cookie is required. Stop on 429/timeouts and retry later rather than forcing another endpoint. | No media before both an explicit v-key and download approval; after failure retain reported working files. A new invocation searches again; it cannot resume the old approval. |
| Download or conversion fails | Read the error block for `Download / MP3-Konvertierung`, including the tool cause and exit code when available. For more console detail on an approved retry, add `--verbose`. | The printed working folder can contain source or partial files. The planned MP3 path alone does not confirm a saved file. |
| Transfer reports a connection reset or read timeout | For direct YouTube audio, watch for the next attempt in the same run. The retry notice shows the wait and retained bytes. See [download recovery](#resume-an-interrupted-download). | Keep the reported working folder and partial file after a final failure or cancellation. A new invocation uses a fresh working folder. |
| No usable proposal, missing release data or conflicting identities | Read each source's status and evidence. Reject uncertain results or explicitly choose a usable displayed alternative. Do not infer missing tags from a video title. | Unapproved download remains at `Quelle` |
| HTTP 429 or recognition timeout | Stop repeated attempts and try later if appropriate. A remote service limit is not evidence that reinstalling/deleting config will help. Other sources may still offer usable, explicitly uncertain proposals. | Retained download; restarting the full command may contact services again |
| Table looks repeated after resizing | Record the terminal/panel, widths/resize trigger and what the visible/copy output shows. Use the offline fixture below; visible redraw does not establish repeated tagging. | Captured stream events and actual files; keep original display evidence |
| Tag write or publication fails | Read `Tags / Ablage`, its cause and source/target paths. Check access, disk space and existing destination. Do not overwrite a target or approve a guessed replacement path. | Original is retained until successful publication; inspect any explicitly reported saved target |
| Saved target and source both remain | Treat the run as partial completion, even if the target exists. Inspect both paths before any manual cleanup or retry. | Both printed paths; a second run is not automatic recovery or deduplication |
| Initial/later debug-write failure | Initial failure aborts before download; later failure warns without approving/changing the media decision. Check the reported diagnostic directory/access. | Existing diagnostic files plus the separately reported media outcome |

Normal conversion/recognition can be quiet. Wait for the choice or a failure; a completed download bar alone is not a completed song filing. Ctrl+C cancels with status 130; read any partial-completion message if cancellation occurs during filing.

Immediately after a native command in PowerShell, `$LASTEXITCODE` reports its status. URL runs return `0` after successful filing or saving the MP3 in download-only mode, `1` on rejection/no usable result/failure (including partial completion), `2` for invalid arguments and `130` on cancellation. uv/setup failures can have their own statuses. Status 1 alone does not distinguish a deliberate rejection from a technical failure: retain the message too.

Information commands/config reads/no-ops/approved config writes also return 0. Invalid settings or malformed configuration return 2; I/O failures or rejected/noninteractive config writes return 1. Help/manual/examples still work with broken settings, without tool execution or logs. Use `config show --json` to inspect public values and origins; never pipe `yes` to bypass a write or media choice.

## Resume an interrupted download

For direct HTTP(S) YouTube audio, a connection reset, read timeout or premature end of a response with a known length can trigger up to two attempts in the same approved run. The status line shows the next attempt, wait and already retained byte count. A continuation needs a known total size and a strong entity tag or a qualifying Last-Modified date. The server must confirm the same audio and exact remaining byte range.

If retries run out, the range or identity cannot be verified, or media access expires, read the cause and keep the printed partial path. Rate limiting also stops the transfer. Starting the command again uses a new working folder. SoundCloud and fragmented audio keep their existing transfer behavior.

## Collect local diagnostics only when useful

For an installed run, add debug before or after the URL:

```powershell
sd --debug "https://www.youtube.com/watch?v=VIDEO_ID"
```

`VIDEO_ID` is a placeholder, not a test recording. For checkout mode use `.\songdl.cmd --debug "https://www.youtube.com/watch?v=VIDEO_ID"` from the project root. This is a normal media run with diagnostics, not a read-only inspection command: it can download audio and requires the same explicit choice before tagging/filing. Reproduce only if another attempt is useful and authorized; do not repeat rate-limited requests to obtain a log.

1. Read the printed `Diagnoseordner` path. Installed runs use `%LOCALAPPDATA%\SongDownloader\logs\<run-id>\`; checkout runs use `<project>\logs\<run-id>\`. Each debug invocation has a new directory.
2. Find the phase and message relevant to the symptom:

   | File | Useful information |
   | --- | --- |
   | `app.log` | Overall phases, tools, tag/file operations and final outcome |
   | `download.log` | Captured external-tool messages, including sample extraction when used |
   | `recognition.jsonl` | Recognition attempts/results or service failure |
   | `metadata.jsonl` | Catalogue/source candidates and exact preview/selection |

   Files are created lazily: a failed early run may not have every file. JSONL contains one JSON record per line, not one JSON document for the whole file.
3. Review any excerpt before sharing. Logs can contain personal paths, video IDs and metadata despite sanitization. Do not send credentials, cookies, signed URLs, audio or complete raw logs by default. No automatic upload is performed. Without debug, normal application runs create no persistent application logs; help/version do not start diagnostics.

## Read an existing log locally

Use the directory printed for that run. Replace `RUN_ID`, or use the complete printed path for a checkout. The following PowerShell example reads only the last 30 application events and selects a few fields. It does not contact a provider.

```powershell
$run = Join-Path $env:LOCALAPPDATA 'SongDownloader\logs\RUN_ID'
Get-ChildItem -LiteralPath $run -File | Select-Object Name, Length
Get-Content -LiteralPath (Join-Path $run 'app.log') -Encoding UTF8 -Tail 30 |
    ForEach-Object { $_ | ConvertFrom-Json } |
    Select-Object time, event, step, outcome, exitcode, incomplete
```

Read the final `finished` event first if present. The `step` identifies the last phase. A final `outcome` of `download_rejected` explains a missing MP3. For `identified_and_saved` look for the approved target. If `target_published` is followed by `source_removal_failed`, check both paths. An `incomplete` flag, truncated final line or absent final record limits what you can infer. Preserve the original log and rely on the printed message and actual files too.

For a disputed choice, inspect `metadata.jsonl` locally for `candidate_preview` and `decision` events. Compare the candidate key to the path in the same run. Entries from different runs can reuse a key for different releases. Share only the minimal reviewed facts in the [report template](#report-a-problem).

## Reproduce a display issue offline

For the optional panel test, compare these observations before reporting a duplicate:

1. Resize during the bar and again after the table; copy the displayed table before entering `n`. Record the actual host and resize trigger.
2. In the printed capture directory, open `stdout.txt` and `combined.txt` as UTF-8. Compare their static `Songvorschläge` section with the visible/copied table. `stderr.txt` contains separate application error-stream writes. Progress carriage returns are preserved; native input prompts/echo and host reflow are not captured.
3. Inspect `result.json`: rejection should show `code: 1`, `preview_calls: 1`, `save_calls: 0`, `tag_calls: 0` and `source_unchanged: true`. A single recorded preview with repeated screen/clipboard lines points to a host display/copy issue; it does not establish repeated application operations. Keep conflicting evidence; a fix requires verification in the affected host. The terminal-output investigation plan was removed at the user's request; this fixture remains optional diagnosis, not an active planned task.

Developers with checkout prerequisites and FFmpeg can run `uv run --locked -- python tests/terminal_console.py --panel` in an actual Windows terminal. Follow the [fixture instructions](DEVELOPMENT.md#choose-and-run-checks), resize the affected panel and choose `n` to retain the synthetic source. Compare the visible/copy result with its printed capture file. If the embedded panel alone repeats output, compare in a separate native CMD/PowerShell console, the locally tested fixture hosts. A passing native console or single stream emission does not establish a fix in the affected panel.

## Report a problem

Use a short report with the following facts; replace personal details with placeholders consistently:

```text
Application version:
OS and architecture:
Execution mode: installed source / installed standalone / extracted folder / checkout
Build source SHA if available:
Last approval or refusal and phase:
Sanitized command and URL class (no credentials or signed URLs):
Expected outcome:
Actual outcome and failed phase/message:
Exit status:
Retained source / saved target / both (sanitized paths):
Steps to reproduce and terminal/resize details if relevant:
Optional reviewed diagnostic excerpt:
```

State what you observed rather than a guessed internal cause. Preserve source and partial-result evidence until the outcome is understood. A successful local fixture or another recognized song does not resolve a remote outage or prove recognition of your recording.
