"""Promote the checked test copy's layout onto the real project.
Copies only widgets, widgetsByStepId, pocketNavigation (button rows) and navigationFlow; backs up first.
Usage: python engine/promote.py <test-slug> <real-slug> [--publish]"""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent))
from studio_client import Studio, log

src, dst = sys.argv[1], sys.argv[2]
s = Studio(); s.login()
s.backup(dst)
a = s.inventory(src)
r = s.inventory(dst)
assert [x.get("id") for x in a["navigationFlow"]["steps"]] == [x.get("id") for x in r["navigationFlow"]["steps"]], "step ids differ"
sc = a["showcaseConfig"]
sections = {"widgets": sc["widgets"], "widgetsByStepId": sc["widgetsByStepId"]}
if sc.get("pocketNavigation"):
    sections["pocketNavigation"] = sc["pocketNavigation"]   # packed button rows (chrome anchors)
s.patch_showcase(dst, {"set": sections})
s._call("PUT", s.cfg(f"/projects/{dst}/inventory"), {"navigationFlow": a["navigationFlow"]})
log("promoted", src=src, dst=dst)
print("promoted layout", src, "->", dst)
if "--publish" in sys.argv:
    res = s.relaunch(dst, "Autopilot: floor/unit title bar fixed, arrows beside building, compass above zoom, single unit-status")
    print("publish:", {k: res.get(k) for k in ("version", "publishedVersion", "skipped") if k in res})
