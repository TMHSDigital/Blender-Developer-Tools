#!/usr/bin/env python3
"""Generate the examples gallery from examples/gallery.json.

Emits the gallery index (docs/gallery/index.html) AND one detail page per
example (docs/gallery/<name>/index.html) that opens on the large render, then a
run-it-yourself command, the example's README rendered inline, and
a link to the script on GitHub (the source is linked, not inlined, so a page
does not change when only its script does).

The index is the Asset Browser from scripts/site/browser.py, the same one the
landing page carries: categories, search and a panel for the selected piece.
Each entry needs a plain ``summary`` and a ``category``; the build fails without
them, so a new entry reaches both pages from its gallery.json line alone. With
JavaScript disabled every card is a plain link.

This is a LOCAL, this-repo gallery that rides alongside the generated
docs/index.html (which scripts/site/build_site.py owns and overwrites). It
writes ONLY under docs/gallery/ so it never collides with the landing build's
docs/index.html, docs/fonts/, or docs/assets/.

examples/gallery.json is the source of truth for examples. showcase/gallery.json
is the source of truth for showcase pieces (``pieces`` key). This script merges
both into one docs/gallery/ index so each tree owns its JSON. Run after editing
either file, an example or showcase script, or a README:

    python scripts/build_gallery.py

Stdlib only (no Jinja2, no Pygments), so the Pages workflow can regenerate it
without extra deps. Uses token replacement (not str.format) so CSS braces
need no escaping.
"""
import hashlib
import html
import json
import posixpath
import re
import shlex
import sys
import urllib.parse
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
DATA = REPO / "examples" / "gallery.json"
SHOWCASE_DATA = REPO / "showcase" / "gallery.json"
OUT_DIR = REPO / "docs" / "gallery"
TOKENS_CSS = REPO / "scripts" / "site" / "tokens.css"

# The shared header/footer (scripts/site/chrome.py), also used by the landing build.
sys.path.insert(0, str(REPO / "scripts" / "site"))
import browser  # noqa: E402
import chrome  # noqa: E402
from browser import CATEGORIES, display_title, is_prop  # noqa: E402,F401  (validate.yml imports CATEGORIES)

GALLERY_ASSETS = REPO / "scripts" / "site" / "gallery"


def _gallery_asset(name: str) -> str:
    """The gallery's CSS and JS live as real files (#528) so editors can lint
    and highlight them; __PLACEHOLDER__ tokens in them are filled below."""
    return (GALLERY_ASSETS / name).read_text(encoding="utf-8")


SITE_TITLE = "Blender Developer Tools"
# One license string for every footer: the landing build reads the same
# manifest field, so the two cannot disagree (#454).
LICENSE = json.loads((REPO / ".cursor-plugin" / "plugin.json").read_text(encoding="utf-8"))["license"]

def thumb_path(hero: str) -> str:
    """``…-hero.webp`` -> ``…-hero-640.webp`` (written by scripts/make_thumbs.py)."""
    return re.sub(r"\.webp$", "-640.webp", hero)


# Social card for the gallery index, shared with the landing page (site.json).
OG_CARD_SIZE = (1200, 630)
OG_CARD_ALT = ("Four renders from the examples gallery: a teal and cream vintage car, "
               "a yellow mini excavator, a stained-glass window casting colored light, "
               "and a sunflower")

# Upper bound for an entry's ``alt`` (one descriptive sentence, never truncated).
ALT_MAX = 200

def load_gallery_entries() -> tuple[dict, list]:
    """Examples gallery metadata plus concatenated example + showcase cards."""
    data = json.loads(DATA.read_text(encoding="utf-8"))
    entries = list(data["examples"])
    if SHOWCASE_DATA.is_file():
        show = json.loads(SHOWCASE_DATA.read_text(encoding="utf-8"))
        for piece in show.get("pieces", []):
            item = dict(piece)
            tags = list(item.get("tags") or [])
            if "showcase" not in tags:
                tags.append("showcase")
            item["tags"] = tags
            entries.append(item)
    return data, entries


