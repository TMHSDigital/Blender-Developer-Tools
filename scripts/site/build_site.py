#!/usr/bin/env python3
"""Build a GitHub Pages site from plugin metadata and a Jinja2 template.

Reads .cursor-plugin/plugin.json, site.json, skills/, rules/, and
mcp-tools.json from a tool repository and renders a single-page site.
"""

import argparse
import datetime
import json
import re
import shutil
import subprocess
import sys
from pathlib import Path
from urllib.parse import urlparse

from jinja2 import Environment, FileSystemLoader
from markupsafe import Markup, escape

# chrome.py sits beside this file; the gallery build imports the same module.
sys.path.insert(0, str(Path(__file__).resolve().parent))
import chrome  # noqa: E402

# Pages rendered from scripts/site/<slug>.html.j2 to docs/<slug>/index.html.
LEGAL_PAGES = ("privacy", "terms")


def load_json(path: Path) -> dict | list:
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def parse_frontmatter(text: str) -> tuple[dict[str, str], str]:
    """Extract YAML frontmatter and return (metadata_dict, body_after_frontmatter)."""
    lines = text.splitlines(keepends=True)
    if not lines or lines[0].strip() != "---":
        return {}, text

    end_idx = None
    for i, line in enumerate(lines[1:], start=1):
        if line.strip() == "---":
            end_idx = i
            break

    if end_idx is None:
        return {}, text

    meta: dict[str, str] = {}
    block = lines[1:end_idx]
    i = 0
    while i < len(block):
        line = block[i]
        i += 1
        if ":" in line and not line.strip().startswith("-") and not line[:1].isspace():
            key, _, val = line.partition(":")
            val = val.strip()
            if val in (">", ">-", "|", "|-"):
                # A folded or literal block scalar: the indented lines below
                # are the value (folded joins them with spaces).
                parts = []
                while i < len(block) and (block[i][:1].isspace() or not block[i].strip()):
                    parts.append(block[i].strip())
                    i += 1
                sep = " " if val.startswith(">") else "\n"
                val = sep.join(p for p in parts if p)
            meta[key.strip().lower()] = val

    body = "".join(lines[end_idx + 1:])
    return meta, body


def _extract_frontmatter_list(lines: list[str], key: str) -> list[str]:
    """Parse the YAML block list under ``key:`` from frontmatter lines.

    An inline scalar (``key: value``) comes back as a one-item list, so a
    single-glob rule written without list syntax still reports its scope."""
    items: list[str] = []
    in_list = False
    for line in lines:
        stripped = line.strip()
        if stripped.startswith(f"{key}:"):
            inline = stripped[len(key) + 1:].strip().strip("\"'")
            if inline:
                return [inline]
            in_list = True
            continue
        if in_list:
            if stripped.startswith("- "):
                items.append(stripped[2:].strip().strip("\"'"))
            else:
                break
    return items


def _extract_tools_from_frontmatter(lines: list[str]) -> list[str]:
    """Parse a YAML list of tools from frontmatter lines (handles ``tools:`` key)."""
    return _extract_frontmatter_list(lines, "tools")


def _extract_trigger_section(body: str) -> list[str]:
    """Pull bullet items from the ``## Trigger`` section of a SKILL.md body."""
    triggers: list[str] = []
    in_trigger = False
    for line in body.splitlines():
        stripped = line.strip()
        if re.match(r"^##\s+Trigger", stripped, re.IGNORECASE):
            in_trigger = True
            continue
        if in_trigger:
            if stripped.startswith("##"):
                break
            if stripped.startswith("- "):
                triggers.append(stripped[2:].strip())
    return triggers


def _truncate_words(text: str, limit: int) -> str:
    """Cut *text* at a word boundary under *limit* chars, with an ellipsis."""
    if len(text) <= limit:
        return text
    cut = text[:limit].rsplit(" ", 1)[0].rstrip(",;:")
    return cut + "…"


