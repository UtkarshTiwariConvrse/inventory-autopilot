"""Ask the locally logged-in Claude CLI for a structured answer (no API key).

ask(prompt, schema) -> dict. The CLI runs with no tools, so it only reads what we send.
Every call is logged (event, seconds) to work/run.log; prompts and answers are saved
under work/ai/ so a run can be audited and replayed.
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import time
from pathlib import Path

from studio_client import log

AI_DIR = Path(__file__).resolve().parent.parent / "work" / "ai"


class AIError(RuntimeError):
    pass


def _exe() -> str | None:
    """The real claude.exe. On Windows `claude` is a .cmd shim, and cmd.exe would treat any
    < > | & in our arguments (regex text in the schema) as shell syntax."""
    shim = shutil.which("claude")
    if shim and shim.lower().endswith(".cmd"):
        real = Path(shim).parent / "node_modules" / "@anthropic-ai" / "claude-code" / "bin" / "claude.exe"
        if real.exists():
            return str(real)
    return shim


def available() -> bool:
    return _exe() is not None


def ask(name: str, prompt: str, schema: dict, timeout: int = 300) -> dict:
    exe = _exe()
    if not exe:
        raise AIError("Claude CLI not found")
    AI_DIR.mkdir(parents=True, exist_ok=True)
    (AI_DIR / f"{name}.prompt.txt").write_text(prompt, encoding="utf-8")
    cmd = [exe, "-p", "--output-format", "json", "--tools", "", "--json-schema", json.dumps(schema)]
    model = os.environ.get("AUTOPILOT_MODEL")
    if model:
        cmd += ["--model", model]
    t0 = time.time()
    p = subprocess.run(cmd, input=prompt, capture_output=True, text=True, encoding="utf-8", timeout=timeout)
    secs = round(time.time() - t0, 1)
    try:
        msgs = json.loads(p.stdout)
        res = next(m for m in reversed(msgs if isinstance(msgs, list) else [msgs]) if m.get("type") == "result")
    except Exception as e:  # noqa: BLE001
        (AI_DIR / f"{name}.stdout.txt").write_text(p.stdout + "\n--- stderr ---\n" + p.stderr, encoding="utf-8")
        log("ai_error", name=name, secs=secs, err=(p.stderr or str(e))[:160])
        raise AIError(f"{name}: unreadable CLI output (exit {p.returncode})") from e
    out = res.get("structured_output")
    if res.get("is_error") or not isinstance(out, dict):
        log("ai_error", name=name, secs=secs, err=str(res.get("result"))[:120])
        raise AIError(f"{name}: {str(res.get('result'))[:200]}")
    (AI_DIR / f"{name}.answer.json").write_text(json.dumps(out, indent=2), encoding="utf-8")
    log("ai", name=name, secs=secs)
    return out
