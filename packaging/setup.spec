# Embed the already verified directory without a second application build.
import os
from pathlib import Path

root = Path(SPECPATH).parent
payload = Path(os.environ["SD_VERIFIED_FOLDER"])
a = Analysis([str(root / "packaging/setup_entry.py")], pathex=[str(root)],
             datas=[(str(payload.parent / "inventory.json"), ".")])
# Add the folder after dependency analysis so nested executables stay byte-identical.
a.datas += [("payload/" + p.relative_to(payload).as_posix(),
             str(p), "DATA") for p in payload.rglob("*") if p.is_file()]
pyz = PYZ(a.pure)
exe = EXE(pyz, a.scripts, a.binaries, a.datas, [], name="Setup", console=True, upx=False)
