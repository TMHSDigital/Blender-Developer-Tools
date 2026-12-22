# Vertex Colour AO

A runnable example baking **ambient occlusion into a colour attribute** — the
cheap contact shadows an engine gets for free if it reads vertex colour. Unlike
most bakes this one can be checked against a *formula* rather than against a
previous run's numbers: the hemisphere visibility integral has closed forms.

For a point on the floor a distance `d` from an infinitely wide wall of height
`H`, integrating the cosine-weighted hemisphere over the directions the wall
blocks gives (the φ integral collapses to `π / √(1+k²)`):

```
A(k) = ½ (1 − 1/√(1+k²)),   k = H/d        AO = 1 − A(k)
```

`AO` depends only on the ratio `H/d` and increases strictly with `d` — which is
exactly "a concave corner darkens monotonically with depth", as an equation.
For an unoccluded flat surface the integral is exactly **1**.

**The asset, for reuse:** `Well.Stone`, a 2.5 m stone village well — three
courses of 16-17 chamfered masonry blocks of irregular width on a 16-slab
paved apron, a 15-slab coping
ring, an open lined shaft with water at the bottom, two braced timber posts
standing on the coping under a crossbeam, an iron-banded windlass with a crank
and turns of rope, and an open pail on a bent bail. 11 parts, 12 materials,
16800 vertices. Origin at the ground contact centre (`z == 0` is where it rests),
identity transforms, datablocks under `Well.Stone.*`. Every part ships with the
AO baked into two colour attributes, and `default_color_name` points at the
linear one so an engine reads the right channel.

**Pipeline arc neighbours:** attribute domains in
[`attribute-domain-shear`](../attribute-domain-shear/) and
[`color-attribute-wheel`](../color-attribute-wheel/), the second UV set for
*texture*-baked lighting in [`lightmap-uv-channel`](../lightmap-uv-channel/),
topology gates in [`mesh-hygiene-audit`](../mesh-hygiene-audit/).

**What it witnesses** (all closed form or independently re-derived):

- **Analytic AO.** The integrator matches `1 − A(H/d)` at six probe distances
  spanning two decades of `H/d` (60.0 down to 0.60); worst error
  **6.760e-04** against a **2.5e-03** gate.
- **Unoccluded is exactly 1.** An isolated flat plate bakes to
  **1.000000000** — not approximately, exactly, because no ray can self-hit.
- **Monotone with depth.** AO rises strictly across the calibration ruler,
  **0.508301 → 0.928467**.
- **Range and spread.** Every baked value on the asset lies in [0, 1] and the
  bake actually uses the range (measured spread **1.000000**); a silently
  constant bake would pass a bare range check and fails this one.
- **Storage.** `FLOAT_COLOR` round-trips the linear value exactly
  (**0.000e+00**). `BYTE_COLOR` does not — see below.
- **Depsgraph survival.** Both attributes read back off the evaluated mesh at
  deviation **exactly 0.0**, keeping `data_type` and `domain`.
- **Reuse hygiene.** Identity scales, `Well.Stone.*` names, no default
  datablocks, `min z == 0.00e+00`, render colour attribute pinned to `AO`.

## Hazards found while authoring

- **`BYTE_COLOR` is sRGB-encoded 8-bit, not linear 8-bit.** Writing linear
  0.735 reads back **0.7379107**. The round-trip error peaks at **4.063e-03**,
  and the readback matches an independent
  encode → quantise → decode model to **3.247e-07** — so the encoding is
  confirmed, not guessed. Darks get more precision than a linear ramp would
  give and midtones get less. An exporter that hands the raw bytes to an
  engine expecting linear occlusion ships visibly wrong shadows. Store AO in
  `FLOAT_COLOR` unless the target genuinely wants sRGB.
- **`bmesh.ops.bevel` offsets along *cached* face normals.** Moving a vertex
  does not refresh them. While the stale normal is within 90° of the true one
  the bevel merely skews; past 90° it flips sign and grows the solid outward.
  Measured while authoring, on a ring of bevelled boxes placed around a
  circle: the boxes at 0/36/72° bevelled correctly and the one at **108°**
  grew by exactly one offset (**12 mm**) in both z directions, putting geometry
  below the ground plane. `t.normal_update()` before every bevel is the fix,
  and every `_box`/`_prism` here calls it; the hygiene check (exit 8) is what
  caught it.
- **Point-domain AO needs vertices to vary across.** An 8-vertex slab bakes to
  one nearly-constant value per face, so the crevice gradient never reaches
  the attribute. The first draft rendered as flat pale stone with a correct
  bake underneath. Parts are subdivided before the bake for this reason.
