"""Apply the brand colour and font from the start answers to a project.

  python engine/brand.py <slug> [--colour "#RRGGBB"] [--font "Name"] [--publish]
  (without flags it reads brand_colour / brand_font from work/intake/<slug>/answers.json)

Colour -> showcaseConfig.widgetChrome.accentColor (the shared palette every widget uses for its
accent: Block Now, active chips, selected floor). Font -> every fontFamily in the widget styles, in
both copies Studio keeps (widgets and widgetsByStepId), as "<font>, Arial, sans-serif".
Empty answers = nothing changes. Backs the project up first.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from studio_client import Studio, log  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
HEX = re.compile(r"^#[0-9a-fA-F]{6}$")


def set_fonts(obj, family: str) -> int:
    n = 0
    if isinstance(obj, dict):
        for k, v in obj.items():
            if k == "fontFamily" and isinstance(v, str) and v != family:
                obj[k] = family
                n += 1
            else:
                n += set_fonts(v, family)
    elif isinstance(obj, list):
        n += sum(set_fonts(v, family) for v in obj)
    return n


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("slug")
    ap.add_argument("--colour", default=None)
    ap.add_argument("--font", default=None)
    ap.add_argument("--answers", default=None, help="answers.json to read (default: this slug's)")
    ap.add_argument("--publish", action="store_true")
    a = ap.parse_args()
    ans_path = Path(a.answers) if a.answers else ROOT / "work" / "intake" / a.slug / "answers.json"
    ans = json.loads(ans_path.read_text(encoding="utf-8")) if ans_path.exists() else {}
    colour = (a.colour if a.colour is not None else ans.get("brand_colour", "")).strip()
    font = (a.font if a.font is not None else ans.get("brand_font", "")).strip()
    if colour and not HEX.match(colour):
        sys.exit(f"Brand colour '{colour}' is not a hex colour like #1F2A44")
    if not colour and not font:
        print("No brand colour or font given; nothing changed")
        return

    s = Studio()
    s.login()
    s.backup(a.slug)
    sc = s.inventory(a.slug)["showcaseConfig"]
    sets, done = {}, []
    if colour:
        chrome = dict(sc.get("widgetChrome") or {})
        if chrome.get("accentColor") != colour:
            chrome["accentColor"] = colour
            sets["widgetChrome"] = chrome
            done.append(f"accent colour {colour}")
    if font:
        family = f"{font}, Arial, sans-serif"
        n = 0
        for key in ("widgets", "widgetsByStepId"):
            n += set_fonts(sc.get(key) or {}, family)
            sets[key] = sc.get(key) or {}
        done.append(f"font '{font}' in {n} places" if n else f"font '{font}' already set")
        if not n:
            sets.pop("widgets", None)
            sets.pop("widgetsByStepId", None)
    if sets:
        s.patch_showcase(a.slug, {"set": sets})
    log("brand_applied", slug=a.slug, changes="; ".join(done))
    print("Brand:", "; ".join(done) or "already as asked")
    if a.publish and sets:
        r = s.relaunch(a.slug, "Autopilot: brand colour and font")
        print("publish:", {k: r.get(k) for k in ("version", "skipped") if k in r})


if __name__ == "__main__":
    main()