def kind_noun(entry: dict) -> str:
    """Card noun for *entry*. Showcase pieces are not examples; say so.

    Both kinds share the gallery grid (``load_gallery_entries`` concatenates
    them), so every user-facing noun has to be derived per entry rather than
    hardcoded, or the chrome silently relabels 26 props as examples.
    """
    return "showcase piece" if "showcase" in (entry.get("tags") or []) else "example"


def check_alts(entries: list) -> None:
    """Every entry needs an ``alt``: one sentence saying what its still shows.

    Alts used to be derived from ``teaches``, which describes the API, not the
    picture, and was cut at 160 characters (#213). A description cannot be
    derived; it has to be written, so a missing one fails the build.
    """
    for e in entries:
        alt = (e.get("alt") or "").strip()
        if not alt:
            raise SystemExit(f"gallery entry {e['name']!r} has no 'alt': add one sentence "
                             "describing what its still shows")
        if len(alt) > ALT_MAX:
            raise SystemExit(f"gallery entry {e['name']!r} alt is {len(alt)} chars "
                             f"(max {ALT_MAX}); describe the still in one sentence")
        if "`" in alt:
            # An attribute cannot carry <code>, so a backtick would be read
            # aloud and shown literally; teaches/witnessesFix render it (#368).
            raise SystemExit(f"gallery entry {e['name']!r} alt contains a backtick; "
                             "alt text is plain prose")


def inline_code(text: str) -> str:
    """Escape text and render its `backtick` spans as <code>, as the landing
    page does. Unbalanced backticks stay literal."""
    parts = html.escape(text).split("`")
    if len(parts) % 2 == 0:
        return "`".join(parts)
    return "".join(f"<code>{p}</code>" if i % 2 else p for i, p in enumerate(parts))


# ---------------------------------------------------------------------------
# Shared page shell. __ROOT__ is the relative prefix from the page to the
# gallery root ("" for the index, "../" for detail pages); __SITEROOT__ is the
# prefix to the site root ("../" for the index, "../../" for detail pages).
# ---------------------------------------------------------------------------

SHELL = """<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1" />
  <title>__TITLE__</title>
  <meta name="description" content="__DESC__" />
__CANONICALTAGS__  <link rel="icon" href="__SITEROOT__assets/favicon.svg" type="image/svg+xml" />
  <meta name="theme-color" content="#1a1b1e" />
  <meta name="color-scheme" content="dark" />
  <meta property="og:type" content="__OGTYPE__" />
  <meta property="og:title" content="__TITLE__" />
  <meta property="og:description" content="__DESC__" />
__OGIMAGETAGS__  <meta property="og:site_name" content="Blender Developer Tools" />
  <meta name="twitter:title" content="__TITLE__" />
  <meta name="twitter:description" content="__DESC__" />
  <link rel="preload" href="__SITEROOT__fonts/barlow-condensed-600.woff2" as="font" type="font/woff2" crossorigin />
  <link rel="preload" href="__SITEROOT__fonts/inter-regular.woff2" as="font" type="font/woff2" crossorigin />
  <link rel="stylesheet" href="__GALLERYROOT__gallery.css?v=__CSSV__" />
  <script>document.documentElement.classList.add('js');</script>
</head>
<body>
  <a class="skip" href="#main">Skip to content</a>
__HEADER__
__CONTENT__
__FOOTER__
  <p class="sr-only" id="srStatus" role="status" aria-live="polite"></p>
  <script>
__CHROMEJS__
__PAGEJS__
  </script>
</body>
</html>
"""

# One stylesheet for every gallery page, written to docs/gallery/gallery.css
# (cached once instead of inlined into each page). Its placeholders
# are filled from tokens.css, chrome.py and browser.css in scripts/site/.
GALLERY_CSS = _gallery_asset("gallery.css")


DETAIL_JS = _gallery_asset("detail.js")

# ---------------------------------------------------------------------------
# Minimal Markdown renderer for the example READMEs (headings, paragraphs,
# ordered and unordered lists, pipe tables, fenced code, inline
# code/bold/emphasis/links/images). Relative links are resolved against the
# example's directory on GitHub.
# ---------------------------------------------------------------------------

