# Verified media executables are copied after COLLECT, without binary rewriting.
from pathlib import Path
from PyInstaller.utils.hooks import copy_metadata, collect_data_files

root = Path(SPECPATH).parent
data = copy_metadata("shazamio", recursive=True) + copy_metadata("mutagen")
data += collect_data_files("shazamio") + collect_data_files("shazamio_core")
data += [(str(root / "install/manifest.json"), ".")]
data += [(str(root / "scripts/maintenance-console.ps1"), ".")]
a = Analysis([str(root / "packaging/application.py")], pathex=[str(root)], datas=data)
pyz = PYZ(a.pure)
exe = EXE(pyz, a.scripts, [], exclude_binaries=True, name="sd", console=True, upx=False)
folder = COLLECT(exe, a.binaries, a.datas, name="SongDownloader", upx=False)
