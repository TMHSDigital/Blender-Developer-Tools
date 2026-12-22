<h1 align="center">Blender Developer Tools</h1>

<p align="center">
  <strong>Teach AI coding agents the Blender Python that actually runs on 5.2 LTS and 4.5 LTS.</strong>
</p>

<p align="center">
  <a href="https://github.com/TMHSDigital/Blender-Developer-Tools/releases"><img src="https://img.shields.io/github/v/release/TMHSDigital/Blender-Developer-Tools?style=flat-square&color=e87d0d&label=release" alt="Release" /></a>
  <a href="https://github.com/TMHSDigital/Blender-Developer-Tools/actions/workflows/blender-smoke.yml"><img src="https://img.shields.io/github/actions/workflow/status/TMHSDigital/Blender-Developer-Tools/blender-smoke.yml?branch=main&style=flat-square&label=blender%20smoke" alt="Blender smoke tests" /></a>
  <a href="https://github.com/TMHSDigital/Blender-Developer-Tools/actions/workflows/validate.yml"><img src="https://img.shields.io/github/actions/workflow/status/TMHSDigital/Blender-Developer-Tools/validate.yml?branch=main&style=flat-square&label=validate" alt="Validate" /></a>
  <a href="#supported-blender-versions"><img src="https://img.shields.io/badge/blender-5.2%20LTS%20%7C%204.5%20LTS-e87d0d?style=flat-square&logo=blender&logoColor=white" alt="Blender 5.2 LTS and 4.5 LTS" /></a>
  <br />
  <a href="#claude-code"><img src="https://img.shields.io/badge/Claude%20Code-plugin-d97757?style=flat-square&logo=claude&logoColor=white" alt="Claude Code plugin" /></a>
  <a href="#cursor"><img src="https://img.shields.io/badge/Cursor-plugin-384d54?style=flat-square&logo=cursor&logoColor=white" alt="Cursor plugin" /></a>
  <a href="#license"><img src="https://img.shields.io/badge/license-CC%20BY--NC--ND%204.0%20%2B%20MIT%20code-384d54?style=flat-square" alt="License: CC BY-NC-ND 4.0, with snippets and templates under MIT" /></a>
  <a href="https://github.com/sponsors/TMHSDigital"><img src="https://img.shields.io/badge/sponsor-%E2%99%A5-ea4aaa?style=flat-square&logo=githubsponsors&logoColor=white" alt="Sponsor TMHSDigital on GitHub Sponsors" /></a>
</p>

<p align="center">
  <a href="#quick-start"><strong>Quick start</strong></a>
  &nbsp;&bull;&nbsp; <a href="https://tmhsdigital.github.io/Blender-Developer-Tools/gallery/"><strong>Gallery</strong></a>
  &nbsp;&bull;&nbsp; <a href="skills/">Skills</a>
  &nbsp;&bull;&nbsp; <a href="#using-rules-in-cursor">Rules</a>
  &nbsp;&bull;&nbsp; <a href="#using-the-templates">Templates</a>
  &nbsp;&bull;&nbsp; <a href="snippets/">Snippets</a>
  &nbsp;&bull;&nbsp; <a href="#examples-and-showcase">Examples</a>
  &nbsp;&bull;&nbsp; <a href="ROADMAP.md">Roadmap</a>
  &nbsp;&bull;&nbsp; <a href="CHANGELOG.md">Changelog</a>
</p>

<p align="center">
  <a href="https://tmhsdigital.github.io/Blender-Developer-Tools/gallery/ik-excavator-reach/"><img src="docs/gallery/assets/ik-excavator-reach-hero-640.webp" width="23%" alt="A yellow mini excavator on rubber tracks reaching forward, its boom and stick bent at a red-capped elbow pin and the bucket's heavy steel teeth resting on the floor." /></a>
  <a href="https://tmhsdigital.github.io/Blender-Developer-Tools/gallery/driver-clock-movement/"><img src="docs/gallery/assets/driver-clock-movement-hero-640.webp" width="23%" alt="A brass clock movement in a dark green iron frame: a large toothed wheel, an open dial with blue hands showing ten past ten, an escape wheel and a short pendulum." /></a>
  <a href="https://tmhsdigital.github.io/Blender-Developer-Tools/gallery/gn-corner-building/"><img src="docs/gallery/assets/gn-corner-building-hero-640.webp" width="23%" alt="A cream stone Paris corner building at dusk with a slate dome, iron balconies, lit windows and a cafe with red striped awnings at street level." /></a>
  <a href="https://tmhsdigital.github.io/Blender-Developer-Tools/gallery/espresso-machine/"><img src="docs/gallery/assets/espresso-machine-hero-640.webp" width="23%" alt="A brushed stainless E61 espresso machine with twin gauges, a chrome group head and a walnut-handled portafilter over a shot cup, cups on its warmer tray, beside a tamper, milk pitcher and knock box." /></a>
