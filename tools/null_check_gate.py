#!/usr/bin/env python3
"""
null_check_gate.py - the package gate's null-check row (amf-every-pointer-read-is-null-checked) for the Oblivion
Remastered framework: every pointer AMF reads is null-checked, or the count of those that are not may only fall.

    python tools/null_check_gate.py            (no arguments; exit 0 = PASS, 1 = FAIL)

Ported 2026-12-05 from the Skyrim framework's tools/null_check_gate.py. It runs tools/null_check_audit.py (the Skyrim
audit, adapted to this repo: sources in src\\, src\\pch.h, the UE:: / OBSE:: game types, and the defines and include
paths read from xmake's build\\compile_commands.json) with --gate.

THE RAMP. The first measurement of this repo (2026-12-05, 1.0.8) found 677 unchecked pointer reads and exported
pointer parameters (474 of them cimgui export parameters, which the Skyrim framework guards with tools/harden-cimgui.py).
While tools/null-check-baseline.json exists the gate passes that file's count to the audit, and the count may only
FALL - a new unchecked read fails the package. Lower the baseline as reads are guarded; delete the file at zero, and
from then on any unchecked read fails (as the Skyrim framework's gate has since 2.3.0).

FAILS CLOSED. A gate that cannot measure must not pass, so it prints FAIL and exits 1 when:
  - the clang Python bindings (clang==20.1.5) cannot be imported - after first re-running itself under `py -3`;
  - libclang.dll is missing or will not load (LIBCLANG_PATH, else C:\\Program Files\\LLVM\\bin\\libclang.dll);
  - build\\compile_commands.json is missing (make it with: xmake project -k compile_commands build);
  - there is not enough free memory to run the audit (free-RAM floor AMF_NULL_GATE_FREE_FLOOR_MB, default 2.5 GB;
    waits at most AMF_NULL_GATE_MAX_WAIT_S, default 2 minutes);
  - the audit reports parse errors (a file it could not read is a file it did not count), or ends without a
    GATE PASS line.
"""
import json
import os
import shutil
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(HERE)
AUDIT = os.path.join(HERE, "null_check_audit.py")
BASELINE = os.path.join(HERE, "null-check-baseline.json")
BUILD = os.path.join(REPO, "build")
OUT = os.path.join(REPO, "build", "null-check-audit")
CLANG_VERSION = "20.1.5"
FREE_FLOOR_MB = int(os.environ.get("AMF_NULL_GATE_FREE_FLOOR_MB", "2560"))
MAX_WAIT_S = int(os.environ.get("AMF_NULL_GATE_MAX_WAIT_S", "120"))
LOW_MEMORY_EXIT = 4   # null_check_audit.py's exit code when the memory wait ran out
REEXEC = "AMF_NULL_GATE_REEXEC"


def fail(msg):
    print("FAIL: null-check gate: " + msg, flush=True)
    return 1


def reexec_under_py3(why):
    if os.environ.get(REEXEC):
        return None
    py = shutil.which("py")
    if not py:
        return None
    print("null-check gate: %s under %s - re-running under py -3" % (why, sys.executable), flush=True)
    env = dict(os.environ)
    env[REEXEC] = "1"
    return subprocess.run([py, "-3", os.path.abspath(__file__)], env=env).returncode


def bindings_problem():
    try:
        import clang.cindex  # noqa: F401
    except Exception as e:
        return "the clang Python bindings are not importable (%s: %s)" % (type(e).__name__, e)
    try:
        from importlib.metadata import version
        v = version("clang")
    except Exception:
        v = None
    if v != CLANG_VERSION:
        return "the clang Python bindings are %s, the audit needs clang==%s" % (v or "of unknown version", CLANG_VERSION)
    return None


def libclang_problem():
    import clang.cindex as ci
    cands = ([os.environ["LIBCLANG_PATH"]] if os.environ.get("LIBCLANG_PATH")
             else [r"C:\Program Files\LLVM\bin\libclang.dll"])
    lib = next((p for p in cands if p and os.path.isfile(p)), None)
    if not lib:
        return "libclang.dll not found (looked at %s) - install LLVM or set LIBCLANG_PATH" % ", ".join(cands)
    try:
        ci.Config.set_library_file(lib)
        ci.Index.create()
    except Exception as e:
        return "libclang.dll at %s will not load (%s: %s)" % (lib, type(e).__name__, e)
    return None


def main():
    p = bindings_problem()
    if p:
        rc = reexec_under_py3(p)
        if rc is not None:
            return 0 if rc == 0 else 1
        return fail(p + " - pip install clang==%s for the python that runs the gate" % CLANG_VERSION)
    p = libclang_problem()
    if p:
        return fail(p)
    if not os.path.isfile(AUDIT):
        return fail("tools/null_check_audit.py is missing")
    if not os.path.isfile(os.path.join(BUILD, "compile_commands.json")):
        return fail("no build\\compile_commands.json - run: xmake project -k compile_commands build")

    cmd = [sys.executable, AUDIT, "--repo", REPO, "--build", BUILD, "--out", OUT, "--gate",
           "--free-floor-mb", str(FREE_FLOOR_MB), "--max-wait-s", str(MAX_WAIT_S)]
    base = None
    if os.path.isfile(BASELINE):
        with open(BASELINE, encoding="utf-8") as f:
            base = json.load(f).get("total_unchecked")
        cmd += ["--baseline", BASELINE]
        print("null-check gate: ramp - the unchecked count may not rise above the baseline %s" % base, flush=True)
    else:
        print("null-check gate: no baseline - any unchecked pointer read fails", flush=True)

    proc = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, errors="replace")
    out = proc.stdout or ""
    tail = [l for l in out.splitlines() if l.strip()][-6:]
    for l in tail:
        print("  " + l)
    gate_line = next((l for l in reversed(out.splitlines()) if l.startswith("GATE ")), "")
    if proc.returncode != 0:
        if proc.returncode == LOW_MEMORY_EXIT and "not enough free memory" in out:
            return fail("not enough free memory to run the null-check audit; rerun when memory frees "
                        "(floor %d MB, waited up to %d s)" % (FREE_FLOOR_MB, MAX_WAIT_S))
        if gate_line.startswith("GATE FAIL"):
            return fail(gate_line[len("GATE FAIL: "):] + " - the reads are in build\\null-check-audit\\unchecked.txt")
        return fail("the audit exited %d without a verdict: %s" % (proc.returncode, tail[-1] if tail else "(no output)"))
    try:
        with open(os.path.join(OUT, "summary.json"), encoding="utf-8") as f:
            summary = json.load(f)
    except Exception as e:
        return fail("the audit wrote no readable summary.json (%s)" % e)
    if summary.get("parse_errors"):
        return fail("libclang could not parse %d source file(s): %s - an unread file is an uncounted file"
                    % (len(summary["parse_errors"]), ", ".join(sorted(summary["parse_errors"]))[:300]))
    if not gate_line.startswith("GATE PASS"):
        return fail("the audit ended without a GATE PASS line")
    total = summary.get("total_unchecked")
    if base is None and total != 0:
        return fail("%s unchecked pointer reads (must be 0) - they are in build\\null-check-audit\\unchecked.txt" % total)
    print("PASS: null-check gate: %s unchecked pointer reads%s" % (total, "" if base is None else " (baseline %d)" % base),
          flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
