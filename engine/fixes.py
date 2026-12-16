"""Engine fixes applied through the API (never by clicking).

sync_step_copies : make the per-step widget copy (widgetsByStepId) agree with the page copy
                   (widgets) on variant / position / style, for the steps whose page reads
                   the per-step copy (floor, unit). Root cause of the Floor title-bar bug.
apply_arrows     : write the layout planner's arrow plan into all three places Studio keeps it
                   (widgets, widgetsByStepId, navigationFlow) so a later Studio save can't revert it.

Usage: python fixes.py <slug> <plan.json> [--publish]
Always backs the project up first. Staging only (see studio_client).
"""
from __future__ import annotations

import copy
from collections import defaultdict
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from studio_client import Studio, log  # noqa: E402

STEP_COPY_PAGES = ("floor", "unit")           # pages that read widgetsByStepId (Floor.tsx, Unit.tsx)
SYNC_FIELDS = ("variant", "x", "y", "pos", "styleOverrides", "visible")


def sync_step_copies(sc: dict) -> list[str]:
    changes = []
    widgets = sc.get("widgets", {})
    by_step = sc.setdefault("widgetsByStepId", {})
    # The tower page renders the title bar correctly: use its style as the one source.
    good_nav = copy.deepcopy(widgets.get("tower", {}).get("projectCard", {}))
    for page in STEP_COPY_PAGES:
        page_w = widgets.get(page, {})
        if "projectCard" in page_w and good_nav:
            # undo the 1px Up/collapse workaround: same title bar as the tower page
            page_w["projectCard"]["styleOverrides"] = copy.deepcopy(good_nav.get("styleOverrides"))
            props = page_w["projectCard"].setdefault("props", {})
            props["styleOverrides"] = copy.deepcopy(good_nav.get("styleOverrides"))
            changes.append(f"{page}.projectCard: title-bar style copied from tower page")
        step = by_step.setdefault(page, {})
        for key, w in page_w.items():
            if key in ("byTowerId", "byFloorTypeId") or not isinstance(w, dict):
                continue
            s = step.setdefault(key, {})
            for f in SYNC_FIELDS:
                if f in w and s.get(f) != w[f]:
                    s[f] = copy.deepcopy(w[f])
                    changes.append(f"{page}.{key}.{f} -> {str(w[f])[:40]}")
            if "props" in w:
                s["props"] = {**(s.get("props") or {}), **copy.deepcopy(w["props"])}
    return changes


def apply_arrows(inv: dict, plan: dict) -> list[str]:
    ch = next(c for c in plan["changes"] if c["widget"] == "rotationControl")
    x100, y100 = round(ch["x"] * 100, 2), round(ch["y"] * 100, 2)
    sc = inv["showcaseConfig"]
    for bucket in (sc["widgets"].get("tower", {}), sc.get("widgetsByStepId", {}).get("tower", {})):
        rc = bucket.setdefault("rotationControl", {"visible": True, "type": "rotation-control", "variant": "sideArrows"})
        rc.update({"x": x100, "y": y100, "pos": {"x": x100, "y": y100}})
        rc["props"] = {**(rc.get("props") or {}), **ch["props"]}
    for step in inv["navigationFlow"]["steps"]:
        for c in step.get("components", []):
            if c.get("type") == "rotation-control":
                c["position"] = {"x": ch["x"], "y": ch["y"]}
                c["props"] = {**(c.get("props") or {}), **ch["props"]}
    return [f"tower.rotationControl -> x {x100}% y {y100}% gap {ch['props']['gap']}"]


ANCHOR_GAP = 16  # px between packed buttons (the template's own spacing: 24 + 42 + 16 = 82)


def _visible(sc: dict, page: str, key: str) -> bool:
    for bucket in (sc.get("widgetsByStepId", {}).get(page, {}), sc.get("widgets", {}).get(page, {})):
        w = bucket.get(key)
        if isinstance(w, dict) and "visible" in w:
            return w["visible"] is not False
    return False


# Where a widget that has no snap rule belongs in the compact layout (px from that corner).
HOME_SLOTS = {
    "disclaimer": {"anchor": "top-right", "x": 999, "y": 31, "width": 28},  # y 31 = centred on 42 px buttons   # joins the button row (packed); 28 px icon
    # The floor mini-map keeps its own % place: snapping it to a corner cut it off (tested 2026-12-16).
    "unitFloorContextMap": None,
}


