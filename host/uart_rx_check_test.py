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
The packed receiver (uart_rx_packed_program) gets the same kinds of line stimuli, checked through unpack_rx(), plus its own: the sizes of the
words (3 bytes, partial words after a pause) and a next byte that starts at every clock around the moment the flush timer runs out. Its
planted bugs: no_stop_check, no_glitch_filter, stop_wrong_level, no_error_flag, no_flush, waith_after_flush.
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


def write_prog(path, D, mut=(), packed=False):
    prog = rxp.uart_rx_packed_program(D, mut=mut) if packed else rxp.uart_rx_program(D, mut)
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


def simulate(vvp, tag, line, mut=(), packed=False):
    os.makedirs(BUILD, exist_ok=True)
    cpb = round(uw.F_CLK / 115200)
    prog_f, edges_f, out_f = (os.path.join(BUILD, f"{tag}.{x}") for x in ("hex", "edges", "out"))
    write_prog(prog_f, cpb - 2, mut, packed)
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


def packed_cases(vvp, mut=()):
    """List of (name, ok, detail) for one variant of the packed receiver."""
    cpb = round(uw.F_CLK / 115200)
    bit = cpb * CYC_NS
    rnd = random.Random(7)
    out = []

    def run(name, build, want, errors=(), sizes=None, sizes_ok=None):
        ln = Line(bit)
        build(ln)
        words, fault = simulate(vvp, "packed_" + str(len(out)) + "".join("_" + m for m in mut), ln, mut, packed=True)
        try:
            got, errs = rxp.unpack_rx(words)
        except ValueError as e:
            out.append((name, False, str(e)))
            return
        n = [w & 3 for w in words]
        ok = got == bytes(want) and errs == list(errors) and fault == "0" and (sizes is None or n == sizes) and (sizes_ok is None or sizes_ok(n))
        first = next((i for i, (x, y) in enumerate(zip(got, want)) if x != y), None)
        out.append((name, ok, "" if ok else f"{len(got)}/{len(want)} bytes, first difference {first}, errors {errs}, word sizes {n[:12]}, fault {fault}"))

    pay = [rnd.randrange(256) for _ in range(81)]

    def normal(ln):
        for b in pay[:24]:
            ln.frame(b)
            ln.idle(rnd.choice([0, 1, 3]))
    run("packed: 24 bytes with short gaps: full words of 3", normal, pay[:24], sizes=[3] * 8)

    def tails(ln):
        for k, b in enumerate(pay[:7]):
            ln.frame(b)
            if k == 4:
                ln.idle(30)                        # after 5 bytes: 3 + a flushed 2
        ln.idle(2)
    run("packed: partial words are sent after a pause", tails, pay[:7], sizes=[3, 2, 2])

    def single(ln):
        ln.frame(0xA5); ln.idle(30); ln.frame(0x00); ln.idle(1)
    run("packed: single bytes (including 0x00) are sent on their own", single, [0xA5, 0x00], sizes=[1, 1])

    def ferr(ln):
        ln.frame(0x11); ln.idle(2); ln.frame(0x5A, stop=0); ln.idle(2); ln.frame(0x22); ln.idle(1)
    run("packed: stop bit low: flagged on that byte", ferr, [0x11, 0x5A, 0x22], errors=[1], sizes=[2, 1])

    def brk(ln):
        ln.frame(0x33); ln.idle(2); ln.low_pulse(30); ln.idle(3); ln.frame(0x44); ln.idle(1)
    run("packed: break: one flagged 0x00, then reception resumes", brk, [0x33, 0x00, 0x44], errors=[1], sizes=[2, 1])

    def glitch(ln):
        ln.frame(0x55); ln.idle(2); ln.low_pulse(0.3); ln.idle(2); ln.frame(0x66); ln.idle(30)
        ln.low_pulse(0.3); ln.idle(2); ln.frame(0x77); ln.idle(1)
    run("packed: glitches are ignored, with and without bytes held", glitch, [0x55, 0x66, 0x77])

    def boundary(ln):                              # the next start bit at every clock from 40 before to 40 after 9.5 idle bits (about where the timer ends)
        for k, b in enumerate(pay):
            ln.frame(b)
            ln.idle(9.5 + (k - 40) / cpb)
    run("packed: next byte arriving as the flush timer ends (81 offsets, 1 clock apart)", boundary, pay,
        sizes_ok=lambda n: 1 in n and any(x > 1 for x in n))      # both sides of the timer were really reached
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
    print("Phase 3: the packed receiver against the UART rules")
    for name, ok, detail in packed_cases(vvp):
        report(name, ok, detail)
    print("Phase 4: planted bugs in the packed receiver must be caught")
    for m in ("no_stop_check", "no_glitch_filter", "stop_wrong_level", "no_error_flag", "no_flush", "waith_after_flush"):
        res = packed_cases(vvp, (m,))
        report(f"packed mutant: {m}  ({sum(not ok for _, ok, _ in res)} checks notice it)", all(ok for _, ok, _ in res), "", expect="fail")
    bad = [n for n, ok in RESULTS if not ok]
    print(f"RESULT uart_rx_check_test: {'PASS' if not bad else 'FAIL'} ({len(RESULTS) - len(bad)}/{len(RESULTS)} cases as expected)")
    sys.exit(1 if bad else 0)


if __name__ == "__main__":
    main()
