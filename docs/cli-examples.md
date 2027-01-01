# Short CLI recipes

Use `sd` for the installed application. From a standalone program folder, replace it with `.\sd.exe`. Run `.\sd.exe --check-bundle` to test the bundled tools offline. In a checkout replace it with `.\songdl.cmd` from the root, or `uv run --locked -- python songdl.py`. `VIDEO_ID` and the sample drive paths are placeholders: substitute a video and locations you intend to use. Quote URLs, paths containing spaces and templates. Settings commands do not start media work.

Choose a task and run the commands one at a time. Stop on an unexpected result. These examples use PowerShell.

- **First use** — [inspect settings](#inspect-before-changing-anything), [read JSON](#read-settings-in-powershell) or [try one download](#one-download-with-temporary-choices).
- **Organize a library** — [separate incoming audio](#keep-incoming-audio-separate), [choose a profile](#try-a-separate-profile) or [change a layout](#persist-a-custom-layout-then-return-to-the-default).
- **Change installations** — [preview an import](#preview-an-import-without-changing-your-defaults) or [restore a managed tool](#return-to-a-managed-tool).
- **Resolve a mistake** — [reset an override](#select-another-file-and-create-or-reset-an-override) or [inspect a backup](TROUBLESHOOTING.md#recover-settings-after-an-interrupted-write).

## Spotify title hint without an account

```powershell
sd "https://open.spotify.com/track/TRACK_ID" --audio-quality 192K
```

Replace `TRACK_ID` with a real 22-character public track ID. No Spotify account/key is needed. Choose a displayed `v1`–`v5` YouTube source, then review/approve the separate download paths and later final metadata/library choice. Enter/n at either pre-download decision creates no media; final rejection retains the downloaded MP3. A title alone cannot establish artist/version; there is no Spotify-tag choice. See [the workflow](USAGE.md#experimental-spotify-title-to-youtube-workflow).

## Import checkout settings into an installed copy

```powershell
sd config import "D:/Checkout/songdl.local.json"
```

The path is a placeholder. Run the installed `sd`, review public value conflicts, exact target/backup and the resolved source-relative folders/tool paths, then approve explicitly. Unknown/private source fields are skipped and the source stays unchanged. For a different target put `--config FILE` first. No tools or music are copied. See [merge, consent and recovery rules](cli-reference.md#import-public-settings-from-another-file).

## Inspect before changing anything

```powershell
sd --help
sd --manual
sd help config
sd help paths
sd --examples
sd config show
sd config show --json
sd config get audio_quality
```

In `sd --help`, look for the option in the `Lang` column and any value it takes in `Wert`. For example, `[PAKET]` is optional for `--update`, and `{album,artist,flat}` means to choose one value for `--layout`. The [reference](cli-reference.md) explains the notation and lists the flags and settings.

These inspection commands are non-writing and do not require a URL or media tools.

## Read settings in PowerShell

Use the JSON form to inspect paths without parsing translated output. This example prints the selected file, its existence, the effective download folder, the origin of that value and the FFmpeg choice.

```powershell
$raw = sd config show --json
if ($LASTEXITCODE -ne 0) { throw "Cannot read SongDownloader settings" }
$settings = $raw | ConvertFrom-Json
$settings.config_path
$settings.exists
$settings.values.downloads
$settings.origins.downloads
$settings.values.tools.ffmpeg
$settings.origins.'tools.ffmpeg'
```

`values.tools` is a nested object. Tool origins use literal dotted names, so quote `'tools.ffmpeg'`. An origin of `default` for downloads can still point inside a custom output folder. `exists` refers to the settings file, not the folders. To check an existing folder without creating it, use `Test-Path -LiteralPath $settings.values.downloads -PathType Container`. A false result before the first download can be normal.

## One download with temporary choices

`ARTIST/TRACK` is a placeholder too. URL runs ask for source/format/download-path approval before media writes, then a separate metadata/library choice. Rejecting the first prompt creates no download; rejecting the second retains the downloaded MP3.

```powershell
sd "https://www.youtube.com/watch?v=VIDEO_ID"
sd "https://soundcloud.com/ARTIST/TRACK" --audio-quality 192K
sd "https://www.youtube.com/watch?v=VIDEO_ID" --audio-quality 192K --layout flat
sd --output "D:/Music" --downloads "D:/Incoming" "https://www.youtube.com/watch?v=VIDEO_ID"
sd "https://www.youtube.com/watch?v=VIDEO_ID" --path-template "{albumartist}/{album}/{disc_prefix}{track_prefix}{title}"
```

Each line is an alternative invocation, not a batch to run on the same video. The default remains MP3 VBR quality 0 and album hierarchy. Overrides are not saved. After downloading, inspect metadata, warnings and the exact paths; a source key approves that proposal immediately. Enter/`n` retains the unchanged download. Bitrate requests cannot improve the source; templates do not invent missing metadata.

If you only need the MP3 for one run, use `sd --download-only "https://www.youtube.com/watch?v=VIDEO_ID"`. Approve the displayed download path and look for `MP3 gespeichert` when it finishes. [Download-only workflow](USAGE.md#save-only-the-mp3).

To see format, temporary filenames and conversion details during that run, use `sd --download-only --verbose "https://www.youtube.com/watch?v=VIDEO_ID"`.

## Keep incoming audio separate

Suppose you want your music player to index `D:\Library` while downloaded songs awaiting a decision stay in `D:\Review Queue`. First try the two temporary flags from the previous recipe. If the displayed paths are correct, save them separately.

```powershell
sd config set output "D:/Library"
sd config set downloads "D:/Review Queue"
sd config get output
sd config get downloads
```

Each change has its own preview. During the first change the inherited download location may briefly be `D:\Library\downloads`. After the second change, a one-off `--output` will leave `D:\Review Queue` in effect. The application does not move earlier files into the new folders.

To put **future** downloads back under the current output directory, review one reset and then check the result.

```powershell
sd config reset downloads
sd config get downloads
```

## Try a separate profile

A profile here is simply a separate JSON file you select on every invocation. Choose a new private path outside the checkout. If it already exists, inspect it before editing. This example keeps a flat library for a player and uses a specific conversion rate.

```powershell
$playerConfig = "D:\Settings\player.json"
sd --config "$playerConfig" config set output "D:/Player"
sd --config "$playerConfig" config set layout flat
sd --config "$playerConfig" config set audio_quality 192K
sd --config "$playerConfig" config show
sd config show
```

Approve only the intended changes. Compare the final two reports. The first should show `D:\Player`, `D:\Player\downloads`, `flat` and `192K` for a newly created file. The second shows your regular settings. A selected file replaces the default file for this invocation. Missing values use defaults and managed tool choices, without inheriting overrides from the regular file.

For one approved song with those settings, use the same variable in the same PowerShell session.

```powershell
sd --config "$playerConfig" "https://www.youtube.com/watch?v=VIDEO_ID"
```

Leaving off `--config` selects the regular file again. The selected profile does not relocate logs or change the installation.

## Preview an import without changing your defaults

Suppose `D:\Old Setup\songdl.local.json` contains the following saved values. Use an existing file you trust. Inspect tool overrides carefully because they determine which programs future downloads run.

```json
{
  "output": "Music",
  "audio_quality": "192K",
  "layout": "artist",
  "tools": { "ffmpeg": "Tools/ffmpeg.exe" }
}
```

```powershell
$sourceFile = "D:\Old Setup\songdl.local.json"
$reviewFile = "D:\Settings\review.json"
sd --config "$sourceFile" config show
sd --config "$reviewFile" config import "$sourceFile"
```

Choose a different, unused review path. At the import question **press Enter** for a preview only. Expect status 1 on refusal. No review file should be created. Inspect these consequences before deciding whether to run the import again.

| Source value | What to look for in the preview |
| --- | --- |
| `Music` | `D:\Old Setup\Music`, even when the new file is under `D:\Settings` |
| `Tools/ffmpeg.exe` | The full path under `D:\Old Setup`. Stop if the tool will disappear with that folder |
| `artist` | A stored target template would be removed |
| No `downloads` entry | An existing explicit target override survives. A new target inherits the imported output folder's `downloads` subfolder |

To save a trial copy, repeat the import and approve the reviewed target. Inspect it with `sd --config "$reviewFile" config show`. To import into your installed defaults, use the [installed import recipe](#import-checkout-settings-into-an-installed-copy) and review the new preview. An existing default file can produce different conflicts or a backup. Explicitly importing an empty `downloads` string differs from omitting the key because the empty string selects the fallback.

## Return to a managed tool

If an old checkout still appears in the installed FFmpeg path, check the override before changing it.

```powershell
sd config get tools.ffmpeg
sd config show
sd config reset tools.ffmpeg
sd config show
```

Use the reset only for an unwanted saved override. Look for `installed` beside the managed executable afterwards. In a checkout the fallback generally uses the program name on PATH. This operation does not download a new executable. Repeat with `tools.yt-dlp` or `tools.deno` only when that override also needs changing.

## Save a setting for later runs

```powershell
sd config set audio_quality 192K
sd config set output "D:/Music"
sd config set tools.ffmpeg "D:/Tools/ffmpeg/bin/ffmpeg.exe"
sd config set layout artist
sd config get layout
```

Run only the changes you want. Every actual write needs its own displayed proposal and explicit confirmation in an interactive terminal. Declining creates no config parent, work file or backup. A saved output change also changes default downloads unless an explicit downloads setting exists. Paths from `config set` become absolute; bare executable names retain PATH lookup.

## Select another file and create or reset an override

```powershell
sd --config "D:/Settings/songdl.json" config set audio_quality 0
sd --config "D:/Settings/songdl.json" config show --json
sd --config "D:/Settings/songdl.json" "https://www.youtube.com/watch?v=VIDEO_ID" --audio-quality 192K
sd --config "D:/Settings/songdl.json" config reset audio_quality
```

`--config` must be first. Set can create exactly that file after approval; reads and downloads require it to exist. Reset removes the named override only. Existing unrelated/legacy fields are preserved. Keep the printed backup for recovery; inspect reported current/work/backup paths if writing fails or is interrupted.

## Persist a custom layout, then return to the default

```powershell
sd config set path_template "{albumartist}/{album}/{track_prefix}{title}"
sd config show
sd config set layout album
```

The first change selects custom mode; selecting `album` removes the stored template. Both operations preview the coupled changes. Do not combine `--layout` and `--path-template` for one download. For more detail use `sd help paths`; existing media is never reorganized by these settings changes.

## Diagnose one useful retry

```powershell
sd --debug "https://www.youtube.com/watch?v=VIDEO_ID"
```

This is a media run, not a read-only inspection. It may download audio and contact services again. Do not loop rate-limited requests just to obtain logs. Review the printed log location and sanitize excerpts before sharing; follow [troubleshooting](TROUBLESHOOTING.md).
