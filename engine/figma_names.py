"""Check Figma frame and outline names against the Excel and say what each should be called.

Naming standard (same words QA sees in the report):
  Frames
    Aerial 1, Aerial 2 ...                 whole-site pictures
    Tower A Front, Tower A Back           one tower from outside
    A Floor 2,5,8,11 / A Floor 2-11       floor plan shared by these floors (ranges allowed)
    A Floor 12 Lower / A Floor 12 Upper    2-level (penthouse) floors
    A-502                                  one home picture (ISO), exactly as in the Excel
    A Floor 2,5,8,11 Unit 2                one home picture shared by these floors
  Outlines inside a frame
    Aerial  -> tower name   (A, B)
    Tower   -> floor number (1, 2 ... 12); a floor drawn in pieces: 5-1, 5-2; penthouse top: 12 Upper
    Floor   -> flat position on the floor (1, 2 ... 6), so 2 on floor 5 = A-502

Usage: python engine/figma_names.py <slug> <figma export json>
Reads work/intake/<slug>/units.csv and files.json (tower match); writes naming_report.md and renames.json there.
"""
from __future__ import annotations

import csv
import json
import re
import sys
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def load_frames(path: Path) -> list[dict]:
    """Accepts the engine's Figma export ({id: {figmaName, shapes:[{name, figmaId}]}}) or a REST-style list."""
    d = json.loads(path.read_text(encoding="utf-8"))
    if isinstance(d, list):
        return d
    return [{"id": k, "name": v.get("figmaName", v.get("name", "")),
             "shapes": [{"id": s.get("figmaId", ""), "name": s["name"]} for s in v.get("shapes", [])]}
            for k, v in d.items() if isinstance(v, dict)]


def _floors(text: str) -> list[int]:
    """'Typical_2,5,8,11' -> [2,5,8,11]; 'Floor 2-11' -> 2..11; 'Floor 1,3-7,12' -> mixed."""
    m = re.search(r"(?:typical|floor|flr)[ _]*((?:\d+(?:\s*-\s*\d+)?\s*,\s*)*\d+(?:\s*-\s*\d+)?)", text, re.I)
    if not m:
        return []
    out = []
    for part in m.group(1).split(","):
        a, _, b = part.strip().partition("-")
        out += list(range(int(a), int(b) + 1)) if b else [int(a)]
    return out


def parse(name: str, tower_alias: dict[str, str], top: dict[str, int]) -> dict:
    """Read what a frame is from a messy name. Returns kind, tower, floors, level, unit, pos, index."""
    raw = name.strip()
    t = re.sub(r"\s+\d+$", "", raw)                       # Figma's trailing " 1" copy counter
    t = re.sub(r"\s*\(\d\)", "", t)                       # "(1)" duplicates
    low = t.lower().replace("areal", "aerial").replace("ariel", "aerial")
    out = {"kind": "unknown", "tower": "", "floors": [], "level": "", "unit": "", "pos": 0, "index": 0}
    if m := re.fullmatch(r"\s*([A-Z])\s*-\s*(\d{3,4})\s*(?:-\s*(upper|lower))?\s*", raw, re.I):
        return {**out, "kind": "home", "tower": m.group(1).upper(), "unit": m.group(2), "level": (m.group(3) or "").lower()}
    if "aerial" in low:
        n = re.findall(r"\d+", low)
        return {**out, "kind": "aerial", "index": int(n[0]) if n else 0}
    label = ""
    if m := re.search(r"(?:twr|tower|block|blk)[\s_-]*([A-Z](?:\s*&\s*[A-Z])?)(?![a-z])", t, re.I):
        label = re.sub(r"\s", "", m.group(1)).upper()
    elif m := re.match(r"\s*([A-Z])\s+(?:floor|flr)", t, re.I):
        label = m.group(1).upper()
    key = re.sub(r"\W", "", label)
    out["tower"] = tower_alias.get(key, label if label in top else "")
    out["label"] = label
    level = "upper" if re.search(r"upper", low) else "lower" if re.search(r"lower|pnt house|pent ?house", low) else ""
    is_plan = re.search(r"plan|cluster|typical|floor|flr|pent ?house|pnt house", low)
    if m := re.search(r"(?:unit|flat)[\s_-]*(\d+)", low):
        out.update(kind="home_group", pos=int(m.group(1)))
    elif is_plan:
        out["kind"] = "floor_plan"
    elif label:
        side = re.search(r"\b(front|back|left|right)\b", low)
        n = re.findall(r"(?:_|\s)(\d+)\s*$", t)
        out.update(kind="tower_view", side=side.group(1).title() if side else "", index=int(n[-1]) if n else 0)
    out["floors"] = _floors(t)
    if not out["floors"] and level and out["tower"] in top:
        out["floors"] = [top[out["tower"]]]
    out["level"] = level if out["floors"] and out["tower"] in top and out["floors"] == [top[out["tower"]]] and level else ""
    if out["kind"] == "floor_plan" and re.search(r"pent ?house|pnt house", low) and not out["level"]:
        out["level"] = "lower"
    return out