- **`color_attributes` enumeration order is not portable** — measured
  `BYTE_COLOR` first on 4.5.11 and `FLOAT_COLOR` first on 5.1.2 for the same
  mesh. Look attributes up by name, never by index.

**What each check catches on failure** (every one probed, with the measured
error): an integrator sampling the full sphere rather than the hemisphere —
AO **0.752686** against a closed form of **0.508332**, error **2.444e-01**
(exit 3); uniform-solid-angle weighting instead of cosine — error **1.202e-02**
(exit 3); rays cast with no normal offset so they self-hit the surface they
start on — unoccluded plate bakes to **0.160644531** instead of 1.0 (exit 4); a
bake collapsed to a constant — spread **0.000000** (exit 5); the sRGB storage
model swapped for naive linear 8-bit quantisation — **4.577e-03** disagreement
with the real readback (exit 6); a Subdivision modifier resampling the
attribute — **3270** evaluated elements against **840** authored (exit 7); a
part sunk below the ground plane — **-1.200e-02** (exit 8); a default `Cube`
datablock name (exit 8).

The exit-7 probe earned its keep twice: the depsgraph check originally compared
`zip(src.data, eva.data)`, which stops at the shorter sequence, so a resampled
attribute reported a clean **0.0** deviation and the probe exited **0**. The
length guard was added because the falsification pass failed to fail.

**Version witness:** check output is byte-identical on Blender 4.5.14 LTS and
5.2.1 LTS — same 16800 vertices, same closed-form errors to every printed digit,
same storage deviations.

**Render as proof:** the well on the dark stage, lit only by the studio rig,
with the baked AO multiplied into base colour — the masonry joints, the shaft
mouth, the coping undersides and the apron contact all darken from the
attribute, not from the lights. Every block, coping slab and flagstone is
chamfered top and bottom, so neighbours meet in a V groove the bake can see
into. The shader raises the AO to the power 2.4 before multiplying it in, so a
joint that is 70 % visible reads clearly darker; stone gets a per-block
Voronoi tone and a chisel bump, timber a streaked grain. The stored attribute
is untouched by any of this. The falsification variant (`--falsify`) writes
the same bake **inverted**: sky-facing coping and apron tops go grimy while the
recesses and post bases glow, occlusion turned inside out.

The studio rig is presentation only. Its fill and rim used to be strongly
blue, which lit the whole stage cold (stage luma 0.243, warmth +0.01 against
the calibration set). Its wedge grazed floor the camera barely saw and left a
hard-edged patch on the back wall. Both are now near neutral, and the wedge
pools warm light on the floor just behind the well from the camera's side:
luma 0.274, warmth +0.023. The bake, the checks and the exit codes are
unchanged.

## Run

```bash
blender --background --python vertex_color_ao.py --
blender --background --python vertex_color_ao.py -- --uniform-hemisphere   # falsifier: uniform instead of cosine-weighted hemisphere; calibration exits 3
blender --background --python vertex_color_ao.py -- --output well.png
blender --background --python vertex_color_ao.py -- --falsify inverted.png
```

The `--output` render path additionally gates framing via
`examples/gallery_framing.py` (fill **0.833y**, margins
**0.241/0.241/0.078/0.089**, no edge touched) and the asset floors via
`examples/gallery_asset_quality.py` (12 materials, `edge90`
**0.039**, no default names).

## Exit codes

Per-script sequential checks. `9` is a valid check code; there is no rule
against it. `10` is the shared framing helper. `11` is the shared asset-quality
helper.

| Code | Meaning |
| --- | --- |
| 0 | Success |
| 1 | Uncaught exception (FATAL wrapper) |
| 2 | argparse / usage |
| 3 | Calibration AO off closed form (`--uniform-hemisphere` lands here) |
| 4 | Unoccluded plate is not 1.0, or AO is not strictly increasing with distance |
| 5 | Bake empty, out of range, or spread too small |
| 6 | FLOAT_COLOR / BYTE_COLOR round-trip contract |
| 7 | Colour attributes missing, retyped, or drifted under the depsgraph |
| 8 | Asset part count, unapplied scale, namespace, render attribute, or ground plane |
| 9 | `--output` produced no file |
| 10 | Gallery framing violation |
| 11 | Gallery asset-quality violation |

The `blender-smoke` workflow runs the check on Blender 5.2 LTS and 4.5 LTS
(5.1 on the weekly cron, the `needs-5.1` PR label, or manual dispatch).
Smoke does not pass `--output` or `--falsify`. Its catalog falsifier is `--uniform-hemisphere` (expect exit 3): sampling uniformly in solid angle instead of cosine-weighted misses the closed form the calibration holds.
