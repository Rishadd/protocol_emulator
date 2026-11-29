#!/usr/bin/env python3
"""The wiring of the chip top that the pin-safety proofs rely on, checked on the netlist of the submitted build.

  python3 formal/top_wiring.py            check src/tt_um_protocol_emulator.v (needs yosys; Linux or WSL)
  python3 formal/top_wiring.py mutants    the check must FAIL on each planted wiring bug

The proofs are about blocks (pin_mgr, engine, spi_slave + mgmt + pin_mgr). They add up to a statement about the chip only if the chip connects the
blocks as the proofs assume. Yosys reads the top with the defines of src/config.json (SYNTHESIS, SHARED_IMEM, LA), keeps the hierarchy and writes
the netlist as JSON; this script compares the nets bit by bit. It is a structural check, not a proof of behaviour: logic between two blocks would
make their nets differ, so "same nets" means "directly connected".
"""
import glob
import json
import os
import shutil
import subprocess
import sys
import tempfile

ROOT = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
TOP = "tt_um_protocol_emulator"


def yosys():
    found = shutil.which("yosys") or (sorted(glob.glob("/nix/store/*-yosys-[0-9]*/bin/yosys")) or [None])[-1]
    if not found:
        sys.exit("yosys not found")
    return found


def netlist(src, work):
    defines = " ".join("-D " + d for d in json.load(open(os.path.join(ROOT, "src", "config.json")))["VERILOG_DEFINES"])
    files = " ".join(sorted(glob.glob(os.path.join(src, "*.v"))))
    out = os.path.join(work, "top.json")
    script = f"read_verilog -sv {defines} -I {src} {files}; hierarchy -top {TOP}; proc; opt_clean; write_json {out}"
    r = subprocess.run([yosys(), "-q", "-p", script], capture_output=True, text=True)
    if r.returncode:
        raise RuntimeError("yosys failed:\n" + r.stderr[-1500:])
    return json.load(open(out))["modules"][TOP]


def check(top):
    """List of (statement, holds)."""
    cells, ports = top["cells"], top["ports"]
    out = []

    def pin(cell, port):
        return cells[cell]["connections"][port]

    def same(text, a, b):
        out.append((text, a == b and len(a) > 0))

    def drivers(bits):
        return sorted({name for name, c in cells.items() for p, v in c["connections"].items()
                       if c.get("port_directions", {}).get(p) == "output" and set(v) & set(bits)})

    for pad in ("uio_oe", "uio_out"):
        same(f"the chip port {pad} is the pin manager's {pad}", ports[pad]["bits"], pin("u_pins", pad))
        out.append((f"nothing but the pin manager drives {pad}", drivers(ports[pad]["bits"]) == ["u_pins"]))
    for e in (0, 1):
        same(f"pin manager oe{e} is engine {e}'s pin_oe", pin("u_pins", f"oe{e}"), pin(f"u_eng{e}", "pin_oe"))
        same(f"pin manager out{e} is engine {e}'s pin_out", pin("u_pins", f"out{e}"), pin(f"u_eng{e}", "pin_out"))
        same(f"engine {e}'s run is bit {e} of the controller's eng_run", pin(f"u_eng{e}", "run"), pin("u_mgmt", "eng_run")[e:e + 1])
    same("the pin manager sees the same two run bits", pin("u_pins", "run"), pin("u_mgmt", "eng_run"))
    for pm, mg in (("we", "pin_we"), ("w_ok", "pin_ok"), ("w_hit", "pin_hit"), ("w_addr", "pin_wa"), ("w_data", "pin_wd"), ("hold", "hold")):
        same(f"pin manager {pm} and controller {mg} are one net", pin("u_pins", pm), pin("u_mgmt", mg))
    for sig in ("byte_valid", "rx_byte", "tx_byte", "frame_end", "frame_clean", "active"):
        same(f"SPI slave and controller share {sig}", pin("u_spi", sig), pin("u_mgmt", sig))
    for i, sig in enumerate(("sclk", "mosi", "cs_n")):
        same(f"SPI slave {sig} is ui_in[{i}]", pin("u_spi", sig), ports["ui_in"]["bits"][i:i + 1])
    for cell in ("u_spi", "u_mgmt", "u_eng0", "u_eng1"):
        same(f"{cell} has the pin manager's reset", pin(cell, "rst_n"), pin("u_pins", "rst_n"))
    return out


MUTANTS = [
    (".run(eng_run[0]),", ".run(eng_run[1]),", "engine 0 runs on engine 1's run bit"),
    (".oe0(oe0), .out0(out0), .oe1(oe1), .out1(out1)", ".oe0(oe1), .out0(out0), .oe1(oe0), .out1(out1)", "the engines' enables are swapped"),
    (".we(pin_we),", ".we(pin_we | ui_in[3]),", "a pin register can be written without the controller"),
    (".clk(clk), .rst_n(srst_n), .run(eng_run),\n        .w_addr", ".clk(clk), .rst_n(srst_n), .run(2'b00),\n        .w_addr", "the pin manager thinks no engine runs"),
    (".uio_oe(uio_oe),", ".uio_oe(pm_oe),", "logic between the pin manager and the pads"),
]


def run(src):
    with tempfile.TemporaryDirectory() as work:
        return check(netlist(src, work))


def main():
    src = os.path.join(ROOT, "src")
    if sys.argv[1:] == ["mutants"]:
        text = open(os.path.join(src, TOP + ".v")).read().replace("\r\n", "\n")
        caught = 0
        for old, new, what in MUTANTS:
            assert text.count(old) == 1, f"planted bug no longer matches the source: {what}"
            changed = text.replace(old, new)
            if "pm_oe" in new:
                changed = changed.replace("    assign uo_out", "    wire [7:0] pm_oe;\n    assign uio_oe = pm_oe | {8{ui_in[3]}};\n    assign uo_out")
            with tempfile.TemporaryDirectory() as copy:
                for f in glob.glob(os.path.join(src, "*.v*")):
                    shutil.copy(f, copy)
                open(os.path.join(copy, TOP + ".v"), "w").write(changed)
                ok = all(holds for _, holds in run(copy))
            caught += not ok
            print(f"  MUTANT {'MISSED ' if ok else 'caught '} {what}")
        print(f"  wiring mutants caught: {caught}/{len(MUTANTS)}")
        return 0 if caught == len(MUTANTS) else 1
    results = run(src)
    for text, holds in results:
        if not holds:
            print(f"  FAIL  {text}")
    bad = sum(not holds for _, holds in results)
    print(f"{'FAIL' if bad else 'PASS'} top_wiring ({len(results) - bad} of {len(results)} connections as the proofs assume)")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
