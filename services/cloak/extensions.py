"""AI-built extensions: proposals, checks, approval, install, rollback.

An *extension* is a small add-on to CLOAK: dashboard widgets (QML) and, optionally,
a backend (a FastAPI router mounted at /api/v1/ext/<id>/). The assistant can write
one on request; nothing is installed until the owner reviews it on screen and enters
their PIN.

What an extension can NOT do, by design:
* change the base OS, system packages, other extensions or CLOAK itself;
* import anything outside an allowlist, open files, run programs or reach the
  network directly (static checks below);
* skip review: every install and every update is a separate owner approval.

The static checks are a strong filter, not a sandbox: Python and QML cannot be fully
sandboxed in-process. Owner review is the real control, and SECURITY.md says so.
Milestone 6 moves extension backends into separate unprivileged processes.

Layout under the data directory:
    extensions/staging/<proposal>/   proposals waiting for review
    extensions/active/<id>/<version>/ installed versions (the newest is live)
    extensions/state.json            enabled extensions, versions and history
"""
from __future__ import annotations

import ast
import json
import re
import secrets
import shutil
import subprocess
import sys
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

ID_RE = re.compile(r"^[a-z][a-z0-9-]{2,31}$")
VERSION_RE = re.compile(r"^\d+\.\d+\.\d+$")
FILE_RE = re.compile(r"^[A-Za-z0-9_-]{1,40}\.(py|qml|json|md)$")
MAX_FILES = 12
MAX_BYTES = 200_000

PY_IMPORTS = {
    "json", "math", "re", "datetime", "random", "statistics", "collections", "itertools",
    "functools", "typing", "dataclasses", "enum", "string", "textwrap", "zoneinfo",
    "fastapi", "pydantic", "cloak.sdk",
}
PY_BANNED_NAMES = {
    "eval", "exec", "compile", "open", "__import__", "globals", "locals", "vars", "input",
    "breakpoint", "getattr", "setattr", "delattr", "memoryview", "exit", "quit",
}
QML_IMPORTS = {"QtQuick", "QtQuick.Layouts", "QtQuick.Controls.Basic"}
QML_BANNED = [
    "Qt.openUrlExternally", "XMLHttpRequest", "Qt.createQmlObject", "Qt.include", "file:",
    "Qt.quit", "Qt.exit", "import \"", "import '", "WebSocket", "Loader",
]

SDK_GUIDE = """Write a CLOAK extension. CLOAK is a touchscreen home hub (1280x800, dark theme).

An extension has:
- manifest.json: {"id": "kebab-case-id", "name": "...", "version": "1.0.0", "description": "...",
  "widgets": [{"id": "...", "title": "...", "file": "SomeWidget.qml"}], "backend": "backend.py" (optional)}
- QML widget files. Rules:
  * Only these imports: `import QtQuick`, `import QtQuick.Layouts`, `import QtQuick.Controls.Basic`.
  * The root is an `Item`. Declare `property var theme` and `property var api`; CLOAK sets them.
  * theme has colors (textPrimary, textSecondary, textMuted, accent, card, raised, divider, good, warning,
    critical), fontFamily, sizes (sizeHero 48, sizeTitle 28, sizeHeading 20, sizeBody 16, sizeSmall 13)
    and spacing (s2 8, s3 12, s4 16, s5 24).
  * Fetch data only through api: api.get(path, cb), api.post(path, body, cb), api.put(path, body, cb),
    api.del(path, cb), with cb(ok, data). Paths are under /api/v1, e.g. "/tasks", "/events", "/weather",
    or your backend at "/ext/<id>/...".
  * Never use XMLHttpRequest, Loader, WebSocket, Qt.openUrlExternally, or file: URLs.
  * The widget fills a card about 380x150 px. Keep it calm: text in theme colors, no gradients or glows.
- backend.py (optional): defines `router = APIRouter()` with FastAPI routes. CLOAK mounts it at
  /api/v1/ext/<id>/ and only signed-in users can call it.
  * Allowed imports: json, math, re, datetime, random, statistics, collections, itertools, functools,
    typing, dataclasses, enum, string, textwrap, zoneinfo, fastapi, pydantic, cloak.sdk.
  * Store data with the injected global `kv`: kv.get(key, default=None), kv.set(key, value), kv.delete(key)
    (values must be JSON-serialisable). No files, no subprocess, no network, no os, no eval/exec/open.
Keep it small and readable: the owner reviews every line before it is installed.
Call the submit_extension tool exactly once with the complete files."""


