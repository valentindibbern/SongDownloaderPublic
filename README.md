# SongDownloader 1.1.0

Save a public YouTube video or SoundCloud track as an MP3 on Windows x64. A public Spotify track link can also start a YouTube search by title, without a Spotify account or API key. You choose the audio, review the download paths, then decide whether to apply tags and file the song. SoundCloud, Spotify matching and recognition are experimental.

## Start here

| I want to… | Guide |
| --- | --- |
| Install, try a standalone folder or switch installations | [Choose a way to run](docs/USAGE.md#choose-how-to-run) · [Updates, cleanup and removal](docs/USAGE.md#update-or-uninstall) |
| Save my first song and understand the German prompts | [Worked example](docs/USAGE.md#follow-one-song-from-link-to-library) · [Source choices](docs/USAGE.md#download-review-and-decide) |
| Change folders, quality or filenames | [CLI recipes](docs/cli-examples.md) · [Settings and path rules](docs/cli-reference.md#settings-and-temporary-overrides) |
| Find a missing MP3 or recover from an error | [Troubleshooting](docs/TROUBLESHOOTING.md) |
| Run the source, test a change or build an executable | [Development](docs/DEVELOPMENT.md) · [Windows builds](docs/BUILDING.md) |

## Install on Windows 10 or 11 x64

The Windows source installer is included in the repository ZIP. On GitHub, open **Code → Download ZIP** for the desired branch, or use the source ZIP for an available release. Extract the ZIP, open PowerShell in the folder containing `songdl.py` and run the following command. Allow internet access and at least 2 GB of free space. Git is optional.

```powershell
powershell -NoProfile -File .\scripts\install-sd.ps1
```

Review the proposed changes before approving. Setup provisions a private runtime and media tools under `%LOCALAPPDATA%\SongDownloader` and registers `sd` for your user. Restart the terminal host before using it.

If you have an authorized [unsigned development build](docs/BUILDING.md#choose-the-right-artifact), [verify the package](docs/BUILDING.md#verify-the-package-in-powershell) and use its offline `*-Setup.exe`. You can also extract the whole program ZIP and use `.\sd.exe` in that folder. Before switching from a registered installation, follow the [maintenance guide](docs/USAGE.md#switch-between-source-setup-and-offline-setup). Fresh Windows account acceptance remains open.

## Try one song

Run the first three commands to check startup and see your settings offline. For the last line, substitute a real public video ID and keep the URL quoted.

```powershell
sd -v
sd --help
sd config show
sd "https://www.youtube.com/watch?v=VIDEO_ID"
```

`sd -v` shows the installed version. `sd --update` checks the public releases and `sd --uninstall` previews removal of the installation, default settings and logs. See [maintenance and recovery](docs/USAGE.md#update-or-uninstall).

1. At `Download prüfen`, check the source, format, quality and paths. Enter declines. Approving with `j` or `y` starts the download and conversion, followed by online recognition and catalogue checks.
   For direct YouTube audio, the same run can resume a verified partial download after a network interruption. See [download recovery](docs/TROUBLESHOOTING.md#resume-an-interrupted-download).
2. At `Songvorschläge`, compare the evidence, missing values, `Quelle` and each `Ziel`. A displayed selectable key approves those tags and that path **immediately**. `j` or `y` approves the marked recommendation. Press Enter to keep the unchanged MP3 instead. Use an interactive terminal.

Default quality is MP3 VBR 0. Look for retained files under `downloads` in your Windows Music folder unless you configured another location. Installed and extracted copies share `%APPDATA%\SongDownloader\songdl.local.json`. A checkout uses its own file beside `songdl.py`. See [settings and import](docs/USAGE.md#locate-files-and-change-settings) before switching.

To save only the MP3, add `--download-only` before the quoted URL. After download approval, the program prints the saved path and exits.

Add `--verbose` to see more download and conversion detail in the terminal. It works with `--download-only`.

## Change a setting

- Save a flat library layout for future runs with `sd config set layout flat`. Review the example path before confirming.
- Use a flat layout for one run with `sd --layout flat "https://www.youtube.com/watch?v=VIDEO_ID"`.
- Check both folder paths with `sd config show`. The download folder follows the output folder unless you set it separately.

## Recognition limits

For other providers, read the [SoundCloud restrictions](docs/USAGE.md#experimental-soundcloud-single-tracks) or the [Spotify title search](docs/USAGE.md#experimental-spotify-title-to-youtube-workflow). A matching title cannot verify the artist or recording. [Recognition limits](docs/USAGE.md#interpret-recognition-limits) include conflicting results and rate limits. Recognition is deferred for audio shorter than three seconds or longer than ten minutes. Decline uncertain proposals.

Use `sd --manual` for German offline help. For a failed run, keep the reported paths and [diagnose the failed step](docs/TROUBLESHOOTING.md) before repeating it. Optional debug logs can contain personal data.

## Work from a checkout

From the project root, run `uv sync --locked` and `.\songdl.cmd --help`. Use the [development guide](docs/DEVELOPMENT.md) for prerequisites and checks. [AGENTS.md](AGENTS.md) defines project rules and [CHANGELOG.md](CHANGELOG.md) records changes. Expand the relevant workflow guides alongside each process change.
