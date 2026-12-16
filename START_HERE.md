# Inventory Autopilot: start here

You do not need to know the configurator. The engine talks to it for you.
Everything happens on **staging** only. It never launches to production and never deletes.

## One-time setup (this PC)

1. Python 3.11 with `pip install openpyxl pillow requests`.
2. Claude Code installed and signed in (`claude` works in a terminal). No API key is needed.
3. Put the staging login in `.env.local` (two lines, `STUDIO_EMAIL=` and `STUDIO_PASSWORD=`).
   Never share this file. It is ignored by git.

## The one command (on a TEST copy of the project)

```
python engine/run.py --slug <project>-autotest --excel "<inventory.xlsx>" --files "<drive folder>"     --figma "<figma export json>" --pictures "<pictures zip or folder>"
```

It reads the files, asks every question once (stops until `answers.json` is filled; `--defaults`
takes the suggested answers), checks the Figma names, puts the pictures on the homes, places the
arrows, fixes the layout and publishes the test copy. Progress: `work/runs/<slug>/status.json`.
Restart from a step with `--from naming|pictures|template|layout|fixes|audit`.

**Layout template:** the first question picks a template from the configurator's own library (Studio: "Choose a flow template"). "Convrse Compact (audited)" is the finished and
audited Avinash Kota layout (logo, pictures and names are the project's own). To save a new
finished layout as a template: `python engine/template.py save <slug> "<name>"` (saves into the library; the engine also keeps the two parts the library skips).

**UI audit:** `python engine/ui_audit.py <slug>` opens every page at 4 screen sizes and lists
overlaps, gaps in button rows, buttons that move between pages, cut-off widgets, misaligned
left column, tiny text, duplicates and template words. Report: `work/audit/<slug>/audit.md`.
Code-level issues it finds are written up in `plan/configurator_code_changes.md`.
After QA approves the test link: `python engine/promote.py <project>-autotest <project> --publish`.

## For each new project (the steps inside the one command)

| Step | What you do | Command (Git Bash, in this folder) | Ready? |
|---|---|---|---|
| 1. Project exists | Ask the Console team to create the project (tenant + slug) | n/a | n/a |
| 2. Drop files | Download the developer's Excel and Drive pictures into one folder | n/a | yes |
| 3. Check files | Engine reads the Excel, sorts the pictures, lists every question once | `python engine/intake.py --slug <slug> --website <url> "<folder or files>"` | yes |
| 4. Answer | Open `work/intake/<slug>/report.md`, then edit `answers.json` (defaults are filled in) | n/a | yes (app screen later) |
| 4b. Figma names | Engine checks every Figma frame and outline name against the Excel and says the right name | `python engine/figma_names.py <slug> <figma export json>` then read `naming_report.md` | yes (live Figma read: needs a Figma token) |
| 5. Build | Engine fills the project from the master template | n/a | partly (scripts, not one command yet) |
| 6. Brand | Colours and fonts are asked at the start (question list) | n/a | asked, not scraped |
| 7. Pictures | Home pictures from a zip, matched by name, each picture uploaded once | `python engine/pictures.py <slug> <zip> [--apply]` | yes |
| 8. Layout + fixes | Arrows beside the building; title bar, Back, legend fixes | `python engine/layout_planner.py ...` then `python engine/fixes.py <slug> work/plan/plan.json --publish` | yes |
| 9. Self-check | Live page check, must show 0 FAIL | `engine/layout_audit.js` in the browser | yes (being updated) |
| 10. QA approves | QA checks the staging link by hand | n/a | manual |
| 11. Copy to real | Copy the checked test project onto the real one (backup first) | `python engine/promote.py <test-slug> <real-slug> --publish` | yes |

## What the file checker writes (`work/intake/<slug>/`)

- `units.csv`: homes in the configurator's CSV layout.
- `mapping.json`: how the Excel was read, so a re-run gives the same result.
- `files.json`: every picture with its tower, floors and flat.
- `coverage.json`: which homes and floors have no picture.
- `questions.json` and `answers.json`: the questions, and your answers.
- `report.md`: a short summary for people.

Private Excel columns (distribution, buyer, phone, email, price...) never leave this PC.
Every action is logged in `work/run.log`, and backups are in `work/backups/`.

## Never

Launch or publish to production. Delete a project. Put passwords anywhere except `.env.local`.

Deeper detail: `API_NOTES.md` (configurator API map) and `plan/Inventory_Autopilot_Plan.drawio` (the full flow).

## Figma naming (the engine checks this)

| What | Frame name | Outlines inside |
|---|---|---|
| Whole site | `Aerial 1` | tower letter: `A`, `B` |
| One tower | `Tower A Front` / `Tower A Back` | floor number: `5`; a floor in pieces: `5-1`, `5-2`; penthouse top: `12 Upper` |
| Floor plan | `A Floor 2,5,8,11` or a range `A Floor 2-11`; penthouse `A Floor 12 Lower` / `A Floor 12 Upper` | flat position: `2` (on floor 5 = A-502) |
| One home (ISO) | `A-502`, or shared by floors `A Floor 2,5,8,11 Unit 2` | none |

## Set up on another computer (Mac or Windows)

1. Get the code: `git clone https://github.com/UtkarshTiwariConvrse/inventory-autopilot.git` (private: ask Utkarsh for access), or unzip `inventory-autopilot-<date>.zip`.
2. Install Python 3.11+, Google Chrome and Claude Code (run `claude` once and sign in).
3. Windows: `powershell -ExecutionPolicy Bypass -File .\setup_windows.ps1`  ·  Mac: `bash setup_mac.sh`
4. Open `.env.local` and type your own staging email and password.
5. Run `python engine/doctor.py` (Mac: `python3`) until everything says OK.
6. In Claude Code type `/inventory-autopilot` and hand over the files.
To update later: `git pull` in that folder (then run the setup script again if requirements changed).
