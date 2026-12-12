#!/usr/bin/env python3
"""Generate the agent-readable copies of rules/*.mdc.

Only Cursor reads .mdc rules. This writes the same plain-markdown summary (one
section per rule: description, load scope, link to the full rule with its
Wrong/Right examples) to four places:

- claude/skills/blender-rules/SKILL.md: a skill the plugin ships
  (.claude-plugin/plugin.json "skills"), so plugin users get the rules with no
  second clone; Claude loads it when writing or reviewing bpy code.
- claude/blender-rules.md: for always-on use, imported from a project's
  CLAUDE.md with ``@path/to/Blender-Developer-Tools/claude/blender-rules.md``.
- exports/AGENTS.md: for agents that read AGENTS.md (Codex, Windsurf, Gemini
  CLI, Copilot's coding agent); append it to a project's AGENTS.md (#376).
- exports/copilot/blender-python.instructions.md: a GitHub Copilot path-scoped
  instructions file (``applyTo: "**/*.py"``, the rules' own scope) for a
  project's .github/instructions/.

Links are absolute GitHub URLs so they open from an installed plugin, a
checkout, or a CLAUDE.md import alike.

    python scripts/build_claude_rules.py          # rewrite the file
    python scripts/build_claude_rules.py --check  # exit 1 if it is stale (CI)
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
OUT = REPO / "claude" / "blender-rules.md"
SKILL_OUT = REPO / "claude" / "skills" / "blender-rules" / "SKILL.md"
AGENTS_OUT = REPO / "exports" / "AGENTS.md"
COPILOT_OUT = REPO / "exports" / "copilot" / "blender-python.instructions.md"
COPILOT_FRONT = """---
applyTo: "**/*.py"
---

