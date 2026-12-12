"""Check a --report file written by templates/ai-asset-pipeline-template/pipeline.py (#569).

    python tests/smoke/check_pipeline_report.py REPORT.json --exit-code 0 --lods 3 --collider convex
    python tests/smoke/check_pipeline_report.py REPORT.json --exit-code 9 --error "over its budget"

Host-side, no Blender. Exit 0 when the report is valid JSON with the expected
shape; exit 1 naming what is wrong. On a success report every file it names
must exist and be non-empty, and each LOD must be within its budget.
"""
from __future__ import annotations

import argparse
import json
import os
import sys

KEYS = {"input", "preset", "blender", "largest_extent_m", "source_tris", "lods",
        "collider", "error", "exit_code"}


def problems(report, exit_code, lods=None, collider=None, error=None):
    out = []
    if not isinstance(report, dict):
        return ["report is not a JSON object"]
    # Every malformed shape is reported as a FAIL line, never a traceback (#615).
    missing = sorted(KEYS - set(report))
    if missing:
        out.append(f"missing keys: {missing}")
    if report.get("exit_code") != exit_code:
        out.append(f"exit_code is {report.get('exit_code')!r}, expected {exit_code}")
    if exit_code == 0:
        if report.get("error") is not None:
            out.append(f"error is {report.get('error')!r} on a success report")
        for key in ("largest_extent_m", "source_tris"):
            if not isinstance(report.get(key), (int, float)) or report.get(key) <= 0:
                out.append(f"{key} is {report.get(key)!r}, expected a positive number")
        files = []
        lod_list = report.get("lods")
        if not isinstance(lod_list, list) or not lod_list:
            out.append(f"lods is {lod_list!r}, expected a non-empty list")
            lod_list = []
        for i, lod in enumerate(lod_list):
            if not isinstance(lod, dict):
                out.append(f"lods[{i}] is {lod!r}, expected an object")
                continue
            if not (isinstance(lod.get("tris"), int) and isinstance(lod.get("budget"), int)
                    and 0 < lod["tris"] <= lod["budget"]):
                out.append(f"lods[{i}]: tris {lod.get('tris')!r} not within budget {lod.get('budget')!r}")
            files.append((f"lods[{i}].file", lod.get("file")))
        col = report.get("collider")
        if col is not None and not isinstance(col, dict):
            out.append(f"collider is {col!r}, expected an object or null")
        elif col:
            files.append(("collider.file", col.get("file")))
        for label, path in files:
            if not path or not os.path.isfile(path) or os.path.getsize(path) == 0:
                out.append(f"{label} {path!r} is missing or empty")
    else:
        if not report.get("error"):
            out.append("a failure report has no error message")
        elif error and error not in report["error"]:
            out.append(f"error {report['error']!r} does not contain {error!r}")
    lod_list = report.get("lods") if isinstance(report.get("lods"), list) else []
    if lods is not None and len(lod_list) != lods:
        out.append(f"{len(lod_list)} lods, expected {lods}")
    if collider == "none":
        if report.get("collider") is not None:
            out.append(f"collider is {report.get('collider')!r}, expected null for --collider none")
    elif collider is not None:
        col = report.get("collider")
        kind = col.get("kind") if isinstance(col, dict) else None
        if kind != collider:
            out.append(f"collider kind is {kind!r}, expected {collider!r}")
    return out


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("report")
    ap.add_argument("--exit-code", type=int, required=True)
    ap.add_argument("--lods", type=int, default=None)
    ap.add_argument("--collider", default=None)
    ap.add_argument("--error", default=None, help="substring the error message must contain")
    args = ap.parse_args(argv)
    try:
        with open(args.report, encoding="utf-8") as fh:
            report = json.load(fh)
    except (OSError, ValueError) as exc:
        print(f"FAIL: cannot read {args.report}: {exc}", file=sys.stderr)
        return 1
    found = problems(report, args.exit_code, args.lods, args.collider, args.error)
    for p in found:
        print(f"FAIL: {args.report}: {p}", file=sys.stderr)
    if not found:
        print(f"OK: {args.report} (exit_code {args.exit_code}, {len(report.get('lods') or [])} lods)")
    return 1 if found else 0


if __name__ == "__main__":
    sys.exit(main())