def canonical(p: dict) -> str:
    fl = ",".join(map(str, p["floors"]))
    lvl = f" {p['level'].title()}" if p["level"] else ""
    return {
        "aerial": f"Aerial {p['index'] or 1}",
        "tower_view": f"Tower {p['tower']} {p.get('side') or {1: 'Front', 2: 'Back'}.get(p['index'], p['index'] or 'Front')}",
        "floor_plan": f"{p['tower']} Floor {fl}{lvl}",
        "home_group": f"{p['tower']} Floor {fl}{lvl} Unit {p['pos']}",
        "home": f"{p['tower']}-{p['unit']}" + (f"-{p['level'].title()}" if p["level"] else ""),
    }.get(p["kind"], "")


def check(units: list[dict], frames: list[dict], tower_alias: dict[str, str]) -> tuple[list[dict], list[str]]:
    towers = sorted({u["tower"] for u in units})
    floors = defaultdict(set)
    pos = defaultdict(set)                                    # (tower, floor) -> flat positions
    for u in units:
        f = int(u["floor"])
        floors[u["tower"]].add(f)
        pos[(u["tower"], f)].add(int(u["unit_number"]) % 100)
    top = {t: max(f) for t, f in floors.items()}
    renames, problems = [], []
    plan_cover = defaultdict(set)                             # (tower, level) -> floors with a plan
    views = defaultdict(int)
    aerials = 0
    seen_names = defaultdict(list)

    for fr in frames:
        p = parse(fr["name"], tower_alias, top)
        if p["kind"] == "unknown":
            problems.append(f"Frame '{fr['name']}': can't tell what it is. Name it like 'Aerial 1', 'Tower A 1', "
                            f"'A Floor 2,5,8,11' or 'A-502'.")
            continue
        if p["kind"] != "aerial" and not p["tower"]:
            if p.get("label"):
                continue                                      # tower not in the sheet (asked once in intake)
            problems.append(f"Frame '{fr['name']}': which tower? Start the name with the tower, e.g. 'Tower A 1'.")
            continue
        good = canonical(p)
        seen_names[good].append(fr["name"])
        if good and good != fr["name"]:
            renames.append({"frame": fr["id"], "shape": "", "old": fr["name"], "new": good})
        if p["kind"] == "aerial":
            aerials += 1
            want = set(towers)
            for s in fr["shapes"]:
                n = s["name"].strip()
                if n.upper() in want:
                    if n != n.upper():
                        renames.append({"frame": fr["id"], "shape": s["id"], "old": n, "new": n.upper(), "in": good})
                elif n.upper() in tower_alias.values() or n.upper() in tower_alias:
                    pass
                else:
                    problems.append(f"{good}: outline '{n}' is not a tower in the sheet ({', '.join(towers)}). "
                                    f"Name each tower outline with its tower letter.")
        elif p["kind"] == "tower_view":
            views[p["tower"]] += 1
            got = defaultdict(list)
            for s in fr["shapes"]:
                m = re.match(r"\s*(?:floor|flr|f)?[\s_-]*(\d+)", s["name"], re.I)
                if not m:
                    problems.append(f"{good}: outline '{s['name']}' has no floor number. Name it with its floor, e.g. '5'.")
                    continue
                got[int(m.group(1))].append(s)
            t_has_upper = any(u.get("isPenthouse") == "true" and u["tower"] == p["tower"] for u in units)
            for f, shapes in sorted(got.items()):
                if f not in floors[p["tower"]]:
                    if f == top[p["tower"]] + 1 and t_has_upper:
                        label = f"{top[p['tower']]} Upper"
                        problems.append(f"{good}: floor {f} is not in the sheet; it looks like the penthouse upper level, "
                                        f"so it is renamed '{label}'. Check this.")
                    else:
                        problems.append(f"{good}: outline for floor {f}, but tower {p['tower']} has floors "
                                        f"{min(floors[p['tower']])}-{top[p['tower']]} in the sheet.")
                        continue
                else:
                    label = str(f)
                many = len(shapes) > 1                            # one floor drawn in several pieces
                for i, sh in enumerate(sorted(shapes, key=lambda x: x["name"]), 1):
                    new = f"{label}-{i}" if many else label
                    if sh["name"].strip() != new:
                        renames.append({"frame": fr["id"], "shape": sh["id"], "old": sh["name"], "new": new, "in": good})
            for f in sorted(floors[p["tower"]] - set(got)):
                problems.append(f"{good}: no outline for floor {f}.")
        elif p["kind"] == "floor_plan":
            if not p["floors"]:
                problems.append(f"Frame '{fr['name']}': which floors? Name it like '{p['tower']} Floor 2,5,8,11'.")
                continue
            plan_cover[(p["tower"], p["level"])].update(p["floors"])
            for f in p["floors"]:
                if f not in floors[p["tower"]]:
                    problems.append(f"{good}: floor {f} is not in the sheet for tower {p['tower']}.")
            want = set().union(*(pos[(p["tower"], f)] for f in p["floors"])) if p["floors"] else set()
            got = defaultdict(list)
            for s in fr["shapes"]:
                n = s["name"].strip()
                m = re.fullmatch(r"(?:unit|flat)?[\s_-]*(\d{1,2})", n, re.I) or \
                    re.fullmatch(rf"{p['tower']}\s*-\s*\d{{1,2}}(\d{{2}})", n, re.I)
                if not m:
                    problems.append(f"{good}: outline '{n}' has no flat number. Name it 1-{max(want) if want else 9} "
                                    f"(flat position, so 2 on floor 5 = {p['tower']}-502).")
                    continue
                k = int(m.group(1))
                got[k].append(n)
                if n != str(k):
                    renames.append({"frame": fr["id"], "shape": s["id"], "old": n, "new": str(k), "in": good})
            for k in sorted(set(got) - want):
                problems.append(f"{good}: outline {k}, but floors {','.join(map(str, p['floors']))} have no flat {k} in the sheet.")
            for k in sorted(want - set(got)):
                ids = ", ".join(f"{p['tower']}-{f * 100 + k}" for f in p["floors"] if k in pos[(p["tower"], f)])
                problems.append(f"{good}: no outline for flat {k} ({ids}).")

    for good, olds in seen_names.items():
        if len(olds) > 1 and not good.startswith(("Aerial", "Tower")):
            problems.append(f"Two frames would both be '{good}': {', '.join(olds)}. Keep one.")
    if not aerials:
        problems.append("No aerial frame. Add one named 'Aerial 1'.")
    for t in towers:
        if not views[t]:
            problems.append(f"No outside view for tower {t}. Add a frame named 'Tower {t} Front'.")
        for f in sorted(floors[t]):
            lvl = "lower" if f == top[t] and (t, "lower") in plan_cover else ""
            if f not in plan_cover[(t, lvl)] and f not in plan_cover[(t, "")]:
                problems.append(f"No floor plan for tower {t} floor {f}. Add it to a frame like '{t} Floor {f}'.")
    return renames, problems


