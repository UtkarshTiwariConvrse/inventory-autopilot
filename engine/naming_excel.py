"""Give the Figma name check back as an Excel a designer/QA can follow row by row.

Sheet "Homes"   : one row per home from the developer's Excel, with the Figma names it needs
                  (floor-plan frame, outline inside it, tower outline, home picture) and whether
                  Figma has them right, needs a rename, or is missing.
Sheet "Rename"  : every frame/outline: Now -> Should be.
Sheet "Problems": what must be added or checked in Figma.
Sheet "How to name": the naming rules.

Usage: python engine/naming_excel.py <slug> <figma export json>
"""
from __future__ import annotations

import csv
import json
import re
import sys
from collections import defaultdict
from pathlib import Path

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill

sys.path.insert(0, str(Path(__file__).parent))
import figma_names as fn  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
GREEN, AMBER, RED = (PatternFill("solid", fgColor=c) for c in ("D9F2D9", "FFF1C9", "F8D7D7"))
HEAD = PatternFill("solid", fgColor="1F2A44")


def _sheet(wb, title, header, rows, widths):
    ws = wb.create_sheet(title)
    ws.append(header)
    for c in ws[1]:
        c.font, c.fill = Font(bold=True, color="FFFFFF"), HEAD
    for r in rows:
        ws.append(r)
    for i, w in enumerate(widths, 1):
        ws.column_dimensions[chr(64 + i)].width = w
    ws.freeze_panes = "A2"
    for row in ws.iter_rows(min_row=2):
        for c in row:
            c.alignment = Alignment(vertical="top", wrap_text=True)
    return ws


