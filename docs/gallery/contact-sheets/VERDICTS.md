# Contact-sheet verdicts

Per-criterion verdicts for showcase contact sheets (CLAUDE.md § Quality Gates,
showcase/README.md § Contact sheet). Measurements come from
`python scripts/contact_sheet.py NAME`; the verdict column is a visual judgment
of the committed composite. Calibration band (armature-bend, damped-track-aim,
bmesh-gear): mean luma 0.237–0.243, stage 0.192–0.252.

| Piece | Mean luma | Stage | Warmth | Sat | Stage darkness | Wedge warmth | Subject fill | Saturation | Thumbnail legibility | Verdict |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| bamboo-clump | 0.271 | 0.199 | +0.142 | 0.134 | in band | warm pool, reads | thin subject, small in frame | low, below band | weak: plant reads as texture at thumb size | Ships with note: legibility is the weak criterion |
| cricket-wicket | 0.268 | 0.230 | +0.173 | 0.205 | in band | warm, reads | good | in band | good: wickets and ball read clearly | Passes |
| sundial | 0.261 | 0.236 | +0.084 | 0.123 | in band | neutral-warm | good | low, below band | fair: dial reads, stone base is flat | Passes with note: saturation low |
| toboggan | 0.289 | 0.284 | +0.124 | 0.154 | brighter than band | warm, reads | good | in band | good: sled silhouette reads | Passes with note: brightest of the four, above band |

Reviewer-facing notes:

- The four sheets were built from the heroes that ship on this commit. `tests/check_contact_sheets.py` checks that each sheet's candidate tile matches its hero.
- Luma and stage values above 0.25 sit above the calibration band. Toboggan is the furthest above, at 0.289.