# Sentence end: terminal punctuation followed by whitespace and a capital,
# backtick or bracket. Dotted API paths (`bpy.types.Operator`) and "e.g."
# never match, so they cannot end a sentence early.
_SENTENCE_END = re.compile(r"(?<!\be\.g)(?<!\bi\.e)(?<!\bvs)[.!?](?=\s+[A-Z`(\"'])")

DESCRIPTION_LIMIT = 340


def _summarize(text: str, limit: int = DESCRIPTION_LIMIT) -> str:
    """Return *text* whole when it fits, else the longest run of whole
    sentences under *limit*; a single over-long sentence falls back to a
    word-boundary cut with an ellipsis."""
    text = text.strip().strip("\"'")
    if len(text) <= limit:
        return text
    fit = ""
    for m in _SENTENCE_END.finditer(text):
        if m.end() > limit:
            break
        fit = text[:m.end()]
    return fit or _truncate_words(text, limit)


def inline_code(text: str) -> Markup:
    """Escape *text* and render its `backtick` spans as <code> elements."""
    parts = str(escape(text)).split("`")
    if len(parts) % 2 == 0:  # unbalanced backticks: leave them literal
        return Markup("`".join(parts))
    return Markup("".join(
        f"<code>{part}</code>" if i % 2 else part for i, part in enumerate(parts)))


def parse_skills(repo_root: Path) -> list[dict]:
    skills_dir = repo_root / "skills"
    if not skills_dir.is_dir():
        return []

    results = []
    for skill_dir in sorted(skills_dir.iterdir()):
        skill_file = skill_dir / "SKILL.md"
        if not skill_file.is_file():
            continue

        text = skill_file.read_text(encoding="utf-8", errors="replace")
        meta, body = parse_frontmatter(text)

        name = meta.get("name", "").replace("-", " ").replace("_", " ").title()
        if not name:
            name = skill_dir.name.replace("-", " ").replace("_", " ").title()
        description = _summarize(meta.get("description", ""))

        if not description:
            for line in body.splitlines():
                stripped = line.strip()
                if not stripped or stripped.startswith("#"):
                    continue
                description = stripped[:200]
                break

        if not name or name == skill_dir.name.replace("-", " ").replace("_", " ").title():
            for line in body.splitlines():
                stripped = line.strip()
                if re.match(r"^#\s+\S", stripped):
                    name = re.sub(r"^#+\s*", "", stripped)
                    break

        fm_lines = text.splitlines()
        tools = _extract_tools_from_frontmatter(fm_lines)
        triggers = _extract_trigger_section(body)

        results.append({
            "name": name,
            "description": description,
            "category": skill_dir.name,
            "tools": tools,
            "triggers": triggers,
        })

    return results


def parse_rules(repo_root: Path) -> list[dict]:
    rules_dir = repo_root / "rules"
    if not rules_dir.is_dir():
        return []

    results = []
    for rule_file in sorted(rules_dir.iterdir()):
        if rule_file.suffix not in (".mdc", ".md"):
            continue

        text = rule_file.read_text(encoding="utf-8", errors="replace")
        meta, body = parse_frontmatter(text)
        fm_lines = text[: len(text) - len(body)].splitlines()

        name = rule_file.stem.replace("-", " ").replace("_", " ").title()
        description = _summarize(meta.get("description", ""))
        if not description:
            for line in body.splitlines():
                stripped = line.strip()
                if stripped and not stripped.startswith("#"):
                    description = stripped[:200]
                    break

        # `globs` is a YAML list in every shipped rule; the old line parser
        # stopped at `description` (always the first key) and never saw it.
        scope = ", ".join(
            _extract_frontmatter_list(fm_lines, "globs")
            or _extract_frontmatter_list(fm_lines, "scope")
        )

        results.append({
            "name": name,
            "slug": rule_file.stem,
            "file": rule_file.name,
            "description": description,
            "scope": scope,
        })

    return results


