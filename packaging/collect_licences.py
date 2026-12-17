"""Copy the licences of everything bundled into the built app. Usage: collect_licences.py APP_DIR"""
import shutil
import sys
from importlib import metadata
from pathlib import Path

PACKAGES = ("gpxpy", "fitdecode", "pystray", "Pillow", "six", "pyinstaller")

root = Path(__file__).resolve().parent.parent
out = Path(sys.argv[1]) / "licences"
out.mkdir(exist_ok=True)
shutil.copy(root / "LICENSE", Path(sys.argv[1]) / "LICENSE.txt")
shutil.copy(Path(sys.base_prefix) / "LICENSE.txt", out / "Python-and-Tcl-Tk.txt")
missing = []
for name in PACKAGES:
    dist = metadata.distribution(name)
    found = [f for f in dist.files or [] if f.name.upper().startswith(("LICENSE", "LICENCE", "COPYING"))]
    for f in found:
        shutil.copy(dist.locate_file(f), out / f"{name}-{f.name.removesuffix('.txt')}.txt")
    if not found:
        missing.append(f"{name} {dist.version}: {dist.metadata.get('License') or dist.metadata.get('License-Expression')}")
(out / "README.txt").write_text(
    "Licences of the software bundled with Route Pacing Planner.\n"
    "pystray is LGPL-3.0; its source is at https://github.com/moses-palmer/pystray\n"
    + "".join(f"{m}\n" for m in missing), encoding="utf-8")
print("Licences collected; without a licence file:", missing or "none")
