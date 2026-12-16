"""Run the packaged setup with native console input in an isolated temporary profile."""
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import traceback

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO))

from scripts.verify_dist import minimal_environment, require
from songdownloader import __version__
from songdownloader.setup_windows import registry_path
from tests.terminal_console import Console


def exercise(setup, hosted):
    root = Path(os.environ["LOCALAPPDATA"]) / "SongDownloader"
    folder = root / "bin"
    settings = Path(os.environ["APPDATA"]) / "SongDownloader/songdl.local.json"
    console = Console()

    def invoke(*args, answer=None, status=0):
        if answer is not None:
            console.type_line(answer)
        result = subprocess.run([setup, *args], timeout=240)
        require(result.returncode == status, f"Setup {args} returned {result.returncode}")

    original = registry_path()
    require(not root.exists(), "Expected an empty test profile")
    invoke(answer="n", status=1)
    require("Apply exactly these changes?" in " ".join(console.snapshot()["lines"]), "No installer prompt")
    require(not root.exists() and registry_path() == original, "Rejected install wrote changes")
    if not hosted:
        return

    settings.parent.mkdir()
    settings.write_bytes(b'{"audio_quality":"192K"}')
    invoke(answer="yes")
    registered, kind = registry_path()
    require(kind == original[1] and registered.split(";").count(str(folder)) == 1, "Registration failed")
    env = dict(os.environ, PATH=os.environ["PATH"] + ";" + registered)
    for shell in (["cmd.exe", "/d", "/c", "sd --version"],
                  ["powershell.exe", "-NoProfile", "-Command", "sd --version"]):
        result = subprocess.run(shell, env=env, capture_output=True, check=True, timeout=45)
        require(result.stdout.decode().strip() == f"SongDownloader {__version__}", "Wrong sd command")
    invoke()  # Reinstall of a matching payload must need no input.
    require(registry_path() == (registered, kind), "Repeated install changed PATH")
    extra = folder / "user.txt"
    extra.write_bytes(b"keep")
    invoke("--uninstall", answer="yes")
    invoke("--uninstall")
    require(registry_path() == original and not (folder / "sd.exe").exists(), "Incomplete uninstall")
    require(settings.read_bytes() == b'{"audio_quality":"192K"}' and extra.read_bytes() == b"keep",
            "Uninstall changed settings or unrelated files")


def check_setup_console(setup):
    # Only an explicitly selected disposable GitHub-hosted runner may test a real user PATH change.
    hosted = os.environ.get("SD_TEST_RUNNER_INSTALL") == "1"
    if hosted:
        require(os.environ.get("GITHUB_ACTIONS") == "true" and os.environ.get("RUNNER_ENVIRONMENT") == "github-hosted",
                "Real user PATH checks require a GitHub-hosted runner")
    with tempfile.TemporaryDirectory(prefix="SD console ") as temp:
        work = Path(temp)
        env = minimal_environment(work)
        for key in ("APPDATA", "LOCALAPPDATA"):
            Path(env[key]).mkdir()
        startup = subprocess.STARTUPINFO()
        startup.dwFlags |= subprocess.STARTF_USESHOWWINDOW
        startup.wShowWindow = subprocess.SW_HIDE
        command = [sys.executable, __file__, setup, "hosted" if hosted else "reject"]
        if hosted:
            for key in ("GITHUB_ACTIONS", "RUNNER_ENVIRONMENT", "SD_TEST_RUNNER_INSTALL"):
                env[key] = os.environ[key]
        result = subprocess.run(command, cwd=work, env=env, startupinfo=startup,
                                creationflags=subprocess.CREATE_NEW_CONSOLE, timeout=720)
        if result.returncode:
            error = work / "failure.txt"
            raise RuntimeError(error.read_text(encoding="utf-8") if error.exists() else "Console fixture failed")
        print("Verified native setup rejection" + (" and hosted install/uninstall." if hosted else "."), flush=True)


if __name__ == "__main__":
    try:
        hosted = sys.argv[2] == "hosted"
        require(not hosted or (os.environ.get("GITHUB_ACTIONS") == "true"
                and os.environ.get("RUNNER_ENVIRONMENT") == "github-hosted"
                and os.environ.get("SD_TEST_RUNNER_INSTALL") == "1"), "Expected a disposable runner")
        exercise(Path(sys.argv[1]), hosted)
    except Exception:
        Path("failure.txt").write_text(traceback.format_exc(), encoding="utf-8")
        raise