_INLINE = re.compile(
    r"`([^`]+)`"
    r"|\*\*(.+?)\*\*"
    r"|(?<![*\w])\*(?![\s*])([^*\n]+?)(?<!\s)\*(?![*\w])"
    r"|(!?)\[([^\]]+)\]\(([^)]+)\)"
)
_OL_ITEM = re.compile(r"^\d+\.\s+")
_TABLE_SEP = re.compile(r"^\|?\s*:?-{3,}:?\s*(\|\s*:?-{3,}:?\s*)*\|?$")
# A README's leading `![alt](preview.webp)` repeats the hero the page already shows.
_PREVIEW_IMAGE = re.compile(r"^!\[[^\]]*\]\((\./)?preview\.webp\)$")


def render_inline(text: str, resolve) -> str:
    out = []
    pos = 0
    for m in _INLINE.finditer(text):
        out.append(html.escape(text[pos:m.start()]))
        if m.group(1) is not None:
            out.append(f"<code>{html.escape(m.group(1))}</code>")
        elif m.group(2) is not None:
            out.append(f"<strong>{render_inline(m.group(2), resolve)}</strong>")
        elif m.group(3) is not None:
            out.append(f"<em>{render_inline(m.group(3), resolve)}</em>")
        else:
            # An inline image becomes a link carrying its alt text: the gallery
            # only publishes the hero, so the image file itself lives on GitHub.
            href = html.escape(resolve(m.group(6)), quote=True)
            out.append(f'<a href="{href}">{render_inline(m.group(5), resolve)}</a>')
        pos = m.end()
    out.append(html.escape(text[pos:]))
    return "".join(out)


def _split_row(row: str) -> list[str]:
    """Split a pipe-table row on `|` outside backtick code spans."""
    row = row.strip()
    if row.startswith("|"):
        row = row[1:]
    if row.endswith("|") and not row.endswith("\\|"):
        row = row[:-1]
    cells, cur, in_code = [], [], False
    for ch in row:
        if ch == "`":
            in_code = not in_code
        if ch == "|" and not in_code:
            cells.append("".join(cur).strip())
            cur = []
        else:
            cur.append(ch)
    cells.append("".join(cur).strip())
    return cells


def _starts_block(lines: list[str], i: int) -> bool:
    s = lines[i].strip()
    if s.startswith(("#", "- ", "```")) or _OL_ITEM.match(s):
        return True
    return (s.startswith("|") and i + 1 < len(lines)
            and bool(_TABLE_SEP.match(lines[i + 1].strip())))


# Ids the detail page itself uses; a README heading must never collide with them.
RESERVED_IDS = frozenset({"main", "heroZoom", "lightbox", "runCmd", "copyRun", "falsifyCmd", "copyFalsify",
                          "related", "related-h", "source", "stageImg", "crumbGallery"})


def slugify(text: str, seen: set[str]) -> str:
    """GitHub-style heading slug from raw Markdown heading text, unique within *seen*."""
    plain = re.sub(r"!?\[([^\]]*)\]\([^)]*\)", r"\1", text)  # links/images -> label
    plain = re.sub(r"[`*_]", "", plain).lower()
    slug = re.sub(r"[^a-z0-9]+", "-", plain).strip("-") or "section"
    candidate, n = slug, 1
    while candidate in seen or candidate in RESERVED_IDS:
        candidate = f"{slug}-{n}"
        n += 1
    seen.add(candidate)
    return candidate


