#!/usr/bin/env python3
"""Automatic RTL mutation campaign: plant one operator-level bug at a time in src/*.v and require that the unit/engine testbenches
(the list of run_tests.ps1, plus the shared-memory testbench with -DSHARED_IMEM) FAIL. A mutant that survives is either a hole in the tests or
an equivalent change (dead code, a don't-care): every survivor is listed for review in the summary.

  python host/rtl_mutate.py [--n 150] [--seed 1] [--jobs 8] [--files alu_unit.v,fifo.v] [--out results/rtl_mutation_<date>] [--list]

Operators (on code with comments removed, one site at a time):  == <-> !=   && <-> ||   '+ 1'b1' -> '- 1'b1'   !x -> x   1'b0 <-> 1'b1.
A mutant that does not compile is reported as invalid and not counted. Mutated copies live in build/rtlmut/ and never touch src/.
Kill criterion per mutant: any testbench exits non-zero, prints FAIL / ERROR, or does not print a PASS result line.
"""
import argparse
import concurrent.futures as cf
import datetime
import glob
import os
import random
import re
import shutil
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, ".."))
if os.name == "nt" and os.path.isdir(r"C:\iverilog\bin"):
    os.environ["PATH"] += os.pathsep + r"C:\iverilog\bin"

SIM = [os.path.join(ROOT, "sim", "ihp_sram", f) for f in ("RM_IHPSG13_1P_core_behavioral_bm_bist.v", "RM_IHPSG13_1P_256x32_c2_bm_bist.v")]
SIM_SHARED = [os.path.join(ROOT, "sim", "ihp_sram", f) for f in ("RM_IHPSG13_2P_512x32_c2_bm_bist.v", "RM_IHPSG13_2P_core_behavioral_bm_bist_ideal.v")]
TBS = ["tb_instr_mem", "tb_pc_reg", "tb_delay_counter", "tb_loop_counter", "tb_fifo", "tb_shift_reg", "tb_alu_unit", "tb_crc_unit", "tb_engine_alu",
       "tb_pin_block", "tb_control_unit", "tb_engine_top", "tb_rx_led_sink", "tb_mgmt_frame", "tb_mgmt_load", "tb_mgmt_dual", "tb_mgmt_read",
       "tb_mgmt_tx", "tb_fetch_equiv", "tb_engine_ops", "tb_pin_mgr", "tb_mgmt_pins", "tb_line_coder", "tb_la_unit"]
SHARED_TBS = ["tb_imem_shared"]                    # compiled with -DSHARED_IMEM and the 2-port macro model
SKIP_FILES = {"tt_um_protocol_emulator.v"}         # the top level only wires blocks together; its mistakes are found by the chip-level suites

OPS = [
    ("== -> !=", re.compile(r"(?<![=!<>])==(?!=)"), "!="),
    ("!= -> ==", re.compile(r"!=(?!=)"), "=="),
    ("&& -> ||", re.compile(r"&&"), "||"),
    ("|| -> &&", re.compile(r"\|\|"), "&&"),
    ("+1 -> -1", re.compile(r"\+ 1'b1"), "- 1'b1"),
    ("!x -> x", re.compile(r"!(?=[\w(])"), ""),
    ("1'b0 -> 1'b1", re.compile(r"1'b0"), "1'b1"),
    ("1'b1 -> 1'b0", re.compile(r"1'b1"), "1'b0"),
]
SKIP_LINE = re.compile(r"^\s*(`|//|module|endmodule|input|output|inout|parameter|localparam|function|endfunction|task|endtask|begin\s*$|end\s*$)")


def sites(path):
    """[(line_index, operator name, column, length, replacement)] for one source file."""
    out = []
    lines = open(path, encoding="utf-8").read().split("\n")
    in_block = False
    for i, line in enumerate(lines):
        code = line
        if in_block:
            if "*/" in code:
                code = code.split("*/", 1)[1]
                in_block = False
            else:
                continue
        code = re.sub(r"/\*.*?\*/", lambda m: " " * len(m.group(0)), code)
        if "/*" in code:
            code = code.split("/*", 1)[0]
            in_block = True
        code = code.split("//", 1)[0]
        if SKIP_LINE.match(code) or "$" in code.split(";")[0] and "$display" in code:
            continue
        for name, rx, rep in OPS:
            for m in rx.finditer(code):
                out.append((i, name, m.start(), m.end() - m.start(), rep))
    return out


def apply(path, site):
    lines = open(path, encoding="utf-8").read().split("\n")
    i, name, col, n, rep = site
    lines[i] = lines[i][:col] + rep + lines[i][col + n:]
    return "\n".join(lines)


