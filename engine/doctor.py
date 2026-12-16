"""Health check for a new computer: is everything the engine needs in place?

  python engine/doctor.py

Checks Python libraries, Google Chrome (used for the page checks), the Claude CLI and its
sign-in (one tiny question), the staging login file and a real staging sign-in.
Prints OK / MISSING with what to do. Nothing is changed.
"""
from __future__ import annotations

import importlib
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(Path(__file__).parent))
ok = True


def line(good: bool, what: str, fix: str = "") -> None:
    global ok
    ok &= good
    print(f"[{'OK' if good else 'MISSING'}] {what}" + ("" if good else f"\n          -> {fix}"))


def main() -> None:
    line(sys.version_info >= (3, 10), f"Python {sys.version.split()[0]}", "install Python 3.10 or newer from python.org")
    for mod, pip in (("openpyxl", "openpyxl"), ("PIL", "pillow"), ("playwright", "playwright"), ("numpy", "numpy"), ("scipy", "scipy")):
        try:
            importlib.import_module(mod)
            line(True, f"library {pip}")
        except ImportError:
            line(False, f"library {pip}", "run the setup script again (pip install -r requirements.txt)")

    try:
        from playwright.sync_api import sync_playwright
        with sync_playwright() as p:
            p.chromium.launch(channel="chrome").close()
        line(True, "Google Chrome (for the page checks)")
    except Exception as e:  # noqa: BLE001
        line(False, "Google Chrome (for the page checks)", f"install Google Chrome ({str(e)[:60]})")

    import ai
    if not ai.available():
        line(False, "Claude CLI", "install Claude Code (https://claude.com/claude-code) and run `claude` once to sign in")
    else:
        try:
            r = ai.ask("doctor", "Reply with ok=true.", {"type": "object", "properties": {"ok": {"type": "boolean"}}, "required": ["ok"]}, timeout=120)
            line(bool(r.get("ok")), "Claude CLI signed in", "run `claude` in a terminal and sign in")
        except Exception as e:  # noqa: BLE001
            line(False, "Claude CLI signed in", f"run `claude` in a terminal and sign in ({str(e)[:80]})")

    env = ROOT / ".env.local"
    filled = env.exists() and all(any(l.startswith(k + "=") and l.strip() != k + "=" for l in env.read_text().splitlines())
                                  for k in ("STUDIO_EMAIL", "STUDIO_PASSWORD"))
    line(filled, ".env.local has the staging login", f"open {env} and fill STUDIO_EMAIL= and STUDIO_PASSWORD= (staging account)")
    if filled:
        try:
            from studio_client import Studio
            Studio().login()
            line(True, "staging sign-in works")
        except Exception as e:  # noqa: BLE001
            line(False, "staging sign-in works", f"check the email/password in .env.local ({str(e)[:80]})")

    tpl = list((ROOT / "templates").glob("*.json"))
    line(bool(tpl), f"engine template files ({len(tpl)})", "copy the templates folder from the package")
    print("\nAll good: you can run the engine." if ok else "\nFix the MISSING items, then run this again.")
    sys.exit(0 if ok else 1)


if __name__ == "__main__":
    main()
