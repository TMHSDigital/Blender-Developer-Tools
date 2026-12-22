# Linked chess set

Thirty-two chessmen that share six meshes and still come in two woods. Skills:
[`procedural-materials-and-shaders`](../../skills/procedural-materials-and-shaders/SKILL.md), [`mesh-editing-and-bmesh`](../../skills/mesh-editing-and-bmesh/SKILL.md).

**What it witnesses:** a material that belongs to the object, not to its mesh. Each kind of
piece is modelled once and shared, so the wood cannot be stored on the mesh. The slot is
switched to `material_slots[0].link = 'OBJECT'` first, then given its wood. The felt under
the base stays on the mesh, because it is the same for every piece. The script checks the
evaluated objects:

- 32 pieces use exactly 6 meshes.
- Every piece shows its own side's wood, and all share one felt.
- The board matches the published final position of Paul Morphy's "Opera Game" (Paris,
  1858). The script replays the 33 half-moves; the check reads squares back from the
  objects' positions and compares them with the position written out separately.
- Heights match the FIDE table (king 9.5 cm, queen 8.5, bishop 7, knight 6, rook 5.5,
  pawn 5) within its 10%, each base is 40 to 50% of the height, and every piece rests on
  what is under it.

**The traps it exposes:**

- `--data-slots` leaves the slot on its default `'DATA'` link. Assigning to
  `obj.material_slots[0].material` then writes to the shared mesh, and the last piece
  painted recolors both armies.
- `--copy-meshes` gives every piece its own mesh. The colors come out right, but the scene
  carries 32 meshes, and an edit to one rook no longer reaches the others.
- `--no-capture` leaves captured pieces standing on their squares.
- `--tall-bishop` makes a bishop taller than the queen.

Sizes follow the [FIDE equipment standards](https://handbook.fide.com/chapter/StandardsOfChessEquipment2022),
with 5.5 cm squares. The five turned pieces are lathed from one shared foot; the bishop's
cut is a boolean. The knight's head is carved as a distance field in NumPy and turned into
a mesh with the `openvdb` module that ships inside Blender. The board is render-only.

## Run

```bash
# Cheap correctness check (no render) — the CI check:
blender --background --python linked_chess_set.py --

# Falsifiers:
blender --background --python linked_chess_set.py -- --copy-meshes   # must exit 3
blender --background --python linked_chess_set.py -- --data-slots   # must exit 4
blender --background --python linked_chess_set.py -- --no-capture   # must exit 5
blender --background --python linked_chess_set.py -- --tall-bishop   # must exit 6

# Also render a still:
blender --background --python linked_chess_set.py -- --output linked_chess_set.png --engine cycles
```

## Exit codes

| Code | Meaning |
| --- | --- |
| 0 | Success |
| 1 | Uncaught exception (FATAL wrapper) |
| 2 | argparse / usage |
| 3 | The pieces do not share six meshes (`--copy-meshes`) |
| 4 | A piece shows the wrong wood (`--data-slots`) |
| 5 | The position differs from the published one (`--no-capture`) |
| 6 | A size is outside the FIDE table, or a piece floats (`--tall-bishop`) |
| 7 | `--output` produced no file |
| 10 | `--output` framing violation (Layer 1 fill / margin gate, `gallery_framing`) |

The `blender-smoke` workflow runs the check on Blender 5.2 LTS and 4.5 LTS
(5.1 on the weekly cron, the `needs-5.1` PR label, or manual dispatch).
Smoke does not pass `--output`.
