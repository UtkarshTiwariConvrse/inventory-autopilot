"""Layout planner: places widgets against the project's own pictures, not template defaults.

Reads the configurator inventory (towers, floor outlines) and works out positions on the
1920x1080 design frame that Studio uses. Writes:
  - plan.json      : the widget changes (x, y as fractions; props), with the reason for each
  - preview_<T>.png: the tower render with the planned widget boxes drawn on it

Nothing is sent to the configurator here. Applying is a separate, checked step.

Usage: python layout_planner.py <inventory.json> <out_dir>
"""
from __future__ import annotations

import io
import json
import sys
import urllib.request
from pathlib import Path

from PIL import Image, ImageDraw

FRAME_W, FRAME_H = 1920, 1080
EDGE = 24            # px margin from screen edges (design frame)
CLEAR = 32           # px gap between the building and an arrow
ARROW = 48           # side-arrow button size (runtime CSS: .inv-rotation-side height 48)


def outline_box(tower: dict) -> tuple[float, float, float, float] | None:
    """Union box of every floor outline, over every rotation frame of one tower."""
    xs, ys = [], []
    for fp in tower.get("floorPolygons") or []:
        for pt in (fp.get("polygon") or {}).get("points", "").split():
            x, y = map(float, pt.split(","))
            xs.append(x)
            ys.append(y)
    if not xs:
        return None
    return min(xs), min(ys), max(xs), max(ys)


def plan_side_arrows(boxes: dict[str, tuple]) -> dict:
    """One arrow pair for the tower page, outside the widest building, at mid-height."""
    left = min(b[0] for b in boxes.values())
    right = max(b[2] for b in boxes.values())
    top = min(b[1] for b in boxes.values())
    bottom = max(b[3] for b in boxes.values())

    x_px = max(EDGE, left - CLEAR - ARROW)
    right_end = min(FRAME_W - EDGE, right + CLEAR + ARROW)
    gap = round(right_end - x_px)
    y_px = (top + bottom) / 2 - ARROW / 2
    return {
        "widget": "rotationControl",
        "x": round(x_px / FRAME_W, 4),
        "y": round(y_px / FRAME_H, 4),
        "props": {"gap": gap},
        "box_px": [x_px, y_px, x_px + gap, y_px + ARROW],
        "why": (f"buildings span x {left:.0f}-{right:.0f}px; arrows sit {CLEAR}px outside them "
                f"at mid-height {((top + bottom) / 2):.0f}px"),
    }


def check(plan: dict, boxes: dict[str, tuple]) -> list[str]:
    """Fail if an arrow button touches any building or leaves the screen."""
    x0, y0, x1, y1 = plan["box_px"]
    buttons = [(x0, y0, x0 + ARROW, y1), (x1 - ARROW, y0, x1, y1)]
    problems = []
    for tid, (bx0, by0, bx1, by1) in boxes.items():
        for i, (ax0, ay0, ax1, ay1) in enumerate(buttons):
            if ax0 < bx1 and bx0 < ax1 and ay0 < by1 and by0 < ay1:
                problems.append(f"{'left' if i == 0 else 'right'} arrow covers tower {tid}")
    if x0 < EDGE or x1 > FRAME_W - EDGE:
        problems.append("arrows run off the screen edge")
    return problems


def preview(tower: dict, box: tuple, plan: dict, out: Path) -> None:
    url = (tower.get("imageFrames") or [None])[0]
    if not url:
        return
    with urllib.request.urlopen(url, timeout=60) as r:
        img = Image.open(io.BytesIO(r.read())).convert("RGB").resize((FRAME_W, FRAME_H))
    d = ImageDraw.Draw(img)
    d.rectangle(box, outline=(255, 200, 0), width=3)                       # building
    x0, y0, x1, y1 = plan["box_px"]
    for ax in (x0, x1 - ARROW):                                            # arrow buttons
        d.ellipse([ax, y0, ax + ARROW, y1], outline=(0, 220, 120), width=5)
    img.save(out)


def main() -> None:
    inv = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))
    out_dir = Path(sys.argv[2])
    out_dir.mkdir(parents=True, exist_ok=True)

    boxes = {t["id"]: b for t in inv.get("towers", []) if (b := outline_box(t))}
    arrows = plan_side_arrows(boxes)
    problems = check(arrows, boxes)

    old = ((inv.get("showcaseConfig") or {}).get("widgets") or {}).get("tower", {}).get("rotationControl", {})
    plan = {
        "project": inv.get("slug"),
        "tower_boxes_px": boxes,
        "changes": [{**arrows, "was": {"x": old.get("x"), "y": old.get("y"), "props": old.get("props")}}],
        "check": problems or ["PASS: no arrow touches a building, all inside the screen"],
    }
    (out_dir / "plan.json").write_text(json.dumps(plan, indent=2), encoding="utf-8")
    for t in inv.get("towers", []):
        if t["id"] in boxes:
            preview(t, boxes[t["id"]], arrows, out_dir / f"preview_{t['id']}.png")
    print(json.dumps({k: plan[k] for k in ("changes", "check")}, indent=2))


if __name__ == "__main__":
    main()
