"""Sort the dropped pictures/drawings by what they are, with Claude reading only the file names.

scan()      : file facts (path, kind, pixels, transparency, size). Nothing is uploaded.
classify()  : Claude labels each picture (aerial, tower view, floor plan, home render...) with
              its tower, floors, flat position and level, and matches file tower names to the
              Excel towers.
coverage()  : plain code checks every home and floor has its pictures -> gaps.
"""
from __future__ import annotations

import json
import re
from collections import defaultdict
from pathlib import Path

from PIL import Image

import ai

IMG = {".jpg", ".jpeg", ".png", ".webp"}
KIND = {**{e: "image" for e in IMG}, ".svg": "vector", ".pdf": "pdf", ".dwg": "cad", ".dxf": "cad",
        ".mp4": "video", ".mov": "video", ".xlsx": "sheet", ".xls": "sheet", ".csv": "sheet"}
ROLES = ["aerial", "tower_view", "floor_plan", "home_render", "logo", "brochure", "outline", "amenity",
         "video", "masterplan", "other"]


def scan(root: Path) -> list[dict]:
    out = []
    for p in sorted(root.rglob("*")):
        if not p.is_file() or p.name.startswith((".", "~$")):
            continue
        f = {"path": p.relative_to(root).as_posix(), "kind": KIND.get(p.suffix.lower(), "other"),
             "mb": round(p.stat().st_size / 1e6, 2)}
        if f["kind"] == "image":
            try:
                with Image.open(p) as im:
                    f["w"], f["h"] = im.size
                    f["alpha"] = im.mode in ("RGBA", "LA") or "transparency" in im.info
            except Exception:  # noqa: BLE001
                f["broken"] = True
        out.append(f)
    return out


RULE = {"type": "object", "properties": {
    "regex": {"type": "string", "description": "Python regex searched in the path (case-insensitive). Named groups allowed: "
              "(?P<tower>...) file tower label, (?P<floors>...) comma list like 2,5,8,11, (?P<flat>...) flat position"},
    "role": {"type": "string", "enum": ROLES},
    "tower": {"type": "string", "description": "fixed Excel tower if the regex has no tower group, else ''"},
    "floors": {"type": "array", "items": {"type": "integer"}, "description": "fixed floors if no floors group, else []"},
    "level": {"type": "string", "enum": ["", "lower", "upper"]},
    "example": {"type": "string", "description": "one path this rule matches"}},
    "required": ["regex", "role", "tower", "floors", "level", "example"]}

SCHEMA = {
    "type": "object",
    "properties": {
        "rules": {"type": "array", "items": RULE, "description": "ordered; first match wins; cover every file"},
        "tower_match": {"type": "array", "items": {"type": "object", "properties": {
            "file_label": {"type": "string", "description": "text captured by a tower group or seen in names"},
            "excel_tower": {"type": "string", "description": "'' if this tower is not in the sheet"},
            "sure": {"type": "boolean"}}, "required": ["file_label", "excel_tower", "sure"]}},
        "notes": {"type": "array", "items": {"type": "string"}},
        "questions": {"type": "array", "items": {"type": "string"}},
    },
    "required": ["rules", "tower_match", "notes", "questions"],
}

PROMPT = """You sort a real-estate project's picture files by their names and sizes (you cannot see them).
Write a SHORT ordered list of naming rules (Python regexes) that a program applies to every path;
the first matching rule wins. Do not list files one by one.

The inventory sheet has towers/floors: {towers}. Flat position = flat number mod 100 (1203 -> 3).
2-level homes (penthouses) are on floor(s) {upper}: their pictures may be split lower/upper.
Roles: aerial (whole site), tower_view (one tower from outside), floor_plan (whole floor, often
"Cluster"), home_render (one home, "Flat n"/"UNIT n"), logo, brochure, outline (svg/dwg outlines),
amenity, video, masterplan, other. Use named groups tower/floors/flat where names carry them
(e.g. "Typical_2,5,8,11" -> floors). Map every tower label in the names to an Excel tower in
tower_match ('' if the sheet has no such tower; "B & C" style folders may serve one sheet tower).
Ask only what names cannot tell, and never about which tower a label belongs to or about missing
pictures (the program asks those itself; use tower_match with sure=false instead).
{retry}
Files (path | pixels | transparent):
{files}
"""


