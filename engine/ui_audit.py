"""UI audit: open every kind of page at several screen sizes and check the layout like a QA person.

  python engine/ui_audit.py <slug> [--quick]

Pages : aerial, every tower, first/middle/top floor of every tower, one home page per tower.
Sizes : 1920x1080 (desktop), 1536x730 (laptop browser), 1366x768, 844x390 (phone, sideways).
Rules :
  overlap      two widgets cover each other
  moves        the same button sits in a different place on different pages (same screen size)
  hole         a gap in a row of buttons (e.g. a hidden button left its slot empty)
  edge         a widget is cut off or touches the screen edge
  left-edge    the left column is not lined up
  tiny-text    text smaller than 9 px on screen (hard to read)
  duplicate    the same panel twice (e.g. "Unit status" twice)
  words        template words left in (Godrej, Welcome Guest, Lorem, example.com)
Writes work/audit/<slug>/audit.json, audit.md and one screenshot per page/size.
Exit code 1 when anything FAILs (WARN does not fail).
"""
from __future__ import annotations

import json
import re
import sys
import time
from collections import defaultdict
from pathlib import Path

from playwright.sync_api import sync_playwright

sys.path.insert(0, str(Path(__file__).parent))
from studio_client import Studio, list_units, log  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
SITE = "https://inventory.staging.convrse.ai/inventory?project={slug}#/inventory/{route}"
SIZES = {"desktop": (1920, 1080), "laptop": (1536, 730), "small-laptop": (1366, 768), "phone": (844, 390)}
COLLECT = (Path(__file__).parent / "ui_collect.js").read_text(encoding="utf-8")
BAD_WORDS = re.compile(r"godrej|welcome guest|lorem|example\.com", re.I)
PINNED = re.compile(r"back-return|zoom-stack")          # placed by the renderer itself
PASSTHROUGH = re.compile(r"passthrough")                  # big invisible box (side arrows)


def key_of(item: dict) -> str:
    c, l = item["cls"], item["label"].lower()
    if "compass" in c: return "compass"
    if "zoom-stack" in c: return "zoomControls"
    if "back" in c or l == "back": return "backButton"
    if "passthrough" in c and "rotate" in l: return "rotationControl"
    if "go to aerial" in l: return "projectCard"
    if "hide overlays" in l or "show overlays" in l: return "hideOverlays"
    if "fullscreen" in l: return "fullscreenToggle"
    if "filters" in l or "sq. ft" in l: return "filters"
    if re.fullmatch(r"[\d ]+", l): return "floorPicker"
    return "?" + item["label"][:20]