def parse_changelog(repo_root: Path, max_entries: int = 2) -> list[dict]:
    """Parse a Keep-a-Changelog formatted CHANGELOG.md.

    Returns up to *max_entries* release entries (skipping ``[Unreleased]``),
    each as ``{ version, date, sections: [{ heading, items }] }``.
    """
    changelog_path = repo_root / "CHANGELOG.md"
    if not changelog_path.is_file():
        return []

    text = changelog_path.read_text(encoding="utf-8", errors="replace")
    entries: list[dict] = []
    current_entry: dict | None = None
    current_section: dict | None = None

    for line in text.splitlines():
        heading_match = re.match(r"^##\s+\[(.+?)\](?:\s*-\s*(.+))?", line)
        if heading_match:
            version = heading_match.group(1)
            date = (heading_match.group(2) or "").strip()
            if version.lower() == "unreleased":
                continue
            if current_entry is not None:
                if current_section:
                    current_entry["sections"].append(current_section)
                entries.append(current_entry)
                if len(entries) >= max_entries:
                    current_entry = None  # already stored; the tail below must not touch it
                    break
            current_entry = {"version": version, "date": date, "sections": []}
            current_section = None
            continue

        if current_entry is None:
            continue

        sub_match = re.match(r"^###\s+(.+)", line)
        if sub_match:
            if current_section:
                current_entry["sections"].append(current_section)
            current_section = {"heading": sub_match.group(1).strip(), "entries": []}
            continue

        if current_section is not None and line.strip().startswith("- "):
            current_section["entries"].append(line.strip()[2:].strip())

    if current_entry is not None:
        if current_section:
            current_entry["sections"].append(current_section)
        if len(entries) < max_entries:
            entries.append(current_entry)

    return entries


def _hero_site(hero: str) -> str:
    """Repo-root ``docs/...`` hero path → site-relative path under Pages."""
    return hero[len("docs/"):] if hero.startswith("docs/") else hero


def _thumb_site(hero_site: str) -> str:
    """``x-hero.webp`` → ``x-hero-640.webp``, the variant scripts/make_thumbs.py
    writes and scripts/build_gallery.py requires."""
    return re.sub(r"\.webp$", "-640.webp", hero_site)


def load_gallery_items(repo_root: Path, relpath: str, key: str) -> list[dict]:
    """Read a gallery JSON file and attach ``heroSite`` on each entry."""
    gallery_path = repo_root / relpath
    if not gallery_path.is_file():
        return []
    data = load_json(gallery_path)
    items = data.get(key, []) if isinstance(data, dict) else []
    for item in items:
        item["heroSite"] = _hero_site(item.get("hero", ""))
        item["thumbSite"] = _thumb_site(item["heroSite"])
    return items


def load_examples(repo_root: Path) -> list[dict]:
    """Read examples/gallery.json (the examples gallery source of truth)."""
    return load_gallery_items(repo_root, "examples/gallery.json", "examples")


# Every showcase `teaches` reads "A procedural <piece> ... through UVs, bake,
# LOD, collider, and Unity glTF, asserting recomputed budgets ...". The tail is
# the same for all pieces and the section lede already says it, so a card that
# shows the sentence from the start spends its line on boilerplate.
_SHOWCASE_TEACHES = re.compile(
    r"^A procedural (.+?)[\s,:;—–-]*\b(?:carried |taken |run |all |then |and )?"
    r"through UVs, bake\b", re.S)


def showcase_caption(teaches: str) -> str:
    """The piece-specific clause of a showcase ``teaches``, or the whole
    sentence when it does not follow the template."""
    m = _SHOWCASE_TEACHES.match(teaches)
    if not m:
        return teaches
    cap = m.group(1).strip()
    return cap[:1].upper() + cap[1:]


def load_showcase(repo_root: Path) -> list[dict]:
    """Read showcase/gallery.json. Empty or absent is fine — not an error."""
    pieces = load_gallery_items(repo_root, "showcase/gallery.json", "pieces")
    for piece in pieces:
        piece["caption"] = showcase_caption(piece.get("teaches", ""))
    return pieces


def pick_featured(examples: list[dict]) -> list[dict]:
    """Landing-page showcase subset: entries carrying a ``featured_rank``
    integer in gallery.json, sorted by rank. Returns [] when nothing is
    curated; the template then falls back to the full list."""
    return sorted(
        (ex for ex in examples if isinstance(ex.get("featured_rank"), int)),
        key=lambda ex: ex["featured_rank"],
    )


