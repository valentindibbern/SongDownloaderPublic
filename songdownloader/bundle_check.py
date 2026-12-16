"""Offline self-test for the frozen program. Only generated temporary media is used."""
from pathlib import Path
import subprocess
import sys
import tempfile

from mutagen.id3 import COMM, ID3
from mutagen.mp3 import MP3

from .installation import installation
from .library import save_confirmed, target_path
from .recognition import proposal, Shazam
from .setup_windows import read_json


def check_runtime():
    manifest = read_json(Path(sys._MEIPASS) / "manifest.json")
    tools = installation()["tools"]
    tools["ffprobe"] = str(Path(tools["ffmpeg"]).with_name("ffprobe.exe"))
    for name, executable in tools.items():
        ff = name.startswith("ff")
        expected = manifest["tools"]["ffmpeg" if ff else name]["version"]
        command = [executable, "-version" if ff else "--version"]
        result = subprocess.run(command, check=True, capture_output=True, timeout=45)
        first = result.stdout.decode().splitlines()[0]
        prefix = f"{name} version " if ff else "deno " if name == "deno" else ""
        version = first.removeprefix(prefix).split()[0].split("-")[0]
        if version != expected:
            raise RuntimeError(f"Unexpected {name} version")
        print(f"{name} {expected}", flush=True)

    # Exercise the packaged native dependency and a controlled response, without a service request.
    Shazam()
    answer = {"matches": [{}], "track": {"key": "1", "title": "Tone", "subtitle": "Fixture"}}
    metadata = proposal([answer], 3).candidates[0].metadata
    with tempfile.TemporaryDirectory(prefix="sd-check-") as work:
        audio = Path(work) / "tone.mp3"
        subprocess.run([tools["ffmpeg"], "-nostdin", "-v", "error", "-f", "lavfi", "-i",
                        "sine=frequency=440:duration=3", "-c:a", "libmp3lame", audio], check=True, timeout=30)
        # The only URL allowed in this check is the generated local fixture.
        probe = subprocess.run([tools["yt-dlp"], "--ignore-config", "--no-plugin-dirs", "--no-cache-dir",
                                "--verbose", "--simulate", "--enable-file-urls", "--use-extractors", "generic",
                                "--js-runtimes", "deno:" + tools["deno"], "--", audio.as_uri()],
                               check=True, capture_output=True, timeout=60)
        expected_ejs = manifest["tools"]["yt-dlp"]["ejs"]
        expected_deno = manifest["tools"]["deno"]["version"]
        if (f"yt_dlp_ejs-{expected_ejs}".encode() not in probe.stderr or
                f"JS runtimes: deno-{expected_deno}".encode() not in probe.stderr):
            raise RuntimeError("Bundled yt-dlp did not detect the expected EJS and Deno versions")
        print(f"EJS {expected_ejs} with Deno {expected_deno}")
        tags = ID3(audio)
        tags.add(COMM(encoding=3, lang="eng", desc="check", text="keep"))
        tags.save(audio)
        target = target_path(work, audio, metadata)
        save_confirmed(audio, target, metadata)
        tagged = MP3(target)
        if (audio.exists() or tagged.info.length < 2.9 or str(tagged["TIT2"]) != "Tone"
                or tagged["COMM:check:eng"].text != ["keep"]):
            raise RuntimeError("Synthetic MP3 filing check failed")
    print("Offline bundle check passed.")
