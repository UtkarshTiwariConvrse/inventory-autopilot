"""Read any developer inventory Excel/CSV into Studio units, with Claude deciding the layout once.

1. sketch(): find the header row and pick representative rows (every new row "shape").
   Private columns (distribution, buyer, phone, email, PAN, cheque...) are blanked before
   anything leaves the PC.
2. propose_mapping(): Claude returns a mapping (which column is what, how towers and floors
   are found, continuation rows such as penthouse upper levels, what each status means).
   A keyword guess is computed too; disagreements become notes.
3. apply_mapping(): plain code applies the mapping to every row -> units + anomalies.
"""
from __future__ import annotations

import csv
import re
from pathlib import Path

import openpyxl

import ai

PRIVATE = re.compile(r"distribut|buyer|customer|client|owner|name|phone|mobile|email|e-mail|pan\b|aadhar|aadhaar|cheque|"
                     r"booked\s*by|broker|agent|remark|payment|amount|price|rate|cost", re.I)
EMAILISH = re.compile(r"@|\b\d{10}\b")
FIELDS = ["unit_number", "tower", "floor", "sub_block", "type", "carpet_sqft", "balcony_sqft", "wash_sqft",
          "rera_carpet_sqft", "bua_sqft", "sba_sqft", "facing", "status"]
AREA_FIELDS = ["carpet_sqft", "balcony_sqft", "wash_sqft", "rera_carpet_sqft", "bua_sqft", "sba_sqft"]
KEYWORDS = {
    "unit_number": r"flat|unit|apartment|apt", "tower": r"tower|block(?!.*sub)|wing", "floor": r"floor|level",
    "sub_block": r"sub\s*block|cluster", "type": r"type|bhk|config", "carpet_sqft": r"^carpet\s*(sq\.?\s*ft)?\.?$",
    "balcony_sqft": r"^balcony\s*(sq\.?\s*ft)?\.?$", "wash_sqft": r"^wash", "rera_carpet_sqft": r"rera",
    "bua_sqft": r"^bua\s*$|built", "sba_sqft": r"sba|super", "facing": r"facing|view|side", "status": r"status|sold|avail",
}
STATUSES = ["Available", "Sold", "Hold", "Blocked"]


def _s(v) -> str:
    return "" if v is None else str(v).strip()


def load_rows(path: Path) -> dict[str, list[list]]:
    if path.suffix.lower() == ".csv":
        with path.open(newline="", encoding="utf-8-sig") as f:
            return {"csv": [list(r) for r in csv.reader(f)]}
    wb = openpyxl.load_workbook(path, data_only=True, read_only=True)
    out = {}
    for ws in wb.worksheets:
        rows = [list(r) for r in ws.iter_rows(values_only=True)]
        width = max((len(r) for r in rows), default=0)
        out[ws.title] = [r + [None] * (width - len(r)) for r in rows]
    return out


def header_row(rows: list[list]) -> int:
    best, best_i = 0, 0
    for i, r in enumerate(rows[:60]):
        score = sum(1 for c in r if isinstance(c, str) and any(re.search(p, c.strip(), re.I) for p in KEYWORDS.values()))
        if score > best:
            best, best_i = score, i
    return best_i


def private_cols(header: list) -> set[int]:
    return {i for i, h in enumerate(header) if isinstance(h, str) and PRIVATE.search(h)}


def sketch(rows: list[list], limit: int = 70) -> tuple[int, str, set[int]]:
    h = header_row(rows)
    hidden = private_cols(rows[h])
    secret = {_s(r[j]).upper() for r in rows[h + 1:] for j in hidden if j < len(r) and _s(r[j])}
    shapes, picked = set(), []
    for i, r in enumerate(rows):
        filled = [c for c in r if _s(c)]
        if not filled:
            continue
        heading = len(filled) <= 2 and isinstance(filled[0], str)
        shape = tuple(bool(_s(c)) for c in r) + tuple(not isinstance(c, (int, float)) for c in r[:4])
        if i <= h + 8 or heading or shape not in shapes:
            picked.append(i)
            shapes.add(shape)
        if len(picked) >= limit:
            break
    last_col = max((j for r in rows for j, c in enumerate(r) if _s(c)), default=0)
    lines = []
    for i in picked:
        cells = []
        for j, c in enumerate(rows[i][: last_col + 1]):
            v = _s(c)
            if v and i != h and (j in hidden or v.upper() in secret):
                v = "<hidden>"
            elif EMAILISH.search(v):
                v = "<hidden>"
            if isinstance(c, float):
                v = f"{c:.3f}".rstrip("0").rstrip(".")
            cells.append(v[:24])
        lines.append(f"row {i + 1}: " + " | ".join(f"c{j}={v}" for j, v in enumerate(cells) if v))
    return h, "\n".join(lines), hidden


