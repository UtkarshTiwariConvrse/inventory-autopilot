"""Builds a zip another computer can set up from: python make_package.py -> Downloads/inventory-autopilot-<date>.zip
Left out: logins (.env.local), work/ (project data, backups, logs), caches, old templates, stray files."""
import time
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent
INCLUDE = ["engine", "templates", "skill", "plan/Inventory_Autopilot_Final_Flow.pdf", "plan/Inventory_Autopilot_Final_Flow.drawio",
           "plan/configurator_code_changes.md", "START_HERE.md", "API_NOTES.md", "requirements.txt", ".env.local.example",
           "setup_windows.ps1", "setup_mac.sh", ".gitignore"]
SKIP = ("__pycache__", "/_old", ".env.local\x00", "layout_audit.js")
out = Path.home() / "Downloads" / f"inventory-autopilot-{time.strftime('%Y%m%d')}.zip"
n = 0
with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
    for item in INCLUDE:
        p = ROOT / item
        for f in ([p] if p.is_file() else sorted(p.rglob("*"))):
            rel = f.relative_to(ROOT).as_posix()
            if f.is_dir() or any(s in "/" + rel for s in SKIP) or f.name == ".env.local":
                continue
            z.write(f, "inventory-autopilot/" + rel)
            n += 1
print(f"{out}  ({n} files, {out.stat().st_size // 1024} KB)")
