#!/usr/bin/env python3
"""Assemble the slim Claude Code plugin tree published on the `plugin-dist` branch.

The repo root is ~30 MB of gallery renders, showcase props and history; the
plugin needs ~1 MB of it. This copies only what the plugin uses into --out,
as a self-contained marketplace (its marketplace.json points at "./"):

    skills/  claude/  rules/  snippets/  templates/  LICENSE files
    .claude-plugin/, .cursor-plugin/ and .codex-plugin/ manifests, the logo,
    live-session/ (the opt-in blender-live-session plugin: its manifests,
    mcp.json and skill), and a short README

    python scripts/build_plugin_dist.py --out DIR     # build (DIR must be absent or empty)
    python scripts/build_plugin_dist.py --out DIR --force  # replace a previous build in DIR
    python scripts/build_plugin_dist.py --check       # build to a temp dir, verify, report size
    python scripts/build_plugin_dist.py --fingerprint DIR   # content hash, versions ignored

release.yml force-pushes the built tree as a single orphan commit to
`plugin-dist` on every release, so the branch never accumulates history.
Users add it with `/plugin marketplace add TMHSDigital/Blender-Developer-Tools@plugin-dist`.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import shutil
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
# live-session/ is the second plugin in the marketplace, blender-live-session:
# the Blender Lab MCP server (launched with uvx from a pinned upstream commit;
# GPL, so referenced, never vendored) and its skill. It is opt-in, so the core
# plugin starts no server (#483).
# tools/ carries bpy_lint.py, the stdlib scanner for the rules (#534);
# hooks/hooks.json runs it after each Claude Code edit (#609); commands/ holds
# the /blender-lint, /blender-port and /blender-new-addon commands (#610).
DIRS = ("skills", "claude", "exports", "rules", "snippets", "templates", "tools", "hooks",
        "commands", "live-session")
# The Cursor manifest ships too, so Cursor users can install the same slim
# tree as a local plugin (~/.cursor/plugins/local/) instead of the full repo.
# assets/favicon.svg is the Cursor manifest's "logo" and the Codex manifest's
# icon; the Codex manifest ships so Codex can install the same tree (#511).
FILES = ("LICENSE", ".claude-plugin/plugin.json",
         ".cursor-plugin/plugin.json", ".cursor-plugin/marketplace.json",
         ".codex-plugin/plugin.json", "assets/favicon.svg")
# marketplace.json entry -> source inside the dist tree.
DIST_SOURCES = {"blender-developer-tools": "./", "blender-live-session": "./live-session"}
# Repo files the dist ships after rewriting rather than copying: build() writes
# the Claude marketplace with dist-relative sources. They are not in FILES (a
# plain copy would ship the repo's sources) but they are still shipped (#535).
REWRITTEN = (".claude-plugin/marketplace.json",)
# Every repo path the plugin ships. release.yml's plugin-content-changed.sh and
# release_notes.py read this (--list-paths), so a change to any shipped file,
# manifests and mcp.json included, counts as a plugin change (#494).
SHIPPED = DIRS + FILES + REWRITTEN
# Files build() generates with no repo source (the dist README).
GENERATED = ("README.md",)
MAX_BYTES = 2_000_000
IGNORE = shutil.ignore_patterns("__pycache__", "*.pyc")

DIST_README = """# Blender Developer Tools (Claude Code plugin build)

Generated from https://github.com/TMHSDigital/Blender-Developer-Tools by
`scripts/build_plugin_dist.py` on every release. Do not edit this branch; it
is force-pushed. It carries only what the plugin loads: skills, the
`blender-rules` skill generated from `rules/`, snippets, templates,
`tools/bpy_lint.py` (a stdlib linter with one detector per rule:
`python tools/bpy_lint.py <add-on dir>`) and licenses. `live-session/` is a second, opt-in plugin, `blender-live-session`:
it registers the official Blender Lab MCP server (needs `uv`, and the MCP
add-on enabled in a running Blender 5.1+) and adds a skill for using it safely.
Examples, the showcase and the gallery live on `main`.

```text
/plugin marketplace add TMHSDigital/Blender-Developer-Tools@plugin-dist
/plugin install blender-developer-tools@blender-developer-tools
/plugin install blender-live-session@blender-developer-tools   # optional
```

Cursor: clone this branch into `~/.cursor/plugins/local/blender-developer-tools`
and reload the window (Customize then lists the {skill_count} skills and {rule_count} rules).

