"""Save a finished, audited layout as a template, and start new projects from it.

  python engine/template.py save  <slug> "<name>"    saves into the configurator's template library
  python engine/template.py apply <slug> "<name>" [--publish]

Saved (templates/<name>.json): widget settings for every page (all copies Studio keeps), the
packed button rows (chrome anchors), the page-flow component placement, and the theme.
Left out: anything that belongs to one project: logo and picture links, asset ids, the project
name. Applying keeps the new project's own values for those.
Afterwards the per-project steps still run (arrows from that project's tower outlines, packing,
audit), because buildings differ. Backs the target up first.
"""
from __future__ import annotations

import copy
import json
import re
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from studio_client import Studio, log  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
TPL = ROOT / "templates"
SECTIONS = ["widgets", "widgetsByStepId", "pocketNavigation"]
PRIVATE_KEY = re.compile(r"url|logo|image|src|href|asset|icon(?!Size|Preset)|frames|lqip|video", re.I)
UUIDISH = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-|^https?://|tenants/", re.I)


def strip(obj, project_words: list[str], path="", removed=None):
    """Copy without project-specific values; records what was left out."""
    removed = [] if removed is None else removed
    if isinstance(obj, dict):
        out = {}
        for k, v in obj.items():
            p = f"{path}.{k}" if path else k
            if PRIVATE_KEY.search(k) and isinstance(v, (str, list)) and v:
                removed.append(p)
                continue
            out[k] = strip(v, project_words, p, removed)
        return out
    if isinstance(obj, list):
        return [strip(v, project_words, f"{path}[{i}]", removed) for i, v in enumerate(obj)]
    if isinstance(obj, str) and (UUIDISH.search(obj) or any(w and w.lower() in obj.lower() for w in project_words)):
        removed.append(path)
        return None
    return obj


def merge(tpl, own):
    """Template value wins, except where the template has a hole (None) -> keep the project's own."""
    if isinstance(tpl, dict) and isinstance(own, dict):
        out = copy.deepcopy(own)
        for k, v in tpl.items():
            out[k] = merge(v, own.get(k)) if k in own else v
        return out
    return own if tpl is None else copy.deepcopy(tpl)


def _s() -> Studio:
    s = Studio()
    s.login()
    return s


DESCRIBE = {"Convrse Compact (audited)": "Aerial -> Tower -> Floor -> Home. Compact top bar (logo + breadcrumbs), "
                                     "filters on the left, side arrows beside the building, floor rail on the right, "
                                     "Back centred at the bottom, compass above zoom. Audited at 4 screen sizes."}


