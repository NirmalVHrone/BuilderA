"""Folder-format plugins (like Claude Code plugins) <-> PluginManifest.

Layout (all parts optional except the manifest)::

    my-plugin/
    ├── .agent-plugin/plugin.json      name, version, description, author, homepage, requires_env
    ├── agents/<id>.md                 chat agents (frontmatter + system prompt)
    ├── subagents/<id>.md              sub-agent skills (frontmatter + system prompt)
    ├── skills/<id>/SKILL.md           instruction skills (+ reference files in the same folder)
    ├── commands/<id>.md               Claude-style commands -> instruction skills
    ├── tools/<id>.json                HTTP tools
    ├── .mcp.json                      MCP servers, Claude Code format: {"mcpServers": {...}}
    └── knowledge/<id>/KNOWLEDGE.md    knowledge base metadata (+ any files in that folder = sources)

A Claude Code plugin (`.claude-plugin/plugin.json`) is read with Claude's meaning: `agents/*.md` are sub-agents.
Hooks and Claude Code built-in tool names (Read, Bash, ...) have no equivalent here and are reported in notes.

`${CLAUDE_PLUGIN_ROOT}` / `${PLUGIN_ROOT}` in MCP configs become the ROOT_TOKEN placeholder, which install replaces
with the folder the plugin's files are copied to.
"""

import base64
import io
import json
import os
import re
import shutil
import subprocess
import zipfile
from pathlib import Path, PurePosixPath
from typing import Any

import yaml

from . import knowledge
from .plugins import FORMAT, FORMAT_VERSION, PluginManifest

MANIFEST_DIRS = (".agent-plugin", ".claude-plugin")
ROOT_TOKEN = "{{PLUGIN_ROOT}}"
_ROOT_VARS = re.compile(r"\$\{(CLAUDE_PLUGIN_ROOT|PLUGIN_ROOT)\}")
MAX_UNZIPPED_BYTES = 200 * 1024 * 1024
MAX_SKILL_REFERENCE_BYTES = 200 * 1024
# Claude Code's built-in tool names (used in agents' `tools:`); they have no equivalent in Agent Builder.
CLAUDE_CODE_TOOLS = {"Read", "Write", "Edit", "MultiEdit", "Glob", "Grep", "LS", "Bash", "BashOutput", "KillShell", "WebFetch",
                     "WebSearch", "Task", "Agent", "TodoWrite", "NotebookEdit", "NotebookRead", "Skill", "SlashCommand", "AskUserQuestion"}
_TEXT_EXT = {".md", ".markdown", ".txt", ".json", ".yaml", ".yml", ".csv"}
_CLAUDE_MODELS = {"opus": ("anthropic", "claude-opus-5-5"), "sonnet": ("anthropic", "claude-sonnet-5-5"),
                  "haiku": ("anthropic", "claude-haiku-5-5"), "fable": ("anthropic", "claude-fable-5-2")}


class FolderError(ValueError):
    pass


# ---------------------------------------------------------------- helpers


def parse_frontmatter(text: str) -> tuple[dict, str]:
    """Split `---\\nyaml\\n---\\nbody` into (meta, body). Files without frontmatter return ({}, text)."""
    m = re.match(r"^﻿?---\s*\n(.*?)\n---\s*(?:\n|$)(.*)$", text, re.S)
    if not m:
        return {}, text.strip()
    try:
        meta = yaml.safe_load(m.group(1)) or {}
    except yaml.YAMLError:
        meta = _loose_frontmatter(m.group(1))  # Claude Code accepts e.g. unquoted colons in values
    if not isinstance(meta, dict):
        raise FolderError("Frontmatter must be a YAML mapping")
    return meta, m.group(2).strip()


def _loose_frontmatter(text: str) -> dict:
    """Fallback for frontmatter that isn't strict YAML: `key: value` lines, `- item` lists, continuation lines."""
    meta: dict[str, Any] = {}
    key = None
    for line in text.splitlines():
        km = re.match(r"^([A-Za-z0-9_-]+):\s?(.*)$", line)
        if km:
            key, val = km.group(1), km.group(2).strip()
            meta[key] = val.strip("'\"") if val else []
        elif key and re.match(r"^\s*-\s+", line) and isinstance(meta[key], list):
            meta[key].append(re.sub(r"^\s*-\s+", "", line).strip().strip("'\""))
        elif key and line.strip():
            prev = meta[key]
            meta[key] = (f"{prev} " if isinstance(prev, str) and prev else "") + line.strip()
    return meta