def md_to_html(text: str, resolve, skip_first_h1: bool = True) -> str:
    lines = text.splitlines()
    out: list[str] = []
    i = 0
    seen_h1 = False
    slugs: set[str] = set()
    while i < len(lines):
        line = lines[i]
        stripped = line.strip()

        if not stripped:
            i += 1
            continue

        if stripped.startswith("```"):
            code: list[str] = []
            i += 1
            while i < len(lines) and not lines[i].strip().startswith("```"):
                code.append(lines[i])
                i += 1
            i += 1  # closing fence
            out.append(f'<pre tabindex="0"><code>{html.escape(chr(10).join(code))}</code></pre>')
            continue

        m = re.match(r"^(#{1,3})\s+(.*)$", stripped)
        if m:
            level = len(m.group(1))
            if level == 1 and skip_first_h1 and not seen_h1:
                seen_h1 = True
                i += 1
                continue
            hid = slugify(m.group(2), slugs)
            out.append(f'<h{level} id="{hid}">{render_inline(m.group(2), resolve)}'
                       f'<a class="anchor" href="#{hid}" aria-label="Link to this section">#</a>'
                       f"</h{level}>")
            i += 1
            continue

        if _PREVIEW_IMAGE.match(stripped):
            i += 1
            continue

        if (stripped.startswith("|") and i + 1 < len(lines)
                and _TABLE_SEP.match(lines[i + 1].strip())):
            head = _split_row(stripped)
            i += 2  # header row + separator
            rows: list[list[str]] = []
            while i < len(lines) and lines[i].strip().startswith("|"):
                rows.append(_split_row(lines[i]))
                i += 1
            ths = "".join(f'<th scope="col">{render_inline(c, resolve)}</th>' for c in head)
            trs = "".join(
                "<tr>" + "".join(f"<td>{render_inline(c, resolve)}</td>" for c in r) + "</tr>"
                for r in rows)
            out.append(f'<div class="table-wrap"><table><thead><tr>{ths}</tr></thead>'
                       f"<tbody>{trs}</tbody></table></div>")
            continue

        ordered = bool(_OL_ITEM.match(stripped))
        if stripped.startswith("- ") or ordered:
            marker = _OL_ITEM if ordered else re.compile(r"^- ")
            items: list[str] = []
            while i < len(lines):
                cur = lines[i].strip()
                mm = marker.match(cur)
                if mm:
                    items.append(cur[mm.end():])
                elif cur and lines[i].startswith("  ") and items:
                    items[-1] += " " + cur  # wrapped continuation line
                else:
                    break
                i += 1
            lis = "".join(f"<li>{render_inline(it, resolve)}</li>" for it in items)
            tag = "ol" if ordered else "ul"
            out.append(f"<{tag}>{lis}</{tag}>")
            continue

        para: list[str] = [stripped]
        i += 1
        while i < len(lines):
            if not lines[i].strip() or _starts_block(lines, i):
                break
            para.append(lines[i].strip())
            i += 1
        out.append(f"<p>{render_inline(' '.join(para), resolve)}</p>")

    return "\n".join(out)


# ---------------------------------------------------------------------------
# Page assembly
# ---------------------------------------------------------------------------

def page_relative(repo_rel: str) -> str:
    """docs/gallery/assets/x.webp -> assets/x.webp (relative to the gallery root)."""
    prefix = "docs/gallery/"
    return repo_rel[len(prefix):] if repo_rel.startswith(prefix) else repo_rel


def find_script(ex_dir: Path) -> Path | None:
    scripts = sorted(p for p in ex_dir.glob("*.py") if p.is_file())
    return scripts[0] if scripts else None


def make_resolver(repo_base: str, ex_dir: str):
    """Resolve README-relative links against the example dir on GitHub."""
    def resolve(url: str) -> str:
        if re.match(r"^[a-z]+://", url) or url.startswith("#"):
            return url
        return f"{repo_base}/{posixpath.normpath(posixpath.join(ex_dir, url))}"
    return resolve


def tokens_css() -> str:
    """The shared palette, minus its header comment (the landing page's copy
    carries it)."""
    text = TOKENS_CSS.read_text(encoding="utf-8")
    m = re.search(r"^[ \t]*:root\s*\{", text, re.M)
    if m is None:
        raise SystemExit(f"{TOKENS_CSS.relative_to(REPO)} has no :root block")
    return text[m.start():].rstrip()


def gallery_css() -> str:
    """The full docs/gallery/gallery.css text: tokens + shared chrome + gallery."""
    return (GALLERY_CSS
            .replace("__TOKENS__", tokens_css())
            .replace("__BASE__", chrome.base_css("../"))
            .replace("__CHROME__", chrome.CSS.strip("\n"))
            .replace("__BROWSER__", browser.CSS.rstrip("\n")))


def css_version(css: str) -> str:
    """Short content hash for the stylesheet URL, so a deploy never pairs new
    markup with a cached old stylesheet."""
    return hashlib.sha256(css.encode("utf-8")).hexdigest()[:10]


