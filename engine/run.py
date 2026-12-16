"""One command for the whole run, on a TEST project on staging.

  python engine/run.py --slug <test-slug> --excel "<xlsx>" [--files <folder> ...]
                       [--figma <figma export json>] [--pictures <zip or folder>]
                       [--from <stage>] [--defaults]

Stages (each logged to work/runs/<slug>/<stage>.log; progress in status.json for the app):
  intake    read the Excel and files, write the question list           (engine/intake.py)
  answers   stop until every question has an answer (--defaults takes the defaults)
  naming    Figma names vs the Excel -> Figma_Naming_Check Excel          (engine/naming_excel.py)
  pictures  upload home pictures, matched by name, onto the homes         (engine/pictures.py --apply)
  template  finished layout from templates/<name>.json (default convrse-compact-v1)
  brand     brand colour + font from the answers                         (engine/brand.py)
  layout    arrows beside the building from the tower outlines            (engine/layout_planner.py)
  fixes     title bar / Back / legend fixes + arrows, then publish        (engine/fixes.py --publish)
  audit     every page at 4 screen sizes (engine/ui_audit.py); FAILs listed in work/audit/<slug>/audit.md
  done      prints the staging link; QA checks it by hand

Copying onto the REAL project is a separate step after QA: engine/promote.py.
The slug must look like a test project (contains "test") unless --real is given.
"""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from studio_client import Studio, log  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
PY = sys.executable
STAGES = ["intake", "answers", "naming", "pictures", "template", "brand", "layout", "fixes", "audit", "done"]
LABELS = {"intake": "Reading the Excel and files", "answers": "Checking every question is answered",
          "naming": "Checking Figma names", "pictures": "Putting pictures on the homes",
          "template": "Applying the finished layout template",
          "brand": "Setting the brand colour and font",
          "layout": "Placing the arrows beside the buildings", "fixes": "Fixing the layout and publishing",
          "audit": "Checking the pages on screen sizes (quick when a template is used)", "done": "Ready for QA"}


