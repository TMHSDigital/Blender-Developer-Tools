"""Shared site chrome: the header (brand + primary nav + mobile menu) and the
status-bar footer that every published page wears.

Imported by both builders, so the landing page and all gallery pages carry
one header and one footer:

- scripts/site/build_site.py passes the rendered strings into the Jinja
  context (emitted with ``| safe``);
- scripts/build_gallery.py imports this module through a ``__file__``-relative
  ``sys.path`` entry.

``root`` is the relative prefix from the page to the site root: ``""`` for
docs/index.html, ``"../"`` for the gallery index, ``"../../"`` for a gallery
detail page. Stdlib only; colors come from tokens.css, never from here.
"""
from __future__ import annotations

import html

ALL_TOOLS_URL = "https://tmhsdigital.github.io/Developer-Tools-Directory/"

# (label, path under the site root, key used for aria-current). "#id" paths are
# sections of the landing page.
NAV = (
    ("Browse", "gallery/", "browse"),
    ("Install", "#install", "install"),
    ("Skills", "reference/#skills", "skills"),
    ("Rules", "reference/#rules", "rules"),
    ("Snippets", "reference/#snippets", "snippets"),
    ("What's new", "#new", "new"),
)

# Fonts, reset and buttons for the landing, reference and gallery pages.
# __ROOT__ is the relative prefix from the stylesheet or page to the site root.
BASE_CSS = """
    @font-face { font-family: 'Barlow Condensed'; font-weight: 600; font-display: swap;
      src: url('__ROOT__fonts/barlow-condensed-600.woff2') format('woff2'); }
    @font-face { font-family: 'Inter'; font-weight: 400; font-display: swap;
      src: url('__ROOT__fonts/inter-regular.woff2') format('woff2'); }
    @font-face { font-family: 'Inter'; font-weight: 500; font-display: swap;
      src: url('__ROOT__fonts/inter-medium.woff2') format('woff2'); }
    @font-face { font-family: 'JetBrains Mono'; font-weight: 400; font-display: swap;
      src: url('__ROOT__fonts/jetbrains-mono-regular.woff2') format('woff2'); }
    * { box-sizing: border-box; margin: 0; padding: 0; }
    html { scroll-padding-top: 62px; }
    @media (prefers-reduced-motion: no-preference) { html { scroll-behavior: smooth; } }
    body { background: var(--bg); color: var(--text); font-family: var(--font-body);
      font-size: 1rem; line-height: 1.6; min-height: 100vh; -webkit-font-smoothing: antialiased; }
    a { color: var(--sand); text-underline-offset: 3px; }
    code { font-family: var(--font-mono); font-size: 0.88em; }
    :focus-visible { outline: 2px solid var(--select); outline-offset: 2px; border-radius: 3px; }
    ::selection { background: color-mix(in srgb, var(--select) 40%, transparent); }
    .sr-only { position: absolute; width: 1px; height: 1px; margin: -1px; padding: 0; overflow: hidden;
      clip-path: inset(50%); white-space: nowrap; border: 0; }
    .skip { position: absolute; left: -999px; top: 0; background: var(--sand); color: var(--on-sand);
      padding: 0.5rem 1rem; border-radius: 4px; z-index: 30; font-weight: 500; }
    .skip:focus { left: 0.5rem; top: 0.5rem; }
    .btn { display: inline-flex; align-items: center; justify-content: center; min-height: 42px; padding: 0 1.1rem;
      border: 0; border-radius: 4px; background: var(--sand); color: var(--on-sand);
      font: 500 0.95rem var(--font-body); text-decoration: none; cursor: pointer; }
    .btn:hover { filter: brightness(1.1); text-decoration: none; }
    .btn.quiet { background: #45474e; color: #fff; }
    .btn.small { min-height: 34px; padding: 0 0.85rem; font-size: var(--fs-md); }
"""


def base_css(root: str) -> str:
    return BASE_CSS.replace("__ROOT__", root).strip("\n")