def shell(*, title: str, desc: str, canonical: str, og_image: str,
          og_size: tuple[int, int], og_alt: str, og_type: str,
          site_root: str, gallery_root: str, repo_url: str, css_v: str,
          content: str, page_js: str, current: str = "",
          sources: tuple[str, ...] = ("examples/gallery.json",),
          twitter_image: str = "", twitter_alt: str = "") -> str:
    canon = ""
    if canonical:
        c = html.escape(canonical, quote=True)
        canon = (f'  <link rel="canonical" href="{c}" />\n'
                 f'  <meta property="og:url" content="{c}" />\n')
    if og_image:
        img, alt = html.escape(og_image, quote=True), html.escape(og_alt, quote=True)
        # og:image stays a JPEG/PNG (several scrapers skip webp); X renders
        # webp, so a page may give twitter:image its own hero instead.
        timg = html.escape(twitter_image or og_image, quote=True)
        talt = html.escape(twitter_alt or og_alt, quote=True)
        og = (f'  <meta property="og:image" content="{img}" />\n'
              f'  <meta property="og:image:width" content="{og_size[0]}" />\n'
              f'  <meta property="og:image:height" content="{og_size[1]}" />\n'
              f'  <meta property="og:image:alt" content="{alt}" />\n'
              '  <meta name="twitter:card" content="summary_large_image" />\n'
              f'  <meta name="twitter:image" content="{timg}" />\n'
              f'  <meta name="twitter:image:alt" content="{talt}" />\n')
    else:
        og = '  <meta name="twitter:card" content="summary" />\n'
    source_html = " + ".join(f"<code>{html.escape(s)}</code>" for s in sources)
    return (SHELL
            .replace("__TITLE__", html.escape(title))
            .replace("__DESC__", html.escape(desc, quote=True))
            .replace("__CANONICALTAGS__", canon)
            .replace("__OGIMAGETAGS__", og)
            .replace("__OGTYPE__", og_type)
            .replace("__SITEROOT__", site_root)
            .replace("__GALLERYROOT__", gallery_root)
            .replace("__CSSV__", css_v)
            .replace("__HEADER__", chrome.header(
                root=site_root, repo=repo_url, title=SITE_TITLE, current=current, home_anchors=False).rstrip("\n"))
            .replace("__FOOTER__", chrome.footer(
                root=site_root, repo=repo_url, title=SITE_TITLE, license_=LICENSE,
                source_html=source_html).rstrip("\n"))
            .replace("__CHROMEJS__", chrome.JS.strip("\n"))
            .replace("__PAGEJS__", page_js)
            # Content last, so README and source text are never scanned for
            # the other placeholders.
            .replace("__CONTENT__", content))


def related_entries(ex: dict, entries: list, limit: int = 3) -> list:
    """Entries sharing the most topic tags with *ex*; gallery order breaks ties.

    ``showcase`` is a kind marker, not a topic, so it never counts as shared.
    """
    mine = set(ex.get("tags") or []) - {"showcase"}
    scored = []
    for i, other in enumerate(entries):
        if other["name"] == ex["name"]:
            continue
        shared = len(mine & (set(other.get("tags") or []) - {"showcase"}))
        if shared:
            scored.append((-shared, i, other))
    return [o for _, _, o in sorted(scored, key=lambda t: t[:2])[:limit]]


def pager_html(prev: dict | None, nxt: dict | None, pos: int, total: int) -> str:
    """Links to the neighbours, strongest first. Never wraps."""
    links = "".join(
        f'<a rel="{rel}" href="../{html.escape(e["name"], quote=True)}/">{word}: {html.escape(display_title(e))}</a>'
        for e, rel, word in ((prev, "prev", "Previous"), (nxt, "next", "Next")) if e)
    return f'<nav class="pager" aria-label="Pieces">{links}<span class="pager-pos">{pos} of {total}</span></nav>'


def run_box(cmd: str, ident: str, copy_id: str) -> str:
    # A narrow box may wrap between words, never inside a flag's own "--".
    shown = re.sub(r"(?<!\S)(--?[\w-]*)", r"<span>\1</span>", html.escape(cmd))
    return (f'<div class="runbox"><pre id="{ident}">{shown}</pre>'
            f'<button class="btn quiet small" id="{copy_id}" type="button" data-copy-from="{ident}">Copy</button></div>')


