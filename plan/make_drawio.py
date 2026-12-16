"""Writes Inventory_Autopilot_Plan.drawio (open it in draw.io / app.diagrams.net)."""
from pathlib import Path
from xml.sax.saxutils import escape

DONE, DOING, TODO, LATER = "#d5f5e3", "#fff2cc", "#ffffff", "#eeeeee"
NAVY, GOLD, GREEN, RED = "#243d84", "#c9a227", "#1e8449", "#c0392b"
cells, n = [], [2]


def nid():
    n[0] += 1
    return f"c{n[0]}"


def box(x, y, w, h, text, fill=TODO, stroke=NAVY, bold=False, size=12, font="#1b2440"):
    i = nid()
    style = (f"rounded=1;whiteSpace=wrap;html=1;fillColor={fill};strokeColor={stroke};"
             f"fontColor={font};fontSize={size};{'fontStyle=1;' if bold else ''}arcSize=12;")
    cells.append(f'<mxCell id="{i}" value="{escape(text)}" style="{style}" vertex="1" parent="1">'
                 f'<mxGeometry x="{x}" y="{y}" width="{w}" height="{h}" as="geometry"/></mxCell>')
    return i


def lane(x, y, w, h, title):
    i = nid()
    style = (f"swimlane;horizontal=0;whiteSpace=wrap;html=1;fillColor={NAVY};fontColor=#ffffff;"
             f"strokeColor={NAVY};startSize=34;fontSize=13;fontStyle=1;swimlaneFillColor=#f7f8fc;")
    cells.append(f'<mxCell id="{i}" value="{escape(title)}" style="{style}" vertex="1" parent="1">'
                 f'<mxGeometry x="{x}" y="{y}" width="{w}" height="{h}" as="geometry"/></mxCell>')


def edge(a, b, label="", ex=None, ey=None, nx=None, ny=None, dashed=False, color=NAVY, pts=()):
    i = nid()
    st = (f"edgeStyle=orthogonalEdgeStyle;rounded=1;html=1;endArrow=block;strokeWidth=2;"
          f"strokeColor={color};fontSize=11;labelBackgroundColor=#ffffff;")
    if dashed:
        st += "dashed=1;"
    for k, v in (("exitX", ex), ("exitY", ey), ("entryX", nx), ("entryY", ny)):
        if v is not None:
            st += f"{k}={v};"
    geo = '<mxGeometry relative="1" as="geometry">'
    if pts:
        geo += '<Array as="points">' + "".join(f'<mxPoint x="{x}" y="{y}"/>' for x, y in pts) + "</Array>"
    geo += "</mxGeometry>"
    cells.append(f'<mxCell id="{i}" value="{escape(label)}" style="{st}" edge="1" parent="1" '
                 f'source="{a}" target="{b}">{geo}</mxCell>')


def t(*lines):
    return chr(10).join(lines)


box(40, 20, 1500, 56, "Inventory Autopilot: files in, finished inventory out (staging), QA approves",
    fill=NAVY, stroke=NAVY, bold=True, size=20, font="#ffffff")

lane(40, 100, 1500, 150, "QA / you")
lane(40, 270, 1500, 350, "Engine (Claude CLI on the PC)")
lane(40, 640, 1500, 140, "Configurator API (staging)")

# QA lane
q1 = box(110, 140, 170, 80, t("1. Drop files", "Excel, Figma link, plans,", "renders, logo, website"), DOING)
q2 = box(330, 140, 160, 80, t("3. Answer the", "questions once", "(cards with buttons)"))
q8 = box(1090, 140, 160, 80, t("9. Review page", "screenshots: OK", "or 'change this'"))
q9 = box(1300, 140, 200, 80, t("10. Staging link + QA PDF", "(production = human)"))

# Engine lane: one straight line, left to right
rules = box(110, 320, 170, 90, t("Rules + memory", "every past mistake", "= a rule or a check"), "#e8f0ff")
e2 = box(330, 320, 160, 90, t("2. File checker", "finds every gap,", "maps Excel columns"), DOING)
e4 = box(520, 320, 160, 90, t("4. Build", "from the master", "template"), DONE)
e5 = box(710, 320, 160, 90, t("5. Layout planner", "widgets placed from", "real outlines"), DONE)
e6 = box(900, 320, 160, 90, t("6. Brand from", "website: logo,", "colours, fonts"))
e7 = box(1090, 320, 160, 90, t("7. Self-test (live)", "alignment, overlaps,", "data, clicks"), DONE)
e7b = box(1300, 320, 200, 90, t("8. Fix loop", "re-apply + retest", "until 0 FAIL"), DONE)