class ExtensionError(Exception):
    pass


@dataclass
class CheckResult:
    ok: bool
    problems: list[str] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)


# ---------------------------------------------------------------------------
# Static checks
# ---------------------------------------------------------------------------
def check_python(name: str, src: str) -> list[str]:
    problems = []
    try:
        tree = ast.parse(src, filename=name)
    except SyntaxError as e:
        return [f"{name}: syntax error on line {e.lineno}: {e.msg}"]
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for a in node.names:
                if a.name not in PY_IMPORTS:
                    problems.append(f"{name}:{node.lineno}: import of '{a.name}' is not allowed")
        elif isinstance(node, ast.ImportFrom):
            mod = ("." * node.level) + (node.module or "")
            if node.level or mod not in PY_IMPORTS:
                problems.append(f"{name}:{node.lineno}: import from '{mod}' is not allowed")
        elif isinstance(node, ast.Name) and node.id in PY_BANNED_NAMES:
            problems.append(f"{name}:{node.lineno}: '{node.id}' is not allowed")
        elif isinstance(node, ast.Attribute) and node.attr.startswith("__"):
            problems.append(f"{name}:{node.lineno}: access to '{node.attr}' is not allowed")
        elif isinstance(node, (ast.Global, ast.Nonlocal)) and any(n == "kv" for n in node.names):
            problems.append(f"{name}:{node.lineno}: 'kv' must not be reassigned")
    if not any(isinstance(n, ast.Assign) and any(getattr(t, "id", None) == "router" for t in n.targets)
               for n in tree.body):
        problems.append(f"{name}: must define `router = APIRouter()` at the top level")
    return problems


def check_qml(name: str, src: str) -> list[str]:
    problems = []
    for i, line in enumerate(src.splitlines(), 1):
        s = line.strip()
        if s.startswith("import "):
            mod = s.split()[1].strip("\"'")
            if mod not in QML_IMPORTS:
                problems.append(f"{name}:{i}: import of '{mod}' is not allowed")
    for bad in QML_BANNED:
        if bad in src and not bad.startswith("import"):
            problems.append(f"{name}: uses '{bad}', which extensions may not use")
    if "property var theme" not in src or "property var api" not in src:
        problems.append(f"{name}: must declare `property var theme` and `property var api`")
    if src.count("{") != src.count("}"):
        problems.append(f"{name}: braces don't balance")
    return problems


def _qmllint() -> str | None:
    for c in ("qmllint", "/usr/lib/qt6/bin/qmllint", "pyside6-qmllint"):
        if shutil.which(c):
            return shutil.which(c)
    return None