CSS = """
    /* ---- shared chrome (scripts/site/chrome.py): header + footer ---- */
    .site-header { position: sticky; top: 0; z-index: 20;
      background: color-mix(in srgb, var(--panel) 92%, transparent);
      backdrop-filter: blur(10px); -webkit-backdrop-filter: blur(10px);
      border-bottom: 1px solid var(--border); }
    .site-header-inner { max-width: var(--chrome-maxw); margin: 0 auto; display: flex;
      align-items: center; gap: 1rem; padding: 0 2rem; min-height: 46px; }
    .site-brand { display: flex; align-items: center; gap: 0.6rem; font-weight: 700;
      font-size: 0.9rem; white-space: nowrap; color: var(--text); text-decoration: none; }
    .site-brand:hover { text-decoration: underline; }
    .site-nav { margin-left: auto; }
    .site-nav ul { display: flex; flex-wrap: wrap; gap: 0.25rem 1.1rem; list-style: none; align-items: center; margin: 0; padding: 0; }
    .site-nav a { display: inline-flex; align-items: center; min-height: 32px; color: var(--text);
      font-size: 0.9rem; text-decoration: none; }
    .site-nav a:hover, .site-nav a[aria-current] { text-decoration: underline; text-underline-offset: 6px; }
    .site-nav .gh { border-left: 1px solid var(--border); padding-left: 1.1rem; }
    .site-menu-btn { display: none; margin-left: auto; align-items: center; gap: 0.45rem;
      background: var(--panel-2); border: 1px solid var(--border); border-radius: 4px;
      color: var(--text); font: 500 0.85rem var(--font-body); min-height: 34px; padding: 0 0.8rem; cursor: pointer; }
    .site-menu-btn:hover { background: #45474e; }
    .site-menu-icon, .site-menu-icon::before, .site-menu-icon::after { display: block; width: 14px; height: 2px;
      background: currentColor; border-radius: 1px; position: relative; }
    .site-menu-icon::before, .site-menu-icon::after { content: ''; position: absolute; left: 0; }
    .site-menu-icon::before { top: -4px; } .site-menu-icon::after { top: 4px; }
    @media (max-width: 820px) {
      /* No JS: the nav wraps under the brand instead of hiding. */
      .site-header-inner { flex-wrap: wrap; padding: 0.4rem 1.15rem; }
      .site-nav { margin-left: 0; width: 100%; }
      html.js .site-header-inner { flex-wrap: nowrap; padding-top: 0; padding-bottom: 0; }
      html.js .site-menu-btn { display: inline-flex; }
      html.js .site-nav { display: none; position: absolute; left: 0; right: 0; top: 100%;
        background: var(--panel); border-bottom: 1px solid var(--border);
        box-shadow: 0 12px 24px color-mix(in srgb, var(--bg2) 70%, transparent); }
      html.js .site-header.open .site-nav { display: block; }
      html.js .site-nav ul { flex-direction: column; align-items: stretch; gap: 0; padding: 0.35rem 0; }
      html.js .site-nav a { display: block; padding: 0.7rem 1.25rem; font-size: 0.95rem; }
      html.js .site-nav .gh { border-left: 0; padding-left: 0; border-top: 1px solid var(--border); }
    }

    .site-footer { background: var(--panel); margin-top: 3rem; }
    .site-footer-inner { max-width: var(--chrome-maxw); margin: 0 auto; padding: 1.4rem 2rem;
      display: flex; align-items: center; gap: 0.4rem 1.4rem; flex-wrap: wrap;
      font-size: var(--fs-md); color: var(--soft); }
    .site-footer .links { margin-left: auto; display: flex; flex-wrap: wrap; gap: 0.2rem 1.4rem; }
    .site-footer a { display: inline-flex; align-items: center; min-height: 28px; color: var(--soft); text-decoration: none; }
    .site-footer a:hover { color: var(--text); text-decoration: underline; }
    @media (max-width: 820px) { .site-footer-inner { padding: 1.4rem 1.15rem; } .site-footer .links { margin-left: 0; } }
"""