def main() -> None:
    slug, export = sys.argv[1], Path(sys.argv[2])
    d = ROOT / "work" / "intake" / slug
    units = list(csv.DictReader((d / "units.csv").open(encoding="utf-8")))
    alias = {}
    if (d / "files.json").exists():
        for t in json.loads((d / "files.json").read_text(encoding="utf-8")).get("tower_match", []):
            alias[re.sub(r"\W", "", t["file_label"]).upper()] = t["excel_tower"]
    frames = fn.load_frames(export)
    renames, problems = fn.check(units, frames, alias)
    ren_by_shape = {(r["frame"], r["shape"]): r for r in renames}

    floors = defaultdict(set)
    for u in units:
        floors[u["tower"]].add(int(u["floor"]))
    top = {t: max(f) for t, f in floors.items()}
    plans = defaultdict(list)          # (tower, floor, level) -> (frame, parsed)
    views = defaultdict(list)          # tower -> frames
    homes = {}                         # unit id -> frame
    for fr in frames:
        p = fn.parse(fr["name"], alias, top)
        if not p["tower"]:
            continue
        if p["kind"] == "floor_plan":
            for f in p["floors"]:
                plans[(p["tower"], f, p["level"])].append((fr, p))
        elif p["kind"] == "tower_view":
            views[p["tower"]].append((fr, p))
        elif p["kind"] == "home":
            homes[f"{p['tower']}-{p['unit']}"] = fr
        elif p["kind"] == "home_group":
            for f in p["floors"]:
                homes[f"{p['tower']}-{f * 100 + p['pos']}"] = fr

    def frame_cell(fr, p):
        now, good = fr["name"], fn.canonical(p)
        return (good, "OK") if now == good else (good, f"Rename '{now}'")

    rows, fills = [], []
    for u in units:
        t, f, pos = u["tower"], int(u["floor"]), int(u["unit_number"]) % 100
        lvl = "lower" if u.get("isPenthouse") == "true" else ""
        hit = plans.get((t, f, lvl)) or plans.get((t, f, ""))
        if hit:
            fr, p = hit[0]
            plan_name, plan_state = frame_cell(fr, p)
            shape = next((s for s in fr["shapes"] if re.fullmatch(rf"(?:unit|flat)?[\s_-]*0*{pos}", s["name"].strip(), re.I)), None)
            if shape is None:
                out_name, out_state = str(pos), "Missing: draw it"
            else:
                r = ren_by_shape.get((fr["id"], shape["id"]))
                out_name, out_state = str(pos), (f"Rename '{r['old']}'" if r else "OK")
        else:
            plan_name, plan_state = f"{t} Floor {f}" + (" Lower" if lvl else ""), "Missing: add this frame"
            out_name, out_state = str(pos), "Missing"
        view_state = "OK"
        if not views.get(t):
            view_state = f"Missing: add frame 'Tower {t} 1'"
        else:
            fr, _ = views[t][0]
            has = [s for s in fr["shapes"] if re.match(rf"\s*(?:floor|flr|f)?[\s_-]*{f}(?!\d)", s["name"], re.I)]
            if not has:
                view_state = f"Missing: outline floor {f}"
            elif any((fr["id"], s["id"]) in ren_by_shape for s in has):
                view_state = "Rename: " + ", ".join(f"'{s['name']}' -> '{ren_by_shape[(fr['id'], s['id'])]['new']}'"
                                                    for s in has if (fr["id"], s["id"]) in ren_by_shape)
        iso = homes.get(u["id"])
        iso_name = u["id"]
        iso_state = "OK" if iso and iso["name"] == u["id"] else (f"Rename '{iso['name']}'" if iso else "Not in Figma yet")
        row = [u["id"], t, f, u["unit_number"], u["type"], plan_name, plan_state, out_name, out_state,
               view_state, iso_name, iso_state]
        rows.append(row)
        bad = [s for s in (plan_state, out_state, view_state) if s != "OK"]
        fills.append(RED if any(s.startswith("Missing") for s in bad) else AMBER if bad else GREEN)

    wb = Workbook()
    wb.remove(wb.active)
    ws = _sheet(wb, "Homes", ["Home (Excel)", "Tower", "Floor", "Flat no.", "Type", "Floor-plan frame should be",
                              "Frame in Figma", "Outline name in that frame", "Outline in Figma",
                              "Tower outline (floor)", "Home picture (ISO) name", "ISO in Figma"],
                rows, [12, 7, 7, 9, 9, 24, 34, 12, 22, 34, 14, 22])
    for i, fill in enumerate(fills, 2):
        for c in ws[i]:
            c.fill = fill
    frames_r = [r for r in renames if not r["shape"]]
    shapes_r = [r for r in renames if r["shape"]]
    _sheet(wb, "Rename", ["What", "In frame", "Now", "Should be"],
           [["Frame", "", r["old"], r["new"]] for r in frames_r] +
           [["Outline", r.get("in", ""), r["old"], r["new"]] for r in shapes_r], [10, 26, 46, 26])
    # Suggested names for the home pictures (ISOs) the developer shared, from the file checker's sort.
    iso_rows = []
    if (d / "files.json").exists():
        unit_ids = {u["id"] for u in units}
        for f in json.loads((d / "files.json").read_text(encoding="utf-8"))["files"]:
            if f["role"] != "home_render" or not f["tower"] or not f["floors"]:
                continue
            lvl = f" {f['level'].title()}" if f["level"] and f["floors"] == [top.get(f["tower"])] else ""
            homes = [f"{f['tower']}-{fl * 100 + f['flat']}" for fl in f["floors"]]
            real = [h for h in homes if h in unit_ids]
            name = f"{f['tower']} Floor {fn._compact(f['floors'])}{lvl} Unit {f['flat']}"
            state = "Copy of another picture, not needed" if f.get("duplicate_of") else \
                    "OK" if real else "No such home in the Excel"
            iso_rows.append([Path(f["path"]).name, name, ", ".join(real) or ", ".join(homes), state])
        iso_rows.sort(key=lambda r: r[1])
    _sheet(wb, "ISO names (suggested)", ["Picture now", "Suggested name", "Used for homes", "Check"],
           iso_rows, [58, 30, 46, 30])
    # Homes still waiting for their picture, and the name the picture should have.
    miss_rows = []
    cov_path = d / "coverage.json"
    if cov_path.exists():
        cov = json.loads(cov_path.read_text(encoding="utf-8"))
        by_id = {u["id"]: u for u in units}
        groups = {}                                   # floors sharing one picture, from the files we did get
        if (d / "files.json").exists():
            for f in json.loads((d / "files.json").read_text(encoding="utf-8"))["files"]:
                if f["role"] == "home_render" and f["tower"] and f["floors"]:
                    for fl in f["floors"]:
                        groups.setdefault((f["tower"], fl), f["floors"])
        for level, ids in (("", cov.get("homes_without_render", [])), ("Upper", cov.get("upper_levels_without_render", []))):
            for hid in ids:
                u = by_id.get(hid)
                if not u:
                    miss_rows.append([hid, "", "", "Not in the Excel (row is empty)", ""])
                    continue
                t, fl, pos = u["tower"], int(u["floor"]), int(u["unit_number"]) % 100
                floors = groups.get((t, fl), [fl])
                lvl = f" {level}" if level else (" Lower" if u.get("isPenthouse") == "true" else "")
                name = f"{t} Floor {fn._compact(floors)}{lvl} Unit {pos}"
                also = [f"{t}-{x * 100 + pos}" for x in floors if f"{t}-{x * 100 + pos}" in by_id]
                miss_rows.append([hid, u["type"], f"{level or 'Home'} picture", name, ", ".join(also)])
    _sheet(wb, "Missing pictures", ["Home", "Type", "What is missing", "Send a picture named", "Same picture covers"],
           miss_rows, [10, 9, 16, 30, 40])
    _sheet(wb, "Problems", ["#", "Fix in Figma"], [[i + 1, p] for i, p in enumerate(problems)], [5, 110])
    _sheet(wb, "How to name", ["What", "Frame name", "Outlines inside"], [
        ["Whole site", "Aerial 1, Aerial 2", "Tower letter: A, B"],
        ["One tower from outside", "Tower A Front, Tower A Back", "Floor number: 5. One floor in pieces: 5-1, 5-2. Penthouse top: 12 Upper"],
        ["Floor plan", "A Floor 2,5,8,11 or a range A Floor 2-11 (all floors that share it). Penthouse: A Floor 12 Lower / A Floor 12 Upper",
         "Flat position: 2 (on floor 5 that is A-502)"],
        ["One home picture (ISO)", "A-502 exactly as in the Excel, or A Floor 2,5,8,11 Unit 2 if shared", "none"],
    ], [24, 60, 60])

    ok = sum(1 for f in fills if f is GREEN)
    out = d / f"Figma_Naming_Check_{slug}.xlsx"
    wb.save(out)
    print(f"{len(units)} homes: {ok} all right, {fills.count(AMBER)} need renames, {fills.count(RED)} have something missing")
    print(f"{len(frames_r)} frames + {len(shapes_r)} outlines to rename, {len(problems)} problems")
    print(f"Wrote {out}")


if __name__ == "__main__":
    main()