def run_tb(workdir, srcdir, tb, shared):
    srcs = sorted(glob.glob(os.path.join(srcdir, "*.v")))
    extra = [os.path.join(ROOT, "tb", "ref", "ref_engine.v")] if tb == "tb_fetch_equiv" else []
    exe = os.path.join(workdir, tb + ".vvp")
    cmd = ["iverilog", "-g2012", "-Wno-timescale", "-DFUNCTIONAL"] + (["-DSHARED_IMEM"] if shared else []) + [
        "-I", srcdir, "-I", os.path.join(ROOT, "tb"), "-o", exe, os.path.join(ROOT, "tb", tb + ".v")] + srcs + extra + (SIM_SHARED if shared else SIM)
    r = subprocess.run(cmd, capture_output=True, text=True)
    if r.returncode:
        return "COMPILE", r.stderr[:300]
    try:
        r = subprocess.run(["vvp", "-n", exe], capture_output=True, text=True, timeout=300, cwd=ROOT)
    except subprocess.TimeoutExpired:
        return "KILLED", "timeout"
    out = r.stdout
    if r.returncode or "FAIL" in out or "ERROR" in out:
        return "KILLED", next((l for l in out.splitlines() if "FAIL" in l or "ERROR" in l), f"exit {r.returncode}")
    if not re.search(r"RESULT .*PASS", out):
        return "KILLED", "no PASS line"
    return "PASS", ""


def check_mutant(job):
    n, rel, site, outdir = job
    d = os.path.join(outdir, f"m{n}")
    srcdir = os.path.join(d, "src")
    os.makedirs(srcdir, exist_ok=True)
    for f in glob.glob(os.path.join(ROOT, "src", "*")):
        shutil.copy(f, srcdir)
    open(os.path.join(srcdir, rel), "w", encoding="utf-8", newline="\n").write(apply(os.path.join(ROOT, "src", rel), site))
    result = ("SURVIVED", "")
    for tb in TBS + SHARED_TBS:
        status, why = run_tb(d, srcdir, tb, tb in SHARED_TBS)
        if status == "COMPILE":
            result = ("INVALID", why)
            break
        if status == "KILLED":
            result = ("KILLED", f"{tb}: {why}")
            break
    shutil.rmtree(d, ignore_errors=True)
    return n, rel, site, result


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--n", type=int, default=150, help="number of mutants (random sample over all sites)")
    ap.add_argument("--seed", type=int, default=1)
    ap.add_argument("--jobs", type=int, default=8)
    ap.add_argument("--files", default="", help="comma list of src file names (default: all except the top level)")
    ap.add_argument("--out", default=os.path.join(ROOT, "results", "rtl_mutation_" + datetime.date.today().isoformat()))
    ap.add_argument("--list", action="store_true", help="only count the mutation sites per file")
    a = ap.parse_args()
    files = [f for f in sorted(os.listdir(os.path.join(ROOT, "src"))) if f.endswith(".v") and f not in SKIP_FILES]
    if a.files:
        files = [f for f in a.files.split(",")]
    allsites = [(f, s) for f in files for s in sites(os.path.join(ROOT, "src", f))]
    if a.list:
        for f in files:
            print(f"{f:32s} {sum(1 for g, _ in allsites if g == f)}")
        print("total", len(allsites))
        return 0
    rnd = random.Random(a.seed)
    pick = allsites if a.n >= len(allsites) else rnd.sample(allsites, a.n)
    os.makedirs(a.out, exist_ok=True)
    work = os.path.join(ROOT, "build", "rtlmut")
    os.makedirs(work, exist_ok=True)
    jobs = [(n, f, s, work) for n, (f, s) in enumerate(pick)]
    res = []
    with cf.ThreadPoolExecutor(max_workers=a.jobs) as ex:
        for n, rel, site, (status, why) in ex.map(check_mutant, jobs):
            lines = open(os.path.join(ROOT, "src", rel), encoding="utf-8").read().split("\n")
            print(f"  {status:8s} m{n:<4d} {rel}:{site[0] + 1} {site[1]:12s} | {lines[site[0]].strip()[:90]}  [{why[:60]}]", flush=True)
            res.append((n, rel, site, status, why, lines[site[0]].strip()))
    killed = sum(1 for r in res if r[3] == "KILLED")
    surv = [r for r in res if r[3] == "SURVIVED"]
    inv = sum(1 for r in res if r[3] == "INVALID")
    valid = len(res) - inv
    with open(os.path.join(a.out, "summary.md"), "w", encoding="utf-8") as f:
        f.write(f"# RTL mutation campaign {datetime.date.today()}\n\n{len(res)} mutants sampled (seed {a.seed}) from {len(allsites)} sites in {len(files)} files; "
                f"{inv} did not compile; **{killed} of {valid} valid mutants killed ({100.0 * killed / max(1, valid):.1f} %)**.\n\n")
        f.write("## Survivors (to review: a missing test or an equivalent change)\n\n| mutant | file:line | operator | line |\n|---|---|---|---|\n")
        for n, rel, site, status, why, text in surv:
            f.write(f"| m{n} | {rel}:{site[0] + 1} | {site[1]} | `{text[:100]}` |\n")
    print(f"RESULT rtl_mutate: {killed}/{valid} valid mutants killed, {len(surv)} survived, {inv} invalid; summary {a.out}/summary.md")
    return 0


if __name__ == "__main__":
    sys.exit(main())