def main() -> None:
    slug, export = sys.argv[1], Path(sys.argv[2])
    d = ROOT / "work" / "intake" / slug
    units = list(csv.DictReader((d / "units.csv").open(encoding="utf-8")))
    alias = {}
    fj = d / "files.json"
    if fj.exists():
        for t in json.loads(fj.read_text(encoding="utf-8")).get("tower_match", []):
            alias[re.sub(r"\W", "", t["file_label"]).upper()] = t["excel_tower"]
    renames, problems = check(units, load_frames(export), alias)
    (d / "renames.json").write_text(json.dumps(renames, indent=1), encoding="utf-8")
    frames = [r for r in renames if not r["shape"]]
    shapes = [r for r in renames if r["shape"]]
    lines = [f"# Figma names: {slug}", "",
             f"{len(problems)} problems, {len(frames)} frames and {len(shapes)} outlines to rename.", "",
             "## Problems (fix these in Figma)", ""] + [f"- {x}" for x in problems] + \
            ["", "## Rename frames", "", "| Now | Should be |", "|---|---|"] + \
            [f"| {r['old']} | {r['new']} |" for r in frames] + \
            ["", "## Rename outlines", "", "| Frame | Now | Should be |", "|---|---|---|"]
    grouped = defaultdict(list)
    for r in shapes:
        grouped[r["in"]].append(f"{r['old']} -> {r['new']}")
    lines += [f"| {k} | {len(v)} outlines | {'; '.join(v[:6])}{' ...' if len(v) > 6 else ''} |" for k, v in grouped.items()]
    (d / "naming_report.md").write_text("\n".join(lines), encoding="utf-8")
    print("\n".join(lines[:4]))
    print(f"Wrote {d / 'naming_report.md'}")


if __name__ == "__main__":
    main()


def _compact(floors: list[int]) -> str:
    """[2,3,4,5,9] -> '2-5,9'; [2,5,8,11] -> '2,5,8,11' (runs of 3+ become a range)."""
    fl, out, i = sorted(set(floors)), [], 0
    while i < len(fl):
        j = i
        while j + 1 < len(fl) and fl[j + 1] == fl[j] + 1:
            j += 1
        out += [f"{fl[i]}-{fl[j]}"] if j - i >= 2 else [str(x) for x in fl[i:j + 1]]
        i = j + 1
    return ",".join(out)