def render_frontmatter(meta: dict, body: str) -> str:
    meta = {k: v for k, v in meta.items() if v not in ("", None, [], {})}
    head = yaml.safe_dump(meta, sort_keys=False, allow_unicode=True, width=1000).strip() if meta else ""
    body = body.strip()
    if not head:
        return f"{body}\n"
    return f"---\n{head}\n---\n\n{body}\n" if body else f"---\n{head}\n---\n"


def as_list(v: Any) -> list[str]:
    """Frontmatter lists may be YAML lists or comma-separated strings (Claude uses `tools: Read, Grep`)."""
    if v is None:
        return []
    if isinstance(v, str):
        return [x.strip() for x in v.split(",") if x.strip()]
    return [str(x).strip() for x in v if str(x).strip()]


def find_root(base: Path, max_depth: int = 3) -> Path:
    """Locate the plugin root (the folder holding .agent-plugin/ or .claude-plugin/) at or below `base`."""
    candidates = [base] + [p for p in base.rglob("*") if p.is_dir() and len(p.relative_to(base).parts) <= max_depth]
    for c in candidates:
        if any((c / d / "plugin.json").is_file() for d in MANIFEST_DIRS):
            return c
    raise FolderError("No plugin manifest found (expected .agent-plugin/plugin.json or .claude-plugin/plugin.json)")


def _read(path: Path) -> str:
    return path.read_text(encoding="utf-8", errors="replace")


def _root_token(obj: Any) -> Any:
    if isinstance(obj, str):
        return _ROOT_VARS.sub(ROOT_TOKEN, obj)
    if isinstance(obj, list):
        return [_root_token(x) for x in obj]
    if isinstance(obj, dict):
        return {k: _root_token(v) for k, v in obj.items()}
    return obj


def substitute_root(obj: Any, root: str) -> Any:
    if isinstance(obj, str):
        return obj.replace(ROOT_TOKEN, root)
    if isinstance(obj, list):
        return [substitute_root(x, root) for x in obj]
    if isinstance(obj, dict):
        return {k: substitute_root(v, root) for k, v in obj.items()}
    return obj


def _mcp_servers(data: Any) -> dict[str, Any]:
    """Accept both {"mcpServers": {...}} and a flat {"name": {...}} map (both are used by Claude Code plugins)."""
    if not isinstance(data, dict):
        return {}
    if isinstance(data.get("mcpServers"), dict):
        data = data["mcpServers"]
    return {k: v for k, v in data.items() if isinstance(v, dict) and ("command" in v or "url" in v)}


# ---------------------------------------------------------------- folder -> manifest


