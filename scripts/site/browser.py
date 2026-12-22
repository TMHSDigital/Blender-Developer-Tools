"""The Asset Browser and the render stage, shared by both builders.

- scripts/site/build_site.py puts the browser on the landing page, under the
  full-screen stage;
- scripts/build_gallery.py puts the same browser on docs/gallery/ and the same
  stage on every piece page.

One module, so a new gallery.json entry shows up in both places from the same
markup. Laid out like Blender's own Asset Browser: categories on the left,
renders in the middle, the selected piece on the right. Everything is a plain
link and every card is visible with JavaScript off. Stdlib only.
"""
from __future__ import annotations

import html
import re
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parent.parent

# category key -> label, in display order. Examples teach one API; showcase
# pieces are finished props. Every entry carries one key of its own kind.
EXAMPLE_CATEGORIES = {
    "modeling": "Modeling",
    "geometry-nodes": "Geometry nodes",
    "materials": "Materials and light",
    "motion": "Motion and simulation",
    "game-export": "Game export",
    "images": "Images, video, drawing",
}
CATEGORIES = {
    "village": "Village",
    "vehicles": "Vehicles",
    "nature": "Nature",
    "household": "Household",
    "sports": "Sports",
    "terrain": "Terrain",
}
ALL_CATEGORIES = {**EXAMPLE_CATEGORIES, **CATEGORIES}

# Slug words that a plain .capitalize() would mangle in a display title.
TITLE_WORDS = {
    "gn": "GN", "sdf": "SDF", "gltf": "glTF", "vse": "VSE", "uv": "UV", "lod": "LOD",
    "png": "PNG", "exr": "EXR", "ao": "AO", "usd": "USD", "gp": "GP", "bmesh": "BMesh",
    "ik": "IK", "fcurve": "F-Curve",
}

# Longest ``summary``: two lines on a card.
SUMMARY_MAX = 115
# Cards that load at once; the rest are lazy.
EAGER = 6

CSS = (HERE / "browser.css").read_text(encoding="utf-8")
JS = (HERE / "browser.js").read_text(encoding="utf-8")


def _e(s: str) -> str:
    return html.escape(s, quote=True)


def display_title(entry: dict) -> str:
    """``title`` from gallery.json when present, else the slug as words:
    ``gn-sdf-remesh`` -> ``GN SDF Remesh``."""
    if entry.get("title"):
        return entry["title"]
    return " ".join(TITLE_WORDS.get(w, w.capitalize()) for w in entry["name"].split("-"))


def asset(entry: dict, kind: str) -> str:
    """File name of one of an entry's stills: hero, hero-640, stage, wide or film."""
    return f"{entry['name']}-{kind}.webp"


def is_prop(entry: dict) -> bool:
    return entry["dir"].startswith("showcase/")


def script_path(entry: dict) -> str:
    """Repo path of the entry's script, or '' when it ships none."""
    found = sorted((REPO / entry["dir"]).glob("*.py"))
    return f"{entry['dir']}/{found[0].name}" if found else ""


# Where the landing page puts its text beside the subject; template.html.j2 matches.
WIDE_MEDIA = "(min-width: 1180px)"


def check_entries(entries: list[dict]) -> None:
    """Fail the build on a missing or unusable ``summary``, ``category``,
    ``featured_rank`` or ``stage``, naming the entry and the fix."""
    ranks: dict[int, str] = {}
    for e in entries:
        name = e["name"]
        summary = (e.get("summary") or "").strip()
        if not summary:
            raise SystemExit(f"gallery entry {name!r} has no 'summary': add one plain sentence "
                             "saying what it is, for someone new to Blender scripting")
        if len(summary) > SUMMARY_MAX or "`" in summary:
            raise SystemExit(f"gallery entry {name!r} summary must be plain prose of at most "
                             f"{SUMMARY_MAX} characters (it is {len(summary)})")
        allowed = CATEGORIES if is_prop(e) else EXAMPLE_CATEGORIES
        if e.get("category") not in allowed:
            raise SystemExit(f"gallery entry {name!r} has category {e.get('category')!r}; "
                             f"expected one of {', '.join(allowed)}")
        rank = e.get("featured_rank")
        if rank is not None:
            if rank in ranks:
                raise SystemExit(f"{name!r} and {ranks[rank]!r} share featured_rank {rank}; "
                                 "ranks are one list across examples and showcase")
            ranks[rank] = name
        if e.get("stage"):
            if rank is None:
                raise SystemExit(f"gallery entry {name!r} has 'stage' but no 'featured_rank'")
            for kind in ("stage", "wide", "film"):
                if not (REPO / "docs" / "gallery" / "assets" / asset(e, kind)).is_file():
                    raise SystemExit(f"{asset(e, kind)} is missing: run python scripts/render_hero.py "
                                     f"--blender PATH --stage --only {name}")


