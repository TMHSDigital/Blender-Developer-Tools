"""Run every shipped example through run_example.classify via run_example.py.

Runs every row and exits non-zero at the end listing all failures, so one PR
shows every broken example in one CI round-trip. ``--fail-fast`` restores
stop-at-first-failure. An empty catalog is a failure, not a pass.

Each row also lists ``falsifiers``: inputs that must break the contract. Every
one runs after the row's happy path and must fail exactly as declared
(``expect_exit: N``, or ``expect_sidecar_fail: true`` for a falsifier the
post-exit sidecar check catches). A check that can no longer fail turns the
job red here instead of passing silently. ``--no-falsifiers`` skips them.

A row may set ``timeout`` (seconds) for an example that legitimately needs
longer than run_example.py's default; a hung run is killed and reported as a
failure, and the catalog moves on to the next row.

``--shard K/N`` runs only rows whose catalog index is K mod N, so CI can split
the catalog across parallel jobs (#529); the shards partition every row.

Local use, one example with its falsifiers (#567):

    python tests/smoke/run_catalog.py --blender PATH --only bmesh-gear
    python tests/smoke/run_catalog.py --list

``--only`` takes exact row names (comma-separated or repeated); an unknown
name is a usage error that lists the close matches. Without ``--series`` the
series is read from ``blender --version``; without ``--out`` renders go to a
temporary directory.
"""
from __future__ import annotations

import argparse
import difflib
import json
import os
import re
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from protocol import in_shard, parse_shard, parse_version  # noqa: E402
from run_example import append_status  # noqa: E402


def select_rows(catalog, shard):
    """The rows this shard runs; every row lands in exactly one shard."""
    return [row for i, row in enumerate(catalog) if in_shard(i, shard)]


def select_only(catalog, names):
    """The rows named in ``names``, in catalog order. Returns (rows, unknown):
    unknown maps each name that matches no row to its closest row names."""
    known = [row["name"] for row in catalog]
    unknown = {n: difflib.get_close_matches(n, known, n=5, cutoff=0.6)
               or [k for k in known if n in k][:5]
               for n in names if n not in known}
    return [row for row in catalog if row["name"] in names], unknown


def blender_series(blender):
    """'5.2' from `blender --version` ("Blender 5.2.1 LTS"), or None."""
    try:
        out = subprocess.run([blender, "--version"], capture_output=True, text=True,
                             timeout=600).stdout
    except (OSError, subprocess.SubprocessError):
        return None
    m = re.search(r"^Blender (\d+\.\d+)", out, re.M)
    return m.group(1) if m else None


