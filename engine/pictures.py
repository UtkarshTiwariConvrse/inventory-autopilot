"""Put the home pictures (ISOs) on every home, matched by name. Each picture is uploaded once.

  python engine/pictures.py <slug> <zip or folder> [--apply]

1. Unzips into work/pictures/<slug>/files (a folder is used as it is).
2. Sorts the pictures with the same naming rules as the file checker (intake_files.classify),
   so it works with the agreed Figma names and with raw Drive names.
3. Plans: home -> picture (lower level, and upper level for 2-level homes). Written to
   work/pictures/<slug>/plan.csv. Without --apply nothing is uploaded.
4. --apply: shrinks each picture (longest side 2400 px, keeps transparency), asks Studio for an
   upload link (POST inventory/upload-url), uploads, asks for the preview (process-image), then
   sets flatPlanUrl (and duplex + upper.flatPlanUrl) on each home (PUT inventory/units/<id>).
   Uploaded pictures are remembered in uploaded.json, so a re-run only does what is left.
Staging only; never deletes; homes that already have a picture are left alone unless --replace.
"""
from __future__ import annotations

import csv
import hashlib
import io
import json
import sys
import urllib.request
import zipfile
from pathlib import Path

from PIL import Image

sys.path.insert(0, str(Path(__file__).parent))
import intake_files as ifl  # noqa: E402
from studio_client import Studio, list_units, log  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
MAX_SIDE = 2400


def unpack(src: Path, out: Path) -> Path:
    if src.is_dir():
        return src
    dest = out / "files"
    if not dest.exists():
        with zipfile.ZipFile(src) as z:
            for m in z.infolist():                         # refuse paths that climb out of the folder
                target = (dest / m.filename).resolve()
                if not str(target).startswith(str(dest.resolve())):
                    raise SystemExit(f"unsafe path in zip: {m.filename}")
            z.extractall(dest)
    return dest


def shrink(path: Path) -> tuple[bytes, str, str]:
    with Image.open(path) as im:
        alpha = im.mode in ("RGBA", "LA") or "transparency" in im.info
        im = im.convert("RGBA" if alpha else "RGB")
        im.thumbnail((MAX_SIDE, MAX_SIDE))
        buf = io.BytesIO()
        if alpha:
            im.save(buf, "PNG", optimize=True)
            return buf.getvalue(), "image/png", ".png"
        im.save(buf, "JPEG", quality=88, optimize=True)
        return buf.getvalue(), "image/jpeg", ".jpg"


def plan(units: list[dict], roles: dict) -> list[dict]:
    renders = {}
    for f in roles["files"]:
        if f["role"] != "home_render" or f.get("duplicate_of"):
            continue
        for fl in f["floors"]:
            renders.setdefault((f["tower"], fl, f["flat"], f["level"] or "lower"), f)
    rows = []
    for u in units:
        t, fl, pos = u["towerId"], int(u["floorNumber"]), int(u["unitNumber"]) % 100
        lower = renders.get((t, fl, pos, "lower"))
        upper = renders.get((t, fl, pos, "upper"))
        rows.append({"home": f"{t}-{u['unitNumber']}", "_id": u["_id"],
                     "lower": lower["path"] if lower else "", "upper": upper["path"] if upper else "",
                     "has_picture": bool(u.get("flatPlanUrl"))})
    return rows


def main() -> None:
    slug, src = sys.argv[1], Path(sys.argv[2])
    apply, replace = "--apply" in sys.argv, "--replace" in sys.argv
    out = ROOT / "work" / "pictures" / slug
    out.mkdir(parents=True, exist_ok=True)
    folder = unpack(src, out)

    s = Studio()
    s.login()
    units = [u for u in list_units(s, slug) if u.get("towerId") and u.get("unitNumber")]
    files = [{**f, "_abs": str(folder / f["path"])} for f in ifl.scan(folder) if f["kind"] == "image"]
    print(f"{len(units)} homes on {slug}; {len(files)} pictures in {folder}")
    excel_like = [{"tower": u["towerId"], "floor": u["floorNumber"], "hasUpperLevel": bool(u.get("duplex"))
                   or int(u["floorNumber"]) == max(int(x["floorNumber"]) for x in units if x["towerId"] == u["towerId"])}
                  for u in units]
    roles = ifl.classify(files, excel_like)
    (out / "files.json").write_text(json.dumps(roles, indent=1), encoding="utf-8")
    rows = plan(units, roles)
    with (out / "plan.csv").open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=["home", "lower", "upper", "has_picture", "_id"])
        w.writeheader()
        w.writerows(rows)
    need = [r for r in rows if r["lower"] and (replace or not r["has_picture"])]
    missing = [r["home"] for r in rows if not r["lower"]]
    pics = sorted({r["lower"] for r in need} | {r["upper"] for r in need if r["upper"]})
    print(f"plan: {len(need)} homes to set from {len(pics)} pictures; {len(missing)} homes have no picture")
    if missing:
        print("  no picture:", ", ".join(missing[:25]) + (" ..." if len(missing) > 25 else ""))
    if not apply:
        print(f"Dry run. Plan in {out / 'plan.csv'}. Add --apply to upload.")
        return

    done_path = out / "uploaded.json"
    done = json.loads(done_path.read_text()) if done_path.exists() else {}
    for i, rel in enumerate(pics, 1):
        p = folder / rel
        digest = hashlib.sha1(p.read_bytes()).hexdigest()
        if digest in done:
            continue
        data, mime, ext = shrink(p)
        name = f"{Path(rel).stem[:60]}{ext}".replace(" ", "_")
        r = s._call("POST", s.cfg(f"/projects/{slug}/inventory/upload-url"), {"filename": name, "contentType": mime})
        req = urllib.request.Request(r["uploadUrl"], data=data, method="PUT", headers={"Content-Type": mime})
        with urllib.request.urlopen(req, timeout=300) as resp:
            if resp.status >= 300:
                raise SystemExit(f"upload failed for {rel}: {resp.status}")
        try:
            s._call("POST", s.cfg(f"/projects/{slug}/inventory/process-image"), {"key": r["key"]})
        except Exception:  # noqa: BLE001 - preview is best-effort, same as Studio
            pass
        done[digest] = r.get("assetId") or r["key"]
        done_path.write_text(json.dumps(done, indent=1))
        log("picture_uploaded", slug=slug, file=rel[-80:])
        print(f"  uploaded {i}/{len(pics)}", flush=True)

    asset = {rel: done[hashlib.sha1((folder / rel).read_bytes()).hexdigest()] for rel in pics}
    for r in need:
        body = {"flatPlanUrl": asset[r["lower"]]}
        if r["upper"]:
            body.update(duplex=True, upper={"flatPlanUrl": asset[r["upper"]]})
        s._call("PUT", s.cfg(f"/projects/{slug}/inventory/units/{r['_id']}"), body)
    log("pictures_set", slug=slug, homes=len(need), pictures=len(pics))
    print(f"Set pictures on {len(need)} homes. Publish to see them live.")


if __name__ == "__main__":
    main()