"""
RULE_URL = "https://github.com/TMHSDigital/Blender-Developer-Tools/blob/main/rules/"
# The plugin skill's description is what makes Claude Code load the rules, so
# it names every rule's topic. One entry per rules/*.mdc stem; a rule without
# one fails the build (#618: five newer rules were missing from a hand-kept
# description).
TOPICS = {
    "always-free-bmesh": "bmesh leaks",
    "prefer-data-over-ops-in-loops": "bpy.ops in loops",
    "prefer-temp-override-over-context-copy": "deprecated context-copy overrides",
    "use-foreach-set-for-bulk-data": "bulk mesh writes",
    "type-annotate-props-and-defend-context": "prop annotations and context guards",
    "target-extensions-platform-format": "Extensions manifest",
    "validate-imported-mesh-scale": "import scale",
    "no-unapplied-modifiers-on-export": "export modifiers",
    "use-correct-axis-rna-per-exporter": "glTF/FBX axis RNA",
    "no-bgl": "the removed bgl module",
    "no-removed-normals-api": "the normals API removed in 4.1",
    "no-legacy-vse-sequences": "VSE .sequences",
    "no-legacy-action-fcurves": "action.fcurves",
    "principled-v2-socket-names": "Principled v2 socket names",
    "no-nodes-modifier-idprop-inputs": "NodesModifier inputs on 5.2",
    "branch-eevee-engine-id": "the EEVEE engine id",
    "no-idprop-access-for-registered-props": "registered props read as ID properties",
    "branch-grease-pencil-datablocks": "grease_pencils vs grease_pencils_v3",
    "no-name-test-for-evaluated-mesh": "evaluated-mesh name tests",
    "no-version-string-checks": "version_string checks",
    "no-prefixed-gpu-builtin-shaders": "2D_/3D_ builtin shader names",
    "no-blf-size-dpi": "blf.size dpi",
    "no-node-group-socket-new": "node group inputs.new",
    "branch-use-nodes": "use_nodes on 5.x",
    "branch-compositor-node-tree": "the compositor node tree on 5.x",
    "branch-new-effect-length": "new_effect frame_end vs length",
}


def skill_front() -> str:
    stems = sorted(p.stem for p in (REPO / "rules").glob("*.mdc"))
    missing = [s for s in stems if s not in TOPICS]
    if missing:
        raise SystemExit(f"add a TOPICS entry in scripts/build_claude_rules.py for: {missing}")
    topics = ", ".join(TOPICS[s] for s in TOPICS if s in stems)
    return ("---\nname: blender-rules\n"
            f"description: Blender Python anti-pattern rules ({topics}). Use when writing, "
            "reviewing or fixing any bpy / Blender add-on or script code.\n---\n\n")


def parse(path: Path) -> tuple[str, list[str]]:
    text = path.read_text(encoding="utf-8").replace("\r\n", "\n")
    m = re.match(r"---\n(.*?)\n---\n", text, re.S)
    if not m:
        raise SystemExit(f"{path}: missing frontmatter")
    front = m.group(1)
    desc = re.search(r"^description:\s*(.+)$", front, re.M)
    if not desc:
        raise SystemExit(f"{path}: missing description")
    globs = re.findall(r'^\s+-\s+"?([^"\n]+)"?\s*$', front.split("globs:", 1)[-1], re.M)
    return desc.group(1).strip(), globs


# Where each output's reader finds the linter (#566). The plugin skill is read
# from an install, where Claude Code expands ${CLAUDE_PLUGIN_ROOT}; the others
# are read from a checkout or from the plugin-dist clone the README names bdt/.
LINT_PLUGIN = ('"${CLAUDE_PLUGIN_ROOT}/tools/bpy_lint.py"',
               "It ships with this plugin, whose hook also runs it after every Write or "
               "Edit of a .py file that imports bpy and shows you its findings "
               "(`BDT_LINT_HOOK=0` turns that off, #609).")
LINT_CHECKOUT = ("tools/bpy_lint.py",
                 "The path is relative to the Blender Developer Tools checkout; give its "
                 "full path when you run it from another project.")
LINT_CLONE = ("bdt/tools/bpy_lint.py",
              "`bdt/` is the `plugin-dist` clone these rules were copied from; adjust the "
              "path to where it lives.")


def lint_section(lint: tuple[str, str]) -> list[str]:
    path, where = lint
    return [
        "## Check your work",
        "",
        "After writing or changing Blender Python, run the linter over it. It has one",
        "detector per rule above, needs only the Python standard library, and does not",
        f"need Blender. {where}",
        "",
        "```text",
        f"python {path} <file or directory> --json",
        "```",
        "",
        "Exit 0 means no findings, 1 means findings (each names its rule and the skill",
        "that owns the fix), 2 is a usage error. For a finding that is intended, put",
        "`# bpy-lint: ignore[rule-name]` on that line or the line above, with the reason.",
        "",
        "A finding whose fix is a known rename names it. `--diff` prints, and `--fix`",
        "applies, the renames that are exact on both 4.5 LTS and 5.x (`.sequences` to",
        "`.strips` on a sequence editor, the 1:1 Principled socket renames); code that",
        "tests for the old name on purpose is left alone.",
        "",
    ]


def render(title: str = "Blender Developer Tools rules (Claude Code)",
           lint: tuple[str, str] = LINT_CHECKOUT) -> str:
    lines = [
        f"# {title}",
        "",
        "<!-- Generated by scripts/build_claude_rules.py from rules/*.mdc. Do not edit. -->",
        "",
        "Apply these when writing or reviewing Blender Python. Each rule links to the",
        "full version with Wrong/Right examples.",
        "",
    ]
    for path in sorted((REPO / "rules").glob("*.mdc")):
        desc, globs = parse(path)
        lines += [
            f"## {path.stem}",
            "",
            desc,
            "",
            f"Applies to: {', '.join(f'`{g}`' for g in globs) or 'n/a'}. Full rule: [`rules/{path.name}`]({RULE_URL}{path.name}).",
            "",
        ]
    lines += lint_section(lint)
    return "\n".join(lines).rstrip("\n") + "\n"


def outputs() -> dict[Path, str]:
    body = render()
    generic = render("Blender Developer Tools rules", LINT_CLONE)
    return {OUT: body, SKILL_OUT: skill_front() + render(lint=LINT_PLUGIN), AGENTS_OUT: generic,
            COPILOT_OUT: COPILOT_FRONT + generic}


def main(argv=None) -> int:
    import argparse
    ap = argparse.ArgumentParser(description=__doc__.strip().splitlines()[0])
    ap.add_argument("--check", action="store_true", help="exit 1 if a generated copy is stale")
    if ap.parse_args(argv).check:
        stale = []
        for path, new in outputs().items():
            old = path.read_text(encoding="utf-8").replace("\r\n", "\n") if path.exists() else ""
            if old != new:
                stale.append(path.relative_to(REPO).as_posix())
        if stale:
            print(f"{', '.join(stale)} stale; run python scripts/build_claude_rules.py",
                  file=sys.stderr)
            return 1
        print("rules exports (claude/, exports/AGENTS.md, exports/copilot/) are up to date")
        return 0
    for path, new in outputs().items():
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(new, encoding="utf-8", newline="\n")
        print(f"wrote {path.relative_to(REPO)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