</p>

<p align="center">
  <sub>Each of these was modelled and rendered by a single Python script in this repository.</sub>
</p>

Install it in Claude Code ([Cursor](#cursor) and [other agents](#other-agents) are below):

```text
/plugin marketplace add TMHSDigital/Blender-Developer-Tools@plugin-dist
/plugin install blender-developer-tools@blender-developer-tools
```

## What it fixes

AI agents learned `bpy` from years of older code, so they write calls that Blender has since removed. The skills and rules here steer them to the form that works:

| Agents often write | What happens | What this pack teaches |
| --- | --- | --- |
| `bpy.ops.object.delete(ctx)` with `ctx = bpy.context.copy()` | `ValueError` since 4.0 | `with bpy.context.temp_override(...):` |
| `action.fcurves.new(...)` | `AttributeError` on 5.x; on 4.5 a fresh action's keys never play | `obj.keyframe_insert(...)`, or the slot's channelbag |
| `bsdf.inputs["Emission"]` | `KeyError` since 4.0 | `bsdf.inputs["Emission Color"]` |
| `mod["Socket_2"] = 2.5` on a Geometry Nodes modifier | `TypeError` on 5.2 | `mod.properties.inputs`, behind a 5.2 version branch |
| `import bgl` | The add-on fails to register on 5.x | The `gpu` module |
| `export_scene.gltf(export_yup=False)` | The model lands on its back in every engine | `export_yup=True` |

Each contract is backed by headless examples, smoke-tested on both LTS versions (three need 5.x).

## Overview

| Layer | Count | What it does |
| --- | --- | --- |
| [**Skills**](skills/) | 26 skills | Guided workflows an agent loads when the task matches |
| [**Rules**](#using-rules-in-cursor) | 26 rules | Guardrails for the most common AI mistakes, from `bpy.ops` in loops to the 5.x breaks |
| [**Templates**](#using-the-templates) | 3 templates | An Extensions Platform add-on, a headless batch script, and a GLB-in, engine-ready-out asset pipeline |
| [**Snippets**](#snippets) | 31 snippets | Small standalone Python files showing one canonical pattern each |
| [**Examples**](#examples-and-showcase) | 80 examples | Runnable headless scripts; each asserts an API contract and exits non-zero on failure |
| [**Showcase**](#examples-and-showcase) | 80 showcase pieces | Game props built by the whole asset pipeline: cleanup, bake, LODs, collider and engine export, against measured budgets |

<details>
<summary>What the skills cover</summary>

Scaffolding, operators, panels, properties, mesh and bmesh, headless batch, slotted actions, geometry nodes, procedural materials, depsgraph queries, drivers and handlers, `bl_info` migration, video sequencer, imported-mesh cleanup, high-to-low baking, engine export presets, extension runtime and packaging, timers, modal operators and threading, GPU drawing and viewport overlays, porting add-ons to Blender 5, Grease Pencil v3, constraints and parenting, images and pixels, curves and text, compositor nodes, UV layers and mesh attributes.

</details>

An agent picks a skill up when its description matches the task. Cursor applies `rules/*.mdc` wherever their scope globs match; Claude Code does not read `.mdc` files, so it gets the same rules through a generated `blender-rules` skill. Any agent that can read files in a workspace can use the content the same way. There is no build step for it: edit the Markdown and Python files directly.

## Quick start

You don't need to clone `main`. Every install below uses the slim `plugin-dist` branch (about 0.3 MB, rebuilt on every release), which leaves out the gallery renders, showcase props and history.

### Claude Code

```text
/plugin marketplace add TMHSDigital/Blender-Developer-Tools@plugin-dist
/plugin install blender-developer-tools@blender-developer-tools
```

Run `/skills` to check: it lists all 26 skills plus `blender-rules`. You also get three slash commands:

| Command | What it does |
| --- | --- |
| `/blender-lint [path]` | Lints Blender Python and explains each finding |
| `/blender-port <add-on>` | Walks the 5.x porting triage |
| `/blender-new-addon <id> "<Name>"` | Scaffolds an add-on from the extension template |

<details>
<summary>The automatic lint hook, and how rules load</summary>

**Lint hook.** After Claude writes or edits a `.py` file that imports `bpy`, a `PostToolUse` hook runs `tools/bpy_lint.py` over the file and hands the findings back to Claude. It needs Python 3.9+ on `PATH`; set `BDT_LINT_HOOK=0` to turn it off.

**Rules.** The plugin ships them as the `blender-rules` skill (generated from `rules/`), which Claude loads when it writes or reviews bpy code. No second clone is needed. To keep the rules in context all the time instead, add `@/path/to/Blender-Developer-Tools/claude/blender-rules.md` to your project's `CLAUDE.md` from a checkout.

**Without the plugin.** Copy `skills/*` and `claude/skills/*` into your project's `.claude/skills/`.

**Without `@plugin-dist`.** Adding the marketplace from the plain repository name still works, but it clones all of `main`. The plugin itself installs from `plugin-dist` either way.

</details>

### Cursor

Clone the slim build into Cursor's local plugin folder, then run **Developer: Reload Window**.

macOS and Linux:

```bash
git clone --branch plugin-dist --single-branch https://github.com/TMHSDigital/Blender-Developer-Tools.git ~/.cursor/plugins/local/blender-developer-tools
```

Windows, in PowerShell (which does not expand `~` or `%USERPROFILE%` for `git`):

```powershell
git clone --branch plugin-dist --single-branch https://github.com/TMHSDigital/Blender-Developer-Tools.git "$env:USERPROFILE\.cursor\plugins\local\blender-developer-tools"
```

**Customize** lists the 26 skills and 26 rules when it worked. The rules apply by glob scope, so there is nothing to copy.

<details>
<summary>Team marketplaces, symlinks and single-project installs</summary>

- **Teams** can import the repository as a team marketplace instead; it carries `.cursor-plugin/marketplace.json`.
- **Symlinks** that point outside the plugin folder are skipped by Cursor, so clone or copy rather than link.
- **One project only, without the plugin:** from a checkout, copy `skills/*` into that project's `.cursor/skills/` and `rules/*.mdc` into `.cursor/rules/`. Copying only the rules gives you no skills.

</details>

### Other agents

For Codex, GitHub Copilot, Windsurf and Gemini CLI, clone the slim build once, then copy what your agent reads into each project.

<details>
<summary>macOS and Linux</summary>

```bash
git clone --branch plugin-dist --single-branch https://github.com/TMHSDigital/Blender-Developer-Tools.git bdt
# Skills: agents that read .agents/skills/ (Codex, Cursor project skills)
mkdir -p .agents/skills && cp -r bdt/skills/* .agents/skills/
# Rules: agents that read AGENTS.md (Codex, Windsurf, Gemini CLI, Copilot's coding agent)
cat bdt/exports/AGENTS.md >> AGENTS.md
# Rules: GitHub Copilot path-scoped instructions (applies to **/*.py)
mkdir -p .github/instructions && cp bdt/exports/copilot/blender-python.instructions.md .github/instructions/
```

</details>

<details>
<summary>Windows (PowerShell)</summary>

```powershell
git clone --branch plugin-dist --single-branch https://github.com/TMHSDigital/Blender-Developer-Tools.git bdt
New-Item -ItemType Directory -Force .agents\skills | Out-Null; Copy-Item -Recurse -Force bdt\skills\* .agents\skills\
Get-Content bdt\exports\AGENTS.md -Encoding utf8 | Add-Content -Encoding utf8 AGENTS.md
New-Item -ItemType Directory -Force .github\instructions | Out-Null; Copy-Item bdt\exports\copilot\blender-python.instructions.md .github\instructions\
```

</details>

`exports/AGENTS.md` and the Copilot file are generated from `rules/`, and CI fails if they fall out of date. The layouts follow each agent's documented conventions; CI does not run the agents themselves.

### Live Blender session (MCP)

A second, **opt-in** plugin, `blender-live-session` ([`live-session/`](live-session/)), registers the official [Blender Lab MCP server](https://www.blender.org/lab/mcp-server/) so the agent can inspect and drive a running Blender: scene and object summaries, screenshots, viewport renders, `bpy` execution and bundled API docs. The core plugin starts no server, so it needs neither `uv` nor a running Blender.

> [!WARNING]
> The server runs whatever code the agent sends inside your Blender session, without guards. Attach it only to scenes you can afford to lose.

<details>
<summary>Set up the live session</summary>

1. Install [uv](https://docs.astral.sh/uv/getting-started/installation/) so `uvx` is on `PATH`. The first launch fetches and builds the server.
2. In **Blender 5.1 or newer** (the add-on's minimum, so 4.5 LTS has no live session), install the MCP add-on at the same reviewed commit: zip [`addon/blender_mcp_addon/`](https://projects.blender.org/lab/blender_mcp/src/commit/dbbf836ad4b1025f14a2b3b504c43903f39e0b04/addon/blender_mcp_addon) from the upstream repository and use **Edit → Preferences → Get Extensions → Install from Disk**. Start its server from the add-on preferences, or turn on auto-start. It listens on `localhost:9876`.
3. Install the plugin:
   - Claude Code: `/plugin install blender-live-session@blender-developer-tools`
   - Cursor: copy the `live-session/` folder of your `plugin-dist` clone to `~/.cursor/plugins/local/blender-live-session` and reload the window.
4. Optional: set `BLENDER_PATH` if `blender` is not on `PATH` (the `*_for_cli` tools use it to run background Blender), and `BLENDER_MCP_HOST`/`BLENDER_MCP_PORT` to move the socket.

Without the add-on running, the `blender` tools just report that they cannot connect. If you already registered the server yourself, install either that or this plugin, not both, so the tools are not listed twice.

</details>

<details>
<summary>How the server is pinned and tested</summary>

The plugin launches the server with `uvx` from [projects.blender.org/lab/blender_mcp](https://projects.blender.org/lab/blender_mcp), pinned to a reviewed commit, and passes `--exclude-newer` so the server's dependencies resolve to the versions reviewed with that pin. A weekly CI job installs that exact command and checks that it answers `tools/list`. The server is GPL-licensed and is referenced from upstream, not copied into this repository.

The plugin also adds the `live-blender-session` skill, which has the agent read the scene before mutating it, save first, and hand back a script proven with `blender --background`.

</details>

### Run the examples or contribute

The examples, showcase and gallery live on `main`. The renders make a full clone several times larger than the tree's ~40 MB, and `--depth 1` keeps it small:

```bash
git clone --depth 1 https://github.com/TMHSDigital/Blender-Developer-Tools.git
cd Blender-Developer-Tools
blender --background --python examples/bmesh-gear/bmesh_gear.py --
```

Every example checks itself, exits non-zero on failure, and needs no GPU for the check. Leave out `--depth 1` if you plan to send a change.

> [!TIP]
> Download **5.2 LTS** (primary target) or **4.5 LTS** (supported fallback) from [blender.org/download/lts](https://www.blender.org/download/lts/). The `blender` command above is that binary; on macOS it is inside the app bundle at `/Applications/Blender.app/Contents/MacOS/Blender`.

### Updating and uninstalling

Releases ship often; [CHANGELOG.md](CHANGELOG.md) lists what each one changed.

<details>
<summary>Claude Code plugin</summary>

```text
/plugin marketplace update blender-developer-tools
```

This refreshes the marketplace and its plugins. From a shell, use `claude plugin update blender-developer-tools@blender-developer-tools`. To remove it:

```text
/plugin uninstall blender-developer-tools
/plugin marketplace remove blender-developer-tools
```

</details>

<details>
<summary>Cursor plugin, and the other-agents <code>bdt</code> clone</summary>

`plugin-dist` is rebuilt as a single new commit and force-pushed on every release, so `git pull` refuses it ("unrelated histories"). Reset to the new build instead, then reload the Cursor window:

```bash
git -C ~/.cursor/plugins/local/blender-developer-tools fetch origin plugin-dist
git -C ~/.cursor/plugins/local/blender-developer-tools reset --hard FETCH_HEAD
```

In PowerShell use `"$env:USERPROFILE\.cursor\plugins\local\blender-developer-tools"` for the `-C` path. For the `bdt` clone, use its path and re-run the copy commands above.

Deleting the folder and cloning again does the same. Remove the folder to uninstall.

</details>

<details>
<summary>Full checkout</summary>

Run `git pull` in the clone. This covers per-project Cursor copies, the optional always-on Claude rules import, and the examples. Copied `.mdc` files do not update themselves: symlink `rules/*.mdc` into `.cursor/rules/` instead of copying, or re-copy after each pull.

To uninstall, delete the copied or linked rules and the `@.../blender-rules.md` line from your `CLAUDE.md`.

</details>

## Examples and showcase

<p align="center">
  <a href="https://tmhsdigital.github.io/Blender-Developer-Tools/gallery/gn-phyllotaxis-sunflower/"><img src="docs/gallery/assets/gn-phyllotaxis-sunflower-hero-640.webp" width="23%" alt="A sunflower head on a small walnut stand, turned three-quarter: golden rays round a disc whose dark seeds and green buds sit on interlocking spirals." /></a>
  <a href="https://tmhsdigital.github.io/Blender-Developer-Tools/gallery/curve-tracery-window/"><img src="docs/gallery/assets/curve-tracery-window-hero-640.webp" width="23%" alt="Sun shining through a gothic stained-glass window in a dark stone wall, throwing its blue, ruby and amber pattern across the flagstone floor." /></a>
  <a href="https://tmhsdigital.github.io/Blender-Developer-Tools/gallery/linked-chess-set/"><img src="docs/gallery/assets/linked-chess-set-hero-640.webp" width="23%" alt="A polished walnut and maple chessboard with boxwood and rosewood pieces on it, and the captured pieces, among them three carved knights, standing in front." /></a>
  <a href="https://tmhsdigital.github.io/Blender-Developer-Tools/gallery/rigid-body-domino-spiral/"><img src="docs/gallery/assets/rigid-body-domino-spiral-hero-640.webp" width="23%" alt="A spiral of 132 dominoes shading from teal through ivory to orange, the outer turns already toppled behind a steel ball and the inner ones still standing." /></a>
  <a href="https://tmhsdigital.github.io/Blender-Developer-Tools/gallery/road-bicycle/"><img src="docs/gallery/assets/road-bicycle-hero-640.webp" width="23%" alt="A deep red lugged-steel road bicycle leaning on its kickstand: chromed lugs and fork socks, tan-wall 700c wheels, a honey leather saddle, cream-taped drop bars and a chain over a double crankset." /></a>
  <a href="https://tmhsdigital.github.io/Blender-Developer-Tools/gallery/car-mirror-symmetry/"><img src="docs/gallery/assets/car-mirror-symmetry-hero-640.webp" width="23%" alt="A small teal 1960s-style car with a cream roof in front three-quarter view, its seats and steering wheel visible through the glass, with round headlamps and a chrome bumper." /></a>
  <a href="https://tmhsdigital.github.io/Blender-Developer-Tools/gallery/motor-scooter/"><img src="docs/gallery/assets/motor-scooter-hero-640.webp" width="23%" alt="A pastel sea-green 1960s scooter on its centre stand: cream and oxblood saddle, louvred side cowl, curved chrome-rimmed leg shield, split-rim front wheel, black silencer." /></a>
  <a href="https://tmhsdigital.github.io/Blender-Developer-Tools/gallery/planet-rover/"><img src="docs/gallery/assets/planet-rover-hero-640.webp" width="23%" alt="A six-wheeled rocker-bogie rover with gold-foil sides, a camera mast, a dish antenna and a finned power unit, its arm drilling a boulder on red-grey regolith." /></a>
</p>

<p align="center">
  <strong><a href="https://tmhsdigital.github.io/Blender-Developer-Tools/gallery/">Browse the full gallery</a></strong>, with filters, full-size renders and each script's README.
</p>

- **80 examples** in [`examples/`](examples/) each assert one API contract and carry a [falsifier](#falsifiers). Those whose contract is visible also render a still. Three need 5.x and record a SKIP on 4.5: `gn-bundle-roundtrip`, `exit-pre-sidecar` and `gpu-offscreen-draw`.
- **80 showcase pieces** in [`showcase/`](showcase/) show the skills working together at production scale. Each is one headless script that models a game prop, runs it through the cleanup, high-to-low bake, LOD, collider and export steps the skills teach, and fails if it misses a measured budget (triangle counts, colliders, materials, real-world size). They are not API examples; see [`showcase/README.md`](showcase/README.md) for the conventions.

## Supported Blender versions

| Version | Status | Tested |
| --- | --- | --- |
| **Blender 5.2 LTS** | Primary target; examples assume it unless a 4.5 path is shown | Every pull request and push to `main` |
| **Blender 4.5 LTS** | Supported fallback; skills show both code paths where 4.x and 5.x diverge | Every pull request and push to `main` |
| **Blender 5.3** | Newest release | Weekly |
| **Blender 5.1** | Prior stable | Weekly, or on a pull request labelled `needs-5.1` |
| **Daily builds** | In-development beta and alpha | Weekly, non-blocking |

<details>
<summary>Support policy</summary>

When a new LTS ships, it becomes the primary target and the older of the two supported LTS lines leaves support in a release whose notes say so. Its code paths stay in the skills for that release, then go.

CI follows the highest point release of each series, so a fix in a point release reaches the checks without a change here. A failure on a daily build updates a "Blender X.Y compatibility" issue without blocking anything, so an upcoming API break is tracked before that version ships.

</details>

## Falsifiers

A test that has only ever passed proves nothing: it could be comparing a constant to itself. So every one of the 80 examples carries a **falsifier**, a flag that changes the input so a real assertion fails. It never disables the assertion or skips the check. It feeds the script something the contract says must not pass, and the same check that guards the happy path catches it.

```bash
# The contract holds: exit 0
blender --background --python examples/bmesh-gear/bmesh_gear.py --

# The falsifier: skip the extrude, so the topology no longer matches the
# closed form. The topology check fires and the script exits 3.
blender --background --python examples/bmesh-gear/bmesh_gear.py -- --no-extrude
```

<details>
<summary>What does not count as a falsifier</summary>

`--check-pixels` and `--output` select a code path rather than break a contract. `--api` usually selects a path too, but forcing the wrong era's path can be a version-gated falsifier: `gn-modifier-inputs` registers `--api dict` (exit 5 on 5.2+) in its catalog row.

Shipping an example requires demonstrating the falsifier's non-zero exit and reporting the measured error. Full conventions, including the per-script exit-code model, are in [`CONTRIBUTING.md`](CONTRIBUTING.md#exit-codes).

</details>

## Using rules in Cursor

With the Cursor plugin installed, the 26 rules apply automatically in a Blender Python project, scoped by the `globs` in each rule's frontmatter. Claude Code gets the same rules as the `blender-rules` skill.

<details>
<summary><strong>Removed or renamed APIs</strong> (9)</summary>

| Rule | What it flags |
| --- | --- |
| [`no-legacy-action-fcurves`](rules/no-legacy-action-fcurves.mdc) | `action.fcurves`, `action.groups` and `action.id_root` (removed in 5.0; reach F-curves through the slot's channelbag) |
| [`prefer-temp-override-over-context-copy`](rules/prefer-temp-override-over-context-copy.mdc) | `bpy.context.copy()` passed to operators (deprecated 3.2, removed 4.0) |
| [`no-bgl`](rules/no-bgl.mdc) | `import bgl` or any `bgl.` call (removed in 5.x; the add-on fails to register) |
| [`no-removed-normals-api`](rules/no-removed-normals-api.mdc) | `use_auto_smooth`, `auto_smooth_angle`, `calc_normals_split()` and the other normals calls removed in 4.1 |
| [`no-legacy-vse-sequences`](rules/no-legacy-vse-sequences.mdc) | `sequence_editor.sequences` / `.sequences_all` (removed in 5.x; `.strips` / `.strips_all` exist on 4.5 too) |
| [`principled-v2-socket-names`](rules/principled-v2-socket-names.mdc) | Principled BSDF inputs by 3.x name (`Emission`, `Specular`, `Clearcoat`, ...) or by index (renamed in 4.0) |
| [`no-node-group-socket-new`](rules/no-node-group-socket-new.mdc) | `.inputs.new` / `.outputs.new` on a node group (removed 4.0; use `interface.new_socket`) |
| [`no-prefixed-gpu-builtin-shaders`](rules/no-prefixed-gpu-builtin-shaders.mdc) | `gpu.shader.from_builtin('2D_...')` / `('3D_...')` (ValueError on 5.x; use the unprefixed name) |
| [`no-blf-size-dpi`](rules/no-blf-size-dpi.mdc) | `blf.size(font_id, size, dpi)` (the dpi argument raises TypeError since 4.0) |

</details>

<details>
<summary><strong>Differences between 4.5 and 5.x</strong> (9)</summary>

| Rule | What it flags |
| --- | --- |
| [`no-nodes-modifier-idprop-inputs`](rules/no-nodes-modifier-idprop-inputs.mdc) | `mod["Socket_N"] = value` on a Geometry Nodes modifier without a 5.2 version branch (the dict write raises on 5.2) |
| [`branch-eevee-engine-id`](rules/branch-eevee-engine-id.mdc) | A literal `'BLENDER_EEVEE_NEXT'` / `'BLENDER_EEVEE'` engine id without a 5.0 version branch |
| [`no-idprop-access-for-registered-props`](rules/no-idprop-access-for-registered-props.mdc) | `scene["my_prop"]`, `.get("my_prop")` and `"my_prop" in x.keys()` for a `bpy.props` property the file registers (KeyError on 5.x; `keys()` and `get()` silently miss it) |
| [`branch-grease-pencil-datablocks`](rules/branch-grease-pencil-datablocks.mdc) | `bpy.data.grease_pencils` / `grease_pencils_v3` without a version branch (legacy GPencil on 4.5, v3 on 5.x; `_v3` is gone in 5.x) |
| [`branch-compositor-node-tree`](rules/branch-compositor-node-tree.mdc) | `scene.node_tree` without a version branch (`compositing_node_group` on 5.x) |
| [`branch-use-nodes`](rules/branch-use-nodes.mdc) | `use_nodes = True` without a 4.x branch (deprecated on 5.x, still needed on 4.5) |
| [`branch-new-effect-length`](rules/branch-new-effect-length.mdc) | `new_effect(frame_end=)` / `(length=)` without a version branch (each exists on one side of 5.0) |
| [`no-name-test-for-evaluated-mesh`](rules/no-name-test-for-evaluated-mesh.mdc) | `==` / `!=` on the `.name` of an evaluated object or mesh (on 5.2 it keeps the original's name, so the test silently stops working) |
| [`no-version-string-checks`](rules/no-version-string-checks.mdc) | `bpy.app.version_string` compared, sliced, parsed or given a string method; branch on the `bpy.app.version` tuple |

</details>

<details>
<summary><strong>Add-on structure, memory and speed</strong> (5)</summary>

| Rule | What it flags |
| --- | --- |
| [`target-extensions-platform-format`](rules/target-extensions-platform-format.mdc) | Add-ons missing `blender_manifest.toml` |
| [`type-annotate-props-and-defend-context`](rules/type-annotate-props-and-defend-context.mdc) | `bpy.props` assignment form and unguarded `context.active_object` |
| [`always-free-bmesh`](rules/always-free-bmesh.mdc) | `bmesh.new()` without paired `bm.free()` in `try`/`finally` |
| [`prefer-data-over-ops-in-loops`](rules/prefer-data-over-ops-in-loops.mdc) | `bpy.ops.*` calls inside object iteration |
| [`use-foreach-set-for-bulk-data`](rules/use-foreach-set-for-bulk-data.mdc) | Python loops over `mesh.vertices` setting `co`, normals, or other per-element bulk data |

</details>

<details>
<summary><strong>Import and export</strong> (3)</summary>

| Rule | What it flags |
| --- | --- |
| [`validate-imported-mesh-scale`](rules/validate-imported-mesh-scale.mdc) | GlTF/FBX import then mesh work with no `transform_apply` and no unit-scale check |
| [`no-unapplied-modifiers-on-export`](rules/no-unapplied-modifiers-on-export.mdc) | Export of objects with live modifiers when the export does not request evaluated geometry |
| [`use-correct-axis-rna-per-exporter`](rules/use-correct-axis-rna-per-exporter.mdc) | `export_scene.gltf` calls that pass FBX `axis_forward` / `axis_up`, and `export_scene.fbx` calls that pass glTF `export_yup` |

</details>

## Checking code against the rules

`tools/bpy_lint.py` (stdlib only, shipped in the plugin) flags the pattern each rule names, with the owning skill:

```bash
python tools/bpy_lint.py my_addon/                   # path:line: rule: message [skill: ...]
python tools/bpy_lint.py my_addon/ --json            # for agents
python tools/bpy_lint.py my_addon/ --format github   # ::error annotations in GitHub Actions
```

Exit 0 means no findings, 1 findings, 2 usage. Silence a reviewed hit with `# bpy-lint: ignore[rule-name] <why>` on the line or the line above. The detectors are deliberately narrow: a clean run is not proof the code is right, so still run it on 4.5 LTS and 5.2 LTS.

<details>
<summary>Markdown files, version-aware rules and CI</summary>

- **Markdown.** It reads `.py` files and the ```` ```python ```` blocks of `.md` / `.mdc` files, at their line in the file. A block that shows an anti-pattern on purpose is skipped under a heading that says "Wrong", when it carries a `# WRONG` comment, or with `<!-- bpy-lint: wrong -->` in the three lines above its fence.
- **Version branches.** Those rules read the add-on's `blender_version_min` from the nearest `blender_manifest.toml` (or `--min-blender X.Y`): on a 5.0+ add-on a bare `'BLENDER_EEVEE'`, `bpy.data.grease_pencils` or `new_effect(length=...)` is correct and is not reported.
- **CI.** The extension template ships a copy as `tests/bpy_lint.py` and runs it in its CI.

</details>

## Using the templates

| Template | Start here for | Run it with |
| --- | --- | --- |
| [`extension-addon-template`](templates/extension-addon-template/) | A Blender extension with an Operator, a Panel and a PropertyGroup, and symmetric `register()` / `unregister()` | `blender --command extension build --source-dir <dir> --output-dir dist` |
| [`headless-batch-script-template`](templates/headless-batch-script-template/) | Unattended jobs: open a `.blend`, optionally add and apply a modifier to every mesh, export to glTF, with explicit exit codes for CI | `blender --background <input.blend> --python-exit-code 1 --python script.py -- --output ...` |
| [`ai-asset-pipeline-template`](templates/ai-asset-pipeline-template/) | GLB in, engine-ready out: the `ai-mesh-cleanup` order, an LOD chain, an optional collider, and a Unity, Godot or Unreal glTF preset | `blender --background --python pipeline.py -- --input ... --outdir ... --preset unity` |

For the extension, copy the directory and edit `blender_manifest.toml` first (id, version, name, maintainer, and `copyright`, which ships as the template author's). Install the built zip via **Edit → Preferences → Get Extensions → Install from Disk**, which does not take a directory.

## Snippets

The 31 snippets are standalone Python files under [`snippets/`](snippets/), 5 to 75 lines each. They are not loaded as a package: open one, copy the relevant lines into your script, and adapt the names. Each file's header comment says what the pattern is for; most also cite the Blender API page it came from.

## How content is organized

```text
skills/<name>/SKILL.md   - 26 skill files, YAML frontmatter, one canonical pattern each
rules/<name>.mdc         - 26 rule files, anti-pattern + correction
templates/<name>/        - 3 template directories, each a working starter
snippets/<name>.py       - 31 standalone Python snippets, 5 to 75 lines each
examples/<name>/         - 80 example directories: script, README with exit codes and falsifier
showcase/<name>/         - 80 showcase pieces: budget-gated game props, script and README
claude/                  - generated Claude Code copies of the rules (blender-rules skill + import file)
```

## Canonical references

| Resource | Use it for |
| --- | --- |
| [Blender 5.2 LTS Python API](https://docs.blender.org/api/current/) | Authoritative reference for current stable APIs |
| [Blender 5.1 Python API](https://docs.blender.org/api/5.1/) | Prior stable |
| [Blender 4.5 LTS Python API](https://docs.blender.org/api/4.5/) | LTS reference when targeting 4.5 |
| [Extensions Platform manual](https://docs.blender.org/manual/en/latest/advanced/extensions/index.html) | `blender_manifest.toml` schema, hosting, install flow |
| [developer.blender.org](https://developer.blender.org/) | Release notes, breaking change tracking, design docs |

When community content (Stack Overflow, older add-on source) conflicts with the official docs, prefer the docs. The 2.x to 4.x to 5.x churn around Actions, Extensions, and property handling has invalidated a lot of older material.

## Contributing

Issues and pull requests are welcome. Start with [CONTRIBUTING.md](CONTRIBUTING.md) for the workflow, and [ROADMAP.md](ROADMAP.md) for the candidate pool and what ships next. New examples must follow the anatomy of [`examples/bmesh-gear/`](examples/bmesh-gear/) and the render look in [`docs/VISUAL-STYLE.md`](docs/VISUAL-STYLE.md).

Report vulnerabilities through [SECURITY.md](SECURITY.md). Community standards are in [CODE_OF_CONDUCT.md](CODE_OF_CONDUCT.md).

## License

Copyright (c) 2026 TM Hospitality Strategies.

- **Code you copy and adapt is MIT:** [`snippets/`](snippets/LICENSE) and [`templates/`](templates/LICENSE). Copy lines or whole files into your own projects, modify them, and ship the result commercially; keep the copyright notice with substantial copies.
- **Everything else is [CC-BY-NC-ND-4.0](LICENSE):** skills, rules, examples, showcase pieces, docs and the site. The license covers this material itself: do not redistribute modified copies of it, and do not sell or commercially republish it.

A `LICENSE` file inside a directory governs that directory.

The site's webfonts are third-party and not covered by either license: Inter, Barlow Condensed and JetBrains Mono ship under the SIL Open Font License 1.1, with each family's text beside the font files in [`scripts/site/fonts/`](scripts/site/fonts/) and on the published site.

### Can I use this to build a commercial or GPL add-on?

**Yes.** Using the skills and rules while you (or your AI agent) write your own add-on, script or pipeline, including paid and client work, is the intended use. The code you write with their guidance is yours, under whatever license you choose. Blender extensions must be GPL-compatible, and that is fine too: the add-on template ships with `license = ["SPDX:GPL-3.0-or-later"]` in its manifest, and its MIT license lets you relicense your copy under the GPL.

What the NC-ND terms restrict is redistributing this pack: republishing modified copies of the skills, rules, examples or showcase pieces, or selling them (for example, bundling them into a paid course or a paid skill pack). Code copied out of `snippets/` and `templates/` is MIT and carries no such limit; keep the copyright notice with substantial copies.
