#!/usr/bin/env python3
"""Regenerate gallery hero and preview webps from the code, one committed path.

For each named entry in ``examples/gallery.json`` / ``showcase/gallery.json``:

1. render the README's documented ``--output`` command to a lossless PNG,
   keeping every other documented flag (``--engine cycles`` ...);
2. write the hero, ``docs/gallery/assets/<name>-hero.webp`` at 1280x720;
3. write the preview at the entry's ``preview`` path, 1200x675 (Lanczos);
4. write the 640x360 card variant beside the hero (``scripts/make_thumbs.py``).

Both are webp quality 90, the setting every showcase script uses when it
writes webp itself. Before this file the PNG -> webp step lived in uncommitted
scratch scripts, so nobody could regenerate a still and get the committed
result (#200). The script's own ``--output`` render path runs the framing
(exit 10) and asset-quality (exit 11) gates before it writes, so a
non-zero exit here leaves the committed files untouched.

With ``--stage`` it writes only the opening stills of the landing page:
``<name>-wide.webp`` (2160x900, the subject on the right with room for text on
the left), ``<name>-stage.webp`` (1920x1080, the hero framing at 150%, for the
piece's own page) and ``<name>-film.webp`` (224x126, its filmstrip frame). Only pieces whose
gallery.json entry sets ``"stage": true`` need them.

Authoring tool, not CI: host Python with Pillow; one full render per entry.

Usage:
    python scripts/render_hero.py --blender PATH --only NAME [--only NAME ...] [--stage]

Exit codes: 0 all written, 2 usage, 3 at least one render failed.
"""
from __future__ import annotations

import argparse
import subprocess
import sys
import tempfile
from pathlib import Path

from PIL import Image

from make_thumbs import write_thumb
from measure_hero_drift import REPO, entries, render_args

HERO_SIZE = (1280, 720)
PREVIEW_SIZE = (1200, 675)
QUALITY = 90
STAGE_SIZE = (1920, 1080)
WIDE_SIZE = (2160, 900)
FILM_SIZE = (224, 126)
STAGE_QUALITY = 80

