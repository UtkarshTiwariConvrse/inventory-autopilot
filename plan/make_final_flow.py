"""Writes Inventory_Autopilot_Final_Flow.drawio: the final pipeline, who does what, which script, which access.
Open in app.diagrams.net (File > Open from device) or draw.io desktop; open_final_flow.txt has a view link."""
import base64
import urllib.parse
import zlib
from pathlib import Path
from xml.sax.saxutils import escape

DONE, TODO, MANUAL, NEVER = "#d5f5e3", "#ffffff", "#fff2cc", "#fde2e2"
NAVY, GOLD, GREEN, RED, GREY = "#243d84", "#b8860b", "#1e8449", "#c0392b", "#7f8c8d"
cells, n = [], [2]


def nid():
    n[0] += 1
    return f"c{n[0]}"


def box(x, y, w, h, text, fill=TODO, stroke=NAVY, bold=False, size=11, font="#1b2440", align="center"):
    i = nid()
    style = (f"rounded=1;whiteSpace=wrap;html=1;fillColor={fill};strokeColor={stroke};fontColor={font};"
             f"fontSize={size};{'fontStyle=1;' if bold else ''}arcSize=10;align={align};spacingLeft=6;spacingRight=6;")
    cells.append(f'<mxCell id="{i}" value="{escape(text)}" style="{style}" vertex="1" parent="1">'
                 f'<mxGeometry x="{x}" y="{y}" width="{w}" height="{h}" as="geometry"/></mxCell>')
    return i


def lane(x, y, w, h, title, color=NAVY):
    i = nid()
    style = (f"swimlane;horizontal=0;whiteSpace=wrap;html=1;fillColor={color};fontColor=#ffffff;strokeColor={color};"
             f"startSize=34;fontSize=13;fontStyle=1;swimlaneFillColor=#f7f8fc;")
    cells.append(f'<mxCell id="{i}" value="{escape(title)}" style="{style}" vertex="1" parent="1">'
                 f'<mxGeometry x="{x}" y="{y}" width="{w}" height="{h}" as="geometry"/></mxCell>')


def edge(a, b, label="", ex=None, ey=None, nx=None, ny=None, dashed=False, color=NAVY, pts=()):
    i = nid()
    st = (f"edgeStyle=orthogonalEdgeStyle;rounded=1;html=1;endArrow=block;strokeWidth=2;strokeColor={color};"
          f"fontSize=10;labelBackgroundColor=#ffffff;fontColor={color};")
    if dashed:
        st += "dashed=1;"
    for k, v in (("exitX", ex), ("exitY", ey), ("entryX", nx), ("entryY", ny)):
        if v is not None:
            st += f"{k}={v};"
    geo = '<mxGeometry relative="1" as="geometry">'
    if pts:
        geo += '<Array as="points">' + "".join(f'<mxPoint x="{x}" y="{y}"/>' for x, y in pts) + "</Array>"
    geo += "</mxGeometry>"
    cells.append(f'<mxCell id="{i}" value="{escape(label)}" style="{st}" edge="1" parent="1" source="{a}" target="{b}">{geo}</mxCell>')


def t(*lines):
    return chr(10).join(lines)


W = 1900
box(40, 20, W - 40, 56, "Inventory Autopilot: final flow. Files in once, questions once, finished inventory on staging, QA approves, copied to the real project",
    fill=NAVY, stroke=NAVY, bold=True, size=17, font="#ffffff")

lane(40, 96, W - 40, 170, "QA / you")
lane(40, 286, W - 40, 330, "Engine on one PC  (one command: python engine/run.py)")
lane(40, 636, W - 40, 150, "Configurator (STAGING only)", color="#34495e")

X = [100, 290, 480, 670, 860, 1050, 1240, 1430, 1620]           # 9 columns, 170 wide
BW = 170

# QA lane
q1 = box(X[0], 130, BW, 110, t("1. Drop files once", "• Inventory Excel", "• Pictures zip (ISOs)", "• Figma names export",
                               "• Project slug"), DONE, bold=False)
