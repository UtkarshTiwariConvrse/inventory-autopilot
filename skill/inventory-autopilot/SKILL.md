---
name: inventory-autopilot
description: Build or fix a Convrse inventory (configurator) project on STAGING from a developer's files - Excel, pictures zip, Figma names - asking every question once, then checking and fixing the layout itself. Use when the user says "run the inventory autopilot", "build the inventory for <project>", "/inventory-autopilot", or hands over inventory files for a Convrse project.
---

# Inventory Autopilot

The engine lives in `{{ENGINE_DIR}}`. Run every command from that folder. It works on the
Convrse **staging** configurator only; production is blocked in its code. Read `START_HERE.md`
there for the full picture and `plan/Inventory_Autopilot_Final_Flow.pdf` for the flow.

## Rules (always)

- Staging only. Never launch, never publish to production, never delete. The engine refuses these; do not work around it.
- Never open, print or copy `.env.local` (the staging login). Only check the lines are filled (the doctor does this).
- Work on a **test copy** (slug containing `test`). The real project changes only through `promote.py`, and only when the user says so in chat.
- Never invent data, prices, areas or statuses. Unclear Excel content becomes a question.
- Short, plain replies. Say which step is running.

## Steps

1. **Health check**: `python engine/doctor.py`. If anything is MISSING, tell the user the one-line fix it prints and stop.
2. **Collect the inputs** (ask once, all together):
   - test project slug (e.g. `<project>-autotest`; it must exist in Console) and the real project slug,
   - the inventory Excel path,
   - the folder (or zip) of developer files and the pictures zip,
   - Figma names export (optional).
3. **Read the files and get the questions**:
   `python engine/run.py --slug <test-slug> --excel "<xlsx>" --files "<folder>" --pictures "<zip>" [--figma "<json>"]`
   It stops at "questions need an answer". Open `work/intake/<slug>/questions.json`, ask the user **all**
   of them in one go (first one: which template, or fresh), showing each default. Write the answers into
   `work/intake/<slug>/answers.json` (keep ids; text answers as given).
4. **Run the rest**: same command plus `--from naming`. Tell the user each `[OK]` / `[!!]` step as it prints.
5. **Report**: the staging link it prints; `work/intake/<slug>/Figma_Naming_Check_<slug>.xlsx` (renames,
   missing pictures); `work/audit/<slug>/audit.md`. If the audit lists FAILs that are not the known phone
   button gaps (configurator code issue), say what they are. For flat outlines that stick out:
   `python engine/edge_check.py <slug>` then `python engine/fix_outlines.py <slug> <T/F ...> --apply`, re-check.
6. **Copy to the real project** only after the user confirms QA approved:
   `python engine/promote.py <test-slug> <real-slug> --publish`, and for home pictures
   `python engine/pictures.py <real-slug> "<pictures zip>" --apply`. Both back up first.

## Useful single commands

- `python engine/template.py list x x` - templates in the configurator library
- `python engine/template.py save <slug> "<name>"` - save a finished, audited layout as a template
- `python engine/ui_audit.py <slug> [--quick]` - check every page at 4 screen sizes
- `python engine/brand.py <slug> --colour "#RRGGBB" --font "Name"` - brand colour and font