# API lane: each call under the step that makes it
a1 = box(110, 675, 170, 80, t("Login", "(engine token,", ".env.local)"), DONE)
a2 = box(520, 675, 160, 80, t("Create project", "settings + homes", "+ outline links"), DONE)
a3 = box(710, 675, 160, 80, t("PATCH widgets", "(all 3 copies", "kept in step)"), DONE)
a4 = box(900, 675, 160, 80, t("Upload pictures", "(backgrounds", "removed)"))
a5 = box(1090, 675, 160, 80, t("Publish (Relaunch)", "backup first,", "rollback ready"), DONE)
a6 = box(1300, 675, 200, 80, t("Never: Launch, Delete,", "production", "(blocked in code)"), "#fde2e2", stroke=RED)

# flow
edge(q1, e2, "files", ex=1, ey=0.5, nx=0.25, ny=0)
edge(e2, q2, "questions", ex=0.75, ey=0, nx=0.75, ny=1)
edge(q2, e4, "answers", ex=1, ey=0.5, nx=0.5, ny=0)
edge(e4, e5)
edge(e5, e6)
edge(e6, a5, "publish", ex=1, ey=0.8, nx=0, ny=0.5, pts=((1075, 392), (1075, 715)))
edge(a5, e7, "live link", ex=0.5, ey=0, nx=0.5, ny=1)
edge(e7, e7b, "FAIL", color=RED)
edge(e7b, a3, "re-apply", ex=0.5, ey=1, nx=0.5, ny=0, dashed=True, color=GOLD, pts=((1400, 560), (790, 560)))
edge(e7, q8, "0 FAIL", ex=0.5, ey=0, nx=0.5, ny=1, color=GREEN)
edge(q8, q9, "OK", color=GREEN)
edge(q8, e5, "change this", ex=0, ey=0.5, nx=0.5, ny=0, dashed=True, color=GOLD, pts=((790, 180),))
edge(e4, a2, "API", ex=0.5, ey=1, nx=0.5, ny=0)
edge(e5, a3, "API", ex=0.5, ey=1, nx=0.5, ny=0)
edge(e6, a4, "API", ex=0.5, ey=1, nx=0.5, ny=0)
edge(a1, a2, "token", ex=1, ey=0.5, nx=0, ny=0.5)

# side panels
box(40, 810, 480, 200, t(
    "LOGINS NEEDED", "✓ Staging Configurator (.env.local): working", "✓ Figma token on this PC",
    "✓ GitHub read (UtkarshTiwariConvrse)", "• Claude CLI on the QA PC (for the app)",
    "• Drive: not needed (you download)"))
box(540, 810, 480, 200, t(
    "LOGGING POINTS (work/run.log → progress screen)", "files checked → project created → homes imported →",
    "outlines placed → pictures uploaded → brand applied →", "layout planned → published → self-test pass/fail →",
    "fix round N → ready for QA", "(each with time taken + screenshot)"))
box(1060, 810, 480, 200, t(
    "PROVEN ON AVINASH KOTA (test copy, 16 Dec)", "• Floor-page bug fixed by API, no code change",
    "• Arrows placed from tower outlines", "• 5 pages × 0 FAIL at 1536×730",
    "LATER (optional small code changes)", "• empty towers clickable • zoom/Back pinned by renderer"))

for k, (fill, label) in enumerate(((DONE, "done"), (DOING, "in progress"), (TODO, "to build"), (LATER, "later"))):
    box(40 + k * 150, 1030, 130, 34, label, fill, size=11)

xml = ('<mxfile host="app.diagrams.net"><diagram name="Inventory Autopilot" id="plan">'
       '<mxGraphModel dx="1600" dy="1100" grid="1" gridSize="10" guides="1" tooltips="1" connect="1" '
       'arrows="1" fold="1" page="1" pageScale="1" pageWidth="1600" pageHeight="1100" math="0" shadow="0">'
       '<root><mxCell id="0"/><mxCell id="1" parent="0"/>' + "".join(cells) +
       "</root></mxGraphModel></diagram></mxfile>")
out = Path(__file__).with_name("Inventory_Autopilot_Plan.drawio")
out.write_text(xml.replace(chr(10), "&#xa;"), encoding="utf-8")
print(out)