MAPPING_SCHEMA = {
    "type": "object",
    "properties": {
        "header_row": {"type": "integer", "description": "1-based row number of the column headings"},
        "columns": {"type": "object", "properties": {f: {"type": "integer"} for f in FIELDS},
                    "required": FIELDS, "description": "0-based column index for each field, -1 if absent. Prefer sq ft columns for areas."},
        "tower_from": {"type": "string", "enum": ["column", "section_rows", "single"]},
        "section_regex": {"type": "string", "description": "Python regex on a section row's first non-empty cell; group 1 = tower name. Empty if not used."},
        "single_tower": {"type": "string"},
        "floor_from": {"type": "string", "enum": ["column", "unit_div_100", "unit_div_1000"]},
        "unit_regex": {"type": "string", "description": "Python regex a real unit-number cell matches fully"},
        "continuation": {"type": "object", "properties": {
            "present": {"type": "boolean"}, "col": {"type": "integer"}, "regex": {"type": "string"},
            "meaning": {"type": "string"}}, "required": ["present", "col", "regex", "meaning"],
            "description": "Rows that are not homes but add areas to the home above (e.g. penthouse upper level)"},
        "row_variants": {"type": "array", "description": "Rows whose layout differs, e.g. columns shifted on penthouse rows",
            "items": {"type": "object", "properties": {
                "when_col": {"type": "integer"}, "when_regex": {"type": "string"},
                "field": {"type": "string", "enum": FIELDS}, "col": {"type": "integer"}},
                "required": ["when_col", "when_regex", "field", "col"]}},
        "status_values": {"type": "array", "items": {"type": "object", "properties": {
            "raw": {"type": "string"}, "status": {"type": "string", "enum": STATUSES}}, "required": ["raw", "status"]}},
        "blank_status": {"type": "string", "enum": STATUSES},
        "blank_status_sure": {"type": "boolean"},
        "ignore_columns": {"type": "array", "items": {"type": "object", "properties": {
            "col": {"type": "integer"}, "reason": {"type": "string"}}, "required": ["col", "reason"]}},
        "notes": {"type": "array", "items": {"type": "string"}},
        "questions": {"type": "array", "items": {"type": "string"},
                      "description": "Only what cannot be decided from the sheet; plain words for a non-technical QA person"},
    },
    "required": ["header_row", "columns", "tower_from", "section_regex", "single_tower", "floor_from", "unit_regex",
                 "continuation", "row_variants", "status_values", "blank_status", "blank_status_sure", "ignore_columns", "notes", "questions"],
}

PROMPT = """You map a real-estate developer's inventory sheet to a fixed schema. One home per unit row.
Rows below are a sample: the header, the first rows, and one example of every other row shape
(section headings, totals, continuation rows, summary tables). "<hidden>" cells are private and
must be ignored. Columns are written c0, c1, ... (0-based).

Fields: unit_number (flat number), tower, floor, sub_block, type (e.g. 4 BHK), carpet_sqft,
balcony_sqft, wash_sqft, rera_carpet_sqft, bua_sqft, sba_sqft, facing, status.
Prefer square-feet columns over square-metre ones. Use -1 when a field is absent.
If the tower comes from heading rows (e.g. "BLOCK-A ..."), set tower_from=section_rows and a regex
whose group 1 is the tower letter/name. If floors are not a column, derive them from the unit number.
Some row shapes may put a field in a different column (e.g. penthouse rows with an extra
terrace column): describe those with row_variants (when cell when_col matches when_regex,
read field from col).
unit_regex must match ONLY real unit numbers (not totals, not continuation rows, not summary rows).
List every distinct raw status text you see and what it means. Say what a blank status most likely
means and whether you are sure. Ask questions only when the sheet cannot answer them, and never
about blank statuses or rows with no details (the program asks those itself).

File: {name}  Sheet: {sheet}
{sketch}
"""


def keyword_guess(header: list) -> dict[str, int]:
    guess = {}
    for f, pat in KEYWORDS.items():
        for j, h in enumerate(header):
            if isinstance(h, str) and re.search(pat, h.strip(), re.I) and j not in guess.values():
                guess[f] = j
                break
    return guess


def propose_mapping(path: Path, sheet: str, rows: list[list]) -> dict:
    h, sk, hidden = sketch(rows)
    m = ai.ask(f"excel_mapping_{re.sub(r'[^A-Za-z0-9]+', '_', sheet)}", PROMPT.format(name=path.name, sheet=sheet, sketch=sk), MAPPING_SCHEMA)
    notes = list(m.get("notes", []))
    for f, j in keyword_guess(rows[h]).items():
        a = m["columns"].get(f, -1)
        if a != -1 and a != j and f in ("unit_number", "status", "facing", "type"):
            notes.append(f"check: {f} mapped to c{a} ('{_s(rows[h][a])}') but heading c{j} ('{_s(rows[h][j])}') also fits")
    for f, j in m["columns"].items():
        if j in hidden and j != -1:
            m["columns"][f] = -1
            notes.append(f"{f} pointed at a private column c{j}; dropped")
    m["notes"], m["private_columns"] = notes, sorted(hidden)
    return m