def _first_comment_sentence(path: Path) -> str:
    """The opening sentence of a snippet's leading ``#`` comment block."""
    words: list[str] = []
    for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
        s = line.strip()
        if not s.startswith("#") or s == "#":
            break
        words.append(s.lstrip("#").strip())
    text = " ".join(words)
    m = _SENTENCE_END.search(text)
    return text[:m.end()] if m else text


# Kinds the "What's new" strip can show; on a tie (one commit adding a skill,
# its snippet and its example together) the earlier kind leads.
RECENT_KIND_ORDER = ("skill", "rule", "snippet", "example", "showcase")


def text_entries(repo_root: Path, gallery_dirs: set[str]) -> list[dict]:
    """Recent-strip entries for content with no gallery render: skills, rules,
    snippets and the check-only examples. Each carries ``dir`` (the path whose
    first add dates it), ``kind``, ``desc`` and ``href`` (its GitHub path,
    filled in by the caller)."""
    out: list[dict] = []
    for p in sorted((repo_root / "skills").glob("*/SKILL.md")):
        out.append({"name": p.parent.name, "dir": f"skills/{p.parent.name}", "kind": "skill",
                    "desc": _summarize(_description(p), 150), "tree": True})
    for p in sorted((repo_root / "rules").glob("*.mdc")):
        out.append({"name": p.stem, "dir": f"rules/{p.name}", "kind": "rule",
                    "desc": _summarize(_description(p), 150), "tree": False})
    for p in sorted((repo_root / "snippets").glob("*.py")):
        out.append({"name": p.stem, "dir": f"snippets/{p.name}", "kind": "snippet",
                    "desc": _summarize(_first_comment_sentence(p), 150), "tree": False})
    index = repo_root / "examples" / "index.json"
    summaries = ({e["path"].rstrip("/"): e.get("summary", "") for e in load_json(index)}
                 if index.is_file() else {})
    for d in content_dirs(repo_root, "examples"):
        if d not in gallery_dirs and (repo_root / d / "README.md").is_file():
            out.append({"name": d.split("/", 1)[1], "dir": d, "kind": "example",
                        "checkOnly": True, "desc": _summarize(summaries.get(d, ""), 150),
                        "tree": True})
    return out


def recent_additions(repo_root: Path, entries: list[dict], limit: int = 6) -> list[dict]:
    """The *limit* entries whose path entered the repo most recently.

    *entries* mixes gallery items (``dir`` is ``examples/<name>`` or
    ``showcase/<name>``) and text entries from :func:`text_entries`
    (``skills/<name>``, ``rules/<file>``, ``snippets/<file>``, check-only
    ``examples/<name>``). Gallery JSON order is not add order, so the first
    commit that added a file under each entry's ``dir`` decides. A shallow
    clone has no history to ask (every entry would look added today), so it
    yields [] and the section hides.
    """
    def git(*args: str) -> str:
        return subprocess.run(["git", "-C", str(repo_root), *args], capture_output=True,
                              text=True, encoding="utf-8", check=True).stdout
    try:
        if git("rev-parse", "--is-shallow-repository").strip() != "false":
            return []
        log = git("log", "--diff-filter=A", "--format=%x00%cs", "--name-only",
                  "--", "examples", "showcase", "skills", "rules", "snippets")
    except (OSError, subprocess.CalledProcessError):
        return []

    by_dir = {e.get("dir", "").rstrip("/"): e for e in entries if e.get("dir")}
    added: dict[str, tuple[int, str]] = {}  # dir -> (commit ordinal, date); log is newest first
    for ordinal, block in enumerate(log.split("\0")[1:]):
        date, _, files = block.partition("\n")
        for f in files.split():
            d = "/".join(f.split("/")[:2])
            if d in by_dir:
                added[d] = (ordinal, date.strip())  # keep overwriting: the oldest add wins

    def rank(kv: tuple[str, tuple[int, str]]) -> tuple[int, int, str]:
        kind = by_dir[kv[0]].get("kind", "example")
        order = RECENT_KIND_ORDER.index(kind) if kind in RECENT_KIND_ORDER else len(RECENT_KIND_ORDER)
        return kv[1][0], order, kv[0]

    newest = sorted(added.items(), key=rank)[:limit]
    return [dict(by_dir[d], added=date) for d, (_, date) in newest]