def ordered(entries: list[dict]) -> list[dict]:
    """Strongest first: the featured pieces by rank, then examples and then
    props, each newest first (gallery.json is append-only)."""
    best = sorted((e for e in entries if e.get("featured_rank")), key=lambda e: e["featured_rank"])
    rest = [e for e in reversed(entries) if not e.get("featured_rank")]
    return best + [e for e in rest if not is_prop(e)] + [e for e in rest if is_prop(e)]


def stage_entries(entries: list[dict]) -> list[dict]:
    return [e for e in ordered(entries) if e.get("stage")]


def _extra_words(entry: dict, title: str) -> str:
    """Search words that are not already in the card's own text."""
    seen = f"{title} {entry['summary']} {entry['alt']}".lower()
    words: list[str] = []
    text = f"{entry['name']} {entry['name'].replace('-', ' ')} {' '.join(entry.get('tags') or [])} {entry['teaches']}".lower()
    for w in re.split(r"[\s,;:()`\"\u2014\u2192]+", text):
        w = w.strip(".'")
        if len(w) > 2 and w not in seen and w not in words:
            words.append(w)
    return " ".join(words)


def card(entry: dict, *, gallery: str, eager: bool) -> str:
    a = f"{gallery}assets/"
    name, title = entry["name"], display_title(entry)
    script = script_path(entry)
    tags = " ".join(t for t in entry.get("tags") or [] if t != "showcase")
    return (
        f'<li class="b-item" data-name="{_e(name)}" data-kind="{"showcase" if is_prop(entry) else "examples"}"'
        f' data-cat="{_e(entry["category"])}"{" data-best" if entry.get("featured_rank") else ""}'
        f' data-tags="{_e(tags)}" data-script="{_e(script)}" data-words="{_e(_extra_words(entry, title))}">'
        f'<a href="{_e(gallery + name)}/"><img src="{_e(a + asset(entry, "hero-640"))}" alt="{_e(entry["alt"])}"'
        f' width="640" height="360" loading="{"eager" if eager else "lazy"}" decoding="async" />'
        f'<span class="b-title">{html.escape(title)}</span>'
        f'<span class="b-sum">{html.escape(entry["summary"])}</span></a></li>'
    )