def load_folder(root: Path) -> tuple[PluginManifest, list[str], str]:
    """Read a plugin folder. Returns (manifest, notes, format) where format is "folder" or "claude"."""
    manifest_dir = next((root / d for d in MANIFEST_DIRS if (root / d / "plugin.json").is_file()), None)
    if manifest_dir is None:
        raise FolderError("No plugin manifest found (expected .agent-plugin/plugin.json or .claude-plugin/plugin.json)")
    claude = manifest_dir.name == ".claude-plugin"
    try:
        meta = json.loads(_read(manifest_dir / "plugin.json"))
    except ValueError as exc:
        raise FolderError(f"{manifest_dir.name}/plugin.json is not valid JSON: {exc}") from exc
    author = meta.get("author", "")
    if isinstance(author, dict):
        author = author.get("name", "")

    notes: list[str] = []
    kbs, tools, skills, agents = [], [], [], []
    names = {"kb": {}, "tool": {}, "skill": {}}  # plain id -> internal ref, for resolving frontmatter references

    # knowledge/<id>/
    for d in sorted(p for p in (root / "knowledge").glob("*") if p.is_dir()):
        kmeta, kbody = parse_frontmatter(_read(d / "KNOWLEDGE.md")) if (d / "KNOWLEDGE.md").exists() else ({}, "")
        sources = [{"type": "url", "name": u, "url": u} for u in as_list(kmeta.get("urls"))]
        for f in sorted(p for p in d.rglob("*") if p.is_file() and p.name != "KNOWLEDGE.md" and not p.name.startswith(".")):
            rel = f.relative_to(d).as_posix()
            if f.suffix.lower() not in knowledge.SUPPORTED_EXTENSIONS:
                notes.append(f"knowledge/{d.name}/{rel}: unsupported file type, skipped")
                continue
            sources.append({"type": "file", "name": rel, "filename": f.name, "content_base64": base64.b64encode(f.read_bytes()).decode()})
        ref = f"kb:{d.name}"
        names["kb"][d.name] = ref
        kbs.append({"ref": ref, "name": kmeta.get("name") or d.name, "description": kmeta.get("description") or kbody[:500], "sources": sources})

    # tools/<id>.json (HTTP)
    for f in sorted((root / "tools").glob("*.json")):
        try:
            t = json.loads(_read(f))
        except ValueError as exc:
            raise FolderError(f"tools/{f.name} is not valid JSON: {exc}") from exc
        ref = f"http:{f.stem}"
        names["tool"][f.stem] = ref
        cfg = {k: t[k] for k in ("method", "url", "headers", "params") if k in t}
        tools.append({"ref": ref, "name": t.get("name") or f.stem, "description": t.get("description", ""), "type": "http", "config": cfg})

    # .mcp.json (Claude Code format)
    servers: dict[str, Any] = {}
    sources = [(root / ".mcp.json", ".mcp.json")]
    inline = meta.get("mcpServers")
    if isinstance(inline, str):  # plugin.json may point at another file
        target = (root / inline).resolve()
        if target.is_relative_to(root.resolve()):
            sources.append((target, inline))
    for path, label in sources:
        if path.is_file():
            try:
                data = json.loads(_read(path))
            except ValueError as exc:
                raise FolderError(f"{label} is not valid JSON: {exc}") from exc
            servers.update(_mcp_servers(data))
    if isinstance(inline, dict):
        servers.update(_mcp_servers(inline))
    if servers:
        for key, s in servers.items():
            kind = s.get("type") or s.get("transport") or ("stdio" if s.get("command") else "http")
            transport = {"http": "streamable_http", "streamable-http": "streamable_http", "streamable_http": "streamable_http", "sse": "sse"}.get(kind, "stdio")
            cfg = {"transport": transport, "command": s.get("command", ""), "args": s.get("args", []), "env": s.get("env", {}),
                   "url": s.get("url", ""), "headers": s.get("headers", {}), "enabled_tools": s.get("enabled_tools", [])}
            ref = f"mcp:{key}"
            names["tool"].setdefault(key, ref)
            tools.append({"ref": ref, "name": s.get("name") or key, "description": s.get("description", ""), "type": "mcp", "config": _root_token(cfg)})

    def add_skill(ref_id: str, name: str, desc: str, body: str, **extra):
        ref = f"skill:{ref_id}"
        if ref_id in names["skill"]:
            notes.append(f"Duplicate skill id '{ref_id}', second one skipped")
            return None
        names["skill"][ref_id] = ref
        skills.append({"ref": ref, "name": name, "description": desc, "instructions": body, **extra})
        return skills[-1]

    # skills/<id>/SKILL.md
    for d in sorted(p for p in (root / "skills").glob("*") if p.is_dir()):
        if not (d / "SKILL.md").exists():
            notes.append(f"skills/{d.name}: no SKILL.md, skipped")
            continue
        smeta, body = parse_frontmatter(_read(d / "SKILL.md"))
        refs, size = [], 0
        for f in sorted(p for p in d.rglob("*") if p.is_file() and p.name != "SKILL.md" and not p.name.startswith(".")):
            rel = f.relative_to(d).as_posix()
            if f.suffix.lower() in _TEXT_EXT and size + f.stat().st_size <= MAX_SKILL_REFERENCE_BYTES:
                size += f.stat().st_size
                refs.append(f"\n\n---\n## Reference file: {rel}\n\n{_read(f)}")
            else:
                notes.append(f"skills/{d.name}/{rel}: not included (scripts and binary files can't run here; text references are limited to 200 KB)")
        add_skill(d.name, smeta.get("name") or d.name, smeta.get("description", ""), body + "".join(refs), type="instructions")

    # commands/<id>.md -> instruction skills
    for f in sorted((root / "commands").glob("*.md")):
        cmeta, body = parse_frontmatter(_read(f))
        add_skill(f"command-{f.stem}", cmeta.get("name") or f.stem, cmeta.get("description") or f"Procedure from the /{f.stem} command.", body, type="instructions")
        notes.append(f"commands/{f.name}: imported as instruction skill '{cmeta.get('name') or f.stem}'")

    def model_of(m: dict) -> tuple[str, str]:
        provider, model = str(m.get("provider") or ""), str(m.get("model") or "")
        if model.lower() in _CLAUDE_MODELS:
            return _CLAUDE_MODELS[model.lower()]
        if model.lower() == "inherit":
            return provider, ""
        return provider, model

    def resolve(kind: str, items: list[str], where: str) -> list[str]:
        out, claude_tools = [], []
        for raw in items:
            if kind == "tool" and raw.split("(")[0] in CLAUDE_CODE_TOOLS:
                claude_tools.append(raw)
                continue
            if kind == "tool" and (raw.startswith("builtin:") or raw in ("calculator", "current_datetime", "fetch_webpage")):
                out.append(raw if raw.startswith("builtin:") else f"builtin:{raw}")
                continue
            key = raw.split(":", 1)[1] if raw.split(":", 1)[0] in ("mcp", "http", "kb", "skill") and ":" in raw else raw
            ref = names[kind].get(key)
            if ref:
                out.append(ref)
            else:
                notes.append(f"{where}: unknown {kind} '{raw}' ignored")
        if claude_tools:
            notes.append(f"{where}: Claude Code tools not available here, ignored: {', '.join(claude_tools)}")
        return out

    # sub-agents: subagents/*.md, and agents/*.md in Claude Code plugins
    sub_files = sorted((root / "subagents").glob("*.md")) + (sorted((root / "agents").glob("*.md")) if claude else [])
    pending_subs = []
    for f in sub_files:
        ameta, body = parse_frontmatter(_read(f))
        provider, model = model_of(ameta)
        s = add_skill(f.stem, ameta.get("name") or f.stem, ameta.get("description", ""), body, type="subagent", provider=provider, model=model)
        if s:
            pending_subs.append((s, ameta, f"{f.parent.name}/{f.name}"))
    for s, ameta, where in pending_subs:  # resolved after all tools/kbs are known
        s["tool_refs"] = resolve("tool", as_list(ameta.get("tools")), where)
        s["kb_refs"] = resolve("kb", as_list(ameta.get("knowledge")), where)

    # chat agents: agents/*.md (this app's format only)
    if not claude:
        for f in sorted((root / "agents").glob("*.md")):
            ameta, body = parse_frontmatter(_read(f))
            provider, model = model_of(ameta)
            where = f"agents/{f.name}"
            agents.append({"ref": f"agent:{f.stem}", "name": ameta.get("name") or f.stem, "description": ameta.get("description", ""),
                           "system_prompt": body, "provider": provider or "anthropic", "model": model,
                           "kb_refs": resolve("kb", as_list(ameta.get("knowledge")), where),
                           "skill_refs": resolve("skill", as_list(ameta.get("skills")), where),
                           "tool_refs": resolve("tool", as_list(ameta.get("tools")), where),
                           "guardrails": ameta.get("guardrails") or {}, "memory": bool(ameta.get("memory", False)),
                           "response_schema": ameta.get("response_schema") or {}})

    if (root / "hooks").exists() or "hooks" in meta:
        notes.append("hooks: not supported yet, skipped")
    for key in ("commands", "agents", "skills"):
        if key in meta:
            notes.append(f"plugin.json '{key}': custom locations are not supported; only the default folders were read")

    manifest = {
        "format": FORMAT, "format_version": FORMAT_VERSION,
        "name": meta.get("name") or root.name, "version": str(meta.get("version", "0.1.0")),
        "description": meta.get("description", ""), "author": author, "homepage": meta.get("homepage") or meta.get("repository", "") or "",
        "requires_env": as_list(meta.get("requires_env")),
        "knowledge_bases": kbs, "tools": tools, "skills": skills, "agents": agents,
    }
    if isinstance(manifest["homepage"], dict):
        manifest["homepage"] = manifest["homepage"].get("url", "")
    return PluginManifest.model_validate(manifest), notes, ("claude" if claude else "folder")