def load_mcp_tools(repo_root: Path) -> list[dict]:
    mcp_file = repo_root / "mcp-tools.json"
    if not mcp_file.is_file():
        return []
    data = load_json(mcp_file)
    if isinstance(data, list):
        return data
    return []


# Tokens that should render upper-case when humanizing a package name into a
# display name (e.g. "screencast-mcp" -> "Screencast MCP").
_ACRONYMS = {"mcp", "api", "ai", "ui", "cfx", "cli", "sdk", "id", "os", "npm"}


def _humanize_package_name(name: str) -> str:
    """Turn an npm package name into a display name. ``@tmhs/screencast-mcp``
    becomes ``Screencast MCP``."""
    base = name.split("/")[-1] if name else ""
    words = [w for w in base.replace("_", "-").split("-") if w]
    return " ".join(w.upper() if w.lower() in _ACRONYMS else w.capitalize() for w in words)


def _clean_repo_url(url: str) -> str:
    url = re.sub(r"^git\+", "", url or "")
    url = re.sub(r"\.git$", "", url)
    return url


def content_dirs(repo_root: Path, top: str) -> list[str]:
    """Shipped content directories under ``top`` (``examples/<name>``, ...),
    ignoring caches and private helpers."""
    base = repo_root / top
    if not base.is_dir():
        return []
    return sorted(f"{top}/{d.name}" for d in base.iterdir()
                  if d.is_dir() and not d.name.startswith((".", "_")))


def load_plugin_meta(repo_root: Path, site: dict) -> dict:
    """Return the plugin metadata the template needs.

    Prefer ``.cursor-plugin/plugin.json`` when present (cursor plugins). When it
    is absent (MCP server repos do not ship one) fall back to ``site.json`` plus
    ``package.json`` for the display name, description, repository, version, and
    license, so the shared template can build an MCP-server site without a
    synthesized manifest."""
    plugin_path = repo_root / ".cursor-plugin" / "plugin.json"
    if plugin_path.is_file():
        meta = load_json(plugin_path)
        # The manifest description is written for a plugin listing; site.json
        # may carry a page-specific one for the meta/og description.
        if site.get("description"):
            meta = {**meta, "description": site["description"]}
        return meta

    pkg_path = repo_root / "package.json"
    pkg = load_json(pkg_path) if pkg_path.is_file() else {}
    if not pkg and not site:
        print(
            f"ERROR: {plugin_path} not found and no package.json/site.json to "
            "fall back to",
            file=sys.stderr,
        )
        sys.exit(1)

    links = site.get("links") or {}
    repo = links.get("github", "")
    if not repo:
        repository = pkg.get("repository")
        if isinstance(repository, dict):
            repo = _clean_repo_url(repository.get("url", ""))
        elif isinstance(repository, str):
            repo = _clean_repo_url(repository)

    display = (
        site.get("title")
        or site.get("displayName")
        or _humanize_package_name(pkg.get("name", ""))
        or "Tool"
    )
    return {
        "displayName": display,
        "description": site.get("description") or pkg.get("description", ""),
        "repository": repo,
        "version": pkg.get("version", "0.0.0"),
        "license": pkg.get("license", "CC-BY-NC-ND-4.0"),
        "logo": site.get("logo"),
    }


def group_by_category(items: list[dict]) -> dict[str, list[dict]]:
    groups: dict[str, list[dict]] = {}
    for item in items:
        cat = item.get("category", "General") or "General"
        groups.setdefault(cat, []).append(item)
    return dict(sorted(groups.items()))