q2 = box(X[1], 130, BW, 110, t("3. Answer once", "1st: template or fresh?", "brand colour + font", "Excel doubts", "picture gaps"), DONE)
q3 = box(X[2], 130, BW, 110, t("4. Designer fixes", "Figma names from the", "returned Excel", "(rename + missing", "pictures sheets)"), MANUAL)
q4 = box(X[7], 130, BW, 110, t("11. QA checks the", "staging link by hand", "(phone + laptop)", "OK or 'change this'"), MANUAL)
q5 = box(X[8], 130, 210, 110, t("12. Approve", "→ engine copies the test", "project onto the real one", "(backup first)"), MANUAL)

# Engine lane: run.py stages in order
e1 = box(X[0], 320, BW, 120, t("2. intake", "Claude reads the Excel", "layout once → rules;", "code applies them", "(private columns stay", "on the PC)"), DONE)
e2 = box(X[1], 320, BW, 120, t("answers", "stops until every", "question is answered", "(defaults filled in)"), DONE)
e3 = box(X[2], 320, BW, 120, t("5. naming", "Figma names vs Excel", "→ Excel back: rename,", "missing pictures,", "ISO name suggestions"), DONE)
e4 = box(X[3], 320, BW, 120, t("6. pictures", "match by name,", "each picture uploaded", "once, shared by its", "floors"), DONE)
e5 = box(X[4], 320, BW, 120, t("7. template", "library template:", "copied exactly", "(+ 2 parts it skips)", "FRESH: matching", "default set"), DONE)
e6 = box(X[5], 320, BW, 120, t("8. brand", "accent colour + font", "from the answers"), DONE)
e7 = box(X[6], 320, BW, 120, t("9. layout + fixes", "arrows from tower", "outlines; sync copies;", "pack button rows;", "snap loose widgets"), DONE)
e8 = box(X[7], 320, BW, 120, t("10. audit (self-test)", "every page × 4 sizes:", "overlap, gaps, moves,", "edges, tiny text, words", "+ outline-edge check"), DONE)
e9 = box(X[8], 320, 210, 120, t("fix loop", "fix_outlines.py pulls", "outlines onto the", "building; fixers rerun;", "re-measure until 0 FAIL"), DONE)

# Not built yet
nb = box(X[0], 470, 360, 80, t("NOT BUILT YET: new project from scratch", "create towers, floors, outlines, homes", "from Figma + Excel (today: existing projects)"), TODO, stroke=GREY)
cl = box(X[2], 470, 360, 80, t("NEXT: 'Convrse Light' template", "production look rebuilt on staging, audited,", "saved in the library = default choice"), TODO, stroke=GREY)
ad = box(X[4], 470, 360, 80, t("NEXT: 'everything matches' audit rule", "flags leftovers of another brand's template", "and mixed block styles"), TODO, stroke=GREY)

# Configurator lane
a1 = box(X[0], 670, BW, 90, t("Login", "company login service", "(token, never printed)"), DONE)
a2 = box(X[2], 670, BW, 90, t("Template library", "'Choose a flow template'", "save / apply"), DONE)
a3 = box(X[3], 670, BW, 90, t("Upload link →", "picture → preview;", "set on each home"), DONE)
a4 = box(X[4], 670, 2 * BW + 20, 90, t("Project settings", "widgets (all copies), button rows, floor outlines,", "page flow, theme — backup before every write"), DONE)
a5 = box(X[7], 670, BW, 90, t("Publish", "new version,", "rollback ready"), DONE)
a6 = box(X[8], 670, 210, 90, t("NEVER", "Launch, Delete, production", "(blocked in the code)"), NEVER, stroke=RED, bold=True)

# Flow arrows
edge(q1, e1, "files", ex=0.5, ey=1, nx=0.5, ny=0)
edge(e1, e2)
edge(e2, q2, "questions", ex=0.5, ey=0, nx=0.5, ny=1, color=GOLD)
edge(q2, e3, "answers", ex=0.9, ey=1, nx=0.15, ny=0)
edge(e3, q3, "Excel back", ex=0.8, ey=0, nx=0.5, ny=1, color=GOLD)
edge(q3, e3, "names fixed", ex=0.3, ey=1, nx=0.3, ny=0, dashed=True, color=GOLD)
edge(e3, e4)
edge(e4, e5)
edge(e5, e6)
edge(e6, e7)
edge(e7, a5, "publish", ex=0.7, ey=1, nx=0.2, ny=0, pts=((1359, 630), (1464, 630)))
edge(a5, e8, "live link", ex=0.6, ey=0, nx=0.6, ny=1)
edge(e8, e9, "FAIL", color=RED)
edge(e9, e7, "re-apply", ex=0.5, ey=0, nx=0.5, ny=0, dashed=True, color=RED, pts=((1725, 300), (1325, 300)))
edge(e8, q4, "0 FAIL", ex=0.5, ey=0, nx=0.5, ny=1, color=GREEN)
edge(q4, q5, "OK", color=GREEN)
edge(q4, e7, "change this", ex=0, ey=0.5, nx=0.7, ny=0, dashed=True, color=GOLD, pts=((1360, 185),))
edge(a1, a2, "token", ex=1, ey=0.5, nx=0, ny=0.5)

