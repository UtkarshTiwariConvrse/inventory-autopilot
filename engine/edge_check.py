"""Do the flat outlines fit the floor picture? Measured, not eyeballed.

  python engine/edge_check.py <slug> [tower/floor ...]     e.g. A/9 B/5 (default: every floor of every tower)

For each floor page (1920x1080): one screenshot with the outlines and one with them hidden (the page's
floor's SVG outline layer switched off). The difference = the outline paint. Then:
  spill  = outline paint lying on the plain background (outline bigger than the building)
  gap    = building pixels in a 12 px band just outside the outlines that are not corridor/lobby grey
           (outline smaller than the flat: balcony or wall left uncovered)
Writes work/edges/<slug>/<T>-<F>.png (red = spill, yellow = gap) and edges.json. A floor FAILs when
spill > 0.5 % of the outline area or any spill blob is more than 6 px deep.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np
from PIL import Image
from playwright.sync_api import sync_playwright
from scipy import ndimage

sys.path.insert(0, str(Path(__file__).parent))
from studio_client import Studio, list_units  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
URL = "https://inventory.staging.convrse.ai/inventory?project={slug}#/inventory/tower/{t}/floor/{f}"


def shots(pg, slug, t, f, out: Path):
    pg.goto(URL.format(slug=slug, t=t, f=f))
    try:
        pg.wait_for_load_state("networkidle", timeout=20000)
    except Exception:  # noqa: BLE001
        pass
    try:                                                       # outlines arrive after the picture
        pg.wait_for_selector(".inv-canvas-svg polygon, .inv-canvas-svg path", timeout=25000)
    except Exception:  # noqa: BLE001
        pass
    pg.wait_for_timeout(2500)
    a = np.asarray(Image.open(_shot(pg, out / "_on.png")).convert("RGB")).astype(int)
    # The flat outlines are the shapes in the floor's SVG layer; switch only those off.
    n = pg.evaluate("""() => { const el = [...document.querySelectorAll('.inv-canvas-svg path, .inv-canvas-svg polygon')];
                               el.forEach(e => e.style.visibility = 'hidden'); return el.length; }""")
    pg.wait_for_timeout(400)
    b = np.asarray(Image.open(_shot(pg, out / "_off.png")).convert("RGB")).astype(int)
    return a, b, n


def _shot(pg, p: Path) -> str:
    pg.screenshot(path=str(p), type="png")
    return str(p)


def measure(on: np.ndarray, off: np.ndarray, png: Path) -> dict:
    H, W, _ = on.shape
    paint = np.abs(on - off).sum(axis=2) > 12                     # where outlines change the picture
    paint[:, : int(W * 0.15)] = False                              # ignore the side panels
    paint[:, int(W * 0.93):] = False
    paint[: int(H * 0.1)] = False
    paint[int(H * 0.9):] = False
    paint = ndimage.binary_opening(paint, iterations=1)
    r, g, b = off[..., 0], off[..., 1], off[..., 2]
    bg = (b > r + 25) & (b > g + 8) & (r < 70)                     # the plain dark-blue page background
    grey = (np.abs(r - g) < 18) & (np.abs(g - b) < 22) & (r > 120) # corridor / lobby / core
    spill = paint & bg
    depth = ndimage.distance_transform_edt(spill)
    band = ndimage.binary_dilation(paint, iterations=12) & ~paint
    gap = band & ~bg & ~grey
    area = int(paint.sum()) or 1
    vis = off.copy().astype(np.uint8)
    vis[paint] = (0.6 * vis[paint] + 0.4 * np.array([60, 200, 120])).astype(np.uint8)
    vis[gap] = (255, 210, 0)
    vis[spill] = (255, 40, 40)
    Image.fromarray(vis).save(png)
    return {"outline_px": area, "spill_pct": round(100 * spill.sum() / area, 2), "spill_depth_px": round(float(depth.max()), 1),
            "gap_pct": round(100 * gap.sum() / area, 2)}


def main() -> None:
    slug = sys.argv[1]
    out = ROOT / "work" / "edges" / slug
    out.mkdir(parents=True, exist_ok=True)
    if len(sys.argv) > 2:
        floors = [tuple(x.split("/")) for x in sys.argv[2:]]
    else:
        s = Studio()
        s.login()
        floors = sorted({(u["towerId"], str(u["floorNumber"])) for u in list_units(s, slug) if u.get("towerId")},
                        key=lambda x: (x[0], int(x[1])))
    res = {}
    with sync_playwright() as p:
        b = p.chromium.launch(channel="chrome")
        pg = b.new_page(viewport={"width": 1920, "height": 1080})
        for t, f in floors:
            on, off, n = shots(pg, slug, t, f, out)
            m = measure(on, off, out / f"{t}-{f}.png")
            m["outlines"] = n
            m["result"] = "FAIL" if not n or m["spill_pct"] > 0.5 or m["spill_depth_px"] > 6 else "OK"
            if not n:
                m["note"] = "no outlines on the page"
            res[f"{t}-{f}"] = m
            print(f"{t} floor {f}: spill {m['spill_pct']}% (deepest {m['spill_depth_px']} px), "
                  f"uncovered rim {m['gap_pct']}%  {m['result']}", flush=True)
        b.close()
    (out / "edges.json").write_text(json.dumps(res, indent=1))


if __name__ == "__main__":
    main()