def write_sitemap(repo_root: Path, out_dir: Path, canonical: str) -> None:
    """sitemap.xml: landing, gallery index, every gallery detail page. Gallery
    pages come from the two gallery.json files build_gallery.py renders, so the
    list cannot drift from the site. No robots.txt: this is a project page under
    /Blender-Developer-Tools/, and crawlers only read robots.txt at the host
    root, so submit the sitemap URL in search consoles instead."""
    if not canonical:
        return
    root = canonical.rstrip("/") + "/"
    urls = [root, root + "gallery/"] + [f"{root}{slug}/" for slug in LEGAL_PAGES]
    for rel, key in (("examples/gallery.json", "examples"), ("showcase/gallery.json", "pieces")):
        path = repo_root / rel
        if not path.is_file():
            continue
        data = json.loads(path.read_text(encoding="utf-8"))
        entries = data[key] if isinstance(data, dict) else data
        urls += [f"{root}gallery/{e['name']}/" for e in entries]
    body = "".join(f"  <url><loc>{u}</loc></url>\n" for u in urls)
    (out_dir / "sitemap.xml").write_text(
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n'
        f"{body}</urlset>\n", encoding="utf-8")
    print(f"Wrote {out_dir / 'sitemap.xml'} ({len(urls)} URLs)")



RAW = "https://raw.githubusercontent.com/TMHSDigital/Blender-Developer-Tools/main/"
TREE = "https://github.com/TMHSDigital/Blender-Developer-Tools/tree/main/"


def _description(path: Path) -> str:
    meta, _ = parse_frontmatter(path.read_text(encoding="utf-8", errors="replace"))
    desc = meta.get("description", "").strip()
    if len(desc) >= 2 and desc[0] == desc[-1] and desc[0] in "\"'":
        desc = desc[1:-1].replace('\\"', '"')
    return " ".join(desc.split())