Skills reference bundled files as `${CLAUDE_PLUGIN_ROOT}/snippets/...`, which
Claude Code expands to this plugin's install directory. In Cursor, read it as
the root of this clone. Other repo links are pinned to the release tag.
"""


REPO_URL = "https://github.com/TMHSDigital/Blender-Developer-Tools"
# Skills Claude Code loads get links into the installed plugin instead of main,
# so a pinned install reads the snippet it shipped with, offline (#394).
# Claude Code substitutes ${CLAUDE_PLUGIN_ROOT} in plugin skill content.
_LOCAL_LINK = re.compile(re.escape(REPO_URL) + r"/(?:blob|tree)/main/((?:snippets|templates|rules|claude|skills|tools)(?:/[^\s)`\"'#]*)?)")
_MAIN_LINK = re.compile(re.escape(REPO_URL) + r"/(blob|tree)/main/")
_LOCAL_REF = re.compile(r"\$\{CLAUDE_PLUGIN_ROOT\}/([^\s)`\"'#]+)")
TEXT_SUFFIXES = {".md", ".mdc", ".py", ".toml"}

# The release rewrites only "version" values in the manifests and the release
# tag in pinned links, so a build whose fingerprint matches the published
# branch carries no new plugin content.
_VERSION = re.compile(rb'("version"\s*:\s*")[^"]*(")')
_TAG = re.compile(rb"(/(?:blob|tree)/)v\d+\.\d+\.\d+/")


def rewrite_links(text: str, tag: str, local: bool) -> str:
    """Point repo links at the installed plugin (`local`) or at the release tag."""
    if local:
        text = _LOCAL_LINK.sub(r"${CLAUDE_PLUGIN_ROOT}/\1", text)
    return _MAIN_LINK.sub(lambda m: f"{REPO_URL}/{m.group(1)}/{tag}/", text)


def fingerprint(tree: Path) -> str:
    """sha256 over every file's path and bytes, with manifest versions blanked
    and line endings normalized. Equal fingerprints mean a release would
    publish nothing new to plugin users (#350)."""
    h = hashlib.sha256()
    for p in sorted(q for q in tree.rglob("*") if q.is_file() and ".git" not in q.parts):
        data = p.read_bytes().replace(b"\r\n", b"\n")
        if p.suffix == ".json":
            data = _VERSION.sub(rb"\1\2", data)
        elif p.suffix in TEXT_SUFFIXES:
            data = _TAG.sub(rb"\1", data)
        h.update(p.relative_to(tree).as_posix().encode() + b"\0" + data + b"\0")
    return h.hexdigest()


def unsafe_out(out: Path, force: bool) -> str | None:
    """Why `out` must not be deleted, or None when building there is safe.

    build() replaces `out` wholesale, so refuse anything that is the repo,
    contains the repo, or is a git checkout, and only replace a non-empty
    directory when the caller asked for it with --force.
    """
    out = out.resolve()
    if out == ROOT or out in ROOT.parents:
        return f"{out} is the repository or one of its parents"
    if (out / ".git").exists():
        return f"{out} contains a .git directory"
    if out.exists() and not out.is_dir():
        return f"{out} exists and is not a directory"
    if out.is_dir() and any(out.iterdir()) and not force:
        return f"{out} is not empty; pass --force to replace it"
    return None


def build(out: Path) -> int:
    if out.exists():
        shutil.rmtree(out)
    out.mkdir(parents=True)
    for d in DIRS:
        shutil.copytree(ROOT / d, out / d, ignore=IGNORE)
    for f in FILES:
        (out / f).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(ROOT / f, out / f)
    market = json.loads((ROOT / ".claude-plugin" / "marketplace.json").read_text(encoding="utf-8"))
    for entry in market["plugins"]:
        entry["source"] = DIST_SOURCES[entry["name"]]
    (out / ".claude-plugin" / "marketplace.json").write_text(
        json.dumps(market, indent=2) + "\n", encoding="utf-8", newline="\n")
    # Counts come from disk at build time, so adding a skill or rule does not
    # edit this script (#606).
    readme = (DIST_README
              .replace("{skill_count}", str(len(list((ROOT / "skills").glob("*/SKILL.md")))))
              .replace("{rule_count}", str(len(list((ROOT / "rules").glob("*.mdc"))))))
    (out / "README.md").write_text(readme, encoding="utf-8", newline="\n")
    tag = "v" + (ROOT / "VERSION").read_text(encoding="utf-8").strip()
    for p in out.rglob("*"):
        if p.is_file() and p.suffix in TEXT_SUFFIXES:
            text = p.read_text(encoding="utf-8")
            new = rewrite_links(text, tag, local=p.name == "SKILL.md")
            if new != text:
                p.write_text(new, encoding="utf-8", newline="")
    return sum(p.stat().st_size for p in out.rglob("*") if p.is_file())


def verify(out: Path, size: int) -> list[str]:
    errors = []
    plugin = json.loads((out / ".claude-plugin" / "plugin.json").read_text(encoding="utf-8"))
    skill_dirs = [out / "skills"] + [out / s for s in plugin.get("skills", [])]
    for d in skill_dirs:
        if not any(d.glob("*/SKILL.md")):
            errors.append(f"{d.relative_to(out)} has no SKILL.md")
    if not (out / "claude" / "skills" / "blender-rules" / "SKILL.md").is_file():
        errors.append("blender-rules skill missing")
    # The README's "Other agents" commands copy these (#376). Not agents/:
    # Claude Code would load every agents/*.md in the plugin as a subagent.
    for rel in ("exports/AGENTS.md", "exports/copilot/blender-python.instructions.md"):
        if not (out / rel).is_file():
            errors.append(f"{rel} missing (the README's other-agents commands copy it)")
    cursor = json.loads((out / ".cursor-plugin" / "plugin.json").read_text(encoding="utf-8"))
    if "mcpServers" in plugin or "mcpServers" in cursor:
        errors.append("the core plugin must not start an MCP server; that is "
                      "blender-live-session's job (#483)")
    live = out / "live-session"
    for kind in (".claude-plugin", ".cursor-plugin"):
        manifest = json.loads((live / kind / "plugin.json").read_text(encoding="utf-8"))
        mcp = manifest.get("mcpServers")
        if not (isinstance(mcp, str) and (live / mcp).is_file()):
            errors.append(f"live-session/{kind}/plugin.json mcpServers {mcp!r} missing from the dist")
        for rel in manifest.get("skills", []):
            if not (live / rel).is_file():
                errors.append(f"live-session/{kind} skills path {rel} missing from the dist")
    if not any((live / "skills").glob("*/SKILL.md")):
        errors.append("live-session/skills has no SKILL.md")
    for entry in json.loads((out / ".claude-plugin" / "marketplace.json")
                            .read_text(encoding="utf-8"))["plugins"]:
        src = entry["source"]
        if not (out / src / ".claude-plugin" / "plugin.json").is_file():
            errors.append(f"marketplace entry {entry['name']} source {src} has no plugin.json")
    for key in ("skills", "rules"):
        for rel in cursor.get(key, []):
            if not (out / rel).is_file():
                errors.append(f"Cursor manifest {key} path {rel} missing from the dist")
    for p in out.rglob("*"):
        if not (p.is_file() and p.suffix in TEXT_SUFFIXES):
            continue
        text = p.read_text(encoding="utf-8")
        rel = p.relative_to(out).as_posix()
        for target in _LOCAL_REF.findall(text):
            if not (out / target.rstrip(".,;:")).exists():
                errors.append(f"{rel} links ${{CLAUDE_PLUGIN_ROOT}}/{target}, which is not in the dist")
        if _MAIN_LINK.search(text):
            errors.append(f"{rel} still links the repo's main branch")
    if size > MAX_BYTES:
        errors.append(f"dist is {size} bytes, over the {MAX_BYTES} budget")
    return errors


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--out", type=Path)
    ap.add_argument("--check", action="store_true")
    ap.add_argument("--force", action="store_true",
                    help="replace a non-empty --out directory")
    ap.add_argument("--fingerprint", type=Path, metavar="DIR",
                    help="print the content fingerprint of a built tree and exit")
    ap.add_argument("--list-paths", action="store_true",
                    help="print every repo path the plugin ships, one per line, and exit")
    a = ap.parse_args(argv)
    if a.list_paths:
        print("\n".join(SHIPPED))
        return 0
    if a.fingerprint:
        print(fingerprint(a.fingerprint))
        return 0
    if not a.out and not a.check:
        ap.error("give --out DIR or --check")
    if a.out:
        reason = unsafe_out(a.out, a.force)
        if reason:
            print(f"::error::refusing to build into {reason}", file=sys.stderr)
            return 2
    with tempfile.TemporaryDirectory() as td:
        out = a.out or Path(td) / "dist"
        size = build(out)
        errors = verify(out, size)
        n = sum(1 for p in out.rglob("*") if p.is_file())
        for e in errors:
            print(f"::error::{e}", file=sys.stderr)
        print(f"plugin dist: {n} files, {size / 1e6:.2f} MB" + ("" if errors else " ok"))
        return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