def main(argv=None):
    p = argparse.ArgumentParser()
    p.add_argument("--blender", help="Blender binary (required unless --list)")
    p.add_argument("--catalog", default=os.path.join(HERE, "catalog.json"))
    p.add_argument("--series", help="e.g. 5.2; default: read from `blender --version`")
    p.add_argument("--status", default=os.environ.get("BDT_SMOKE_STATUS"))
    p.add_argument("--out", help="scratch dir for --output renders (default: a temp dir)")
    p.add_argument("--only", action="append", default=[], metavar="NAME[,NAME...]",
                   help="run only these catalog rows (exact names), with their falsifiers")
    p.add_argument("--list", action="store_true",
                   help="print every row name with its falsifier args, then exit")
    p.add_argument("--xvfb", action="store_true")
    p.add_argument("--fail-fast", action="store_true", help="stop at the first failure")
    p.add_argument("--no-falsifiers", action="store_true",
                   help="run only the happy paths (local iteration; CI runs falsifiers)")
    p.add_argument("--shard", type=parse_shard, default=None, metavar="K/N",
                   help="run only rows with index %% N == K (parallel CI jobs)")
    args = p.parse_args(argv)

    with open(args.catalog, encoding="utf-8") as fh:
        catalog = json.load(fh)
    if not catalog:
        print("ERROR: catalog is empty; nothing would be smoke-tested", file=sys.stderr)
        return 1
    if args.list:
        for row in catalog:
            flags = "; ".join(" ".join(f["args"]) for f in row.get("falsifiers") or [])
            print(f"{row['name']}\t{flags}")
        return 0
    only = [n.strip() for chunk in args.only for n in chunk.split(",") if n.strip()]
    if only:
        catalog, unknown = select_only(catalog, only)
        if unknown:
            for name, close in unknown.items():
                hint = f"; did you mean: {', '.join(close)}" if close else ""
                print(f"ERROR: no catalog row named {name!r}{hint}", file=sys.stderr)
            print("(--list prints every row name)", file=sys.stderr)
            return 2
    if not args.blender:
        p.error("--blender is required (unless --list)")
    if not args.series:
        args.series = blender_series(args.blender)
        if not args.series:
            p.error(f"could not read a version from `{args.blender} --version`; pass --series")
        print(f"series {args.series} (from {args.blender} --version)", flush=True)
    if not args.out:
        args.out = tempfile.mkdtemp(prefix="bdt-smoke-out-")
    total = len(catalog)
    catalog = select_rows(catalog, args.shard)
    if not catalog:
        print(f"ERROR: shard {args.shard} selects no row of {total}", file=sys.stderr)
        return 1

    os.makedirs(args.out, exist_ok=True)
    runner = os.path.join(HERE, "run_example.py")
    n = 0
    n_falsifiers = 0
    failures = []
    def row_cmd(item, run_name, extra, falsifier=None):
        cmd = [
            sys.executable, runner,
            "--name", run_name,
            "--blender", args.blender,
            "--script", item["script"],
            "--series", args.series,
            "--status", args.status or "",
        ]
        if args.xvfb:
            cmd.append("--xvfb")
        if item.get("min_version"):
            cmd.extend(["--min-version", item["min_version"]])
        if item.get("expect_sidecar"):
            cmd.extend([
                "--expect-sidecar",
                item["expect_sidecar"].replace("$OUT", args.out),
            ])
        if item.get("sidecar_contains"):
            cmd.extend(["--sidecar-contains", item["sidecar_contains"]])
        if item.get("timeout"):
            cmd.extend(["--timeout", str(item["timeout"])])
        if falsifier is not None:
            if falsifier.get("expect_sidecar_fail"):
                cmd.append("--expect-sidecar-fail")
            else:
                cmd.extend(["--expect-exit", str(falsifier["expect_exit"])])
                if falsifier.get("expect_output"):
                    cmd.extend(["--expect-output", falsifier["expect_output"]])
        if extra:
            cmd.append("--")
            cmd.extend(extra)
        return cmd

    for item in catalog:
        n += 1
        name = item["name"]
        base_args = [a.replace("$OUT", args.out) for a in (item.get("args") or [])]
        expect = (item.get("expect_file") or "").replace("$OUT", args.out)
        if expect and os.path.isfile(expect):
            # A render left by an earlier local run must not satisfy this one.
            os.remove(expect)
        print(f"::group::{name}", flush=True)
        code = subprocess.call(row_cmd(item, name, base_args))
        print("::endgroup::", flush=True)
        if code != 0:
            print(f"catalog FAIL {name} (exit {code})", file=sys.stderr)
            failures.append(f"{name} (exit {code})")
            if args.fail_fast:
                break
        else:
            if expect:
                if not os.path.isfile(expect) or os.path.getsize(expect) == 0:
                    print(f"ERROR: expected output missing {expect}", file=sys.stderr)
                    failures.append(f"{name} (missing {expect})")
                    if args.fail_fast:
                        break
        if args.no_falsifiers:
            continue
        for fz in item.get("falsifiers") or []:
            fargs = [a.replace("$OUT", args.out) for a in fz["args"]]
            label = f"{name} [falsifier {' '.join(fz['args'])}]"
            floor = fz.get("min_version")
            if floor and parse_version(args.series) < parse_version(floor):
                # A falsifier that targets a version-specific API change has
                # nothing to break below it (its README records exit 0 there).
                detail = f"falsifier applies from Blender {floor}; this is {args.series}"
                print(f"[SKIP] {label}: {detail}", flush=True)
                if args.status:
                    append_status(args.status, {"name": label, "status": "SKIP",
                                                "detail": detail, "falsifier": True})
                continue
            n_falsifiers += 1
            print(f"::group::{label}", flush=True)
            fcode = subprocess.call(row_cmd(item, label, base_args + fargs, fz))
            print("::endgroup::", flush=True)
            if fcode != 0:
                print(f"catalog FAIL {label}", file=sys.stderr)
                failures.append(label)
                if args.fail_fast:
                    break
        if failures and args.fail_fast:
            break
    shard = f" (shard {args.shard[0]}/{args.shard[1]} of {total} rows)" if args.shard else ""
    print(f"catalog finished {n} of {len(catalog)} entries{shard}, {n_falsifiers} falsifier run(s)",
          flush=True)
    if failures:
        print(f"{len(failures)} catalog failure(s):", file=sys.stderr)
        for f in failures:
            print(f"  - {f}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