def _apply_rules(files: list[dict], ans: dict) -> tuple[list[dict], list[str]]:
    tmap = {re.sub(r"\W", "", t["file_label"]).upper(): t["excel_tower"] for t in ans["tower_match"]}
    rules = []
    for r in ans["rules"]:
        try:
            rules.append((re.compile(r["regex"], re.I), r))
        except re.error:
            continue
    out, unmatched = [], []
    for f in files:
        for rx, r in rules:
            m = rx.search(f["path"])
            if not m:
                continue
            g = m.groupdict()
            tower = r["tower"]
            if g.get("tower"):
                tower = tmap.get(re.sub(r"\W", "", g["tower"]).upper(), "")
            floors = [int(x) for x in re.findall(r"\d+", g["floors"])] if g.get("floors") else list(r["floors"])
            flat = int(g["flat"]) if g.get("flat") and g["flat"].isdigit() else 0
            out.append({**f, "role": r["role"], "tower": tower, "floors": floors, "flat": flat, "level": r["level"]})
            break
        else:
            unmatched.append(f["path"])
    seen = {}
    for f in out:  # "name (1).png" next to "name.png" is a copy
        key = re.sub(r"\s*\(\d\)(?=\.\w+$)", "", f["path"]).lower()
        f["duplicate_of"] = seen.get(key, "")
        seen.setdefault(key, f["path"])
    return out, unmatched


def classify(files: list[dict], units: list[dict]) -> dict:
    floors = defaultdict(set)
    for u in units:
        floors[u["tower"]].add(int(u["floor"]))
    towers = "; ".join(f"{t}: floors {min(f)}-{max(f)}" for t, f in sorted(floors.items()))
    upper = sorted({int(u["floor"]) for u in units if u.get("hasUpperLevel")}) or "none"
    pics = [f for f in files if f["kind"] in ("image", "vector", "pdf", "video", "cad")]
    NL = chr(10)
    lines = NL.join(f"{f['path']} | {f.get('w', '?')}x{f.get('h', '?')} | {'yes' if f.get('alpha') else 'no'}" for f in pics)
    retry = ""
    for attempt in (1, 2):  # second round only fixes what the first rules missed
        ans = ai.ask(f"file_rules_{attempt}", PROMPT.format(towers=towers, upper=upper, files=lines, retry=retry), SCHEMA)
        sorted_files, unmatched = _apply_rules(pics, ans)
        if not unmatched:
            break
        retry = NL.join(["Your earlier rules (JSON) left these files unmatched; return the full corrected rule list.",
                         json.dumps(ans["rules"]), "Unmatched:", *unmatched[:80], ""])
    ans["files"], ans["unmatched"] = sorted_files, unmatched
    ans["unused_towers"] = sorted({t["file_label"] for t in ans["tower_match"] if not t["excel_tower"]})
    return ans


def coverage(units: list[dict], roles: dict) -> dict:
    files = [f for f in roles["files"] if not f.get("duplicate_of")]
    by_role = defaultdict(list)
    for f in files:
        by_role[f["role"]].append(f)
    renders = defaultdict(list)
    for f in by_role["home_render"]:
        for fl in f["floors"] or [0]:
            renders[(f["tower"], fl, f["flat"])].append(f)
    plans = {(f["tower"], fl) for f in by_role["floor_plan"] for fl in f["floors"]}
    missing_homes, missing_upper, missing_plans = [], [], set()
    for u in units:
        t, fl, pos = u["tower"], int(u["floor"]), int(u["unit_number"]) % 100
        got = renders.get((t, fl, pos), [])
        if not [g for g in got if g["level"] in ("", "lower")]:
            missing_homes.append(u["id"])
        if u.get("hasUpperLevel") and not [g for g in got if g["level"] == "upper"]:
            missing_upper.append(u["id"])
        if (t, fl) not in plans:
            missing_plans.add(f"{t} floor {fl}")
    towers = sorted({u["tower"] for u in units})
    return {
        "counts": {r: len(v) for r, v in sorted(by_role.items())},
        "aerials": len(by_role["aerial"]),
        "tower_views": {t: len([f for f in by_role["tower_view"] if f["tower"] == t]) for t in towers},
        "homes_without_render": missing_homes,
        "upper_levels_without_render": missing_upper,
        "floors_without_plan": sorted(missing_plans, key=lambda s: (s.split()[0], int(re.sub(r"\D", "", s.split()[-1])))),
        "has_logo": bool(by_role["logo"]),
        "transparent_renders": sum(1 for f in by_role["home_render"] if f.get("alpha")),
    }
