"""File checker: drop the files once, get every question up front.

Usage:
  python engine/intake.py --slug <studio-slug> [--website URL] <file or folder> [...]

Writes work/intake/<slug>/:
  units.csv        homes in Studio's CSV layout (from the Excel, via the mapping)
  mapping.json     how the Excel was read (Claude's proposal + private columns), reusable
  files.json       every picture with its role/tower/floors/flat
  coverage.json    which homes/floors have pictures
  questions.json   the one list of questions, each with a default answer
  answers.json     defaults filled in; QA edits this (later: in the app)
  report.md        short summary for people
Nothing is sent to Studio. Private Excel columns never leave the PC.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
import intake_excel as ix  # noqa: E402
import intake_files as ifl  # noqa: E402
from studio_client import log  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent


def q(qid, topic, text, options=None, default=None, kind="choice"):
    return {"id": qid, "topic": topic, "text": text, "kind": kind if options else "text",
            "options": options or [], "default": default if default is not None else (options[0] if options else "")}


def build_questions(args, mapping, anomalies, roles, cov) -> list[dict]:
    qs = []
    # First question: which finished flow + layout to copy. Everything else follows it exactly.
    try:                                                       # the configurator's own template library
        from template import library, _s
        lib = library(_s())
    except Exception:  # noqa: BLE001
        lib = []
    if lib:
        names = [t["name"] for t in lib]
        ours = [n for n in names if (ROOT / "templates" / f"{n}.json").exists()]
        names = ours + [n for n in names if n not in ours]      # audited engine templates first
        info = "; ".join(f"{n}" + (f" (audited, picture: templates/{n}/preview.jpg)" if n in ours else "") for n in names)
        qs.append(q("template", "Flow and layout", f"Which flow and layout should this project use? {info}",
                    names + ["New layout (build and audit from scratch)"]))
    qs.append(q("brand_colour", "Brand", "Main brand colour (hex, e.g. #1F2A44)"))
    qs.append(q("brand_font", "Brand", "Brand font name (e.g. Gill Sans)"))
    ai_text = " ".join(mapping.get("questions", []))
    for i, text in enumerate(mapping.get("questions", [])):
        qs.append(q(f"excel_{i}", "Inventory sheet", text))
    if not mapping.get("blank_status_sure"):
        opts = ["Available", "Hold", "Blocked"]
        d = mapping.get("blank_status", "Available")
        qs.append(q("blank_status", "Inventory sheet", "Homes with no status in the sheet should show as:",
                    [d] + [o for o in opts if o != d]))
    for a in anomalies:
        m = re.match(r"([A-Z0-9]+-(\d+)): row is empty", a)
        if m and m.group(2) not in ai_text:
            qs.append(q(f"empty_{m.group(1)}", "Inventory sheet", f"{m.group(1)} has no details in the sheet. What should happen?",
                        ["Leave it out", "Copy details from the flat next to it", "Show it as sold"]))
    by_tower = {}
    for t in roles.get("tower_match", []):
        if t["excel_tower"]:
            by_tower.setdefault(t["excel_tower"], []).append(t)
    for tower, labels in sorted(by_tower.items()):
        if not all(t["sure"] for t in labels):
            names = " / ".join(sorted({t["file_label"] for t in labels}))
            qs.append(q(f"tower_{tower}", "Pictures", f"Use the pictures named '{names}' for tower {tower}?", ["Yes", "No"]))
    if roles.get("unused_towers"):
        names = ", ".join(roles["unused_towers"])
        qs.append(q("unused_towers", "Pictures", f"Pictures for towers {names} are not in the sheet. Leave them out?",
                    ["Yes, leave them out", "No, the sheet is missing towers"]))
    for i, text in enumerate(roles.get("questions", [])):
        qs.append(q(f"files_{i}", "Pictures", text))
    n = len(cov["homes_without_render"])
    if n:
        sample = ", ".join(cov["homes_without_render"][:8]) + (" ..." if n > 8 else "")
        qs.append(q("missing_renders", "Pictures", f"{n} homes have no home picture ({sample}). What should happen?",
                    ["Publish now, show the floor plan for those homes", "Wait for the pictures"]))
    if cov["upper_levels_without_render"]:
        qs.append(q("missing_upper", "Pictures",
                    f"{len(cov['upper_levels_without_render'])} penthouses have no upper-level picture. What should happen?",
                    ["Publish now without it", "Wait for the pictures"]))
    if cov["floors_without_plan"]:
        qs.append(q("missing_plans", "Pictures",
                    f"No floor picture for: {', '.join(cov['floors_without_plan'][:10])}. What should happen?",
                    ["Use the nearest similar floor's picture", "Wait for the pictures"]))
    if not cov["has_logo"]:
        qs.append(q("logo", "Brand", "No logo file found. Please add the logo (PNG or SVG, transparent).", ["I will send it"]))
    if not cov["aerials"]:
        qs.append(q("aerial", "Pictures", "No aerial (whole site) picture found. Send one?", ["I will send it"]))
    return qs


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--slug", required=True)
    ap.add_argument("--website", default="")
    ap.add_argument("inputs", nargs="+")
    args = ap.parse_args()
    out = ROOT / "work" / "intake" / args.slug
    out.mkdir(parents=True, exist_ok=True)
    t0 = time.time()
    log("intake_start", slug=args.slug)

    files, sheets = [], []
    for raw in args.inputs:
        p = Path(raw)
        if p.is_file():
            facts = [{"path": p.name, "kind": ifl.KIND.get(p.suffix.lower(), "other"), "_abs": str(p)}]
        else:
            facts = [{**f, "path": f"{p.name}/{f['path']}", "_abs": str(p / f["path"])} for f in ifl.scan(p)]
        files += [f for f in facts if f["kind"] != "sheet"]
        sheets += [Path(f["_abs"]) for f in facts if f["kind"] == "sheet"]
    if not sheets:
        sys.exit("No inventory sheet (xlsx/csv) found in the inputs.")
    if len(sheets) > 1:
        print("More than one sheet; using", sheets[0].name, "(others:", [s.name for s in sheets[1:]], ")")

    book = ix.load_rows(sheets[0])
    sheet_name, rows = max(book.items(), key=lambda kv: len(kv[1]))
    print(f"[1/3] Reading {sheets[0].name} / {sheet_name} ...", flush=True)
    mapping = ix.propose_mapping(sheets[0], sheet_name, rows)
    units, anomalies = ix.apply_mapping(rows, mapping)
    empty = {a.split(":")[0] for a in anomalies if "row is empty" in a}
    ix.write_csv([u for u in units if u["id"] not in empty], out / "units.csv")  # empty rows wait for an answer
    (out / "mapping.json").write_text(json.dumps(mapping, indent=1), encoding="utf-8")

    print(f"[2/3] Sorting {len(files)} files ...", flush=True)
    roles = ifl.classify(files, units)
    facts = {f["path"]: f for f in files}
    for f in roles["files"]:
        f.update({k: v for k, v in facts.get(f["path"], {}).items() if k in ("w", "h", "alpha", "mb", "_abs")})
    cov = ifl.coverage(units, roles)
    (out / "files.json").write_text(json.dumps(roles, indent=1), encoding="utf-8")
    (out / "coverage.json").write_text(json.dumps(cov, indent=1), encoding="utf-8")

    print("[3/3] Building the question list ...", flush=True)
    qs = build_questions(args, mapping, anomalies, roles, cov)
    (out / "questions.json").write_text(json.dumps(qs, indent=1), encoding="utf-8")
    answers_path = out / "answers.json"
    old = json.loads(answers_path.read_text()) if answers_path.exists() else {}
    answers = {x["id"]: old.get(x["id"], x["default"]) for x in qs}
    answers_path.write_text(json.dumps(answers, indent=1), encoding="utf-8")

    towers = sorted({u["tower"] for u in units})
    st = {}
    for u in units:
        st[u["status"]] = st.get(u["status"], 0) + 1
    secs = round(time.time() - t0)
    report = [f"# Intake: {args.slug}", "",
              f"- Sheet: {sheets[0].name} ({sheet_name}), {len(units)} homes in towers {', '.join(towers)}; status {st}",
              f"- Private columns kept on this PC: {mapping['private_columns']}",
              f"- Files: {len(files)}; by role {cov['counts']}",
              f"- Homes without a picture: {len(cov['homes_without_render'])}; floors without a plan: {len(cov['floors_without_plan'])}",
              f"- Towers in the files but not the sheet: {roles.get('unused_towers') or 'none'}",
              f"- Questions: {len(qs)}  (answers file: answers.json)", f"- Took {secs} s", "", "## Questions", ""]
    report += [f"{i + 1}. [{x['topic']}] {x['text']}" + (f"  \n   Default: {x['default']}" if x["default"] else "")
               for i, x in enumerate(qs)]
    report += ["", "## Notes", ""] + [f"- {n}" for n in mapping.get("notes", []) + roles.get("notes", [])]
    (out / "report.md").write_text("\n".join(report), encoding="utf-8")
    log("intake_done", slug=args.slug, homes=len(units), files=len(files), questions=len(qs), secs=secs)
    print("\n".join(report[:9]))
    print(f"\nWrote {out}")


if __name__ == "__main__":
    main()
