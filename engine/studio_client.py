"""Configurator (Inventory Studio) API client for the engine.

- Reads the login from ../.env.local (STUDIO_EMAIL / STUDIO_PASSWORD). Never prints it.
- Logs in through Studio's own route (/api/auth/login), keeps the session cookie.
- Staging only. Launch, delete and production hosts are refused in code.
- Every call is written to work/run.log (method, path, status, time) for the progress screen.
"""
from __future__ import annotations

import http.cookiejar
import json
import time
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
BASE = "https://inventory-studio.staging.convrse.ai"
ENGINE = "https://api.staging.convrse.ai/engine/api/v1"
ALLOWED_HOSTS = {"inventory-studio.staging.convrse.ai"}
FORBIDDEN = ("/launch", "/inventory/godrej-fetch-all")   # never called by the engine
LOG = ROOT / "work" / "run.log"


def _env() -> dict[str, str]:
    out = {}
    for line in (ROOT / ".env.local").read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            k, v = line.split("=", 1)
            out[k.strip()] = v.strip()
    return out


def log(event: str, **data) -> None:
    LOG.parent.mkdir(parents=True, exist_ok=True)
    with LOG.open("a", encoding="utf-8") as f:
        f.write(json.dumps({"t": time.strftime("%H:%M:%S"), "event": event, **data}) + "\n")


class StudioError(RuntimeError):
    pass


class Studio:
    def __init__(self) -> None:
        assert BASE.split("/")[2] in ALLOWED_HOSTS, "not a staging host"
        self.jar = http.cookiejar.CookieJar()
        self.opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(self.jar))

    # -- plumbing ---------------------------------------------------------
    def _call(self, method: str, path: str, body=None, raw: bool = False):
        if any(bad in path for bad in FORBIDDEN):
            raise StudioError(f"refused: {path} is never called by the engine")
        if method == "DELETE":
            raise StudioError("refused: the engine never deletes")
        data = None
        headers = {"Accept": "application/json"}
        if getattr(self, "token", None):
            headers["Cookie"] = f"access_token={self.token}"
            headers["Authorization"] = f"Bearer {self.token}"
        if body is not None:
            data = json.dumps(body).encode()
            headers["Content-Type"] = "application/json"
        req = urllib.request.Request(BASE + path, data=data, method=method, headers=headers)
        t0 = time.time()
        try:
            with self.opener.open(req, timeout=120) as r:
                payload = r.read()
                status = r.status
        except urllib.error.HTTPError as e:
            payload, status = e.read(), e.code
        ms = int((time.time() - t0) * 1000)
        log("api", method=method, path=path.split("?")[0], status=status, ms=ms)
        if status >= 400:
            raise StudioError(f"{method} {path} -> {status}: {payload[:300].decode(errors='replace')}")
        if raw:
            return payload
        return json.loads(payload) if payload else None

    def login(self) -> dict:
        """Sign in at the engine (Studio's own /api/auth/login 500s on staging: no ENGINE_URL wired),
        then send the engine token to Studio as the same `access_token` cookie Studio would set."""
        env = _env()
        body = json.dumps({"email": env["STUDIO_EMAIL"], "password": env["STUDIO_PASSWORD"]}).encode()
        req = urllib.request.Request(ENGINE + "/auth/login", data=body, method="POST",
                                     headers={"Content-Type": "application/json", "Accept": "application/json"})
        t0 = time.time()
        try:
            with urllib.request.urlopen(req, timeout=60) as r:
                tok = json.loads(r.read())
                status = r.status
        except urllib.error.HTTPError as e:
            log("login", status=e.code, ms=int((time.time() - t0) * 1000))
            raise StudioError(f"engine login -> {e.code}: {e.read()[:200].decode(errors='replace')}")
        log("login", status=status, ms=int((time.time() - t0) * 1000))
        self.token = tok["accessToken"]
        # claims only (no signature check needed client-side); never print the token
        import base64
        part = self.token.split(".")[1]
        claims = json.loads(base64.urlsafe_b64decode(part + "=" * (-len(part) % 4)))
        return {k: claims.get(k) for k in ("isSuperAdmin", "isConvrseOps", "isTenantAdmin", "tenantSlug", "exp")}

    # -- configurator ------------------------------------------------------
    def cfg(self, path: str) -> str:
        return "/api/configurator" + path

    def config_full(self, slug: str) -> dict:
        return self._call("GET", self.cfg(f"/projects/{slug}/config-full"))

    def inventory(self, slug: str) -> dict:
        return self._call("GET", self.cfg(f"/projects/{slug}/inventory"))

    def duplicate(self, slug: str, body: dict) -> dict:
        return self._call("POST", self.cfg(f"/projects/{slug}/duplicate"), body)

    def patch_showcase(self, slug: str, sections: dict) -> dict:
        return self._call("PATCH", self.cfg(f"/projects/{slug}/inventory/showcase"), sections)

    def publish_status(self, slug: str) -> dict:
        return self._call("GET", self.cfg(f"/projects/{slug}/publish-status"))

    def relaunch(self, slug: str, remark: str) -> dict:
        st = self.publish_status(slug)
        if not st.get("hasUnpublishedChanges"):
            return {"skipped": "nothing to publish"}
        return self._call("POST", self.cfg(f"/projects/{slug}/relaunch"),
                          {"remark": remark, "expectedDraftHash": st.get("draftHash")})

    def versions(self, slug: str, limit: int = 5) -> list:
        return self._call("GET", self.cfg(f"/projects/{slug}/versions?limit={limit}"))

    def backup(self, slug: str) -> Path:
        """Save the whole project to disk before any write."""
        out = ROOT / "work" / "backups" / f"{slug}_{time.strftime('%Y%m%d_%H%M%S')}.json"
        out.parent.mkdir(parents=True, exist_ok=True)
        doc = {"config_full": self.config_full(slug), "inventory": self.inventory(slug)}
        try:  # home records too (pictures live on them); buyer/partner fields are left out
            r = self._call("GET", self.cfg(f"/projects/{slug}/inventory/units"))
            units = r.get("units", r) if isinstance(r, dict) else r
            keep = ("_id", "towerId", "floorNumber", "unitNumber", "floorTypeId", "polygonId", "status",
                    "flatPlanUrl", "flatPlanFrames", "duplex", "upper", "images")
            doc["units"] = [{k: u.get(k) for k in keep if k in u} for u in units or []]
        except StudioError:
            doc["units"] = None
        out.write_text(json.dumps(doc), encoding="utf-8")
        log("backup", slug=slug, file=str(out), bytes=out.stat().st_size)
        return out


