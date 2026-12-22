# Geometry Nodes corner building

A Paris corner building put together by one Geometry Nodes tree from a kit of fourteen
parts. Skills: [`geometry-nodes-python`](../../skills/geometry-nodes-python/SKILL.md), [`depsgraph-and-evaluated-data`](../../skills/depsgraph-and-evaluated-data/SKILL.md).

**What it witnesses:** picking kit parts by index. Collection Info with Separate Children
hands a kit to Instance on Points, and Pick Instance chooses one part per place. The index
follows the children sorted **by name**, ignoring case and reading a run of digits as a
number: "Part 10" comes after "Part 9". It is not the order they were linked in, and not
what Python's `sorted` gives. `Bays per Wing` and `Plain Floors` are modifier inputs; for
three sizes the script reads the instances back from `depsgraph.object_instances` and checks:

- Neighbouring bays meet edge to edge on every storey, round both 45 degree turns
  (within 1 mm; measured 0.002 mm).
- Every place holds the part that a separately written plan asks for.
- The number of parts follows the two inputs: 84, 51 and 103 parts.

**The traps it exposes:**

- `--link-order` takes indices from `collection.objects`. The parts were modelled windows
  first, so dormers land on the pavement.
- `--plain-sort` takes them from `sorted(names)`, which puts "Part 10" before "Part 2".
- `--keep-offsets` leaves Reset Children off, so each part keeps the place it had in the
  kit file on top of its place in the building.
- `--no-turn` forgets to turn the bays round the corner.
- An unlinked Instance Index does not use the value typed in it. It means "each point's own
  index", so the chimney stacks need a linked constant.

Sizes are real: 2.6 m bays, a 4.1 m ground floor, a 3.5 m balcony floor. With two plain
floors the cornice is at 19.6 m, under the 20 m Paris allowed on a 20 m street from 1859.
The pavement, lamps and cafe tables are render-only. Which rooms are lit is an instance
attribute, `Lit`, read in the shader with an `INSTANCER` attribute node.

## Run

```bash
# Cheap correctness check (no render) — the CI check:
blender --background --python gn_corner_building.py --

# Falsifiers:
blender --background --python gn_corner_building.py -- --link-order   # must exit 3
blender --background --python gn_corner_building.py -- --plain-sort   # must exit 3
blender --background --python gn_corner_building.py -- --keep-offsets   # must exit 4
blender --background --python gn_corner_building.py -- --no-turn   # must exit 4

# Also render a still:
blender --background --python gn_corner_building.py -- --output gn_corner_building.png --engine cycles
```

## Exit codes

| Code | Meaning |
| --- | --- |
| 0 | Success |
| 1 | Uncaught exception (FATAL wrapper) |
| 2 | argparse / usage |
| 3 | A place holds the wrong part (`--link-order`, `--plain-sort`) |
| 4 | Neighbouring bays do not meet (`--keep-offsets`, `--no-turn`) |
| 5 | The number of parts does not follow the inputs |
| 7 | `--output` produced no file |
| 10 | `--output` framing violation (Layer 1 fill / margin gate, `gallery_framing`) |

The `blender-smoke` workflow runs the check on Blender 5.2 LTS and 4.5 LTS
(5.1 on the weekly cron, the `needs-5.1` PR label, or manual dispatch).
Smoke does not pass `--output`.