def pages(s: Studio, slug: str, quick: bool) -> list[tuple[str, str]]:
    units = [u for u in list_units(s, slug) if u.get("towerId") and u.get("floorNumber")]
    floors = defaultdict(set)
    for u in units:
        floors[u["towerId"]].add(int(u["floorNumber"]))
    out = [("aerial", "")]
    for t in sorted(floors):
        out.append((f"tower {t}", f"tower/{t}"))
        fl = sorted(floors[t])
        for f in ([fl[len(fl) // 2]] if quick else sorted({fl[0], fl[len(fl) // 2], fl[-1]})):
            out.append((f"floor {t}-{f}", f"tower/{t}/floor/{f}"))
        home = next((u for u in units if u["towerId"] == t and int(u["floorNumber"]) == fl[len(fl) // 2]), None)
        if home:
            out.append((f"home {t}-{home['unitNumber']}", f"unit/{home['_id']}"))
    return out


def check(page: str, size: str, d: dict) -> list[dict]:
    W, H, items = d["W"], d["H"], d["items"]
    found = []

    def add(level, rule, msg, keys=()):
        found.append({"level": level, "rule": rule, "page": page, "size": size, "msg": msg, "keys": list(keys)})

    for it in items:
        it["key"] = key_of(it)
    solid = [i for i in items if not PASSTHROUGH.search(i["cls"])]
    for i, a in enumerate(solid):
        for b in solid[i + 1:]:
            ox = min(a["x"] + a["w"], b["x"] + b["w"]) - max(a["x"], b["x"])
            oy = min(a["y"] + a["h"], b["y"] + b["h"]) - max(a["y"], b["y"])
            if ox > 3 and oy > 3:
                soft = "Floor context" in (a["label"] + b["label"])   # canvas larger than the map it shows
                add("WARN" if soft else "FAIL", "overlap", f"{a['key']} and {b['key']} overlap ({ox}x{oy}px)", (a["key"], b["key"]))
    for a in solid:
        if PINNED.search(a["cls"]):
            continue
        if a["x"] < 4 or a["y"] < 4 or a["x"] + a["w"] > W - 4 or a["y"] + a["h"] > H - 4:
            add("FAIL", "edge", f"{a['key']} is cut off or touches the edge", (a["key"],))
    top = sorted([a for a in solid if a["y"] < H * 0.12 and a["x"] > W / 2 and a["w"] < 120], key=lambda a: a["x"])
    for a, b in zip(top, top[1:]):
        gap = b["x"] - (a["x"] + a["w"])
        if gap > max(24, a["w"] * 0.6):
            add("FAIL", "hole", f"gap of {gap}px between {a['key']} and {b['key']} in the top-right row "
                                f"(a hidden button probably left its slot)", (a["key"], b["key"]))
    left = [a for a in solid if a["x"] < W * 0.1 and a["key"] in ("projectCard", "filters", "floorPicker")]
    if len({a["x"] for a in left}) > 1 and max(a["x"] for a in left) - min(a["x"] for a in left) > 4:
        add("FAIL", "left-edge", "left column not lined up: " + ", ".join(f"{a['key']} x={a['x']}" for a in left),
            [a["key"] for a in left])
    for a in solid:
        if a["minFont"] is not None and a["minFont"] < 9:
            add("WARN", "tiny-text", f"{a['key']}: smallest text is {a['minFont']}px", (a["key"],))
    if len(re.findall(r"unit status", d["text"], re.I)) > 1:
        add("FAIL", "duplicate", "'Unit status' appears more than once")
    for w in sorted(set(m.group(0).lower() for m in BAD_WORDS.finditer(d["text"]))):
        add("FAIL", "words", f"template text on the page: '{w}'")
    return found


def cross_page(shots: dict) -> list[dict]:
    """Same chrome button, same size of screen -> must sit in the same place on every page."""
    found = []
    by_size = defaultdict(lambda: defaultdict(dict))
    for (page, size), d in shots.items():
        for it in d["items"]:
            if it["key"] in ("projectCard", "hideOverlays", "fullscreenToggle"):
                by_size[size][it["key"]][page] = (it["x"] + it["w"], it["y"]) if it["x"] > d["W"] / 2 else (it["x"], it["y"])
    for size, keys in by_size.items():
        for key, where in keys.items():
            xs = {p: v for p, v in where.items()}
            ref = max(set(xs.values()), key=list(xs.values()).count)
            for p, v in xs.items():
                if abs(v[0] - ref[0]) > 4 or abs(v[1] - ref[1]) > 4:
                    found.append({"level": "FAIL", "rule": "moves", "page": p, "size": size, "keys": [key],
                                  "msg": f"{key} is at x={v[0]} here but x={ref[0]} on most pages"})
    return found


def main() -> None:
    slug = sys.argv[1]
    quick = "--quick" in sys.argv
    out = ROOT / "work" / "audit" / slug
    out.mkdir(parents=True, exist_ok=True)
    s = Studio()
    s.login()
    plist = pages(s, slug, quick)
    sizes = {"laptop": SIZES["laptop"], "phone": SIZES["phone"]} if quick else SIZES
    t0 = time.time()
    shots, problems = {}, []
    with sync_playwright() as p:
        b = p.chromium.launch(channel="chrome")
        for size, (w, h) in sizes.items():
            pg = b.new_page(viewport={"width": w, "height": h})
            for name, route in plist:
                pg.goto(SITE.format(slug=slug, route=route))
                try:
                    pg.wait_for_load_state("networkidle", timeout=15000)
                except Exception:  # noqa: BLE001
                    pass
                pg.wait_for_timeout(1500)
                d = pg.evaluate(COLLECT)
                shots[(name, size)] = d
                problems += check(name, size, d)
                pg.screenshot(path=str(out / f"{size}_{re.sub(r'[^A-Za-z0-9-]+', '_', name)}.jpg"), type="jpeg", quality=70)
            pg.close()
        b.close()
    problems += cross_page(shots)
    fails = [x for x in problems if x["level"] == "FAIL"]
    warns = [x for x in problems if x["level"] == "WARN"]
    (out / "audit.json").write_text(json.dumps({"slug": slug, "pages": [n for n, _ in plist], "sizes": list(sizes),
                                                "problems": problems, "secs": round(time.time() - t0)}, indent=1))
    lines = [f"# UI audit: {slug}", "", f"{len(plist)} pages x {len(sizes)} sizes, {round(time.time() - t0)} s. "
             f"**{len(fails)} FAIL, {len(warns)} WARN**", ""]
    grouped = defaultdict(list)
    for x in problems:
        grouped[(x["level"], x["rule"], x["msg"])].append(f"{x['page']} @ {x['size']}")
    for (lvl, rule, msg), where in sorted(grouped.items()):
        lines.append(f"- **{lvl}** [{rule}] {msg}  \n  on: {', '.join(where[:6])}{' ...' if len(where) > 6 else ''}")
    (out / "audit.md").write_text("\n".join(lines), encoding="utf-8")
    log("ui_audit", slug=slug, fails=len(fails), warns=len(warns))
    print("\n".join(lines[:3]))
    print(f"Report: {out / 'audit.md'}")
    sys.exit(1 if fails else 0)


if __name__ == "__main__":
    main()
