<h1 align="center">Blender Developer Tools</h1>

---

<p align="center">
  <strong>Teach Cursor and Claude Code the Blender Python that actually runs on Blender 5.2 LTS and 4.5 LTS.</strong>
</p>

<p align="center">
  Skills and rules that stop AI agents writing the <code>bpy</code> that breaks: <code>bpy.context.copy()</code> operator overrides (removed in 4.0), <code>action.fcurves</code> on 5.x Slotted Actions, glTF exports that land on their back in every engine. Each contract is backed by a headless example that is smoke-tested on both LTS versions.
</p>

<p align="center">
  <code>/plugin marketplace add TMHSDigital/Blender-Developer-Tools@plugin-dist</code><br />
  <code>/plugin install blender-developer-tools@blender-developer-tools</code><br />
  <sub>Claude Code. Cursor and other agents: <a href="#quick-start">Quick start</a>.</sub>
</p>

<p align="center">
  <a href="https://github.com/TMHSDigital/Blender-Developer-Tools/releases"><img src="https://img.shields.io/github/v/release/TMHSDigital/Blender-Developer-Tools?style=flat-square&color=e87d0d&label=release" alt="Release" /></a>
  <a href="https://github.com/TMHSDigital/Blender-Developer-Tools/actions/workflows/blender-smoke.yml"><img src="https://img.shields.io/github/actions/workflow/status/TMHSDigital/Blender-Developer-Tools/blender-smoke.yml?branch=main&style=flat-square&label=blender%204.5%20%2B%205.2%20smoke" alt="Blender smoke tests" /></a>
  <a href="https://github.com/TMHSDigital/Blender-Developer-Tools/actions/workflows/validate.yml"><img src="https://img.shields.io/github/actions/workflow/status/TMHSDigital/Blender-Developer-Tools/validate.yml?branch=main&style=flat-square&label=validate" alt="Validate" /></a>
  <a href="#license"><img src="https://img.shields.io/badge/license-CC%20BY--NC--ND%204.0%20%2B%20MIT%20code-384d54?style=flat-square" alt="License: CC BY-NC-ND 4.0, with snippets and templates under MIT" /></a>
  <a href="https://github.com/sponsors/TMHSDigital"><img src="https://img.shields.io/badge/sponsor-%E2%99%A5-ea4aaa?style=flat-square&logo=githubsponsors&logoColor=white" alt="Sponsor TMHSDigital on GitHub Sponsors" /></a>
</p>

<p align="center">
  <strong>26 skills</strong> &nbsp;&bull;&nbsp; <strong>26 rules</strong> &nbsp;&bull;&nbsp; <strong>3 templates</strong> &nbsp;&bull;&nbsp; <strong>31 snippets</strong> &nbsp;&bull;&nbsp; <strong>69 examples</strong> &nbsp;&bull;&nbsp; <strong>80 showcase pieces</strong>
</p>

<p align="center">
  <a href="https://tmhsdigital.github.io/Blender-Developer-Tools/gallery/">Examples Gallery</a>
  &nbsp;&bull;&nbsp; <a href="#quick-start">Quick start</a>
  &nbsp;&bull;&nbsp; <a href="#examples-and-showcase">Examples</a>
  &nbsp;&bull;&nbsp; <a href="showcase/">Showcase</a>
  &nbsp;&bull;&nbsp; <a href="skills/">Skills</a>
  &nbsp;&bull;&nbsp; <a href="rules/">Rules</a>
  &nbsp;&bull;&nbsp; <a href="templates/">Templates</a>
  &nbsp;&bull;&nbsp; <a href="snippets/">Snippets</a>
  &nbsp;&bull;&nbsp; <a href="ROADMAP.md">Roadmap</a>
</p>

---

## Overview

This repository ships **26 skills, 26 rules, 3 templates, 31 snippets, 69 examples, and 80 showcase pieces** for Blender Python development targeting Blender 5.2 LTS (current LTS) with Blender 4.5 LTS fallback support. Blender 5.1 is prior stable; Blender 5.3, the newest release, runs in the weekly smoke.

