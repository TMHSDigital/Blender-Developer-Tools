# Site design: the render stage and the Asset Browser

The whole site (landing page and `/reference/` via `scripts/site/`, gallery via
`scripts/build_gallery.py`) shares one design, chosen from three mockups on
2026-12-22. It replaced the Blender-viewport HUD look of 2026-07-03.

- **The picture comes first.** The landing page opens on one full-screen render
  over a filmstrip of the strongest pieces; every piece page opens on its own
  render. On a phone the picture sits above the text.
- **Text never sits on a subject.** The opening uses a wide still
  (`-wide.webp`, 2.4:1) with the subject in its right half and bare studio on
  the left for the headline; below 1180 px, and on every piece page, the text
  goes under the picture. No dark fade over a render.
- **Blender's own Asset Browser** is the way through the gallery: categories on
  the left, renders in the middle, the selected piece on the right. The landing
  page and `/gallery/` carry the same one (`scripts/site/browser.py`, `.css`,
  `.js`). Everything is a plain link, so it works without JavaScript.
- **Strongest first.** `featured_rank` in the two `gallery.json` files, then
  newest first, examples before props.
- **Color:** Blender's panel grays. Orange means "this piece is selected" (and
  keyboard focus), blue is the open category, as in Blender. Buttons and links
  take the sand color of the studio backdrop in the renders.
- **Type:** Barlow Condensed 600 for headings in sentence case, Inter for text,
  JetBrains Mono for commands only.
- **Words:** plain sentences a newcomer to Blender scripting understands. API
  detail lives on the piece page, below the picture.

The palette and type live in `scripts/site/tokens.css`, shared chrome and base
styles in `scripts/site/chrome.py`. Change them there, never in a page.