def check_extension(files: dict[str, str]) -> tuple[dict, CheckResult]:
    """Validate a proposed extension. Returns (manifest, result)."""
    res = CheckResult(ok=False)
    if not files or len(files) > MAX_FILES:
        res.problems.append(f"an extension has 1 to {MAX_FILES} files")
        return {}, res
    total = sum(len(v.encode()) for v in files.values())
    if total > MAX_BYTES:
        res.problems.append(f"files total {total} bytes; the limit is {MAX_BYTES}")
    for path in files:
        if not FILE_RE.match(path):
            res.problems.append(f"file name '{path}' is not allowed (letters, digits, - and _ only; .py .qml .json .md; no folders)")
    try:
        manifest = json.loads(files.get("manifest.json", ""))
        if not isinstance(manifest, dict):
            raise ValueError
    except ValueError:
        res.problems.append("manifest.json is missing or not valid JSON")
        return {}, res

    if not ID_RE.match(str(manifest.get("id", ""))):
        res.problems.append("manifest id must be 3-32 lowercase letters, digits or hyphens, starting with a letter")
    if not VERSION_RE.match(str(manifest.get("version", ""))):
        res.problems.append("manifest version must look like 1.0.0")
    for key in ("name", "description"):
        if not isinstance(manifest.get(key), str) or not manifest[key].strip():
            res.problems.append(f"manifest needs a {key}")
    widgets = manifest.get("widgets", [])
    if not isinstance(widgets, list) or len(widgets) > 4:
        res.problems.append("manifest widgets must be a list of up to 4")
        widgets = []
    for w in widgets:
        if not isinstance(w, dict) or not ID_RE.match(str(w.get("id", ""))) or w.get("file") not in files \
                or not str(w.get("file", "")).endswith(".qml") or not str(w.get("title", "")).strip():
            res.problems.append(f"widget entry {w!r} needs an id, a title and a .qml file that is included")
    backend = manifest.get("backend")
    if backend is not None and (backend not in files or not str(backend).endswith(".py")):
        res.problems.append("manifest backend must name an included .py file")
    if not widgets and backend is None:
        res.problems.append("an extension needs at least one widget or a backend")

    for path, src in files.items():
        if path.endswith(".py"):
            if path != backend:
                res.problems.append(f"{path}: only the backend file may be Python")
            res.problems += check_python(path, src)
        elif path.endswith(".qml"):
            res.problems += check_qml(path, src)

    lint = _qmllint()
    if lint and not res.problems:
        import tempfile
        with tempfile.TemporaryDirectory() as d:
            for path, src in files.items():
                if path.endswith(".qml"):
                    Path(d, path).write_text(src)
                    r = subprocess.run([lint, str(Path(d, path))], capture_output=True, text=True, timeout=60)
                    errs = [ln for ln in (r.stdout + r.stderr).splitlines() if "Error" in ln or "error" in ln.lower()[:10]]
                    if r.returncode != 0 and errs:
                        res.problems += [f"{path}: {ln.split(': ', 1)[-1]}" for ln in errs[:5]]
        res.notes.append("QML checked with qmllint")
    elif not lint:
        res.notes.append("qmllint not available: QML syntax will be checked when the widget loads")

    if backend in files and not res.problems:
        res.problems += _trial_import(files[backend])
        if not res.problems:
            res.notes.append("backend imported cleanly in a separate process")

    res.ok = not res.problems
    return manifest, res


def _trial_import(src: str) -> list[str]:
    """Import the backend in a throwaway process to catch errors at load time."""
    import tempfile
    pkg_root = str(Path(__file__).resolve().parents[1])
    with tempfile.TemporaryDirectory() as d:
        Path(d, "ext_backend.py").write_text(src)
        code = ("import sys; sys.path[:0] = [%r, %r]\n"
                "import cloak.sdk as s; import ext_backend as m\n"
                "from fastapi import APIRouter\n"
                "assert isinstance(m.router, APIRouter), 'router is not an APIRouter'\n") % (d, pkg_root)
        try:
            r = subprocess.run([sys.executable, "-I", "-c", code], capture_output=True, text=True, timeout=30)
        except subprocess.TimeoutExpired:
            return ["backend took more than 30 seconds to import"]
    if r.returncode != 0:
        last = (r.stderr.strip().splitlines() or ["unknown error"])[-1]
        return [f"backend failed to load: {last}"]
    return []


