"""Check actual unsigned Windows artifacts from an unrelated working directory."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile

from songdownloader import __version__
from songdownloader.maintenance import inventory


def require(condition, message):
    if not condition:
        raise RuntimeError(message)


def minimal_environment(work):
    system = Path(os.environ["SystemRoot"])
    return {**{key: os.environ[key] for key in ("SystemRoot", "WINDIR", "COMSPEC", "PATHEXT", "PROCESSOR_ARCHITECTURE", "OS")},
            "PATH": os.pathsep.join(map(str, (system / "System32", system, system / "System32/WindowsPowerShell/v1.0"))),
            "TEMP": str(work), "TMP": str(work), "USERPROFILE": str(work),
            "APPDATA": str(work / "Roaming"), "LOCALAPPDATA": str(work / "Local")}


def verify(exe):
    exe = exe.resolve(strict=True)
    with tempfile.TemporaryDirectory(prefix="SD check 音楽 ") as temp:
        work = Path(temp)
        env = minimal_environment(work)
        (work / "Music").mkdir()
        for key in ("APPDATA", "LOCALAPPDATA"):
            Path(env[key]).mkdir()

        def run(*args, status=0, pipe=False):
            redirect = {"input": "yes\n"} if pipe else {"stdin": subprocess.DEVNULL}
            result = subprocess.run([exe, *args], cwd=work, env=env, capture_output=True,
                                    text=True, encoding="utf-8", errors="replace", timeout=240, **redirect)
            require(result.returncode == status, f"{exe.name} {args} exited {result.returncode}: "
                    f"{result.stdout[-1000:]} {result.stderr[-1000:]}")
            return result.stdout

        if exe.name.lower() == "sd.exe":
            before = inventory(exe.parent)
            require(run("--version").strip() == f"SongDownloader {__version__}", "Version mismatch")
            run("--help")
            run("--manual")
            run("--check-bundle")
            run("--unknown-option", status=2)
            report = json.loads(run("config", "show", "--json"))
            expected = work / "Roaming/SongDownloader/songdl.local.json"
            require(Path(report["config_path"]) == expected, "Non-durable config path")
            for name, path in report["values"]["tools"].items():
                require(Path(path) == exe.parent / "_internal/tools" / (name + ".exe"), "External tool fallback")
            for pipe in (False, True):
                run("config", "set", "audio_quality", "192K", status=1, pipe=pipe)
                run("https://youtu.be/jNQXAC9IVRw?a=1&b=%20!", status=1, pipe=pipe)
            require(not expected.exists() and inventory(exe.parent) == before, "Unexpected write")
        else:
            run("--verify")
            for pipe in (False, True):
                run(status=1, pipe=pipe)
            require(not (work / "Local/SongDownloader").exists(), "Noninteractive installation")
        print(f"Verified {exe.name} from a minimal Windows environment.", flush=True)


if __name__ == "__main__":
    verify(Path(sys.argv[1]))