# Runs before the example script in the same Blender. Every example calls
# ``bpy.ops.render.render``, so wrapping that one operator gives two stills
# without an option in each script: the hero framing at 150% (framing is a
# ratio, so its gate holds), then the same view through a wider lens with the
# subject on the right, leaving bare studio on the left for the landing page's
# text. The subject's place comes from the measurement the framing gate makes.
# WIDE_BOX is where the subject goes, as fractions of the wide frame: the page
# crops the still's left side, so the box also fits a frame of 2:1.
WIDE_BOX = {"left": 0.50, "right": 0.965, "bottom": 0.09, "top": 0.91}
STAGE_PRELUDE = """
import sys
import bpy
sys.path.insert(0, "examples")
import gallery_framing
_framing = []
_output = sys.argv[sys.argv.index("--output") + 1]
_measure = gallery_framing.measure_framing
def _record(scene, camera, *args, **kw):
    res = _measure(scene, camera, *args, **kw)
    _framing[:] = [scene, camera, res.margins]
    return res
gallery_framing.measure_framing = _record

def _widen(size, box):
    scene, camera, m = _framing
    cam, rd = camera.data, scene.render
    if cam.type != "PERSP" or cam.sensor_fit == "VERTICAL":
        raise SystemExit("--stage needs a perspective camera fitted to the frame's width")
    old, new = rd.resolution_y / rd.resolution_x, size[1] / size[0]
    # zoom: the largest that keeps the subject inside the box
    zoom = min((box["right"] - box["left"]) / (1 - m["left"] - m["right"]),
               (box["top"] - box["bottom"]) * new / ((1 - m["bottom"] - m["top"]) * old))
    # subject centre, old and new, in frame widths from the frame centre
    x, y = (m["left"] - m["right"]) / 2, (m["bottom"] - m["top"]) / 2 * old
    to_x = (box["left"] + box["right"]) / 2 - 0.5
    to_y = ((box["bottom"] + box["top"]) / 2 - 0.5) * new
    cam.shift_x = zoom * (x + cam.shift_x) - to_x
    cam.shift_y = zoom * (y + cam.shift_y) - to_y
    cam.lens *= zoom
    rd.resolution_x, rd.resolution_y = size
    rd.resolution_percentage = 100
    rd.filepath = rd.filepath[:-4] + "-wide.png"

class _Render:
    def __getattr__(self, name):
        op = getattr(_ops.render, name)
        if name != "render":
            return op
        def render(*args, **kw):
            # the framing and quality gates render mattes of their own
            if bpy.context.scene.render.filepath != _output:
                return op(*args, **kw)
            for scene in bpy.data.scenes:
                scene.render.resolution_percentage = 150
            out = op(*args, **kw)
            _widen(SIZE, BOX)
            op(*args, **kw)
            return out
        return render
class _Ops:
    render = _Render()
    def __getattr__(self, name):
        return getattr(_ops, name)
_ops = bpy.ops
bpy.ops = _Ops()
""".replace("SIZE", repr(WIDE_SIZE)).replace("BOX", repr(WIDE_BOX))


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    p.add_argument("--blender", required=True, help="Blender binary to render with")
    p.add_argument("--only", action="append", required=True,
                   help="entry to regenerate (repeatable)")
    p.add_argument("--stage", action="store_true",
                   help="write the landing page's opening stills and filmstrip frame instead")
    args = p.parse_args(argv)

    blender = str(Path(args.blender).resolve())
    try:
        probe = subprocess.run([blender, "--version"], capture_output=True, text=True,
                               encoding="utf-8", errors="replace")
    except OSError as exc:
        print(f"error: cannot run Blender at {blender}: {exc}", file=sys.stderr)
        return 2
    lines = probe.stdout.splitlines()
    if probe.returncode != 0 or not lines:
        print(f"error: `{blender} --version` failed (exit {probe.returncode}) or printed nothing",
              file=sys.stderr)
        return 2
    version = lines[0]
    print(f"# renderer: {blender}\n# version: {version}", flush=True)

    by_name = {e["name"]: e for e in entries()}
    unknown = [n for n in args.only if n not in by_name]
    if unknown:
        print(f"unknown entries: {', '.join(unknown)}", file=sys.stderr)
        return 2

    failed = []
    with tempfile.TemporaryDirectory() as tmp:
        for name in args.only:
            e = by_name[name]
            png = Path(tmp) / f"{name}.png"
            cmd = render_args(e, png)
            if cmd is None:
                print(f"{name}: no --output command in README", flush=True)
                failed.append(name)
                continue
            script = next((REPO / e["dir"]).glob("*.py"))
            proc = subprocess.run(
                [blender, "--background", "--factory-startup", "--python-exit-code", "1",
                 *(["--python-expr", STAGE_PRELUDE] if args.stage else []), "--python", str(script),
                 "--", *cmd],
                capture_output=True, text=True, encoding="utf-8", errors="replace", cwd=REPO,
            )
            if proc.returncode != 0 or not png.is_file():
                tail = (proc.stdout + proc.stderr).strip().splitlines()[-3:]
                print(f"{name}: render failed, exit {proc.returncode}: {' | '.join(tail)}",
                      flush=True)
                failed.append(name)
                continue
            im = Image.open(png).convert("RGB")
            want = STAGE_SIZE if args.stage else HERO_SIZE
            if im.size != want:
                print(f"{name}: render is {im.size[0]}x{im.size[1]}, expected {want[0]}x{want[1]}",
                      flush=True)
                failed.append(name)
                continue
            if args.stage:
                assets = (REPO / e["hero"]).parent
                written = []
                for kind, img, size in (("stage", im, STAGE_SIZE), ("film", im, FILM_SIZE),
                                        ("wide", Image.open(png.with_name(f"{name}-wide.png")).convert("RGB"),
                                         WIDE_SIZE)):
                    out = assets / f"{name}-{kind}.webp"
                    if img.size != size:
                        img = img.resize(size, Image.LANCZOS)
                    img.save(out, "WEBP", quality=STAGE_QUALITY, method=6)
                    written.append(f"{out.name} ({out.stat().st_size} B)")
                print(f"{name}: wrote {', '.join(written)}", flush=True)
                continue
            hero, preview = REPO / e["hero"], REPO / e["preview"]
            im.save(hero, "WEBP", quality=QUALITY)
            im.resize(PREVIEW_SIZE, Image.LANCZOS).save(preview, "WEBP", quality=QUALITY)
            thumb = write_thumb(hero)
            print(f"{name}: wrote {e['hero']} ({hero.stat().st_size} B), "
                  f"{thumb.relative_to(REPO).as_posix()} ({thumb.stat().st_size} B) and "
                  f"{e['preview']} ({preview.stat().st_size} B)", flush=True)

    print(f"\n# {len(args.only) - len(failed)} regenerated, {len(failed)} failed")
    return 3 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