def build_detail(ex: dict, entries: list, *, base: str, repo_root_url: str, site: str,
                 css_v: str) -> str:
    name, title = ex["name"], display_title(ex)
    prop = is_prop(ex)
    ex_dir = REPO / ex["dir"]
    script = find_script(ex_dir)
    hero_file = page_relative(ex["hero"]).split("/")[-1]
    full_file = browser.asset(ex, "stage") if ex.get("stage") else hero_file
    alt = html.escape(ex["alt"], quote=True)
    # Link the script rather than inline it: inlined, highlighted source made
    # every page several times its script's size and rewrote the page on every
    # script edit (the bulk of repo history growth).
    script_rel = f"{ex['dir']}/{script.name}" if script else ""
    blob = html.escape(f"{base.replace('/tree/', '/blob/', 1)}/{script_rel}", quote=True)

    order = browser.ordered(entries)
    idx = next(i for i, e in enumerate(order) if e["name"] == name)
    pager = pager_html(order[idx - 1] if idx else None,
                       order[idx + 1] if idx + 1 < len(order) else None, idx + 1, len(order))

    # The picture first, then one plain sentence, then the ways in.
    parts = [
        '  <main id="main">',
        f'    <div class="stage piece-stage{"" if ex.get("stage") else " std"}">',
        f'      {browser.stage_img(ex, gallery="../")}',
        '      <div class="stage-cap">',
        f'        <div><h1>{html.escape(title)}</h1>',
        f'          <p class="stage-lead">{html.escape(ex["summary"])}</p></div>',
        '        <div class="stage-side stage-actions">'
        f'<a class="btn" href="{blob}">View the script</a>'
        '<button class="btn quiet" id="heroZoom" type="button">Full size</button></div>',
        '      </div>',
        '    </div>',
        '    <div class="piece">',
        # The Gallery link's href is upgraded by JS to the view the reader left.
        '      <div class="piece-bar"><nav aria-label="Breadcrumb"><a href="../" id="crumbGallery">Back to the gallery</a></nav>'
        f'{pager}</div>',
    ]

    row = example_index().get(name) or {}
    cmd = f"blender --background --python {script_rel} --"
    parts += ['      <section>', '        <h2>Run it yourself</h2>',
              '        <p>From a copy of the repository, with Blender installed. No window opens.</p>',
              f'        {run_box(cmd, "runCmd", "copyRun")}']
    if row:
        since = row.get("min_version", "4.5")
        runs = [label for ver, label in SMOKED_SERIES if version_key(ver) >= version_key(since)]
        parts.append(f'        <p class="quiet-text">Tested on Blender {html.escape(", ".join(runs))}.</p>')
    parts.append('      </section>')

    parts += ['      <section>', '        <h2>What the script checks</h2>']
    if prop:
        # Showcase copy is a parts list and a page of measurements: there for
        # whoever wants it, folded for whoever came for the picture.
        parts += [
            '        <p>The script builds the model, then measures it: size, triangle count, and that no part floats '
            'or cuts through another. If a measurement is off, it stops with an error.</p>',
            f'        <details><summary>How it is built</summary><p>{inline_code(ex["teaches"])}</p></details>',
            f'        <details><summary>Every measurement</summary><p>{inline_code(ex["witnessesFix"])}</p></details>',
        ]
    else:
        parts += [f'        <p>{inline_code(ex["teaches"])}</p>',
                  f'        <details><summary>The details it proves</summary><p>{inline_code(ex["witnessesFix"])}</p></details>']
    fals = next((f for f in row.get("falsifiers", []) if "expect_exit" in f), None)
    if fals:
        only = f" on Blender {fals['min_version']} or newer" if fals.get("min_version") else ""
        parts += [f'        <p>To see the check catch a mistake, run it with the mistake switched on. '
                  f'It should stop with exit code {int(fals["expect_exit"])}{html.escape(only)}.</p>',
                  f'        {run_box(cmd + " " + shlex.join(fals["args"]), "falsifyCmd", "copyFalsify")}']
    parts.append('      </section>')

    kind_key, kind_label = ("showcase", "Finished props") if prop else ("examples", "Examples")
    links = [(f"k={kind_key}", kind_label), (f"c={ex['category']}", browser.ALL_CATEGORIES[ex["category"]])]
    links += [(f"tag={urllib.parse.quote(t)}", t) for t in ex.get("tags") or [] if t != "showcase"]
    parts.append('      <section>\n        <h2>More like this</h2>\n        <p class="topics">'
                 + " ".join(f'<a href="../#{html.escape(h, quote=True)}">{html.escape(t)}</a>' for h, t in links)
                 + '</p>\n      </section>')

    readme = ex_dir / "README.md"
    if readme.is_file():
        parts += ['      <section class="md">', '        <h2>Notes from the README</h2>',
                  md_to_html(readme.read_text(encoding="utf-8"), make_resolver(base, ex["dir"])),
                  '      </section>']
    parts += ['      <section id="source">', '        <h2>Source</h2>',
              f'        <p><a href="{blob}">{html.escape(script_rel)}</a></p>', '      </section>',
              '    </div>']

    related = related_entries(ex, entries)
    if related:
        parts += ['    <section class="related" id="related" aria-labelledby="related-h">',
                  '      <h2 id="related-h">Related</h2>',
                  '      <ul>' + "".join(browser.card(r, gallery="../", eager=False) for r in related) + '</ul>',
                  '    </section>']
    parts += [
        '  </main>',
        '  <dialog class="lightbox" id="lightbox" aria-label="Full-size render">',
        '    <div class="lightbox-bar">'
        '<button class="btn quiet small" id="lightboxNative" type="button" aria-pressed="false">Actual size</button>'
        '<button class="btn small" id="lightboxClose" type="button" autofocus>Close</button></div>',
        f'    <img src="../assets/{html.escape(full_file)}" alt="{alt}" loading="lazy" />',
        '  </dialog>',
    ]

    return shell(
        title=f"{title}: {SITE_TITLE}",
        desc=ex["summary"],
        canonical=f"{site}/gallery/{name}/" if site else "",
        og_image=f"{site}/assets/og-card.jpg" if site else "",
        og_size=OG_CARD_SIZE,
        og_alt=OG_CARD_ALT,
        twitter_image=f"{site}/gallery/assets/{hero_file}" if site else "",
        twitter_alt=ex["alt"],
        og_type="article",
        site_root="../../",
        gallery_root="../",
        css_v=css_v,
        repo_url=repo_root_url,
        content="\n".join(parts),
        page_js=DETAIL_JS,
        sources=(("showcase/gallery.json",) if prop else ("examples/gallery.json",)),
    )