def render(entries: list[dict], *, gallery: str, repo: str, start: str = "all",
           heading: str = "h2", heading_text: str = "Browse every render") -> str:
    """The whole browser. *gallery* is the relative path to the gallery root,
    *start* the category shown first ('best' or 'all')."""
    items = ordered(entries)
    counts = {k: sum(e["category"] == k for e in items) for k in ALL_CATEGORIES}
    props = sum(is_prop(e) for e in items)
    best = sum(bool(e.get("featured_rank")) for e in items)

    def button(key: str, label: str, n: int, cls: str = "") -> str:
        on = "true" if key == start else "false"
        return (f'<li><button type="button" data-view="{key}" aria-pressed="{on}"{cls}>'
                f'{html.escape(label)}<span>{n}</span></button></li>')

    def option(key: str, label: str) -> str:
        sel = " selected" if key == start else ""
        return f'<option value="{key}"{sel}>{html.escape(label)}</option>'

    head = ' class="b-group"'
    top = [("best", "Best pieces", best, ""), ("all", "Everything", len(items), "")]
    groups = ((("examples", "Examples", len(items) - props), EXAMPLE_CATEGORIES),
              (("showcase", "Finished props", props), CATEGORIES))
    tree = [button(*t) for t in top]
    opts = [option(*t[:2]) for t in top]
    for (key, label, n), cats in groups:
        tree.append(button(key, label, n, head))
        tree += [button(k, v, counts[k]) for k, v in cats.items() if counts[k]]
        opts.append(f'<optgroup label="{label}">' + option(key, f"All {label.lower()}")
                    + "".join(option(k, v) for k, v in cats.items() if counts[k]) + "</optgroup>")
    cards = "\n".join(card(e, gallery=gallery, eager=start == "all" and i < EAGER)
                      for i, e in enumerate(items))
    return f"""  <section class="browser" id="browse" data-start="{start}" data-repo="{_e(repo)}" aria-labelledby="browse-h">
    <{heading} id="browse-h">{html.escape(heading_text)}</{heading}>
    <div class="b-bar">
      <label class="b-pick"><span class="sr-only">Category</span><select id="bPick">{"".join(opts)}</select></label>
      <div class="b-search"><input type="search" id="q" placeholder="Search {len(items)} renders" autocomplete="off" spellcheck="false" aria-label="Search {len(items)} renders" /></div>
      <p class="b-count" id="count" role="status" aria-live="polite">{len(items)} renders</p>
      <label class="b-size">Preview size <input type="range" id="bSize" min="150" max="420" value="210" /></label>
    </div>
    <div class="b-app">
      <nav class="b-tree" aria-label="Categories"><ul>{"".join(tree)}</ul></nav>
      <div class="b-main">
        <div class="b-pills" id="bPills" hidden></div>
        <ul class="b-grid{" b-init" if start == "best" else ""}" id="grid">
{cards}
        </ul>
        <p class="b-none" id="noResults" hidden>Nothing matches. Try an object, such as &ldquo;chair&rdquo;, or a Blender term, such as &ldquo;bmesh&rdquo;. <button type="button" id="resetFilters">Clear the search</button></p>
      </div>
      <aside class="b-side" id="bSide" aria-label="Selected piece"></aside>
    </div>
  </section>
"""


def film(entries: list[dict], *, gallery: str) -> str:
    """The filmstrip under the landing stage: one link per stage piece. The
    script swaps the stage instead of following the link."""
    a = f"{gallery}assets/"
    frames = []
    for i, e in enumerate(stage_entries(entries)):
        cur = ' aria-current="true"' if i == 0 else ""
        frames.append(
            f'<li><a href="{_e(gallery + e["name"])}/"{cur} data-title="{_e(display_title(e))}" '
            f'data-sum="{_e(e["summary"])}" data-alt="{_e(e["alt"])}" data-img="{_e(a + e["name"])}">'
            f'<img src="{_e(a + asset(e, "film"))}" alt="{_e(display_title(e))}" width="224" height="126" decoding="async" /></a></li>')
    return "".join(frames)


def opening_img(entry: dict, *, gallery: str) -> str:
    """The landing page's render: on wide screens the still that leaves its left
    side free for the text, elsewhere the ordinary one with the text under it."""
    wide = _e(f"{gallery}assets/{asset(entry, 'wide')}")
    return (f'<picture><source id="stageWide" media="{WIDE_MEDIA}" srcset="{wide}" width="2160" height="900" />'
            f'{stage_img(entry, gallery=gallery)}</picture>')


def stage_img(entry: dict, *, gallery: str) -> str:
    """The large render. Pieces with a 1920 still offer it; the others top out
    at the 1280 hero and the stylesheet keeps them from being stretched."""
    a = f"{gallery}assets/"
    big = f', {_e(a + asset(entry, "stage"))} 1920w' if entry.get("stage") else ""
    hero = _e(a + asset(entry, "hero"))
    return (f'<img id="stageImg" src="{hero}" srcset="{_e(a + asset(entry, "hero-640"))} 640w, {hero} 1280w{big}" '
            f'sizes="100vw" alt="{_e(entry["alt"])}" width="1280" height="720" fetchpriority="high" />')