def anchor_loose_widgets(sc: dict) -> list[str]:
    """Give visible widgets without a snap rule a fixed home, so they stop floating at a % spot
    that lands behind other panels on some screen sizes."""
    pres = ((sc.get("pocketNavigation") or {}).get("presentation") or {})
    if pres.get("chromeLayout") != "compact":
        return []
    anchors = pres.setdefault("chromeAnchors", {})
    changes = []
    for page in ("aerial", "tower", "floor", "unit"):
        rules = anchors.setdefault(page, {})
        for key, slot in HOME_SLOTS.items():
            if slot is None:
                if rules.pop(key, None) is not None:
                    changes.append(f"{page}.{key}: snap rule removed")
                continue
            if key in rules and rules[key].get("anchor") == slot["anchor"] and                     (rules[key].get("width"), rules[key].get("y")) != (slot["width"], slot["y"]):
                rules[key].update(width=slot["width"], y=slot["y"])
                changes.append(f"{page}.{key}: size/row -> {slot['width']} px, y {slot['y']}")
            if key not in rules and _visible(sc, page, key):
                rules[key] = dict(slot)
                changes.append(f"{page}.{key}: snapped to {slot['anchor']}")
    return changes


def pack_chrome_anchors(sc: dict) -> list[str]:
    """Close holes in packed button rows (compact chrome layout).

    Each row (same anchor corner, same y) is repacked from the corner using only the buttons
    that are visible on that page. A hidden button (e.g. the 2D/3D switch on a project with no
    2D plans) then no longer leaves an empty slot between its neighbours."""
    anchors = (((sc.get("pocketNavigation") or {}).get("presentation") or {}).get("chromeAnchors")) or {}
    changes = []
    for page, rules in anchors.items():
        rows = defaultdict(list)
        for key, r in rules.items():
            if r.get("anchor") in ("top-right", "top-left") and isinstance(r.get("width"), (int, float)) \
                    and r.get("width", 0) <= 60 and _visible(sc, page, key):
                rows[(r["anchor"], int(r.get("y", 0)) // 20)].append(key)   # same row within ~20 px
        for (anchor, _y), keys in rows.items():
            keys.sort(key=lambda k: rules[k]["x"])
            x = rules[keys[0]]["x"]
            for k in keys:
                if rules[k]["x"] != x:
                    changes.append(f"{page}.{k}: {anchor} x {rules[k]['x']} -> {x}")
                    rules[k]["x"] = x
                x += rules[k]["width"] + ANCHOR_GAP
    return changes


def main() -> None:
    slug, plan_path = sys.argv[1], sys.argv[2]
    publish = "--publish" in sys.argv
    s = Studio()
    s.login()
    s.backup(slug)
    inv = s.inventory(slug)
    sc = inv["showcaseConfig"]

    changes = sync_step_copies(sc) + apply_arrows(inv, json.loads(Path(plan_path).read_text())) + anchor_loose_widgets(sc) + pack_chrome_anchors(sc)
    sections = {"widgets": sc["widgets"], "widgetsByStepId": sc["widgetsByStepId"]}
    if sc.get("pocketNavigation"):
        sections["pocketNavigation"] = sc["pocketNavigation"]
    s.patch_showcase(slug, {"set": sections})
    s._call("PUT", s.cfg(f"/projects/{slug}/inventory"), {"navigationFlow": inv["navigationFlow"]})
    log("fixes_applied", slug=slug, count=len(changes))
    print(f"{len(changes)} changes:")
    for c in changes:
        print("  -", c)
    if publish:
        r = s.relaunch(slug, "Autopilot: widget copies synced, arrows from tower outlines, button rows packed")
        log("published", slug=slug, result=str(r)[:120])
        print("publish:", {k: r.get(k) for k in ("version", "publishedVersion", "skipped") if k in r})


if __name__ == "__main__":
    main()


def set_widget(inv: dict, page: str, key: str, ctype: str, **fields) -> str:
    """Change one widget on one page in all three copies (widgets, widgetsByStepId, navigationFlow)."""
    sc = inv["showcaseConfig"]
    for bucket in (sc["widgets"].setdefault(page, {}), sc.setdefault("widgetsByStepId", {}).setdefault(page, {})):
        w = bucket.setdefault(key, {"type": ctype})
        if "x" in fields or "y" in fields:
            w.setdefault("pos", {})
        for f, v in fields.items():
            w[f] = v
            if f in ("x", "y"):
                w["pos"][f] = v
    for step in inv["navigationFlow"]["steps"]:
        if step.get("id") != page and step.get("type") != page:
            continue
        for c in step.get("components", []):
            if c.get("type") in (ctype, "unit-status-legend" if ctype == "unit-legend" else ctype):
                if "visible" in fields:
                    c["hidden"] = not fields["visible"]
                if "x" in fields or "y" in fields:
                    pos = c.setdefault("position", {})
                    if "x" in fields: pos["x"] = fields["x"] / 100
                    if "y" in fields: pos["y"] = fields["y"] / 100
    return f"{page}.{key} -> {fields}"