def _num(v) -> float:
    if isinstance(v, (int, float)):
        return float(v)
    try:
        return float(_s(v).replace(",", ""))
    except ValueError:
        return 0.0


def _type(v) -> tuple[str, int]:
    t = re.sub(r"\s*-\s*", " ", _s(v)).upper()
    m = re.search(r"(\d+)\s*BHK", t)
    return (f"{m.group(1)} BHK", int(m.group(1))) if m else (_s(v).title(), 0)


def apply_mapping(rows: list[list], m: dict) -> tuple[list[dict], list[str]]:
    c = m["columns"]
    status_map = {_s(x["raw"]).upper(): x["status"] for x in m["status_values"]}
    unit_re = re.compile(m["unit_regex"])
    sec_re = re.compile(m["section_regex"], re.I) if m.get("section_regex") else None
    cont = m["continuation"]
    cont_re = re.compile(cont["regex"], re.I) if cont.get("present") and cont.get("regex") else None
    tower = m.get("single_tower") or None
    sub, units, anomalies, last = None, [], [], None

    variants = [(v, re.compile(v["when_regex"], re.I)) for v in m.get("row_variants", [])
                if v["col"] not in m.get("private_columns", [])]

    def cell(r, f):
        j = c.get(f, -1)
        for v, rx in variants:
            if v["field"] == f and 0 <= v["when_col"] < len(r) and rx.search(_s(r[v["when_col"]])):
                j = v["col"]
        return r[j] if 0 <= j < len(r) else None

    for i, r in enumerate(rows, 1):
        first = next((_s(x) for x in r if _s(x)), "")
        if not first:
            continue
        if m["tower_from"] == "section_rows" and sec_re:
            hit = sec_re.search(first)
            if hit:
                tower, sub, last = hit.group(1).upper(), None, None
                continue
        if cont_re and 0 <= cont["col"] < len(r) and cont_re.search(_s(r[cont["col"]])):
            if not last:
                anomalies.append(f"row {i}: continuation row with no home above")
                continue
            for f in AREA_FIELDS:
                last[f] = round(last[f] + _num(cell(r, f)), 2)
            last["hasUpperLevel"] = True
            continue
        raw_unit = cell(r, "unit_number")
        if isinstance(raw_unit, float) and raw_unit.is_integer():
            raw_unit = int(raw_unit)
        un = _s(raw_unit)
        if not unit_re.fullmatch(un):
            continue
        if m["tower_from"] == "column":
            tower = _s(cell(r, "tower")).upper() or tower
        if c.get("sub_block", -1) >= 0 and _s(cell(r, "sub_block")):
            sub = _s(cell(r, "sub_block"))
        n = int(re.sub(r"\D", "", un) or 0)
        floor = (_s(cell(r, "floor")) if m["floor_from"] == "column"
                 else str(n // (1000 if m["floor_from"] == "unit_div_1000" else 100)))
        typ, bhk = _type(cell(r, "type"))
        raw_status = _s(cell(r, "status")).upper()
        status = status_map.get(raw_status, m["blank_status"] if not raw_status else None)
        u = {"id": f"{tower}-{un}", "tower": tower or "", "floor": floor, "unit_number": un,
             "status": status or "", "subBlock": sub or "", "type": typ, "bhk": bhk,
             **{f: round(_num(cell(r, f)), 2) for f in AREA_FIELDS},
             "facing": _s(cell(r, "facing")).title(), "hasUpperLevel": False, "_row": i}
        if not tower:
            anomalies.append(f"row {i}: home {un} has no tower")
        if status is None:
            anomalies.append(f"{u['id']}: unknown status '{raw_status}'")
        if not typ and not u["carpet_sqft"]:
            anomalies.append(f"{u['id']}: row is empty (no type, no area)")
        units.append(u)
        last = u
    ids = [u["id"] for u in units]
    for d in sorted({x for x in ids if ids.count(x) > 1}):
        anomalies.append(f"{d}: appears more than once")
    return units, anomalies


CSV_COLS = ["id", "tower", "floor", "unit_number", "status", "subBlock", "type", "bhk", "carpetSqft", "balconySqft",
            "washSqft", "reraCarpetSqft", "buaSqft", "sbaSqft", "facing", "isPenthouse"]


def write_csv(units: list[dict], path: Path) -> None:
    with path.open("w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(CSV_COLS)
        for u in units:
            w.writerow([u["id"], u["tower"], u["floor"], u["unit_number"], u["status"], u["subBlock"], u["type"], u["bhk"],
                        *(f"{u[k]:.2f}" for k in AREA_FIELDS), u["facing"], str(u["hasUpperLevel"]).lower()])