The content is consumed by AI coding agents, installed as a plugin or read from a checkout. An optional second plugin registers the official [Blender Lab MCP server](https://www.blender.org/lab/mcp-server/) for live sessions (see [Live Blender session](#live-blender-session-mcp)); the server is referenced from upstream, not part of this repository, and nothing else depends on it. Cursor and Claude Code both install it as a plugin (see [Quick start](#quick-start)): Cursor loads the skills and applies `rules/*.mdc` wherever their scope globs match; Claude Code loads the skills and gets the rules through a generated `blender-rules` skill, since it does not read Cursor `.mdc` files. An agent picks a skill up when its description matches the task. Any agent that can read files in a workspace can use it the same way. There is no build step for the content — edit the Markdown and Python files directly.

| Layer | Role |
| --- | --- |
| **Skills** | Guided workflows: scaffolding, operators, panels, properties, mesh and bmesh, headless batch, slotted actions, geometry nodes, procedural materials, depsgraph queries, drivers and handlers, `bl_info` migration, video sequencer, imported-mesh cleanup, high-to-low baking, engine export presets, extension runtime and packaging, timers, modal operators and threading, GPU drawing and viewport overlays, porting add-ons to Blender 5, Grease Pencil v3, constraints and parenting, images and pixels, curves and text, compositor nodes, UV layers and mesh attributes |
| **Rules** | Guardrails for the most common AI mistakes: ops-in-loops, bmesh leaks, legacy `bl_info` only, prop assignments, deprecated context-copy override, per-element loops over bulk mesh data, import without scale check, export without evaluated geometry, mixed glTF/FBX axis RNA, and the 5.x breaks: `bgl`, the pre-4.1 normals API, `sequence_editor.sequences`, `action.fcurves`, 3.x Principled socket names, NodesModifier ID-property inputs, the EEVEE engine id |
| **Templates** | A working Extensions Platform add-on starter, a headless batch script starter, and a GLB-in engine-ready asset pipeline |
| **Snippets** | 31 small standalone Python files demonstrating canonical patterns, 5 to 75 lines each |
| **Examples** | Runnable headless scripts under [`examples/`](examples/). Each asserts an API contract and exits non-zero on failure. |
| **Showcase** | Proof that the skills compose: each piece under [`showcase/`](showcase/) is one headless Python script that builds a game prop and runs the whole asset pipeline (cleanup, high-to-low bake, LODs, convex collider, engine export), asserting measured budgets on every LTS. Not API examples. Conventions: [`showcase/README.md`](showcase/README.md) |

## Quick start

Neither agent needs a clone of `main`: both install the slim `plugin-dist` build. Clone the full repository only to [run the examples or contribute](#run-the-examples-or-contribute).

- **Cursor** — install it as a local plugin from the slim `plugin-dist` branch, then run **Developer: Reload Window**. **Customize** lists the 26 skills and 26 rules; the rules apply by glob scope and the agent loads a skill when its description matches the task.

  ```bash
  git clone --branch plugin-dist --single-branch https://github.com/TMHSDigital/Blender-Developer-Tools.git ~/.cursor/plugins/local/blender-developer-tools
  ```

  On Windows, in PowerShell (which does not expand `~` or `%USERPROFILE%` for `git`):

  ```powershell
  git clone --branch plugin-dist --single-branch https://github.com/TMHSDigital/Blender-Developer-Tools.git "$env:USERPROFILE\.cursor\plugins\local\blender-developer-tools"
  ```

  (Cursor skips symlinks that point outside that folder, so clone or copy rather than link.) Teams can import the repository as a team marketplace instead; it carries `.cursor-plugin/marketplace.json`. The plugin already applies the rules, so there is nothing to copy. Only to scope the pack to one project without the plugin, copy `skills/*` into that project's `.cursor/skills/` and `rules/*.mdc` into `.cursor/rules/` from a checkout; copying only the rules gives you no skills.
- **Claude Code** — install as a plugin, then run `/skills` to see all 26 skills plus `blender-rules`:

  ```text
  /plugin marketplace add TMHSDigital/Blender-Developer-Tools@plugin-dist
  /plugin install blender-developer-tools@blender-developer-tools
  ```

  `@plugin-dist` is a generated branch holding only what the plugin loads (about 0.3 MB, rebuilt on every release), so the add does not clone the gallery renders, showcase props and history on `main`. Adding the repo without `@plugin-dist` still works; the plugin itself installs from `plugin-dist` either way.

  Three slash commands run the pack's main jobs: `/blender-lint [path]` lints and explains each finding, `/blender-port <add-on>` walks the 5.x porting triage, and `/blender-new-addon <id> "<Name>"` scaffolds an add-on from the extension template.

  The plugin also ships a `PostToolUse` hook: after Claude writes or edits a `.py` file that imports `bpy`, it runs `tools/bpy_lint.py` over the file and hands the findings back to Claude (it needs Python 3.9+ on `PATH`; set `BDT_LINT_HOOK=0` to turn it off).

  Claude Code does not read Cursor `.mdc` rules, so the plugin ships them as the `blender-rules` skill (generated from `rules/`), which Claude loads when it writes or reviews bpy code. No second clone is needed. To keep the rules in context all the time instead, add `@/path/to/Blender-Developer-Tools/claude/blender-rules.md` to your project's `CLAUDE.md` from a checkout. Without the plugin, copy `skills/*` and `claude/skills/*` into your project's `.claude/skills/`.
- **Other agents (Codex, GitHub Copilot, Windsurf, Gemini CLI)** — clone the same slim build once, then copy into each project:

  ```bash
  git clone --branch plugin-dist --single-branch https://github.com/TMHSDigital/Blender-Developer-Tools.git bdt
  # Skills: agents that read .agents/skills/ (Codex, Cursor project skills)
  mkdir -p .agents/skills && cp -r bdt/skills/* .agents/skills/
  # Rules: agents that read AGENTS.md (Codex, Windsurf, Gemini CLI, Copilot's coding agent)
  cat bdt/exports/AGENTS.md >> AGENTS.md
  # Rules: GitHub Copilot path-scoped instructions (applies to **/*.py)
  mkdir -p .github/instructions && cp bdt/exports/copilot/blender-python.instructions.md .github/instructions/
  ```

  In PowerShell:

  ```powershell
  git clone --branch plugin-dist --single-branch https://github.com/TMHSDigital/Blender-Developer-Tools.git bdt
  New-Item -ItemType Directory -Force .agents\skills | Out-Null; Copy-Item -Recurse -Force bdt\skills\* .agents\skills\
  Get-Content bdt\exports\AGENTS.md -Encoding utf8 | Add-Content -Encoding utf8 AGENTS.md
  New-Item -ItemType Directory -Force .github\instructions | Out-Null; Copy-Item bdt\exports\copilot\blender-python.instructions.md .github\instructions\
  ```

  `exports/AGENTS.md` and the Copilot file are generated from `rules/` by `scripts/build_claude_rules.py`, and CI fails if they fall out of date. The plugin-dist build fails if either file is missing. The layouts follow each agent's documented conventions; CI does not run the agents themselves.

### Live Blender session (MCP)

A second, **opt-in** plugin in the same marketplace, `blender-live-session` ([`live-session/`](live-session/)), registers the official [Blender Lab MCP server](https://www.blender.org/lab/mcp-server/) as `blender`, so the agent can inspect and drive a running Blender: scene and object summaries, screenshots, viewport renders, `bpy` execution and bundled API docs. It also adds the `live-blender-session` skill, which has the agent read the scene before mutating it, save first, and hand back a script proven with `blender --background`. The core plugin starts no server, so installing it needs neither `uv` nor a running Blender.

The plugin launches the server with `uvx` from [projects.blender.org/lab/blender_mcp](https://projects.blender.org/lab/blender_mcp), pinned to a reviewed commit, and passes `--exclude-newer` so the server's dependencies resolve to the versions reviewed with that pin. A weekly CI job installs that exact command and checks that it answers `tools/list`. The server is GPL-licensed and is not copied into this repository. To use it:

1. Install [uv](https://docs.astral.sh/uv/getting-started/installation/) so `uvx` is on `PATH`. The first launch fetches and builds the server.
2. In **Blender 5.1 or newer** (the add-on's minimum, so 4.5 LTS has no live session), install the MCP add-on at the same reviewed commit: zip [`addon/blender_mcp_addon/`](https://projects.blender.org/lab/blender_mcp/src/commit/dbbf836ad4b1025f14a2b3b504c43903f39e0b04/addon/blender_mcp_addon) from the upstream repository and use **Edit → Preferences → Get Extensions → Install from Disk**. Start its server from the add-on preferences, or turn on auto-start. It listens on `localhost:9876`.
3. Install the plugin:
   - Claude Code: `/plugin install blender-live-session@blender-developer-tools`
   - Cursor: copy the `live-session/` folder of your `plugin-dist` clone to `~/.cursor/plugins/local/blender-live-session` and reload the window.
4. Optional: set `BLENDER_PATH` if `blender` is not on `PATH` (the `*_for_cli` tools use it to run background Blender), and `BLENDER_MCP_HOST`/`BLENDER_MCP_PORT` to move the socket.

The server runs whatever code the agent sends inside your Blender session, without guards, so attach it only to scenes you can afford to lose. Without the add-on running, the `blender` tools just report that they cannot connect. If you already registered the server yourself, install either that or this plugin, not both, so the tools are not listed twice.

### Run the examples or contribute

The examples, the showcase and the gallery live on `main` (the renders make a full clone several times larger than the tree's ~40 MB; `--depth 1` keeps it small), so clone it only to run them or to send a change:

```bash
git clone https://github.com/TMHSDigital/Blender-Developer-Tools.git
```

- **Get Blender** — download **5.2 LTS** (primary target) or **4.5 LTS** (supported fallback) from [blender.org/download/lts](https://www.blender.org/download/lts/); current stable lives at [blender.org/download](https://www.blender.org/download/). The `blender` command below is that binary — on macOS it is inside the app bundle at `/Applications/Blender.app/Contents/MacOS/Blender`.
- **Run an example** — every example is a self-checking headless script (exit non-zero on failure, no GPU needed for the check):

```bash
blender --background --python examples/bmesh-gear/bmesh_gear.py --
```

### Updating and uninstalling

Releases ship often; [CHANGELOG.md](CHANGELOG.md) lists what each one changed.

- **Claude Code plugin** — `/plugin marketplace update blender-developer-tools` refreshes the marketplace and its plugins (from a shell: `claude plugin update blender-developer-tools@blender-developer-tools`). Remove it with `/plugin uninstall blender-developer-tools`, then `/plugin marketplace remove blender-developer-tools`.
- **Cursor local plugin** and the **other-agents `bdt` clone** — `plugin-dist` is rebuilt as a single new commit and force-pushed on every release, so `git pull` refuses it ("unrelated histories"). Reset to the new build instead, then reload the Cursor window (for the `bdt` clone, re-run the copy commands above):

  ```bash
  git -C ~/.cursor/plugins/local/blender-developer-tools fetch origin plugin-dist
  git -C ~/.cursor/plugins/local/blender-developer-tools reset --hard FETCH_HEAD
  ```

  In PowerShell use `"$env:USERPROFILE\.cursor\plugins\local\blender-developer-tools"` for the `-C` path.

  Deleting the folder and cloning again does the same. Remove the folder to uninstall.
- **Checkout** (per-project Cursor copies, the optional always-on Claude rules import, examples) — `git pull` in the clone. Copied `.mdc` files do not update themselves: symlink `rules/*.mdc` into `.cursor/rules/` instead of copying, or re-copy after each pull. To uninstall, delete the copied or linked rules and the `@.../blender-rules.md` line from your `CLAUDE.md`.

## Supported Blender versions

| Version | Status |
| --- | --- |
| Blender 5.2 LTS | Primary target (current LTS; all examples assume 5.2 unless a 4.5 path is shown) |
| Blender 5.1 | Prior stable (weekly cron; PR via `needs-5.1` or manual dispatch) |
| Blender 4.5 LTS | Fallback supported (skills show both code paths where 4.x and 5.x APIs diverge) |

**Support policy.** The current LTS and the previous LTS are smoke-tested on every pull request and every push to `main`; the newest non-LTS stable runs on the weekly cron. When a new LTS ships, it becomes the primary target and the older of the two supported LTS lines leaves support in a release whose notes say so. Its code paths stay in the skills for that release, then go. CI follows the highest point release of each series, so a fix in a point release reaches the checks without a change here. Every week the examples also run against Blender's in-development daily builds (beta and alpha), and a failure there updates a "Blender X.Y compatibility" issue without blocking anything, so an upcoming API break is tracked before that version ships.

## Falsifiers

Every one of the 69 examples carries a **falsifier**: a flag that changes the
input so a real assertion fails. It never disables the assertion, skips the
check, or short-circuits to an error — it feeds the script something the
contract says must not pass, and the same check that guards the happy path
catches it.

```bash
# The contract holds: exit 0
blender --background --python examples/bmesh-gear/bmesh_gear.py --

# The falsifier: skip the extrude, so the topology no longer matches the
# closed form. The topology check fires and the script exits 3.
blender --background --python examples/bmesh-gear/bmesh_gear.py -- --no-extrude
```

This is what makes a green run mean something. An assertion that has only
ever passed witnesses nothing — it could be comparing a constant to itself.
Proving each one fails once, on demand, is the difference between a test
suite and a set of scripts that print "OK". Shipping an example requires
demonstrating the falsifier's non-zero exit and reporting the measured error.

`--check-pixels` and `--output` are not falsifiers; they select a code path
rather than break a contract. `--api` usually selects a path too, but forcing
the wrong era's path can be a version-gated falsifier: `gn-modifier-inputs`
registers `--api dict` (exit 5 on 5.2+) in its catalog row. Full conventions, including the
per-script exit-code model, are in
[`CONTRIBUTING.md`](CONTRIBUTING.md#exit-codes).

## Examples and showcase

**69 examples** in [`examples/`](examples/) are runnable, self-checking scripts: each asserts one API contract, carries a falsifier, and runs headless on Blender 5.2 LTS and 4.5 LTS in the `blender-smoke` workflow (three need 5.x and record a SKIP on 4.5: `gn-bundle-roundtrip`, `exit-pre-sidecar`, `gpu-offscreen-draw`) (5.1 and 5.3 on the weekly cron or by manual dispatch). Those whose contract is visible also render a still. **80 showcase pieces** in [`showcase/`](showcase/) exist to show the skills working together at production scale: each is a single headless script that models a game prop, then runs it through the same cleanup, bake, LOD, collider and export steps the skills teach, and fails if a measured budget (triangle counts, colliders, materials, real-world size) is missed. They are not API examples. Conventions: [`showcase/README.md`](showcase/README.md).

Browse both, with filters, full-size renders and each script's README, in the **[gallery](https://tmhsdigital.github.io/Blender-Developer-Tools/gallery/)**.

<p align="center">
  <a href="examples/grease-pencil-rosette/"><img src="examples/grease-pencil-rosette/preview.webp" width="24%" alt="Grease pencil rosette: five nested neon rose curves mounted as a sign on a brass-framed black lacquer board" /></a>
  <a href="examples/parent-inverse-orrery/"><img src="examples/parent-inverse-orrery/preview.webp" width="24%" alt="Parent inverse orrery: a brass tabletop orrery on a turned walnut base with a glowing gold sun and three mottled planets on riser posts" /></a>
  <a href="examples/compositor-glare/"><img src="examples/compositor-glare/preview.webp" width="24%" alt="Compositor glare: three neon rings with colored bloom halos" /></a>
  <a href="examples/image-pixels-testcard/"><img src="examples/image-pixels-testcard/preview.webp" width="24%" alt="Image pixels testcard: a studio monitor showing a procedural broadcast test card" /></a>
  <a href="showcase/apothecary-shelf/"><img src="showcase/apothecary-shelf/preview.webp" width="24%" alt="Apothecary shelf: a stained wooden shelf unit with an arched crest, gallery rails and three drawers, stocked with labelled glass bottles, flasks and glazed jars, on a dark studio floor" /></a>
  <a href="showcase/espresso-machine/"><img src="showcase/espresso-machine/preview.webp" width="24%" alt="Espresso machine: a brushed stainless E61 espresso machine with twin gauges, a chrome group head and a walnut-handled portafilter over a shot cup, cups on its warmer tray, beside a tamper, milk pitcher and knock box on a stone counter" /></a>
  <a href="showcase/wheelbarrow/"><img src="showcase/wheelbarrow/preview.webp" width="24%" alt="Wheelbarrow: a wooden tray with walls of stacked boards and iron straps, a spoked wheel, rear legs, and handles on a dark studio floor" /></a>
  <a href="showcase/farm-tractor/"><img src="showcase/farm-tractor/preview.webp" width="24%" alt="Farm tractor: green farm tractor in muddy ruts beside a puddle: long bonnet, barred grille, rusty exhaust stack, big rear tyres with mud-packed chevron lugs on cream rims with weights, small ribbed fronts." /></a>
</p>

## How content is organized

```
skills/<name>/SKILL.md   - 26 skill files, YAML frontmatter, one canonical pattern each
rules/<name>.mdc         - 26 rule files, anti-pattern + correction
templates/<name>/        - 3 template directories (extension-addon-template, headless-batch-script-template, ai-asset-pipeline-template)
snippets/<name>.py       - 31 standalone Python snippets, 5 to 75 lines each
examples/<name>/         - 69 example directories: script, README with exit codes and falsifier
showcase/<name>/         - 80 showcase pieces: budget-gated game props, script and README
claude/                  - generated Claude Code copies of the rules (blender-rules skill + import file)
```

## Using rules in Cursor

With the Cursor plugin installed, the `.mdc` files in `rules/` apply automatically when Cursor opens a Blender Python project, scoped by the `globs` in each rule's frontmatter. The 26 rules are:

- `prefer-data-over-ops-in-loops`: flags `bpy.ops.*` calls inside object iteration
- `always-free-bmesh`: flags `bmesh.new()` without paired `bm.free()` in `try`/`finally`
- `target-extensions-platform-format`: flags add-ons missing `blender_manifest.toml`
- `type-annotate-props-and-defend-context`: flags `bpy.props` assignment form and unguarded `context.active_object`
- `prefer-temp-override-over-context-copy`: flags `bpy.context.copy()` passed to operators (deprecated 3.2, removed 4.0)
- `use-foreach-set-for-bulk-data`: flags Python loops over `mesh.vertices` setting `co`, normals, or other per-element bulk data
- `validate-imported-mesh-scale`: flags glTF/FBX import then mesh work with no `transform_apply` and no unit-scale check
- `no-unapplied-modifiers-on-export`: flags export of objects with live modifiers when the export does not request evaluated geometry
- `use-correct-axis-rna-per-exporter`: flags `export_scene.gltf` calls that pass FBX `axis_forward` / `axis_up`, and `export_scene.fbx` calls that pass glTF `export_yup`
- `no-bgl`: flags `import bgl` or any `bgl.` call (removed in 5.x; the add-on fails to register)
- `no-removed-normals-api`: flags `use_auto_smooth`, `auto_smooth_angle`, `calc_normals_split()` and the other normals calls removed in 4.1
- `no-legacy-vse-sequences`: flags `sequence_editor.sequences` / `.sequences_all` (removed in 5.x; `.strips` / `.strips_all` exist on 4.5 too)
- `no-legacy-action-fcurves`: flags `action.fcurves`, `action.groups` and `action.id_root` (removed in 5.0; reach F-curves through the slot's channelbag)
- `principled-v2-socket-names`: flags Principled BSDF inputs by 3.x name (`Emission`, `Specular`, `Clearcoat`, ...) or by index (renamed in 4.0)
- `no-nodes-modifier-idprop-inputs`: flags `mod["Socket_N"] = value` on a Geometry Nodes modifier without a 5.2 version branch (the dict write raises on 5.2)
- `branch-eevee-engine-id`: flags a literal `'BLENDER_EEVEE_NEXT'` / `'BLENDER_EEVEE'` engine id without a 5.0 version branch
- `no-idprop-access-for-registered-props`: flags `scene["my_prop"]`, `.get("my_prop")` and `"my_prop" in x.keys()` for a `bpy.props` property the file registers (KeyError on 5.x; `keys()` and `get()` silently miss it)
- `branch-grease-pencil-datablocks`: flags `bpy.data.grease_pencils` / `grease_pencils_v3` without a version branch (legacy GPencil on 4.5, v3 on 5.x; `_v3` is gone in 5.x)
- `no-name-test-for-evaluated-mesh`: flags `==` / `!=` on the `.name` of an evaluated object or mesh (on 5.2 it keeps the original's name, so the test silently stops working)
- `no-version-string-checks`: flags `bpy.app.version_string` compared, sliced, parsed or given a string method; branch on the `bpy.app.version` tuple
- `no-prefixed-gpu-builtin-shaders`: flags `gpu.shader.from_builtin('2D_...')` / `('3D_...')` (ValueError on 5.x; use the unprefixed name)
- `no-blf-size-dpi`: flags `blf.size(font_id, size, dpi)` (the dpi argument raises TypeError since 4.0)
- `no-node-group-socket-new`: flags `.inputs.new` / `.outputs.new` on a node group (removed 4.0; use `interface.new_socket`)
- `branch-use-nodes`: flags `use_nodes = True` without a 4.x branch (deprecated on 5.x, still needed on 4.5)
- `branch-compositor-node-tree`: flags `scene.node_tree` without a version branch (`compositing_node_group` on 5.x)
- `branch-new-effect-length`: flags `new_effect(frame_end=)` / `(length=)` without a version branch (each exists on one side of 5.0)

Cursor: the plugin covers the rules (see [Quick start](#quick-start)); copying `rules/*.mdc` into a project's `.cursor/rules/` is only the per-project alternative without the plugin. Claude Code: the plugin ships the rules as the `blender-rules` skill.

## Checking code against the rules

`tools/bpy_lint.py` (stdlib only, shipped in the plugin) flags the pattern each rule names, with the owning skill:

```bash
python tools/bpy_lint.py my_addon/                   # path:line: rule: message [skill: ...]
python tools/bpy_lint.py my_addon/ --json            # for agents
python tools/bpy_lint.py my_addon/ --format github   # ::error annotations in GitHub Actions
```

It reads `.py` files and the ```` ```python ```` blocks of `.md` / `.mdc` files, at their line in the file. A block that shows an anti-pattern on purpose is skipped under a heading that says "Wrong", when it carries a `# WRONG` comment, or with `<!-- bpy-lint: wrong -->` in the three lines above its fence. The extension template ships a copy as `tests/bpy_lint.py` and runs it in its CI. Version-branch rules read the add-on's `blender_version_min` from the nearest `blender_manifest.toml` (or `--min-blender X.Y`): on a 5.0+ add-on a bare `'BLENDER_EEVEE'`, `bpy.data.grease_pencils` or `new_effect(length=...)` is correct and is not reported. Exit 0 means no findings, 1 findings, 2 usage. Silence a reviewed hit with `# bpy-lint: ignore[rule-name] <why>` on the line or the line above. The detectors are deliberately narrow: a clean run is not proof the code is right, so still run it on 4.5 LTS and 5.2 LTS.

## Using the templates

`templates/extension-addon-template/` is a working Blender extension. Copy the directory, edit `blender_manifest.toml` (id, version, name, maintainer, and `copyright`, which ships as the template author's), build it with `blender --command extension build --source-dir <dir> --output-dir dist`, and install the zip via Edit > Preferences > Get Extensions > Install from Disk (see the template's README); Install from Disk does not take a directory. The template registers an Operator, a Panel, and a PropertyGroup, and demonstrates the `register_classes_factory` pattern with symmetric `register()` and `unregister()`.

`templates/headless-batch-script-template/` is a working starter for unattended Blender batch jobs. It opens a `.blend`, optionally adds and applies a modifier to every mesh, and exports to glTF, with explicit exit codes for CI integration. Run with `blender --background <input.blend> --python-exit-code 1 --python script.py -- --output ...`.

`templates/ai-asset-pipeline-template/` is a working starter for a headless GLB-in / engine-ready-out job. It imports a GLB, runs the `ai-mesh-cleanup` order, emits an LOD chain and optional collider, and exports under a Unity, Godot, or Unreal glTF preset. Run with `blender --background --python pipeline.py -- --input ... --outdir ... --preset unity`.

## Snippets

Each snippet is a standalone Python file under `snippets/`. They are not loaded as a package. Open one, copy the relevant lines into your script, and adapt the names. Each file's header comment says what the pattern is for; most also cite the Blender API page it came from.

## Canonical references

| Resource | Use it for |
| --- | --- |
| [Blender 5.2 LTS Python API](https://docs.blender.org/api/current/) | Authoritative reference for current stable APIs |
| [Blender 5.1 Python API](https://docs.blender.org/api/5.1/) | Prior stable |
| [Blender 4.5 LTS Python API](https://docs.blender.org/api/4.5/) | LTS reference when targeting 4.5 |
| [Extensions Platform manual](https://docs.blender.org/manual/en/latest/advanced/extensions/index.html) | `blender_manifest.toml` schema, hosting, install flow |
| [developer.blender.org](https://developer.blender.org/) | Release notes, breaking change tracking, design docs |

When community content (Stack Overflow, older add-on source) conflicts with the official docs, prefer the docs. The 2.x to 4.x to 5.x churn around Actions, Extensions, and property handling has invalidated a lot of older material.

## Roadmap

See [ROADMAP.md](ROADMAP.md) for the candidate pool and what ships next. Releases are cut automatically from
conventional commits; the full history lives in [CHANGELOG.md](CHANGELOG.md).

## Contributing

Issues and pull requests are welcome — see [CONTRIBUTING.md](CONTRIBUTING.md) for the
workflow, [SECURITY.md](SECURITY.md) for reporting vulnerabilities, and
[CODE_OF_CONDUCT.md](CODE_OF_CONDUCT.md) for community standards. New examples must
follow the anatomy of [`examples/bmesh-gear/`](examples/bmesh-gear/) and the render
look in [`docs/VISUAL-STYLE.md`](docs/VISUAL-STYLE.md).

## License

Copyright (c) 2026 TM Hospitality Strategies.

- **Code you copy and adapt is MIT:** [`snippets/`](snippets/LICENSE) and [`templates/`](templates/LICENSE). Copy lines or whole files into your own projects, modify them, and ship the result commercially; keep the copyright notice with substantial copies.
- **Everything else is [CC-BY-NC-ND-4.0](LICENSE):** skills, rules, examples, showcase pieces, docs and the site. The license covers this material itself: do not redistribute modified copies of it, and do not sell or commercially republish it.

A `LICENSE` file inside a directory governs that directory.

The site's webfonts are third-party and not covered by either license: Inter, Barlow Condensed and JetBrains Mono ship under the SIL Open Font License 1.1, with each family's text beside the font files in [`scripts/site/fonts/`](scripts/site/fonts/) and on the published site.

### Can I use this to build a commercial or GPL add-on?

**Yes.** Using the skills and rules while you (or your AI agent) write your own add-on, script or pipeline, including paid and client work, is the intended use. The code you write with their guidance is yours, under whatever license you choose. Blender extensions must be GPL-compatible, and that is fine too: the add-on template ships with `license = ["SPDX:GPL-3.0-or-later"]` in its manifest, and its MIT license lets you relicense your copy under the GPL.

What the NC-ND terms restrict is redistributing this pack: republishing modified copies of the skills, rules, examples or showcase pieces, or selling them (for example, bundling them into a paid course or a paid skill pack). Code copied out of `snippets/` and `templates/` is MIT and carries no such limit; keep the copyright notice with substantial copies.