# Runs after the header is in the DOM. The menu is a disclosure, not a modal:
# Escape and picking a link close it and hand focus back to the button.
JS = """
    (function () {
      var hdr = document.querySelector('.site-header');
      var btn = hdr && hdr.querySelector('.site-menu-btn');
      if (!btn) return;
      function set(open, refocus) {
        hdr.classList.toggle('open', open);
        btn.setAttribute('aria-expanded', open ? 'true' : 'false');
        if (!open && refocus) btn.focus();
      }
      btn.addEventListener('click', function () { set(!hdr.classList.contains('open'), false); });
      hdr.querySelectorAll('.site-nav a').forEach(function (a) {
        a.addEventListener('click', function () { set(false, false); });
      });
      document.addEventListener('keydown', function (e) {
        if (e.key === 'Escape' && hdr.classList.contains('open')) set(false, true);
      });
      document.addEventListener('click', function (e) {
        if (hdr.classList.contains('open') && !hdr.contains(e.target)) set(false, false);
      });
    })();

    // Copy buttons: data-copy holds the text, data-copy-from an element id.
    // Clipboard API first; execCommand for non-secure origins (file://,
    // plain-http previews) where navigator.clipboard is undefined.
    (function () {
      function copyText(text) {
        if (navigator.clipboard && window.isSecureContext) return navigator.clipboard.writeText(text);
        return new Promise(function (resolve, reject) {
          var ta = document.createElement('textarea');
          ta.value = text; ta.setAttribute('readonly', '');
          ta.style.position = 'fixed'; ta.style.opacity = '0';
          document.body.appendChild(ta); ta.select();
          var ok = false;
          try { ok = document.execCommand('copy'); } catch (e) {}
          document.body.removeChild(ta);
          if (ok) resolve(); else reject();
        });
      }
      document.addEventListener('click', function (e) {
        var btn = e.target.closest && e.target.closest('[data-copy], [data-copy-from]');
        if (!btn) return;
        var from = btn.getAttribute('data-copy-from');
        var label = btn.getAttribute('data-label') || btn.textContent;
        btn.setAttribute('data-label', label);
        copyText(from ? document.getElementById(from).textContent : btn.getAttribute('data-copy')).then(function () {
          return 'Copied';
        }, function () { return 'Copy failed'; }).then(function (msg) {
          btn.textContent = msg;
          var sr = document.getElementById('srStatus');
          if (sr) sr.textContent = msg;
          setTimeout(function () { btn.textContent = label; if (sr) sr.textContent = ''; }, 1600);
        });
      });
    })();
"""


def _e(s: str) -> str:
    return html.escape(s, quote=True)


def header(*, root: str, repo: str, title: str, current: str = "",
           home_anchors: bool = True) -> str:
    """The sticky site header.

    ``home_anchors`` is True on the landing page itself, where in-page
    section links stay bare ``#id``; elsewhere they point back at the root.
    """
    items = []
    for label, path, key in NAV:
        # The landing page carries the browser itself; elsewhere it is /gallery/.
        if home_anchors and key == "browse":
            path = "#browse"
        href = path if (home_anchors and path.startswith("#")) else root + path
        cur = ' aria-current="page"' if key == current else ""
        items.append(f'<li><a href="{_e(href)}"{cur}>{html.escape(label)}</a></li>')
    items.append(f'<li class="gh"><a href="{_e(repo)}">GitHub</a></li>')
    home = root or "./"
    return (
        '  <header class="site-header">\n'
        '    <div class="site-header-inner">\n'
        f'      <a class="site-brand" href="{_e(home)}">{html.escape(title)}</a>\n'
        '      <button class="site-menu-btn" type="button" aria-expanded="false" aria-controls="site-nav">'
        '<span class="site-menu-icon" aria-hidden="true"></span>Menu</button>\n'
        '      <nav class="site-nav" id="site-nav" aria-label="Primary">\n'
        '        <ul>' + "".join(items) + '</ul>\n'
        '      </nav>\n'
        '    </div>\n'
        '  </header>\n'
    )


def footer(*, root: str, repo: str, title: str, license_: str, version: str = "",
           build_date: str = "", source_html: str = "") -> str:
    """The status-bar footer. *source_html* is pre-escaped markup.

    The gallery passes no *version* or *build_date*: docs/gallery/ is committed
    and validate.yml fails on any diff from a fresh build, so a value that a
    release bump or the calendar changes would make every page stale.
    """
    cells = [f'<a href="{_e(root or "./")}">{html.escape(title)}</a>']
    if version:
        cells.append(f'<span>v{html.escape(version)}</span>')
    cells.append(f'<span>{html.escape(license_)}</span>')
    if build_date:
        cells.append(f'<span>built {html.escape(build_date)}</span>')
    if source_html:
        cells.append(f'<span>generated from {source_html}</span>')
    return (
        '  <footer class="site-footer">\n'
        '    <div class="site-footer-inner">\n'
        + "".join(f"      {c}\n" for c in cells) +
        '      <span class="links">'
        f'<a href="{_e(root)}gallery/">Gallery</a>'
        f'<a href="{_e(repo)}/releases">Releases</a>'
        f'<a href="{_e(repo)}/blob/main/CHANGELOG.md">Changelog</a>'
        f'<a href="{_e(repo)}">GitHub</a>'
        '<a href="https://github.com/sponsors/TMHSDigital">Sponsor</a>'
        f'<a href="{_e(ALL_TOOLS_URL)}">All tools</a></span>\n'
        '    </div>\n'
        '  </footer>\n'
    )