class Run:
    def __init__(self, slug: str):
        self.slug = slug
        self.dir = ROOT / "work" / "runs" / slug
        self.dir.mkdir(parents=True, exist_ok=True)
        self.status_path = self.dir / "status.json"
        self.status = {"slug": slug, "started": time.strftime("%Y-%m-%d %H:%M:%S"),
                       "stages": {s: {"label": LABELS[s], "state": "waiting"} for s in STAGES}}

    def save(self) -> None:
        self.status_path.write_text(json.dumps(self.status, indent=1), encoding="utf-8")

    def mark(self, stage: str, state: str, note: str = "", secs: float | None = None) -> None:
        st = self.status["stages"][stage]
        st.update(state=state, note=note)
        if secs is not None:
            st["secs"] = round(secs)
        self.save()
        icon = {"running": "..", "done": "OK", "skipped": "--", "stopped": "!!", "failed": "XX"}.get(state, "  ")
        print(f"[{icon}] {LABELS[stage]}" + (f": {note}" if note else ""), flush=True)
        log("run_stage", slug=self.slug, stage=stage, state=state, note=note[:120])

    def sh(self, stage: str, args: list[str]) -> str:
        """Run one engine script; its output goes to <stage>.log. Raises on failure."""
        t0 = time.time()
        self.mark(stage, "running")
        p = subprocess.run([PY, *args], capture_output=True, text=True, encoding="utf-8", cwd=ROOT)
        (self.dir / f"{stage}.log").write_text(p.stdout + "\n--- stderr ---\n" + p.stderr, encoding="utf-8")
        if p.returncode != 0:
            last = (p.stderr.strip().splitlines() or p.stdout.strip().splitlines() or ["?"])[-1]
            self.mark(stage, "failed", last[:200], time.time() - t0)
            raise SystemExit(f"Stopped at '{stage}'. Details: {self.dir / (stage + '.log')}")
        self.mark(stage, "done", (p.stdout.strip().splitlines() or [""])[-1][:200], time.time() - t0)
        return p.stdout


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--slug", required=True)
    ap.add_argument("--excel", required=True)
    ap.add_argument("--files", nargs="*", default=[])
    ap.add_argument("--figma", default="")
    ap.add_argument("--pictures", default="")
    ap.add_argument("--template", default=None, help="template name in the configurator library (default: the answer to the first question)")
    ap.add_argument("--from", dest="start", default="intake", choices=STAGES)
    ap.add_argument("--defaults", action="store_true", help="take the default answer for every question")
    ap.add_argument("--real", action="store_true", help="allow a non-test slug (normally use promote.py instead)")
    a = ap.parse_args()
    if "test" not in a.slug and not a.real:
        sys.exit(f"'{a.slug}' does not look like a test project. Run on a test copy, then use engine/promote.py.")

    r = Run(a.slug)
    t0 = time.time()
    todo = STAGES[STAGES.index(a.start):]
    for s in STAGES[:STAGES.index(a.start)]:
        r.mark(s, "skipped", "earlier run")
    intake_dir = ROOT / "work" / "intake" / a.slug

    if "intake" in todo:
        r.sh("intake", ["engine/intake.py", "--slug", a.slug, a.excel, *a.files])

    if "answers" in todo:
        qs = json.loads((intake_dir / "questions.json").read_text(encoding="utf-8"))
        ans_path = intake_dir / "answers.json"
        ans = json.loads(ans_path.read_text(encoding="utf-8"))
        if a.defaults:
            ans = {q["id"]: ans.get(q["id"]) or q["default"] for q in qs}
            ans_path.write_text(json.dumps(ans, indent=1), encoding="utf-8")
        open_q = [q for q in qs if not str(ans.get(q["id"], "")).strip()]
        if open_q:
            r.mark("answers", "stopped", f"{len(open_q)} questions need an answer")
            for q in open_q:
                print(f"   - {q['text']}")
            print(f"\nAnswer them in {ans_path}, then run again with --from naming")
            return
        r.mark("answers", "done", f"{len(qs)} answered")

    if "naming" in todo:
        if a.figma:
            r.sh("naming", ["engine/naming_excel.py", a.slug, a.figma])
        else:
            r.mark("naming", "skipped", "no Figma export given")

    if "pictures" in todo:
        if a.pictures:
            r.sh("pictures", ["engine/pictures.py", a.slug, a.pictures, "--apply"])
        else:
            r.mark("pictures", "skipped", "no pictures zip given")

    if a.template is None:
        ans_file = intake_dir / "answers.json"
        chosen = json.loads(ans_file.read_text(encoding="utf-8")).get("template", "") if ans_file.exists() else ""
        a.template = "" if (not chosen or chosen.startswith("New layout")) else chosen
    if "template" in todo:
        if a.template:
            r.sh("template", ["engine/template.py", "apply", a.slug, a.template])
        else:
            r.mark("template", "skipped", "no template")

    if "brand" in todo:
        r.sh("brand", ["engine/brand.py", a.slug, "--answers", str(intake_dir / "answers.json")])

    if "layout" in todo:
        r.mark("layout", "running")
        t1 = time.time()
        s = Studio()
        s.login()
        inv_path = r.dir / "inventory.json"
        inv_path.write_text(json.dumps(s.inventory(a.slug)), encoding="utf-8")
        r.status["stages"]["layout"]["state"] = "waiting"
        out = r.sh("layout", ["engine/layout_planner.py", str(inv_path), str(r.dir / "plan")])
        r.status["stages"]["layout"]["secs"] = round(time.time() - t1)

    if "fixes" in todo:
        r.sh("fixes", ["engine/fixes.py", a.slug, str(r.dir / "plan" / "plan.json"), "--publish"])

    if "audit" in todo:
        t1 = time.time()
        r.mark("audit", "running")
        # A proven template only needs the quick check (2 sizes, 1 floor per tower); a new layout gets all 4 sizes.
        p = subprocess.run([PY, "engine/ui_audit.py", a.slug] + (["--quick"] if a.template else []), capture_output=True, text=True, encoding="utf-8", cwd=ROOT)
        (r.dir / "audit.log").write_text(p.stdout + p.stderr, encoding="utf-8")
        summary = next((l for l in p.stdout.splitlines() if "FAIL" in l), "audit ran")
        r.mark("audit", "done" if p.returncode == 0 else "stopped", summary.replace("*", ""), time.time() - t1)
        if p.returncode != 0:
            print(f"   report: {ROOT / 'work' / 'audit' / a.slug / 'audit.md'}")

    link = f"https://inventory.staging.convrse.ai/inventory?project={a.slug}"
    r.status["link"] = link
    r.status["secs"] = round(time.time() - t0)
    r.mark("done", "done", link)
    print(f"\nFinished in {r.status['secs']} s. QA: open {link}")
    print(f"After QA approves: python engine/promote.py {a.slug} <real-slug> --publish")


if __name__ == "__main__":
    main()
