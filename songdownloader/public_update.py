"""Verified Windows update assets from the public release repository."""
from dataclasses import dataclass
import json
import ntpath
from pathlib import Path, PurePosixPath
import re
import shutil
import stat
import tomllib
import urllib.parse
import urllib.request
import zipfile

from .setup_windows import digest


REPOSITORY = "valentindibbern/SongDownloaderPublic"
RELEASES = f"https://api.github.com/repos/{REPOSITORY}/releases"
LIMIT = 2 * 1024**3
VERSION = r"(?:0|[1-9][0-9]{0,8})(?:\.(?:0|[1-9][0-9]{0,8})){2}"


class ReleaseRedirects(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, request, fp, code, msg, headers, newurl):
        destination = urllib.parse.urlsplit(newurl)
        if destination.scheme != "https" or destination.netloc not in {
            "github.com", "api.github.com", "release-assets.githubusercontent.com",
        }:
            raise ValueError("Unexpected release download redirect.")
        return super().redirect_request(request, fp, code, msg, headers, newurl)


def request(url):
    return urllib.request.build_opener(ReleaseRedirects()).open(url, timeout=25)


def version_key(version):
    if not isinstance(version, str) or not re.fullmatch(VERSION, version):
        raise ValueError("Invalid stable release version.")
    return tuple(map(int, version.split(".")))


@dataclass(frozen=True)
class Asset:
    version: str
    name: str
    size: int
    checksum: str
    url: str


def select_release(releases):
    stable = [release for release in releases if release.get("draft") is False
              and release.get("prerelease") is False
              and re.fullmatch("v" + VERSION, release.get("tag_name") or "")]
    if not stable:
        raise ValueError("No stable release is published in SongDownloaderPublic.")
    return max(stable, key=lambda release: version_key(release["tag_name"][1:]))


def newest_release():
    releases = []
    for page in range(1, 11):
        with request(f"{RELEASES}?per_page=100&page={page}") as response:
            page_data = response.read(8 * 1024**2 + 1)
        if len(page_data) > 8 * 1024**2:
            raise ValueError("Release metadata exceeds the size limit.")
        records = json.loads(page_data)
        if not isinstance(records, list) or not all(isinstance(item, dict) for item in records):
            raise ValueError("Unexpected release metadata.")
        releases.extend(records)
        if len(records) < 100:
            return select_release(releases)
    raise ValueError("Too many release pages to determine the newest version.")


def local_asset(path, route):
    suffix = "source.zip" if route == "source" else "windows-x86_64-Setup.exe"
    name = re.fullmatch(rf"SongDownloader-({VERSION})-{re.escape(suffix)}", path.name)
    if not name:
        raise ValueError(f"Expected a verified SongDownloader release package ending in {suffix}.")
    return name[1]


def release_asset(release, route):
    tag = release["tag_name"]
    version = tag[1:]
    version_key(version)
    suffix = "source.zip" if route == "source" else "windows-x86_64-Setup.exe"
    name = f"SongDownloader-{version}-{suffix}"
    url = f"https://github.com/{REPOSITORY}/releases/download/{tag}/{name}"
    matches = [asset for asset in release["assets"] if asset.get("name") == name]
    if len(matches) != 1:
        raise ValueError(f"Release {tag} is missing the package {name}.")
    asset = matches[0]
    checksum = asset.get("digest") or ""
    size = asset.get("size")
    if (asset.get("browser_download_url") != url or asset.get("state") != "uploaded"
            or not re.fullmatch(r"sha256:[a-f0-9]{64}", checksum)
            or type(size) is not int or not 0 < size <= LIMIT):
        raise ValueError(f"Incomplete or invalid release information for {name}.")
    return Asset(version, name, size, checksum[7:], url)


def download(asset, destination, local=None):
    remaining = asset.size
    with (request(asset.url) if local is None else local.open("rb")) as source, destination.open("xb") as target:
        while chunk := source.read(1024 * 1024):
            remaining -= len(chunk)
            if remaining < 0:
                raise ValueError("Package is larger than the approved release asset.")
            target.write(chunk)
    if remaining or digest(destination) != asset.checksum:
        raise ValueError("Package size or SHA-256 does not match the approved release asset.")


def reserved_windows_name(name):
    if hasattr(ntpath, "isreserved"):
        return ntpath.isreserved(name)
    # Python 3.11 and 3.12 have no ntpath.isreserved. The caller checks
    # invalid characters and trailing spaces/dots separately.
    device = name.partition(".")[0].rstrip(" ").upper()
    return re.fullmatch(r"CON|PRN|AUX|NUL|CONIN\$|CONOUT\$|(?:COM|LPT)[1-9¹²³]", device) is not None


def extract_source(package, stage, expected_version):
    with zipfile.ZipFile(package) as archive:
        files = {}
        entries = archive.infolist()
        if len(entries) > 20000 or sum(entry.file_size for entry in entries) > LIMIT:
            raise ValueError("Source archive exceeds extraction limits.")
        for entry in entries:
            name = entry.filename.rstrip("/")
            path = PurePosixPath(name)
            if (path.as_posix() != name or path.is_absolute() or ".." in path.parts
                    or any(re.search(r'[\\:<>"|?*\x00-\x1f]', part) or part.endswith((".", " "))
                           or reserved_windows_name(part) for part in path.parts)
                    or stat.S_IFMT(entry.external_attr >> 16) not in (0, stat.S_IFREG, stat.S_IFDIR)):
                raise ValueError(f"Unsafe source archive entry: {entry.filename!r}")
            if name.casefold() in files:
                raise ValueError(f"Duplicate source archive entry: {name!r}")
            files[name.casefold()] = entry
        projects = [entry.filename for entry in files.values() if not entry.is_dir()
                    and PurePosixPath(entry.filename).name == "pyproject.toml"
                    and len(PurePosixPath(entry.filename).parts) <= 2]
        if len(projects) != 1:
            raise ValueError("Expected one SongDownloader project in the source archive.")
        project = PurePosixPath(projects[0]).parent
        required = [project / name for name in ("install/manifest.json", "scripts/install-sd.ps1", "uv.lock", ".python-version")]
        if (not all(path.as_posix().casefold() in files and not files[path.as_posix().casefold()].is_dir()
                    for path in required) or files[projects[0].casefold()].file_size > 1024**2
                or tomllib.loads(archive.read(projects[0]).decode("utf-8"))["project"]["version"] != expected_version):
            raise ValueError("Source archive does not match the selected release.")
        stage.mkdir()
        for entry in files.values():
            target = stage / entry.filename
            if entry.is_dir():
                target.mkdir(parents=True, exist_ok=True)
            else:
                target.parent.mkdir(parents=True, exist_ok=True)
                with archive.open(entry) as src, target.open("xb") as dst:
                    shutil.copyfileobj(src, dst)
    return stage / Path(project.as_posix())