if __name__ == "__main__":
    s = Studio()
    print("signed in:", s.login())
    print("publish status:", {k: v for k, v in s.publish_status("avinash-kota").items()
                              if k in ("hasUnpublishedChanges", "publishedVersion", "neverPublished")})
    print("backup:", s.backup("avinash-kota"))


# -- added: copy / import helpers -------------------------------------------
COPY_KEYS = ("aerial", "towers", "floorTypes", "mappingType", "inventoryTheme", "showcaseConfig",
             "gridConfig", "navigationFlow", "customPrimitives", "inventoryPreset")


def upload_csv(self: Studio, slug: str, csv_path: str) -> dict:
    import uuid
    b = "----autopilot" + uuid.uuid4().hex
    data = Path(csv_path).read_bytes()
    body = (f"--{b}\r\nContent-Disposition: form-data; name=\"file\"; filename=\"units.csv\"\r\n"
            f"Content-Type: text/csv\r\n\r\n").encode() + data + f"\r\n--{b}--\r\n".encode()
    req = urllib.request.Request(BASE + self.cfg(f"/projects/{slug}/inventory/csv"), data=body, method="POST",
                                 headers={"Content-Type": f"multipart/form-data; boundary={b}",
                                          "Cookie": f"access_token={self.token}",
                                          "Authorization": f"Bearer {self.token}", "Accept": "application/json"})
    t0 = time.time()
    try:
        with self.opener.open(req, timeout=300) as r:
            out, status = json.loads(r.read()), r.status
    except urllib.error.HTTPError as e:
        log("api", method="POST", path="/inventory/csv", status=e.code)
        raise StudioError(f"csv -> {e.code}: {e.read()[:300].decode(errors='replace')}")
    log("api", method="POST", path="/inventory/csv", status=status, ms=int((time.time() - t0) * 1000))
    return out


def copy_inventory(self: Studio, src_doc: dict, dst: str, csv_path: str) -> dict:
    try:
        self._call("POST", self.cfg(f"/projects/{dst}/inventory"), {"name": src_doc.get("name", dst)})
    except StudioError as e:
        if "409" not in str(e) and "exists" not in str(e).lower():
            raise
    body = {k: src_doc[k] for k in COPY_KEYS if k in src_doc}
    self._call("PUT", self.cfg(f"/projects/{dst}/inventory"), body)
    return upload_csv(self, dst, csv_path)


Studio.upload_csv = upload_csv
Studio.copy_inventory = copy_inventory


UNIT_DROP = {"_id", "__v", "createdAt", "updatedAt", "externalStatus", "bookedBy", "partnerWrite",
             "softHold", "parkingAlloc"}


def list_units(self: Studio, slug: str) -> list:
    u = self._call("GET", self.cfg(f"/projects/{slug}/inventory/units?limit=5000"))
    return u if isinstance(u, list) else u.get("units", u.get("items", []))


def copy_units(self: Studio, src: str, dst: str) -> int:
    if list_units(self, dst):
        raise StudioError(f"{dst} already has unit records; refusing to duplicate them")
    units = [{k: v for k, v in x.items() if k not in UNIT_DROP} for x in list_units(self, src)]
    out = self._call("POST", self.cfg(f"/projects/{dst}/inventory/units/bulk"), {"units": units})
    log("units_copied", src=src, dst=dst, count=out.get("created"))
    return out.get("created", 0)


Studio.list_units = list_units
Studio.copy_units = copy_units