# ---------------------------------------------------------------------------
# Store, install and rollback
# ---------------------------------------------------------------------------
class ExtensionManager:
    def __init__(self, data_dir: Path):
        self.root = Path(data_dir) / "extensions"
        self.staging = self.root / "staging"
        self.active = self.root / "active"
        for d in (self.staging, self.active):
            d.mkdir(parents=True, exist_ok=True)
        self.state_path = self.root / "state.json"

    # state: {"installed": {id: {"version", "enabled", "history": [versions]}}}
    def state(self) -> dict:
        try:
            return json.loads(self.state_path.read_text())
        except (OSError, ValueError):
            return {"installed": {}}

    def _save(self, st: dict) -> None:
        tmp = self.state_path.with_suffix(".tmp")
        tmp.write_text(json.dumps(st, indent=2))
        tmp.replace(self.state_path)

    # ---- proposals --------------------------------------------------------
    def propose(self, files: dict[str, str], request: str, author: str, source: str) -> dict:
        manifest, check = check_extension(files)
        pid = secrets.token_hex(6)
        d = self.staging / pid
        (d / "files").mkdir(parents=True)
        for path, src in files.items():
            if FILE_RE.match(path):
                (d / "files" / path).write_text(src)
        current = self.state()["installed"].get(manifest.get("id", ""), {})
        meta = {
            "id": pid, "request": request, "author": author, "source": source, "created": time.time(),
            "manifest": manifest, "ok": check.ok, "problems": check.problems, "notes": check.notes,
            "replaces": current.get("version"),
        }
        (d / "proposal.json").write_text(json.dumps(meta, indent=2))
        return meta

    def proposals(self) -> list[dict]:
        out = []
        for d in sorted(self.staging.iterdir(), key=lambda p: p.stat().st_mtime, reverse=True):
            try:
                out.append(json.loads((d / "proposal.json").read_text()))
            except (OSError, ValueError):
                continue
        return out

    def proposal(self, pid: str) -> dict:
        if not re.fullmatch(r"[0-9a-f]{12}", pid):
            raise ExtensionError("No such proposal")
        d = self.staging / pid
        try:
            meta = json.loads((d / "proposal.json").read_text())
        except OSError as e:
            raise ExtensionError("No such proposal") from e
        meta["files"] = {p.name: p.read_text() for p in sorted((d / "files").iterdir())}
        return meta

    def discard(self, pid: str) -> None:
        self.proposal(pid)
        shutil.rmtree(self.staging / pid)

    def install(self, pid: str) -> dict:
        """Install an approved proposal. Re-checks the files on disk first."""
        meta = self.proposal(pid)
        manifest, check = check_extension(meta["files"])
        if not check.ok:
            raise ExtensionError("This proposal fails CLOAK's checks: " + "; ".join(check.problems[:3]))
        ext_id, version = manifest["id"], manifest["version"]
        st = self.state()
        cur = st["installed"].get(ext_id)
        if cur and cur["version"] == version:
            raise ExtensionError(f"{ext_id} {version} is already installed; the update needs a new version number")
        dest = self.active / ext_id / version
        if dest.exists():
            shutil.rmtree(dest)
        shutil.copytree(self.staging / pid / "files", dest)
        history = (cur or {}).get("history", [])
        if cur:
            history.append(cur["version"])
        st["installed"][ext_id] = {"version": version, "enabled": True, "history": history[-5:],
                                   "name": manifest["name"], "installed": time.time()}
        self._save(st)
        shutil.rmtree(self.staging / pid)
        return {"id": ext_id, "version": version, "previous": cur["version"] if cur else None}

    def rollback(self, ext_id: str) -> dict:
        st = self.state()
        cur = st["installed"].get(ext_id)
        if not cur:
            raise ExtensionError("That extension isn't installed")
        if cur["history"]:
            prev = cur["history"].pop()
            cur["version"] = prev
            cur["enabled"] = True
            result = {"id": ext_id, "version": prev}
        else:
            cur["enabled"] = False
            result = {"id": ext_id, "version": None}
        self._save(st)
        return result

    def set_enabled(self, ext_id: str, enabled: bool) -> None:
        st = self.state()
        if ext_id not in st["installed"]:
            raise ExtensionError("That extension isn't installed")
        st["installed"][ext_id]["enabled"] = enabled
        self._save(st)

    def remove(self, ext_id: str) -> None:
        st = self.state()
        if st["installed"].pop(ext_id, None) is None:
            raise ExtensionError("That extension isn't installed")
        shutil.rmtree(self.active / ext_id, ignore_errors=True)
        self._save(st)

    def live(self) -> list[dict]:
        """Enabled extensions with their manifest and the directory of the live version."""
        out = []
        for ext_id, info in self.state()["installed"].items():
            d = self.active / ext_id / info["version"]
            try:
                manifest = json.loads((d / "manifest.json").read_text())
            except (OSError, ValueError):
                continue
            out.append({"id": ext_id, "dir": d, "manifest": manifest, **info})
        return out

    def file(self, ext_id: str, name: str) -> Path:
        for e in self.live():
            if e["id"] == ext_id and e["enabled"] and FILE_RE.match(name):
                p = e["dir"] / name
                if p.is_file():
                    return p
        raise ExtensionError("No such file")


def load_backend(path: Path, kv: Any):
    """Import an installed backend file as a module and inject its kv store."""
    import importlib.util
    name = f"cloak_ext_{path.parent.parent.name.replace('-', '_')}_{path.parent.name.replace('.', '_')}"
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)  # type: ignore[union-attr]
    module.kv = kv
    return module
