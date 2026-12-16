"""Pull flat-outline points that stick out past the building back onto its edge.

  python engine/fix_outlines.py <slug> <T/F> [<T/F> ...] [--apply] [--publish]

For each floor: render it at 1920x1080 (where the drawing is 1:1 with the screen), hide the outlines,
take the picture, and mark the plain background. For every outline, each point that sits on the
background (more than 1.5 px out) moves to the nearest building pixel, at most 8 px. Nothing else moves. Both stored forms (`d` and `points`) are rewritten on that
floor type's unitPolygons. Without --apply it only reports. Backs the project up first.
"""
from __future__ import annotations

import copy
import json
import re
import sys
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw
from playwright.sync_api import sync_playwright
from scipy import ndimage

sys.path.insert(0, str(Path(__file__).parent))
from studio_client import Studio, log  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
URL = "https://inventory.staging.convrse.ai/inventory?project={slug}#/inventory/tower/{t}/floor/{f}"
MAX_MOVE = 8


def parse_d(d: str) -> list[tuple[float, float]]:
    nums = [float(x) for x in re.findall(r"-?\d+(?:\.\d+)?", d)]
    return list(zip(nums[0::2], nums[1::2]))


def to_d(pts) -> str:
    return "M " + " L ".join(f"{x:.2f} {y:.2f}" for x, y in pts) + " Z"


def background(pg, slug, t, f) -> np.ndarray:
    pg.goto(URL.format(slug=slug, t=t, f=f))
    try:
        pg.wait_for_load_state("networkidle", timeout=20000)
    except Exception:  # noqa: BLE001
        pass
    pg.wait_for_selector(".inv-canvas-svg polygon, .inv-canvas-svg path", timeout=25000)
    pg.wait_for_timeout(2500)
    ctm = pg.evaluate("() => { const m = document.querySelector('.inv-canvas-svg polygon, .inv-canvas-svg path')?.getScreenCTM();"
                      " return m ? [m.a, m.b, m.c, m.d, m.e, m.f] : null; }")
    if ctm != [1, 0, 0, 1, 0, 0]:
        raise SystemExit(f"{t}/{f}: drawing is not 1:1 with the screen ({ctm}); refusing to move points")
    on = np.asarray(Image.open(pg.screenshot(path=str(ROOT / "work" / "edges" / "_on.png"), type="png") and
                               ROOT / "work" / "edges" / "_on.png").convert("RGB")).astype(int)
    pg.evaluate("() => document.querySelectorAll('.inv-canvas-svg path, .inv-canvas-svg polygon')"
                ".forEach(e => e.style.visibility = 'hidden')")
    pg.wait_for_timeout(400)
    img = np.asarray(Image.open(pg.screenshot(path=str(ROOT / "work" / "edges" / "_bg.png"), type="png") and
                                ROOT / "work" / "edges" / "_bg.png").convert("RGB")).astype(int)
    r, g, b = img[..., 0], img[..., 1], img[..., 2]
    bg = (b > r + 25) & (b > g + 8) & (r < 70)
    paint = ndimage.binary_opening(np.abs(on - img).sum(axis=2) > 12, iterations=1)
    return bg, paint & bg


def fix_polygon(pts, bg: np.ndarray, spill: np.ndarray, target) -> tuple[list, int, float]:
    """Points within 3 px of painted spill go to the nearest pixel 1 px inside the building; an edge
    passing through spill gets a new point there, also snapped inside. Nothing moves > MAX_MOVE px."""
    H, W = bg.shape
    near_spill = ndimage.binary_dilation(spill, iterations=3)
    dist, (iy, ix) = target
    def snap(x, y):
        xi, yi = min(max(int(round(x)), 0), W - 1), min(max(int(round(y)), 0), H - 1)
        if dist[yi, xi] > MAX_MOVE:
            return None
        return float(ix[yi, xi]), float(iy[yi, xi]), float(dist[yi, xi])
    def hot(x, y):
        xi, yi = int(round(x)), int(round(y))
        return 0 <= xi < W and 0 <= yi < H and near_spill[yi, xi]
    out, moved, most = [], 0, 0.0
    for x, y in pts:
        sp = snap(x, y) if hot(x, y) else None
        if sp and sp[2] > 0:
            out.append(sp[:2]); moved += 1; most = max(most, sp[2])
        else:
            out.append((x, y))
    res = []
    for i, a in enumerate(out):                              # edges running through spill
        b = out[(i + 1) % len(out)]
        res.append(a)
        L = ((b[0] - a[0]) ** 2 + (b[1] - a[1]) ** 2) ** 0.5
        n = int(L // 6)
        for k in range(1, n):
            x, y = a[0] + (b[0] - a[0]) * k / n, a[1] + (b[1] - a[1]) * k / n
            if hot(x, y):
                sp = snap(x, y)
                if sp and sp[2] > 0:
                    res.append(sp[:2]); moved += 1; most = max(most, sp[2])
    return [(round(x, 2), round(y, 2)) for x, y in res], moved, most


def main() -> None:
    slug = sys.argv[1]
    floors = [tuple(a.split("/")) for a in sys.argv[2:] if "/" in a]
    apply, publish = "--apply" in sys.argv, "--publish" in sys.argv
    s = Studio()
    s.login()
    inv = s.inventory(slug)
    fts = copy.deepcopy(inv["floorTypes"])
    by_floor = {}
    for t, f in floors:
        ft = next((x for x in fts if x["id"] == f"{t.lower()}_f{f}"), None)
        if ft is None:
            print(f"{t}/{f}: no floor type {t.lower()}_f{f}; skipped")
            continue
        by_floor[(t, f)] = ft
    total = 0
    with sync_playwright() as p:
        b = p.chromium.launch(channel="chrome")
        pg = b.new_page(viewport={"width": 1920, "height": 1080})
        for (t, f), ft in by_floor.items():
            bg, spill = background(pg, slug, t, f)
            if spill.sum() < 20:
                print(f"{t} floor {f}: no spill"); continue
            inside = ndimage.binary_erosion(~bg, iterations=1)                 # 1 px inside the building
            target = ndimage.distance_transform_edt(~inside, return_indices=True)
            for poly in ft["unitPolygons"]:
                pts = parse_d(poly["d"])
                new, moved, most = fix_polygon(pts, bg, spill, target)
                if moved:
                    poly["d"] = to_d(new)
                    if isinstance(poly.get("points"), str):
                        poly["points"] = " ".join(f"{x:.2f},{y:.2f}" for x, y in new)
                    elif isinstance(poly.get("points"), list):
                        poly["points"] = [{"x": x, "y": y} if isinstance(poly["points"][0], dict) else [x, y] for x, y in new]
                    total += moved
                    print(f"{t} floor {f} {poly['id']}: fixed {moved} points (spill was up to {most:.1f} px deep)")
        b.close()
    print(f"{total} points to move")
    if not apply or not total:
        print("Report only." if not apply else "Nothing to change.")
        return
    s.backup(slug)
    s._call("PUT", s.cfg(f"/projects/{slug}/inventory"), {"floorTypes": fts})
    log("outlines_fixed", slug=slug, floors=len(by_floor), points=total)
    print("Saved the floor outlines.")
    if publish:
        r = s.relaunch(slug, "Autopilot: flat outlines pulled back onto the building edge")
        print("publish:", {k: r.get(k) for k in ("version", "skipped") if k in r})


if __name__ == "__main__":
    main()