# Terminal punctuation followed by whitespace and a capital or backtick; a
# dotted API path (`Object.evaluated_get`) never ends a sentence (see #68).
_SENTENCE_END = re.compile(r"(?<!\be\.g)(?<!\bi\.e)(?<!\bvs)[.!?](?=\s+[A-Z`(])")


def first_sentence(text: str) -> str:
    m = _SENTENCE_END.search(text)
    return text[:m.end()] if m else text


# The series blender-smoke.yml runs every example on (5.1 on the weekly cron).
SMOKED_SERIES = (("4.5", "4.5 LTS"), ("5.1", "5.1"), ("5.2", "5.2 LTS"), ("5.3", "5.3"))


def version_key(v: str) -> tuple[int, ...]:
    return tuple(int(p) for p in v.split("."))


_EXAMPLE_INDEX: dict | None = None


def example_index() -> dict[str, dict]:
    """examples/index.json rows by name; showcase pieces have none."""
    global _EXAMPLE_INDEX
    if _EXAMPLE_INDEX is None:
        path = REPO / "examples" / "index.json"
        rows = json.loads(path.read_text(encoding="utf-8")) if path.is_file() else []
        _EXAMPLE_INDEX = {r["name"]: r for r in rows}
    return _EXAMPLE_INDEX


def check_only_examples() -> list[dict]:
    """Examples with no render (``render: false`` in examples/index.json):
    their witness is a data fact, so they have no gallery card (#453)."""
    path = REPO / "examples" / "index.json"
    if not path.is_file():
        return []
    return [e for e in json.loads(path.read_text(encoding="utf-8")) if not e.get("render")]