def preview(slug: str, name: str) -> None:
    """Pictures of the template for the start question: the audit's laptop screenshots + one sheet."""
    from PIL import Image, ImageDraw
    shots = sorted((ROOT / "work" / "audit" / slug).glob("laptop_*.jpg"))
    if not shots:
        print("  (no audit screenshots yet; run engine/ui_audit.py on the source first for previews)")
        return
    pick = [x for x in shots if re.search(r"aerial|tower_A|floor_A-7|home_A", x.name)] or shots[:4]
    d = TPL / name
    d.mkdir(exist_ok=True)
    tiles = []
    for x in pick[:4]:
        im = Image.open(x).convert("RGB")
        im.thumbnail((768, 400))
        im.save(d / x.name, quality=80)
        tiles.append((x.stem.replace("laptop_", ""), im))
    W, H = 768, max(t.height for _, t in tiles)
    sheet = Image.new("RGB", (W * 2, (H + 28) * 2), "white")
    for i, (label, t) in enumerate(tiles):
        x0, y0 = (i % 2) * W, (i // 2) * (H + 28)
        ImageDraw.Draw(sheet).text((x0 + 8, y0 + 6), label, fill="black")
        sheet.paste(t, (x0, y0 + 28))
    sheet.save(d / "preview.jpg", quality=82)
    print(f"  preview: templates/{name}/preview.jpg")


def list_templates() -> list[dict]:
    return [{"name": f.stem, "description": json.loads(f.read_text(encoding="utf-8")).get("description", ""),
             "preview": str(TPL / f.stem / "preview.jpg")} for f in sorted(TPL.glob("*.json"))]


def save(slug: str, name: str) -> None:
    s = Studio()
    s.login()
    inv = s.inventory(slug)
    proj = s._call("GET", s.cfg(f"/projects/{slug}")) or {}
    words = [w for w in {slug.replace("-autotest", ""), (proj.get("project") or proj).get("name", "") if isinstance(proj, dict) else ""} if w and len(w) > 3]
    sc = inv["showcaseConfig"]
    removed: list[str] = []
    data = {
        "name": name, "from": slug, "saved": time.strftime("%Y-%m-%d %H:%M"),
        "showcase": {k: strip(sc.get(k), words, k, removed) for k in SECTIONS if sc.get(k) is not None},
        "inventoryTheme": strip(inv.get("inventoryTheme"), words, "inventoryTheme", removed),
        # The whole page flow (which pages, in which order, what is on each) and the build settings.
        "navigationFlow": strip(inv.get("navigationFlow"), words, "navigationFlow", removed),
        "settings": {k: inv.get(k) for k in ("inventoryPreset", "mappingType", "customPrimitives") if k in inv},
        "flow": {st.get("type") or st.get("id"): [
            {k: strip(c.get(k), words, k, removed) for k in ("type", "variant", "position", "props", "hidden") if k in c}
            for c in st.get("components", [])] for st in inv["navigationFlow"]["steps"]},
    }
    data["left_out"] = sorted(set(removed))
    data["description"] = DESCRIBE.get(name, f"Layout and flow saved from {slug}")
    TPL.mkdir(exist_ok=True)
    (TPL / f"{name}.json").write_text(json.dumps(data, indent=1), encoding="utf-8")
    preview(slug, name)
    log("template_saved", name=name, src=slug, left_out=len(data["left_out"]))
    print(f"Saved templates/{name}.json from {slug}; left out {len(data['left_out'])} project-specific values")


def apply(slug: str, name: str, publish: bool) -> None:
    t = json.loads((TPL / f"{name}.json").read_text(encoding="utf-8"))
    s = Studio()
    s.login()
    s.backup(slug)
    inv = s.inventory(slug)
    sc = inv["showcaseConfig"]
    sets = {k: merge(v, sc.get(k) or {}) for k, v in t["showcase"].items()}
    s.patch_showcase(slug, {"set": sets})
    if t.get("navigationFlow"):
        # Same pages in the same order as the template; the project's own values fill any holes.
        own = {st.get("id"): st for st in inv["navigationFlow"].get("steps", [])}
        flow = copy.deepcopy(t["navigationFlow"])
        flow["steps"] = [merge(st, own.get(st.get("id"), {})) for st in t["navigationFlow"]["steps"]]
        inv["navigationFlow"] = merge(flow, {k: v for k, v in inv["navigationFlow"].items() if k != "steps"})
        inv["navigationFlow"]["steps"] = flow["steps"]
    n = 0
    for st in inv["navigationFlow"]["steps"]:
        tcomps = t["flow"].get(st.get("type") or st.get("id"), [])
        for c in st.get("components", []):
            same = [x for x in tcomps if x.get("type") == c.get("type")]
            if same:
                for k in ("variant", "position", "props", "hidden"):
                    if k in same[0]:
                        c[k] = merge(same[0][k], c.get(k)) if isinstance(same[0][k], dict) else same[0][k]
                n += 1
    body = {"navigationFlow": inv["navigationFlow"], **(t.get("settings") or {})}
    if t.get("inventoryTheme"):
        body["inventoryTheme"] = merge(t["inventoryTheme"], inv.get("inventoryTheme") or {})
    s._call("PUT", s.cfg(f"/projects/{slug}/inventory"), body)
    log("template_applied", name=name, slug=slug, components=n)
    print(f"Applied template {name} to {slug}: {', '.join(sets)} + {n} page-flow components")
    if publish:
        r = s.relaunch(slug, f"Autopilot: layout from template {name}")
        print("publish:", {k: r.get(k) for k in ("version", "skipped") if k in r})


# ── The configurator's own template library (Studio: "Choose a flow template") ──────────────
# Its save/apply (flow-templates.service.ts) copies navigationFlow, widgets, polygonLabels and the
# hover cards, but NOT widgetsByStepId (read by the Floor and Home pages) and NOT pocketNavigation
# (packed button rows). Those two are exactly what broke Avinash Kota, so the engine keeps them in
# templates/<name>.json next to the library entry and puts them back after every apply.

def library(s: Studio) -> list[dict]:
    r = s._call("GET", s.cfg("/flow-templates"))
    return r.get("templates", r) if isinstance(r, dict) else r


def save_library(slug: str, name: str, description: str) -> None:
    save(slug, name)                                            # engine file: the two missing parts + preview
    s = Studio()
    s.login()
    tid = next((t.get("_id") or t.get("id") for t in library(s) if t.get("name") == name), None)
    if tid:
        print(f"Library already has '{name}' ({tid}); kept it (the engine never deletes). Use a new name for a new version.")
    else:
        r = s._call("POST", s.cfg("/flow-templates"), {"name": name, "description": description, "icon": "📐",
                                                       "summary": "Aerial → Tower → Floor → Unit", "sourceSlug": slug})
        tid = (r.get("template") or r).get("_id") or (r.get("template") or r).get("id")
        print(f"Saved '{name}' in the configurator's template library ({tid})")
    f = TPL / f"{name}.json"
    data = json.loads(f.read_text(encoding="utf-8"))
    data["library_id"] = tid
    f.write_text(json.dumps(data, indent=1), encoding="utf-8")
    log("template_library_saved", name=name, id=tid)


def apply_library(slug: str, name: str, publish: bool) -> None:
    import fixes
    side = TPL / f"{name}.json"                                  # only for templates saved by the engine
    t = json.loads(side.read_text(encoding="utf-8")) if side.exists() else {"showcase": {}}
    s = Studio()
    s.login()
    s.backup(slug)
    tid = t.get("library_id") or next((x.get("_id") for x in library(s) if x.get("name") == name), None)
    if not tid:
        raise SystemExit(f"'{name}' is not in the configurator's template library")
    s._call("POST", s.cfg(f"/projects/{slug}/apply-flow-template/{tid}"))
    inv = s.inventory(slug)
    sc = inv["showcaseConfig"]
    extra = {k: merge(t["showcase"][k], sc.get(k) or {}) for k in ("widgetsByStepId", "pocketNavigation") if k in t["showcase"]}
    sc.update(extra)
    changes = fixes.sync_step_copies(sc)                        # widgets -> the Floor/Home page copy
    extra["widgetsByStepId"] = sc["widgetsByStepId"]
    s.patch_showcase(slug, {"set": extra})
    log("template_library_applied", name=name, slug=slug, synced=len(changes))
    print(f"Applied library template '{name}' to {slug} + button rows and page copies ({len(changes)} synced)")
    if publish:
        r = s.relaunch(slug, f"Autopilot: layout from template {name}")
        print("publish:", {k: r.get(k) for k in ("version", "skipped") if k in r})


if __name__ == "__main__":
    cmd, slug, name = sys.argv[1], sys.argv[2], sys.argv[3]
    if cmd == "save":
        save_library(slug, name, DESCRIBE.get(name, ""))
    elif cmd == "list":
        for t in library(_s()):
            print(f"- {t.get('name')}  (from {t.get('sourceSlug')})")
    else:
        apply_library(slug, name, "--publish" in sys.argv)
