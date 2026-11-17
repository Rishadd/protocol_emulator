#!/usr/bin/env python3
"""UART receiver checks: start-bit glitch filter, stop-bit (framing) check, break, and planted bugs (host/uart_rx_prog.py).

  python host/uart_rx_check_test.py

The receiver firmware runs on the real engine (tb/tb_uart_rx.v); a Python 'phone' drives the RX line (logical pin 1). Every word popped from the RX
FIFO is checked against what the UART rules say must come out:
  normal frames       one data word per byte (byte in bits [31:24]), no event word
  framing error       a byte whose stop bit is low: the byte word, then the event word 0x04000001
  break               the line held low for 30 bit times: one byte 0x00 and one framing event, then reception resumes
  glitch              a low pulse of 0.3 bit on an idle line is ignored (no word at all), the next real byte is received
Then each planted bug in the firmware (no_stop_check, no_glitch_filter, stop_wrong_level, no_event) must make at least one of these checks fail.
"""
import os
import random
import subprocess
import sys

import uart_rx_prog as rxp
import uart_rx_workload as rxw
import uart_workload as uw
from uart_workload import word

CYC_NS = rxw.CYC_NS
BUILD = os.path.join(uw.ROOT, "build", "rx_check")
EV, EV_FRAMING = rxp.EV, rxp.EV_FRAMING
RESULTS = []


def write_prog(path, D, mut=()):
    prog = rxp.uart_rx_program(D, mut)
    halt = word("HALT")
    with open(path, "w", newline="\n") as f:
        f.write("@00\n")
        for w, _ in prog:
            f.write(f"{w:08X}\n")
        f.write(f"@{len(prog):02X}\n")
        for i in range(64 - len(prog)):
            f.write(f"{halt:08X}\n")


class Line:
    """Builds the edge list of the RX line (starts idle high)."""

    def __init__(self, bit_ns):
        self.bit, self.t, self.level, self.edges = bit_ns, 2000.0, 1, []

    def set(self, level, at):
        if level != self.level:
            self.edges.append((round(at), level))
            self.level = level

    def idle(self, bits):
        self.t += bits * self.bit

    def frame(self, byte, stop=1):
        t0 = self.t
        bits = [0] + [(byte >> k) & 1 for k in range(8)] + [stop]
        for k, b in enumerate(bits):
            self.set(b, t0 + k * self.bit)
        self.t = t0 + 10 * self.bit
        if stop == 0:
            self.set(1, self.t)                    # the line goes back high at the end of the (bad) stop bit

    def low_pulse(self, bits):
        self.set(0, self.t)
        self.set(1, self.t + bits * self.bit)
        self.t += bits * self.bit

    def end(self):
        return round(self.t + 14 * self.bit)


def simulate(vvp, tag, line, mut=()):
    os.makedirs(BUILD, exist_ok=True)
    cpb = round(uw.F_CLK / 115200)
    prog_f, edges_f, out_f = (os.path.join(BUILD, f"{tag}.{x}") for x in ("hex", "edges", "out"))
    write_prog(prog_f, cpb - 2, mut)
    with open(edges_f, "w") as f:
        f.writelines(f"{t} {lv}\n" for t, lv in line.edges)
    subprocess.run(["vvp", "-n", vvp, f"+PROG={prog_f}", f"+EDGES={edges_f}", f"+OUT={out_f}", f"+TEND={line.end()}"], check=True, capture_output=True)
    words, fault = [], None
    for ln in open(out_f):
        p = ln.split()
        if p[0] == "B":
            words.append(int(p[3]))
        elif p[0] == "STATUS":
            fault = dict(kv.split("=") for kv in p[1:]).get("fault")
    return words, fault


def data(b):
    return b << 24


def cases(vvp, mut=()):
    """List of (name, ok, detail) for one firmware variant."""
    cpb = round(uw.F_CLK / 115200)
    bit = cpb * CYC_NS
    rnd = random.Random(7)
    out = []

    def run(name, build, expect):
        ln = Line(bit)
        build(ln)
        words, fault = simulate(vvp, name + ("_" + "_".join(mut) if mut else ""), ln, mut)
        ok = words == expect and fault == "0"
        out.append((name, ok, "" if ok else f"got {[hex(w) for w in words]}, expected {[hex(w) for w in expect]}"))

    pay = [rnd.randrange(256) for _ in range(24)]

    def normal(ln):
        for b in pay:
            ln.frame(b)
            ln.idle(rnd.choice([0, 1, 3]))
    run("normal frames: one word per byte, no event", normal, [data(b) for b in pay])

    def ferr(ln):
        ln.frame(0x11); ln.idle(2); ln.frame(0x5A, stop=0); ln.idle(2); ln.frame(0x22); ln.idle(1)
    run("stop bit low: the byte, then the framing event", ferr, [data(0x11), data(0x5A), EV_FRAMING, data(0x22)])

    def brk(ln):
        ln.frame(0x33); ln.idle(2); ln.low_pulse(30); ln.idle(3); ln.frame(0x44); ln.idle(1)
    run("break: byte 0x00 and one framing event, then reception resumes", brk, [data(0x33), data(0x00), EV_FRAMING, data(0x44)])

    def glitch(ln):
        ln.frame(0x55); ln.idle(2); ln.low_pulse(0.3); ln.idle(2); ln.frame(0x66); ln.idle(1)
    run("0.3 bit glitch on an idle line is ignored", glitch, [data(0x55), data(0x66)])

    def glitch2(ln):
        ln.frame(0x77); ln.idle(1); ln.low_pulse(0.15); ln.idle(0.5); ln.low_pulse(0.2); ln.idle(2); ln.frame(0x88); ln.idle(1)
    run("two short glitches in a row are ignored", glitch2, [data(0x77), data(0x88)])
    return out


def report(name, ok, detail, expect="pass"):
    tag = {"pass": "PASS" if ok else "FAIL", "fail": "DETECTED" if not ok else "MISSED"}[expect]
    RESULTS.append((name, ok if expect == "pass" else not ok))
    print(f"  {tag:8s} {name}")
    if (expect == "pass") != ok and expect == "pass" and detail:
        print(f"           {detail}")


def main():
    vvp = rxw.compile_tb()
    print("Phase 1: the firmware against the UART rules")
    for name, ok, detail in cases(vvp):
        report(name, ok, detail)
    print("Phase 2: planted bugs must be caught")
    for m in ("no_stop_check", "no_glitch_filter", "stop_wrong_level", "no_event"):
        res = cases(vvp, (m,))
        caught = any(not ok for _, ok, _ in res)
        report(f"mutant: {m}", not caught, "", expect="fail")
    bad = [n for n, ok in RESULTS if not ok]
    print(f"RESULT uart_rx_check_test: {'PASS' if not bad else 'FAIL'} ({len(RESULTS) - len(bad)}/{len(RESULTS)} cases as expected)")
    sys.exit(1 if bad else 0)


if __name__ == "__main__":
    main()