def check_only_html(repo_root_url: str) -> str:
    """The examples with nothing to see, listed under the browser so the
    gallery's count never looks like the whole set."""
    items = check_only_examples()
    if not items:
        return ""
    lis = "\n".join(
        f'        <li><a href="{html.escape(repo_root_url + "/tree/main/" + e["path"], quote=True)}">'
        f'{html.escape(e["name"])}</a>: {inline_code(first_sentence(e.get("summary", "")))}</li>'
        for e in items
    )
    return (
        '    <details class="check-only" id="check-only">\n'
        f"      <summary>{len(items)} more examples have no picture, because they check data rather than something you can see</summary>\n"
        f"      <ul>\n{lis}\n      </ul>\n"
        "    </details>\n"
    )


def build_index(data: dict, *, base: str, repo_root_url: str, site: str, css_v: str) -> str:
    title = data.get("title", "Gallery")
    return shell(
        title=f"{title}: {SITE_TITLE}",
        desc=data.get("description", ""),
        canonical=f"{site}/gallery/" if site else "",
        og_image=f"{site}/assets/og-card.jpg" if site else "",
        og_size=OG_CARD_SIZE,
        og_alt=OG_CARD_ALT,
        og_type="website",
        site_root="../",
        gallery_root="",
        css_v=css_v,
        repo_url=repo_root_url,
        content=('  <main id="main">\n'
                 + browser.render(data["examples"], gallery="", repo=repo_root_url, heading="h1")
                 + check_only_html(repo_root_url) + '  </main>'),
        page_js=browser.JS.rstrip("\n"),
        current="browse",
        sources=("examples/gallery.json", "showcase/gallery.json"),
    )


def main(argv=None) -> int:
    import argparse
    # no options: parsing still turns --help into usage instead of a build (#576)
    argparse.ArgumentParser(description=__doc__.strip().splitlines()[0]).parse_args(argv)
    data, examples = load_gallery_entries()
    data = dict(data)
    data["examples"] = examples
    base = data["repoBaseUrl"].rstrip("/")
    repo_root_url = base.split("/tree/")[0]  # strip /tree/<ref> -> repo home
    site = data.get("siteBaseUrl", "").rstrip("/")
    examples = data["examples"]
    if not examples:
        print("ERROR: no examples in gallery.json", file=sys.stderr)
        return 2

    for ex in examples:
        if not (REPO / ex["hero"]).is_file():
            print(f"ERROR: hero image missing: {ex['hero']}", file=sys.stderr)
            return 3
        if find_script(REPO / ex["dir"]) is None:
            print(f"ERROR: no .py script in {ex['dir']}", file=sys.stderr)
            return 4
        if not (REPO / thumb_path(ex["hero"])).is_file():
            print(f"ERROR: 640px card variant missing: {thumb_path(ex['hero'])}; "
                  "run python scripts/make_thumbs.py", file=sys.stderr)
            return 5

    check_alts(examples)
    browser.check_entries(examples)

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    css = gallery_css()
    css_v = css_version(css)
    (OUT_DIR / "gallery.css").write_text(css, encoding="utf-8", newline="\n")
    (OUT_DIR / "index.html").write_text(
        build_index(data, base=base, repo_root_url=repo_root_url, site=site, css_v=css_v),
        encoding="utf-8", newline="\n",
    )
    for ex in examples:
        page_dir = OUT_DIR / ex["name"]
        page_dir.mkdir(parents=True, exist_ok=True)
        (page_dir / "index.html").write_text(
            build_detail(ex, examples, base=base, repo_root_url=repo_root_url, site=site,
                         css_v=css_v),
            encoding="utf-8", newline="\n",
        )

    # A renamed or removed entry would otherwise leave its old page published
    # forever. Only folders this generator wrote qualify: a lone index.html
    # and nothing else, so assets/, contact-sheets/ and asset-sheets/ are safe.
    names = {ex["name"] for ex in examples}
    for d in sorted(p for p in OUT_DIR.iterdir() if p.is_dir() and p.name not in names):
        if [c.name for c in d.iterdir()] == ["index.html"]:
            (d / "index.html").unlink()
            d.rmdir()
            print(f"Removed stale page {d.relative_to(REPO)}")

    n_showcase = sum(1 for ex in examples if "showcase" in (ex.get("tags") or []))
    print(
        f"Wrote {OUT_DIR / 'index.html'} + {len(examples)} detail pages "
        f"({len(examples) - n_showcase} examples, {n_showcase} showcase pieces)"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