def write_llms_txt(repo_root: Path, out_dir: Path, site: dict) -> None:
    """llms.txt (llmstxt.org index) and llms-full.txt (every skill plus the rules
    summary) so an agent that browses the site can load the pack without
    installing the plugin (#384). Links point at raw files on main."""
    canonical = (site.get("canonical") or "").rstrip("/") + "/"
    lines = [
        "# Blender Developer Tools",
        "",
        f"> {site.get('description', '').strip()}",
        "",
        "Targets Blender 5.2 LTS with a 4.5 LTS fallback. Install as a Claude Code plugin with "
        "`/plugin marketplace add TMHSDigital/Blender-Developer-Tools@plugin-dist`, or as a Cursor "
        "local plugin from the `plugin-dist` branch. Every skill below is plain Markdown you can read "
        f"directly. Full text of all skills and rules: {canonical}llms-full.txt",
        "",
        "## Skills",
        "",
    ]
    skills = sorted((repo_root / "skills").glob("*/SKILL.md"))
    for p in skills:
        name = p.parent.name
        lines.append(f"- [{name}]({RAW}skills/{name}/SKILL.md): {_description(p)}")
    lines += ["", "## Rules", ""]
    for p in sorted((repo_root / "rules").glob("*.mdc")):
        lines.append(f"- [{p.stem}]({RAW}rules/{p.name}): {_description(p)}")
    lines += [
        "",
        "## Examples",
        "",
        f"- [Examples gallery]({canonical}gallery/): runnable headless scripts, each asserting one "
        "API contract and exiting non-zero when it breaks, smoke-tested on 5.2 LTS and 4.5 LTS",
        f"- [examples/]({TREE}examples): source of every example",
        "",
        "## Optional",
        "",
        f"- [snippets/]({TREE}snippets): small standalone patterns",
        f"- [templates/]({TREE}templates): add-on, headless batch and asset-pipeline starters",
        f"- [Rules summary for Claude Code]({RAW}claude/blender-rules.md)",
        f"- [bpy_lint.py]({RAW}tools/bpy_lint.py): stdlib linter with one detector per rule "
        "(`python bpy_lint.py <add-on dir> --json`)",
        f"- [live-blender-session]({RAW}live-session/skills/live-blender-session/SKILL.md): "
        "working against a running Blender through the official Blender Lab MCP server, "
        "from the opt-in `blender-live-session` plugin "
        "(`/plugin install blender-live-session@blender-developer-tools`)",
        "",
    ]
    (out_dir / "llms.txt").write_text("\n".join(lines), encoding="utf-8", newline="\n")

    full = ["# Blender Developer Tools: all skills and rules", ""]
    for p in skills:
        _, body = parse_frontmatter(p.read_text(encoding="utf-8", errors="replace"))
        full += [f"<!-- skills/{p.parent.name}/SKILL.md -->", body.strip(), ""]
    rules_md = repo_root / "claude" / "blender-rules.md"
    if rules_md.is_file():
        full += ["<!-- claude/blender-rules.md -->", rules_md.read_text(encoding="utf-8").strip(), ""]
    (out_dir / "llms-full.txt").write_text("\n".join(full), encoding="utf-8", newline="\n")
    print(f"Wrote {out_dir / 'llms.txt'} ({len(skills)} skills) and llms-full.txt")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--repo-root",
        type=Path,
        required=True,
        help="Path to the checked-out tool repository",
    )
    parser.add_argument(
        "--out",
        type=Path,
        default=Path("docs"),
        help="Output directory (default: docs)",
    )
    args = parser.parse_args()

    repo_root = args.repo_root.resolve()
    out_dir = args.out.resolve()
    template_dir = Path(__file__).parent.resolve()

    site_path = repo_root / "site.json"
    if not site_path.is_file():
        print(f"ERROR: {site_path} not found", file=sys.stderr)
        sys.exit(1)

    site = load_json(site_path)
    plugin = load_plugin_meta(repo_root, site)

    skills = parse_skills(repo_root)
    rules = parse_rules(repo_root)
    examples = load_examples(repo_root)
    featured = pick_featured(examples)
    showcase = load_showcase(repo_root)
    mcp_tools = load_mcp_tools(repo_root)
    mcp_grouped = group_by_category(mcp_tools)
    changelog = parse_changelog(repo_root)
    for piece in showcase:
        piece["kind"] = "showcase"
    for ex in examples:
        ex.setdefault("kind", "example")
    repo_url = (site.get("links") or {}).get("github") or plugin.get("repository", "")
    gallery_dirs = {e.get("dir", "").rstrip("/") for e in examples}
    texts = text_entries(repo_root, gallery_dirs)
    for t in texts:
        t["href"] = f"{repo_url}/{'tree' if t['tree'] else 'blob'}/main/{t['dir']}"
    recent = recent_additions(repo_root, examples + showcase + texts)
    check_only = [t for t in texts if t.get("checkOnly")]
    # site.heroCommand: one string or a list of lines (rendered one per line,
    # copied together newline-separated).
    hero = site.get("heroCommand") or f"git clone {repo_url}"
    hero_commands = [hero] if isinstance(hero, str) else list(hero)
    # Read from disk, not the Cursor manifest: Cursor's plugin schema rejects
    # inventory keys such as "snippets" and "templates" (#347).
    snippet_paths = sorted(p.relative_to(repo_root).as_posix()
                           for p in (repo_root / "snippets").glob("*.py"))
    template_paths = content_dirs(repo_root, "templates")

    # site.json install steps name the inventory with placeholders, filled
    # from disk here so adding a skill or rule does not edit site.json (#606).
    counts = {"{skill_count}": str(len(skills)), "{rule_count}": str(len(rules))}
    steps = []
    for step in site.get("installSteps") or []:
        for key, value in counts.items():
            step = step.replace(key, value)
        steps.append(step)
    if steps:
        site = {**site, "installSteps": steps}

    context = {
        "plugin": plugin,
        "site": site,
        "skills": skills,
        "skill_count": len(skills),
        "rules": rules,
        "rule_count": len(rules),
        "examples": examples,
        "example_count": len(examples),
        # gallery.json lists rendered examples only; the directory count
        # includes check-only ones (the README's count).
        "example_total": len(content_dirs(repo_root, "examples")) or len(examples),
        "featured_examples": featured,
        "featured_count": len(featured),
        "showcase": showcase,
        "showcase_count": len(showcase),
        "featured_showcase": pick_featured(showcase),
        "snippet_count": len(snippet_paths),
        "template_count": len(template_paths),
        # basenames for display: snippets/foo-bar.py -> foo-bar
        "snippets": [
            {"name": p.split("/")[-1].removesuffix(".py"), "path": p}
            for p in snippet_paths
        ],
        "templates": [
            {"name": p.split("/")[-1], "path": p}
            for p in template_paths
        ],
        "mcp_tools": mcp_tools,
        "mcp_tool_count": len(mcp_tools),
        "mcp_grouped": mcp_grouped,
        "changelog": changelog,
        "has_changelog": len(changelog) > 0,
        "latest_release": changelog[0] if changelog else None,
        "recent": recent,
        "check_only": check_only,
        "hero_commands": hero_commands,
        "hero_copy": "\n".join(hero_commands),
        "blender": site.get("blender") or {},
        "build_date": datetime.date.today().isoformat(),
    }
    repo = (site.get("links") or {}).get("github") or plugin.get("repository", "")
    context.update(
        chrome_css=chrome.CSS,
        chrome_js=chrome.JS,
        chrome_header=chrome.header(root="", repo=repo, title=plugin["displayName"]),
        chrome_footer=chrome.footer(
            root="", repo=repo, title=plugin["displayName"],
            version=plugin.get("version", ""), license_=plugin.get("license", ""),
            build_date=context["build_date"]),
    )

    env = Environment(
        loader=FileSystemLoader(str(template_dir)),
        autoescape=True,
        keep_trailing_newline=True,
    )
    env.filters["inline_code"] = inline_code
    template = env.get_template("template.html.j2")
    html = template.render(**context)

    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "index.html").write_text(html, encoding="utf-8")
    print(f"Wrote {out_dir / 'index.html'}")

    # GitHub Pages serves 404.html for any missing path at any depth, so its
    # links are root-absolute: the path component of the canonical URL.
    base = urlparse(site.get("canonical", "")).path or "/"
    if not base.endswith("/"):
        base += "/"
    not_found = env.get_template("404.html.j2").render(site=site, plugin=plugin, base=base)
    (out_dir / "404.html").write_text(not_found, encoding="utf-8")
    print(f"Wrote {out_dir / '404.html'}")

    # Privacy and terms: the plugin manifests link these URLs (#511).
    for slug in LEGAL_PAGES:
        page = env.get_template(f"{slug}.html.j2").render(
            site=site, plugin=plugin, repo=repo, slug=slug,
            chrome_css=chrome.CSS, chrome_js=chrome.JS,
            chrome_header=chrome.header(root="../", repo=repo, title=plugin["displayName"],
                                        home_anchors=False),
            chrome_footer=chrome.footer(root="../", repo=repo, title=plugin["displayName"],
                                        license_=plugin.get("license", "")))
        (out_dir / slug).mkdir(parents=True, exist_ok=True)
        (out_dir / slug / "index.html").write_text(page, encoding="utf-8")
        print(f"Wrote {out_dir / slug / 'index.html'}")

    write_sitemap(repo_root, out_dir, site.get("canonical", ""))
    write_llms_txt(repo_root, out_dir, site)

    fonts_src = template_dir / "fonts"
    fonts_dst = out_dir / "fonts"
    if fonts_src.is_dir():
        if fonts_dst.exists():
            shutil.rmtree(fonts_dst)
        shutil.copytree(fonts_src, fonts_dst)
        print(f"Copied fonts to {fonts_dst}")

    assets_src = repo_root / "assets"
    assets_dst = out_dir / "assets"
    if assets_src.is_dir():
        if assets_dst.exists():
            shutil.rmtree(assets_dst)
        shutil.copytree(assets_src, assets_dst)
        print(f"Copied assets to {assets_dst}")

    print("Done.")


if __name__ == "__main__":
    main()