# Panels
Y = 810
box(40, Y, 460, 250, t(
    "ACCESS (what the engine needs)",
    "✓ Staging configurator login: .env.local (you typed it)",
    "✓ Claude CLI signed in on the engine PC: 2 short questions",
    "   per run (Excel layout, file names). No API key.",
    "✓ GitHub read: convrse-products (code reading only)",
    "✓ Chrome + Python (openpyxl, pillow, playwright, scipy)",
    "✓ Drive: you download the files",
    "✗ Figma: connector hits the Starter-plan limit;",
    "   a Figma token is needed for live reads",
    "✗ Production: never (by design)"), align="left")
box(520, Y, 460, 250, t(
    "SCRIPTS (engine/)",
    "run.py ............ the one command (all steps, resumable --from)",
    "intake.py ........ Excel + files → questions, units.csv",
    "naming_excel.py  Figma names → Excel back",
    "pictures.py ...... home pictures, upload once",
    "template.py ...... library templates save / apply",
    "brand.py .......... colour + font",
    "layout_planner / fixes.py ... arrows, copies, button rows",
    "ui_audit.py / edge_check.py / fix_outlines.py ... self-test",
    "promote.py ....... test → real after QA (backup first)"), align="left")
box(1000, Y, 420, 250, t(
    "WHAT COMES BACK",
    "work/intake/{slug}/report.md + questions + answers",
    "Figma_Naming_Check_{slug}.xlsx  (homes, rename,",
    "   ISO names, missing pictures, problems, how to name)",
    "work/audit/{slug}/audit.md + screenshots",
    "work/edges/{slug}/ outline-fit pictures",
    "work/runs/{slug}/status.json (progress, for a dashboard)",
    "work/run.log (every call, timed) · work/backups/"), align="left")
box(1440, Y, 420, 250, t(
    "PROVEN ON AVINASH KOTA (16 Dec)",
    "• 167 homes read exactly as the hand-checked list",
    "• 146 homes got pictures from 21 uploads",
    "• Floor-page gap + home overlaps fixed",
    "• 8 Tower A floors: outlines fixed (6 px → ≤3.6 px)",
    "• real project: published v19, audit clean except",
    "   phone gaps (configurator code change, drafted)",
    "• run from template step: ~50 s"), align="left")

for k, (fill, label, st) in enumerate(((DONE, "built and tested", NAVY), (MANUAL, "a person does it", NAVY),
                                       (TODO, "next / not built", GREY), (NEVER, "never", RED))):
    box(40 + k * 170, 1080, 150, 32, label, fill, stroke=st, size=11)

xml = ('<mxfile host="app.diagrams.net"><diagram name="Final flow" id="final">'
       f'<mxGraphModel dx="{W}" dy="1150" grid="1" gridSize="10" guides="1" tooltips="1" connect="1" arrows="1" fold="1" '
       f'page="1" pageScale="1" pageWidth="{W}" pageHeight="1150" math="0" shadow="0">'
       '<root><mxCell id="0"/><mxCell id="1" parent="0"/>' + "".join(cells) + "</root></mxGraphModel></diagram></mxfile>")
xml = xml.replace(chr(10), "&#xa;")
here = Path(__file__).parent
(here / "Inventory_Autopilot_Final_Flow.drawio").write_text(xml, encoding="utf-8")
c = zlib.compressobj(9, zlib.DEFLATED, -15)
raw = c.compress(urllib.parse.quote(xml, safe="").encode()) + c.flush()
(here / "open_final_flow.txt").write_text("https://viewer.diagrams.net/?lightbox=1&nav=1#R" + base64.b64encode(raw).decode(), encoding="utf-8")
print(here / "Inventory_Autopilot_Final_Flow.drawio")
