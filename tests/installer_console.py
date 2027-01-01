"""Run the packaged setup with native console input in an isolated temporary profile."""
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time
import traceback

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO))

from scripts.verify_dist import minimal_environment, require
from songdownloader import __version__
from songdownloader.frozen_setup import conflicts
from songdownloader.setup_windows import registry_path
from tests.terminal_console import Console


def invoke_setup(console, setup, args=(), *, answer=None, status=0, expected_output=None, timeout=240):
    """Read each new prompt before sending native keys and retain failures."""
    previous = console.snapshot()["lines"]

    def new_lines():
        current = console.snapshot()["lines"]
        # The first write can extend the previous cursor line.
        start = len(previous) - 1
        if start < 0 or len(current) <= start:
            return current
        return [current[start].removeprefix(previous[start]), *current[start + 1:]]

    deadline = time.monotonic() + timeout
    with subprocess.Popen([setup, *args]) as process:
        try:
            if answer is not None:
                prompt = "Apply exactly these changes?"
                while process.poll() is None and time.monotonic() < deadline:
                    if prompt in " ".join(new_lines()):
                        console.type_line(answer)
                        break
                    time.sleep(0.05)
                else:
                    raise RuntimeError("Setup did not show its confirmation prompt")
            result = process.wait(timeout=max(0, deadline - time.monotonic()))
            if result != status:
                raise RuntimeError(f"Setup returned {result}, expected {status}")
            if expected_output is not None and expected_output not in " ".join(new_lines()):
                raise RuntimeError(f"Setup did not report {expected_output!r}")
        except (RuntimeError, OSError, subprocess.TimeoutExpired) as error:
            if process.poll() is None:
                process.kill()
                process.wait()
            tail = "\n".join(new_lines()[-30:])
            raise RuntimeError(f"Setup {args}: {error}\nConsole output:\n{tail}") from error


def exercise(setup, hosted):
    root = Path(os.environ["LOCALAPPDATA"]) / "SongDownloader"
    folder = root / "bin"
    settings = Path(os.environ["APPDATA"]) / "SongDownloader/songdl.local.json"
    console = Console()
    console.resize(120)

    def invoke(*args, answer=None, status=0):
        invoke_setup(console, setup, args, answer=answer, status=status)

    original = registry_path()
    require(not root.exists(), "Expected an empty test profile")

    if not hosted:
        try:
            conflicts(folder, original[0])
        except ValueError:
            # The disposable filesystem does not replace the real user PATH.
            invoke_setup(console, setup, status=1, expected_output="Another sd command exists.")
            require(not root.exists() and registry_path() == original, "Conflicting setup wrote changes")
            return "the existing command blocks setup"
    invoke(answer="n", status=1)
    require(not root.exists() and registry_path() == original, "Rejected install wrote changes")
    if not hosted:
        return "native setup rejection"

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
    return "native setup rejection and hosted install/uninstall"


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
        print(f"Verified {(work / 'result.txt').read_text(encoding='utf-8')}.", flush=True)


if __name__ == "__main__":
    try:
        hosted = sys.argv[2] == "hosted"
        require(not hosted or (os.environ.get("GITHUB_ACTIONS") == "true"
                and os.environ.get("RUNNER_ENVIRONMENT") == "github-hosted"
                and os.environ.get("SD_TEST_RUNNER_INSTALL") == "1"), "Expected a disposable runner")
        outcome = exercise(Path(sys.argv[1]), hosted)
        Path("result.txt").write_text(outcome, encoding="utf-8")
    except Exception:
        Path("failure.txt").write_text(traceback.format_exc(), encoding="utf-8")
        raise