# ---------------------------------------------------------------- manifest -> folder


def _slug(s: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", s.lower()).strip("-") or "item"


def manifest_to_files(m: dict) -> dict[str, bytes]:
    """Render a manifest as plugin-folder files {relative path: bytes}."""
    files: dict[str, bytes] = {}
    put = lambda path, text: files.__setitem__(path, text.encode("utf-8"))  # noqa: E731
    ids: dict[str, str] = {}
    used: set[str] = set()

    def ident(ref: str, name: str) -> str:
        base = _slug(ref.split(":", 1)[-1] if ":" in ref else ref) or _slug(name)
        out, i = base, 2
        while out in used:
            out, i = f"{base}-{i}", i + 1
        used.add(out)
        ids[ref] = out
        return out

    put(".agent-plugin/plugin.json", json.dumps({k: m.get(k) for k in ("name", "version", "description", "author", "homepage", "requires_env") if m.get(k)}, indent=2) + "\n")

    for kb in m.get("knowledge_bases", []):
        d = f"knowledge/{ident(kb['ref'], kb['name'])}"
        urls = [s["url"] for s in kb.get("sources", []) if s["type"] == "url"]
        put(f"{d}/KNOWLEDGE.md", render_frontmatter({"name": kb["name"], "description": kb.get("description", ""), "urls": urls}, ""))
        taken: set[str] = set()
        for s in kb.get("sources", []):
            if s["type"] == "url":
                continue
            fname = (Path(s.get("filename") or s["name"]).name if s["type"] == "file" else f"{_slug(s['name'])}.md")
            stem, ext, i = Path(fname).stem, Path(fname).suffix, 2
            while fname in taken:
                fname, i = f"{stem}-{i}{ext}", i + 1
            taken.add(fname)
            files[f"{d}/{fname}"] = base64.b64decode(s["content_base64"]) if s["type"] == "file" else s["text"].encode("utf-8")

    mcp = {}
    for t in m.get("tools", []):
        tid = ident(t["ref"], t["name"])
        c = t["config"]
        if t["type"] == "http":
            put(f"tools/{tid}.json", json.dumps({"name": t["name"], "description": t.get("description", ""), **{k: c[k] for k in ("method", "url", "headers", "params") if k in c}}, indent=2) + "\n")
        else:
            entry: dict[str, Any] = {"name": t["name"], "description": t.get("description", "")}
            if c.get("transport", "stdio") == "stdio":
                entry.update({"command": c.get("command", ""), "args": c.get("args", []), "env": c.get("env", {})})
            else:
                entry.update({"type": "http" if c.get("transport") == "streamable_http" else "sse", "url": c.get("url", ""), "headers": c.get("headers", {})})
            if c.get("enabled_tools"):
                entry["enabled_tools"] = c["enabled_tools"]
            mcp[tid] = substitute_root(entry, "${PLUGIN_ROOT}")
    if mcp:
        put(".mcp.json", json.dumps({"mcpServers": mcp}, indent=2) + "\n")

    ref_id = lambda r: r if r.startswith("builtin:") else ids.get(r, r)  # noqa: E731
    for s in m.get("skills", []):
        ident(s["ref"], s["name"])
    for s in m.get("skills", []):
        sid = ids[s["ref"]]
        if s["type"] == "instructions":
            put(f"skills/{sid}/SKILL.md", render_frontmatter({"name": s["name"], "description": s.get("description", "")}, s.get("instructions", "")))
    for s in m.get("skills", []):
        if s["type"] == "subagent":
            put(f"subagents/{ids[s['ref']]}.md", render_frontmatter({
                "name": s["name"], "description": s.get("description", ""), "provider": s.get("provider", ""), "model": s.get("model", ""),
                "tools": [ref_id(r) for r in s.get("tool_refs", [])], "knowledge": [ref_id(r) for r in s.get("kb_refs", [])]}, s.get("instructions", "")))
    for a in m.get("agents", []):
        aid = ident(a["ref"], a["name"])
        put(f"agents/{aid}.md", render_frontmatter({
            "name": a["name"], "description": a.get("description", ""), "provider": a.get("provider", ""), "model": a.get("model", ""),
            "knowledge": [ref_id(r) for r in a.get("kb_refs", [])], "skills": [ref_id(r) for r in a.get("skill_refs", [])],
            "tools": [ref_id(r) for r in a.get("tool_refs", [])], "guardrails": a.get("guardrails") or {},
            "memory": bool(a.get("memory")) or "", "response_schema": a.get("response_schema") or {}}, a.get("system_prompt", "")))

    contents = "\n".join(f"- `{p}`" for p in sorted(files))
    put("README.md", f"# {m['name']}\n\n{m.get('description', '')}\n\nVersion {m.get('version', '')}"
                     f"{' · by ' + m['author'] if m.get('author') else ''}\n\n"
                     + (f"Requires in `backend/.env`: {', '.join('`' + e + '`' for e in m.get('requires_env', []))}\n\n" if m.get("requires_env") else "")
                     + f"## Files\n\n{contents}\n")
    return files


def zip_files(files: dict[str, bytes], top: str) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for path, data in sorted(files.items()):
            z.writestr(f"{top}/{path}", data)
    return buf.getvalue()


# ---------------------------------------------------------------- staging (zip / git)


def safe_extract_zip(data: bytes, dest: Path) -> None:
    """Extract a zip, rejecting absolute paths, `..` traversal, symlinks and zip bombs."""
    try:
        z = zipfile.ZipFile(io.BytesIO(data))
    except zipfile.BadZipFile as exc:
        raise FolderError("Not a valid .zip file") from exc
    total = 0
    with z:
        for info in z.infolist():
            name = PurePosixPath(info.filename)
            if name.is_absolute() or ".." in name.parts:
                raise FolderError(f"Unsafe path in zip: {info.filename}")
            if (info.external_attr >> 16) & 0o170000 == 0o120000:
                raise FolderError(f"Symlinks are not allowed in plugin zips: {info.filename}")
            total += info.file_size
            if total > MAX_UNZIPPED_BYTES:
                raise FolderError("Plugin zip is too large when extracted (limit 200 MB)")
        for info in z.infolist():
            target = dest / info.filename
            if info.is_dir():
                target.mkdir(parents=True, exist_ok=True)
                continue
            target.parent.mkdir(parents=True, exist_ok=True)
            with z.open(info) as src, open(target, "wb") as out:
                shutil.copyfileobj(src, out)


def git_clone(url: str, dest: Path, ref: str = "") -> None:
    if not re.match(r"^(https://|git@|ssh://)", url):
        raise FolderError("Git URL must start with https://, ssh:// or git@")
    cmd = ["git", "clone", "--depth", "1", "--quiet"] + (["--branch", ref] if ref else []) + ["--", url, str(dest)]
    try:
        # inherit the environment (proxy / CA settings), but never prompt for credentials
        subprocess.run(cmd, check=True, capture_output=True, text=True, timeout=180, env={**os.environ, "GIT_TERMINAL_PROMPT": "0"})
    except FileNotFoundError as exc:
        raise FolderError("git is not installed on the backend machine") from exc
    except subprocess.TimeoutExpired as exc:
        raise FolderError("git clone timed out") from exc
    except subprocess.CalledProcessError as exc:
        raise FolderError(f"git clone failed: {(exc.stderr or '').strip()[:300]}") from exc


def copy_plugin_files(src: Path, dest: Path) -> None:
    shutil.copytree(src, dest, ignore=shutil.ignore_patterns(".git", "__pycache__", "node_modules", ".DS_Store"), symlinks=False)
