# Contributing to Blender Developer Tools

Thanks for helping improve this repository. This document describes how to set up locally, extend skills, rules, snippets, templates, examples, and showcase pieces, and submit changes.

## Your first contribution

The fastest useful contributions are small and need no Blender run:

- **Fix a skill or rule.** If a skill tells an agent something that is wrong
  for Blender 5.2 or 4.5, edit `skills/<name>/SKILL.md` or `rules/<name>.mdc`,
  say in the PR how you know (a docs link, or a short `blender --background`
  script and its output), and run the checks below.
- **Improve a snippet.** `snippets/*.py` are short standalone patterns (MIT).
- **Pick up a starter issue:** issues labelled
  [`good first issue`](https://github.com/TMHSDigital/Blender-Developer-Tools/labels/good%20first%20issue).

Then: fork, branch, `uv sync`,
`uv run python tests/run_all.py`, and open a PR with a DCO sign-off (`git commit -s`;
see the end of this file). Examples and showcase pieces have more gates
(falsifiers, exit-code tables, renders); read
[Adding an Example](#adding-an-example) or
[Adding a Showcase Piece](#adding-a-showcase-piece) first.

## Getting Started

1. **Fork** the repository on GitHub.
2. **Clone** your fork:

   ```bash
   git clone https://github.com/<your-username>/Blender-Developer-Tools.git
   cd Blender-Developer-Tools
   ```

3. **Create a branch** for your work:

   ```bash
   git checkout -b your-feature-name
   ```

4. **Run the checks** before you open a pull request. One command runs every
   Validate check that does not need Blender (the frontmatter, catalog,
   exit-code, gallery, link and packaging gates, plus the tooling tests):

   ```bash
   uv sync                                   # pins: pyproject.toml + uv.lock
   uv run python tests/run_all.py            # or: ... tests/run_all.py -k catalog
   ```

   No uv yet? `pip install uv` first. If you change a pin in
   `pyproject.toml`, run `uv lock` and commit `uv.lock` with it; CI fails on a
   stale lock.

   Blender smoke runs in CI on 5.2 LTS and 4.5 LTS. To run one example's
   catalog row and its falsifiers locally:

   ```bash
   python tests/smoke/run_catalog.py --blender PATH/TO/blender --only bmesh-gear
   python tests/smoke/run_catalog.py --list   # every row name and its falsifier flags
   ```

   `tests/smoke/run_example.py` is the single-run runner underneath it.

   The templates' contracts are cases in `tests/smoke/template_cases.json`,
   each with at least one falsifier per template:

   ```bash
   python tests/smoke/run_templates.py --blender PATH/TO/blender
   python tests/smoke/run_templates.py --blender PATH/TO/blender --only pipeline-missing-input
   ```

## Repository Structure

This repo is a content collection (skills, rules, snippets, templates, examples, and showcase pieces) for Blender Python development. There is no runtime and no MCP server of its own; `live-session/mcp.json` only registers the upstream Blender Lab MCP server for the opt-in `blender-live-session` plugin, pinned to a commit (plus `--exclude-newer`) that `tests/check_manifest_meta.py` requires and `tests/check_mcp_server.py` exercises. Headless checks run through `tests/smoke/run_example.py`; CI validates frontmatter, syntax, and aggregate counts.

```text
skills/
  <skill-name-kebab>/
    SKILL.md
rules/
  <rule-name>.mdc
snippets/
  <snippet-name>.py
templates/
  extension-addon-template/        # an add-on: manifest + package
    blender_manifest.toml
    __init__.py
    README.md
  headless-batch-script-template/  # a script: script.py + README.md
  ai-asset-pipeline-template/      # a script: pipeline.py + README.md
examples/
  gallery.json
  <example-name>/
    README.md
showcase/
  README.md
  gallery.json
  <piece-name>/
    README.md
```

- **`skills/`** - one directory per skill, each containing `SKILL.md` with YAML frontmatter (`name`, `description`, `standards-version`).
- **`rules/`** - Cursor-style rules as `.mdc` files with YAML frontmatter (`description`, `alwaysApply`, `globs`, `standards-version`).
- **`snippets/`** - small standalone `.py` files (5 to 75 lines) demonstrating a single canonical pattern.
- **`templates/`** - copy-paste starting points; one directory per template.
- **`showcase/`** - budget-conformance props, sibling of `examples/`. Not API
  contracts. Conventions: [`showcase/README.md`](showcase/README.md).

## Adding a Skill

1. Add a **kebab-case** directory under `skills/`, e.g. `skills/procedural-materials-and-shaders/`.
2. Create **`SKILL.md`** with YAML frontmatter:

   ```yaml
   ---
   name: procedural-materials-and-shaders
   description: "What it covers. Use when the user mentions X, does Y, or hits error Z."
   standards-version: <current meta-repo STANDARDS_VERSION>
   ---
   ```

3. Aim for 150 to 350 lines covering the canonical pattern, common AI mistakes, version-correctness notes, and one or two worked code examples. Cite Blender API doc URLs where relevant. Avoid encyclopedic API tours.
4. The skill `name` in frontmatter must match the directory name exactly (CI enforces this).
5. Every ```python block must compile (`tests/check_content_catalog.py`). Put `<!-- smoke: run -->` on the line directly above a block that is self-contained, so Content Smoke executes it on 4.5 and 5.2 in a factory-startup scene: no input files, no render, and it ends with `assert`s on what it built. Tag at least one block per skill where the API allows it; Validate requires it unless `tests/smoke/skill_blocks.json` gives the skill a `compile_only` reason naming the example that proves it, and the total tagged count may not drop below that file's `floor` (raise the floor when you tag more).
6. Map at least one example to the skill in `examples/skills.json`; an example mapped to no skill fails Validate.

## Adding a Rule

1. Add a **`.mdc`** file under `rules/`, e.g. `rules/use-foreach-set-for-bulk-data.mdc`.
2. Start with YAML **frontmatter**:

   ```yaml
   ---
   description: One-line summary for humans and tooling.
   alwaysApply: false
   globs:
     - "**/*.py"
   standards-version: <current meta-repo STANDARDS_VERSION>
   ---
   ```

   `alwaysApply: false` is deliberate and is what makes `globs` load-bearing:
   the rule enters context only when a file it matches does. `alwaysApply:
   true` would apply the rule in every context and make `globs` decorative, so
   the two must never both be set as if they compose. Pick globs that cover
   every file the rule is meant to guard before setting this — a glob that is
   too narrow means the rule silently stops firing, which is worse than
   over-applying. Record the scope in the `CLAUDE.md` rules table to match.

3. Keep it focused (the shipped rules run about 70 to 170 lines): the anti-pattern, a code example showing it wrong, a code example showing it right, and a short "Why it matters" section.

## Adding a Snippet

1. Add a `.py` file under `snippets/`, e.g. `snippets/depsgraph-evaluated-mesh.py`.
2. Keep it 5 to 75 lines, fully working code, with a header comment naming the snippet and citing the relevant Blender doc URL or research section.
3. Add an entry to `tests/smoke/snippet_checks.py`: a `check` that calls the snippet's functions and asserts one observable fact, and a `falsify` (old, new) source edit that must make the check fail. Content Smoke (`.github/workflows/content-smoke.yml`) runs the snippet in place on 4.5 and 5.2; Validate fails a snippet without an entry. Run it locally with `blender --background --factory-startup --python tests/smoke/run_content.py -- --only <name>`.
4. Map it to the skills it serves in `snippets/skills.json`, then run `python scripts/build_examples_index.py`: each skill's generated section lists its snippets, and Validate fails a snippet that maps to no skill.

## Adding a Template

1. Add a directory under `templates/`, e.g. `templates/headless-batch-script-template/`.
2. Include all files needed for an immediate copy-paste starting point. For add-on templates, include `blender_manifest.toml`, `__init__.py`, and a brief `README.md`.

## Adding an Example

An example is a runnable headless script that asserts one API contract and
exits non-zero when it breaks. The full procedure, render standard and gates
are in [`docs/new-example-prompt.md`](docs/new-example-prompt.md) and
`CLAUDE.md` § Examples; copy the anatomy of `examples/bmesh-gear/`.
`python scripts/new_example.py NAME --skills skill-a,skill-b` starts one: it
writes a runnable check-only skeleton (one check, one falsifier, the README
exit table) and wires the catalog row, `examples/skills.json` and the index,
then prints what is left. Every example needs:

1. `examples/<kebab-name>/` with the script and a README that has an exit-code
   table (`0` pass, `1` uncaught exception, `2` argparse usage, checks from
   `3` up) and a falsifier: a flag that breaks the contract so one named check
   exits with its own code.
2. A `tests/smoke/catalog.json` row with at least one falsifier
   (`{"args": ["--your-flag"], "expect_exit": N}`; add `"expect_output": "<the
   check's error message>"` when other checks return the same code).
   `tests/check_smoke_catalog.py`
   rejects a row without one.
3. An `examples/skills.json` entry naming the skills it proves, then
   `python scripts/build_examples_index.py` (Validate fails on a missing entry).
4. **Rendered examples only** (when the contract is visible in pixels): an
   `examples/gallery.json` entry with a plain `title`, a one-sentence `summary`
   a newcomer understands (at most 115 characters), a `category`
   (`EXAMPLE_CATEGORIES` in `scripts/site/browser.py`) and an `alt` sentence,
   a 1280x720 hero
   webp in `docs/gallery/assets/`, its 640x360 card `<name>-hero-640.webp`
   (`python scripts/make_thumbs.py`; the gallery build exits 5 without it), a
   1200x675 preview webp, the framing gate on the `--output` path, a
   committed contact sheet, then `python scripts/build_gallery.py`.
   `python scripts/render_hero.py --blender PATH --only NAME` writes all three
   webps. A **check-only** example skips this step and stays out of
   `gallery.json`.
5. Run `python tests/check_counts.py --fix` to update every stated count (`validate-counts`).

## Adding a Showcase Piece

Read [`showcase/README.md`](showcase/README.md) first. Showcase asserts
budget conformance, never an API contract.

1. Add `showcase/<kebab-name>/` with a script, a README that includes an
   exit-code table, and a falsifier that breaks one pipeline stage so a
   **named** budget fails.
2. Add a
   `tests/smoke/catalog.json` row with at least one entry in `falsifiers`
   (`{"args": ["--your-flag"], "expect_exit": N}`, matching the README
   falsifier table). The runner takes opaque script paths.
3. Add a `showcase/gallery.json` `pieces[]` entry, including a `category`, a
   plain one-sentence `summary` (at most 115 characters) and an `alt`: one
   sentence saying what the still shows (the generator fails without them).
   Render a still, and run `python scripts/build_gallery.py`. Do not hand-edit `docs/gallery/` HTML.
4. Run `python tests/check_counts.py --fix` to update the showcase-piece
   counts. `validate-counts` checks them separately from the example total.

## Blender Version Targeting

Content targets **Blender 5.2 LTS** as primary, **Blender 5.1** as prior stable, and **Blender 4.5 LTS** as fallback. When the API differs, branch on `bpy.app.version` and document both paths. Example:

```python
if bpy.app.version >= (5, 0, 0):
    # 5.x path
    ...
else:
    # 4.5 LTS path
    ...
```

## Blender smoke on pull requests

Default PR smoke is Blender 5.2 and 4.5 (`.github/workflows/blender-smoke.yml`).
5.1 is not in that matrix.

- Apply the `needs-5.1` label when the change can diverge on 5.1 (bake, UV
  RNA, version-branched API). That starts a 5.1 smoke job. Auto-label will
  not apply this; it is opt-in.
- Run any series on demand: Actions > Blender Smoke Test > Run workflow,
  pick the branch and the `series` input.
- Monday 07:00 UTC cron runs 5.3, 5.2, 5.1, and 4.5. Do not treat cron as
  PR evidence.
- **`blender-smoke.yml` also runs on `push` to `main`**, with the same
  `paths` filter as pull requests (examples/, showcase/, templates/, tests/smoke/, the sweep gate, the workflow and its resolver; Markdown excluded). It exists so a direct push to `main` is
  smoke-tested before `release.yml` releases it: the release gate waits for
  that run. For a merged PR the gate reads the PR's own checks, so the PR-head
  5.2 and 4.5 jobs remain the merge evidence.
- **`pages.yml` is path-filtered.** A workflow-or-docs-only merge does not
  deploy Pages. Observed on `13ea521` (`ci:` #137): Validate, drift-check,
  and Release ran; Pages did not. Intentional, not a failed job.

## Branch protection on `main`

What `main` enforces today, why required status checks cannot be added on a
user-owned repository, and what changes if that becomes possible: see
[AGENTS.md § Branch protection on `main`](AGENTS.md#branch-protection-on-main).
Contributors only need to know that PRs merge on green CI.

## Falsifiers must fail the budget they target

Every falsifier declares the budget it aims at, and it must fail **that**
budget. A falsifier that exits non-zero on some earlier check proves
nothing about its target: the run is red for the wrong reason, and the
budget it was built for was never reached.

Fix a collision by changing the model or the falsifier. **Never widen a
band so an ill-aimed falsifier lands.**

Worked example. `showcase/stone-archway`'s arch falsifier began as
`--flat-arch`, laying the voussoirs as a flat lintel. A lintel is 0.62 m
shorter than the arch, so it tripped the bounding-box budget (exit 8) and
never reached the intrados circle fit (exit 19) it existed to break.
Widening the bbox tolerance to let it through would have destroyed a real
budget to rescue a bad falsifier. It was replaced by `--off-circle`, which
keeps the angles, joints, materials, triangle count and envelope identical
and wanders only the intrados radius. Four other falsifiers in the same run
needed the same treatment: a stray vertex moved inside the silhouette, a
`--short-skids` that floats one runner of three instead of all of them, a
`--same-seed` split into design and placement RNG streams, and a
`--sink-keystone` that no longer changes the Y envelope.

`tests/check_falsifier_targets.py` enforces the declaration. Its default
static mode reads each showcase piece's falsifier table and asserts the
flags are real argparse flags, the declared exit codes appear in that
piece's exit-code table, and every falsifier names a target budget. Its
`--run BLENDER` mode executes each falsifier and asserts the **observed**
exit equals the declared one — the mode that catches an ill-aimed
falsifier. Runtime costs one Blender launch per falsifier, measured at
276 s for the whole showcase tree on one version, so it is an authoring
and cron tool rather than a per-PR smoke step.

## Exit codes

Three roles, not one global table. Do not copy a code from one script into
another and assume it means the same thing. `9` is a valid sequential-check
code; there is no rule against it.

**Per-script exits** (examples and headless templates). `0` success. `2`
argument or usage error, matching argparse. `3` and above for that script's
own sequential check failures, in the order the checks run. These codes are
file-local and are not portable, except that `2` is argparse's usage exit
everywhere: no template or example spends it on a check, so a CI caller can
tell a bad invocation from bad input (#490; `tests/check_exit_code_readme.py`
enforces it). `no-mesh` is `5` in both templates. Copy a template's own table
from that template, not from this paragraph.

**Reserved in examples/.** Three codes mean one thing in every example. `2`
is argparse's usage exit only, never a check. `10` is the gallery framing
gate (`gallery_framing.EXIT_FRAMING`) and `11` is the asset-quality gate
(`gallery_asset_quality.EXIT_ASSET_QUALITY`). An example returns the
helper's constant or check call for those, and gives its own checks other
numbers. A shared code makes a falsifier impossible to target (catalog
falsifiers may not expect 2) or misattributes which check fired.
`tests/check_exit_code_readme.py` rejects a literal 2, 10 or 11 at an
example's exit site, and an Exit codes row for them that says anything
else or adds "also".

**FATAL wrapper.** `sys.exit(1)` on an uncaught exception in the `__main__`
guard. Uniform across the examples. `1` means crashed, never a named check.

**Smoke protocol.** Owned by `tests/` and the runner, not by product check
tables. `0` pass, `1` fail (`tests/smoke/run_example.py`,
`tests/check_import_export_rules.py`), `77` skip (`tests/smoke/canary_skip.py`,
and the product scripts that self-skip below their catalog `min_version`:
`examples/gn-bundle-roundtrip/`, `examples/exit-pre-sidecar/`, `examples/gpu-offscreen-draw/`). A script under test prints `SMOKE_SKIP:` and
exits 77; the runner records SKIP and returns 0 so the YAML step stays green.

**Version-gated falsifiers.** A falsifier for a cross-version removal or
rename is version-gated by nature. It exits its documented code on versions
where the API changed and exits 0 on versions where the old API still works.
That is the correct witness: the naive script is still valid on the older
binaries. It differs from every other falsifier in the tree (for example
`--same-axis`), which is red on all three versions.

Do not "fix" these flags to fail unconditionally. The examples that behave
this way:

- `examples/gn-modifier-inputs/`, `examples/cross-version-property-delete/`,
  `examples/bake-normal-high-to-low/` (their catalog falsifiers carry `min_version`)
- `examples/vse-linear-modifiers/` (`--assume-present`)
- `examples/gn-socket-rename/` (`--legacy-ids`)
- `examples/eval-mesh-datablock-name/` (`--assume-distinct-names`)
- `examples/mesh-automasking-settings/` (`--assume-brush-attrs`)

## Standards-version Markers

Files that participate in ecosystem drift checking must carry a `standards-version` marker matching the current meta-repo `STANDARDS_VERSION` (which is decoupled from this repo's `VERSION`):

- `AGENTS.md`, `CLAUDE.md`, `ROADMAP.md`: HTML comment first line, e.g. `<!-- standards-version: <STANDARDS_VERSION> -->`.
- `skills/*/SKILL.md`, `rules/*.mdc`: YAML frontmatter field `standards-version: <STANDARDS_VERSION>`.

The drift-check workflow enforces these on every push and PR.

## Aggregate Counts

`README.md` declares aggregate counts (its first paragraph and overview table). The `validate-counts` job in `.github/workflows/validate.yml` enforces these substrings against the filesystem on every push and PR. Showcase pieces are counted separately from examples. When you add or remove content, run `python tests/check_counts.py --fix` in the same commit: it rewrites every stale count in the checked docs and adds or drops the skill and rule entries in `.cursor-plugin/plugin.json`. What it leaves is real writing: the README rule list entry, the CLAUDE.md table row and, for a new theme, the ROADMAP row.

## Pull Request Process

1. **Update docs** if you change skill or rule lists, content counts, or versioning (`README.md`, `CLAUDE.md`, `ROADMAP.md` as appropriate). The release workflow rewrites `CHANGELOG.md`, `CLAUDE.md` `**Version:**` line, and `ROADMAP.md` `**Current:**` line automatically when a `feat:` or `fix:` commit lands on `main`, so only edit those files for content beyond the version markers.
2. **Open a PR** against `main` with a clear title and summary of changes.
3. **Use Conventional Commits** for the PR title (and the squash-merge subject, which is what the release workflow scans). Prefixes: `feat:` (minor bump), `fix:` (patch bump), `feat!:` / `fix!:` / `BREAKING CHANGE` (major bump from 1.0 on; a minor before 1.0, where 1.0.0 needs a `Release-As: 1.0.0` footer), `chore:` / `docs:` / `ci:` / `refactor:` (no release — the workflow runs and exits without tagging — unless a patch release is also cut when plugin content changed since the last tag, whatever the commit type (the paths `scripts/build_plugin_dist.py --list-paths` prints; `.github/scripts/plugin-content-changed.sh`)). A mixed range still releases if any commit since the last tag is a `feat:`/`fix:`. `[skip ci]` remains an optional override and is no longer required to avoid a release for non-release commits.
4. **Respond to review** feedback; CI must pass before merge. Documentation-only and chore changes do not trigger a release unless they touch plugin content (see above).

## Developer Certificate of Origin and Inbound License Grant

This project uses CC-BY-NC-ND-4.0 as its outbound license, which forbids derivatives. Every pull request is a derivative. Contributions are accepted inbound under a broader grant via the Developer Certificate of Origin (DCO), which resolves the conflict so the project can accept and redistribute contributions.

### Required grant

By submitting a contribution to this repository, you certify that you have the right to do so under the Developer Certificate of Origin (DCO) 1.1, and you grant TMHSDigital a perpetual, worldwide, non-exclusive, royalty-free, irrevocable license to use, reproduce, prepare derivative works of, publicly display, publicly perform, sublicense, and distribute your contribution under the license that governs the part of the tree you contribute to (CC-BY-NC-ND-4.0 at the repository root, MIT for `snippets/` and `templates/`) or any successor license chosen by the project.

### DCO sign-off

Every commit in a pull request must have a `Signed-off-by:` trailer matching the commit author:

```
Signed-off-by: Jane Developer <jane@example.com>
```

Signing is done at commit time:

```bash
git commit -s -m "feat: add new skill"
```

No CI check enforces the sign-off today; reviewers check for the `Signed-off-by` trailer before merging.

For the full inbound/outbound model and rationale, see [`standards/licensing.md`](https://github.com/TMHSDigital/Developer-Tools-Directory/blob/main/standards/licensing.md) in the Developer-Tools-Directory meta-repo.

## Code of Conduct

This project follows the guidelines in [CODE_OF_CONDUCT.md](CODE_OF_CONDUCT.md). By participating, you agree to uphold them.
