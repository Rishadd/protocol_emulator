#!/usr/bin/env python3
"""Stage 0: can SignalTap be trusted as the judge of the protocol tests?  (quartus/chip_pico on the board, Pico bridge, nothing else wired)

    python host/hw_stage0.py --port COM7 [--repeat 10]

A the probes of released pins          nobody drives: all drive enables 0, all pins high (the FPGA's weak pull-ups)
B all 8 pins and exact timing          an engine pulses pin 0, 1, ... 7 in turn; every width and gap must be the number of clocks that
                                       the instruction timing gives (instructions.md: an instruction acts in its first clock, WAIT d lasts d+1)
C the check can fail                   one pulse is made one clock longer: the same check must reject it and name that pin
D a chip reply, read from the wires    the ID is decoded from the SPI wires in a capture and compared with what the PC received
E repeatability                        B again, many captures; none may report a JTAG integrity error
Pass or fail comes from the SignalTap samples only; the PC only starts the programs.
"""
import argparse
import os
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import asm as A                                               # noqa: E402
import chip_host as C                                         # noqa: E402
import shmem_host as S                                        # noqa: E402
from serial_link import SerialLink                            # noqa: E402
from stap import Capture, CaptureError                        # noqa: E402

errs = 0
TAIL = 200                                                     # WAIT after the pulse of pin 7


def width(pin):
    return 10 * (pin + 1) + 2                                  # SETH (1 clock) + WAIT 10(pin+1) (that + 1 clocks)


PERIOD = sum(width(p) for p in range(8)) + 7 + (1 + TAIL + 1 + 1)   # 7 gaps of 1; after pin 7: SETLO, WAIT TAIL, JMP


def check(name, ok, detail=""):
    global errs
    errs += not ok
    print(("  OK   " if ok else "  FAIL ") + name + (f"   {detail}" if detail else ""), flush=True)


def marker_prog(wrong_pin=None):
    a = A.Asm()
    a.REGION()
    for p in range(8):
        a.DIRO(p)
    a.label("l")
    for p in range(8):
        a.SETH(p)
        a.WAIT(10 * (p + 1) + (1 if p == wrong_pin else 0))
        a.SETLO(p)
    a.WAIT(TAIL)
    a.JMP("l")
    return a


def judge_marker(shot):
    """Problems found in a capture of the marker program (empty list: exactly as the instruction timing says)."""
    problems = []
    if set(shot.bus("uio_oe")) != {0xFF}:
        problems.append(f"drive enables not all on: values {sorted(set(shot.bus('uio_oe')))}")
    if any(bin(v).count("1") > 1 for v in shot.bus("pad")):
        problems.append("two pins high at the same time")
    pulses = {p: shot.pulses(p) for p in range(8)}
    for p in range(8):
        got = sorted({b - a for a, b in pulses[p]})
        if len(pulses[p]) < 10:
            problems.append(f"pin {p}: only {len(pulses[p])} pulses")
        elif got != [width(p)]:
            problems.append(f"pin {p}: pulse width {got} clocks, expected {width(p)}")
    order = sorted((a, b, p) for p in range(8) for a, b in pulses[p])
    for (a, b, p), (a2, _, p2) in zip(order, order[1:]):
        want_pin, want_gap = (p + 1, 1) if p < 7 else (0, 1 + TAIL + 1 + 1)
        if (p2, a2 - b) != (want_pin, want_gap):
            problems.append(f"after pin {p}: pin {p2} rose {a2 - b} clocks later, expected pin {want_pin} after {want_gap}")
            break
    periods = {y - x for (x, _), (y, _) in zip(pulses[0], pulses[0][1:])}
    if periods and periods != {PERIOD}:
        problems.append(f"loop period {sorted(periods)} clocks, expected {PERIOD}")
    return problems


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--port", required=True)
    ap.add_argument("--repeat", type=int, default=10)
    a = ap.parse_args()
    with SerialLink(a.port) as link:
        sent = []                                               # what the PC itself sent and received
        plain = link.transfer
        link.transfer = lambda mosi: (sent.append((bytes(mosi), plain(mosi))) or sent[-1][1])
        chip = S.ShmemHost(link)
        chip.resync2()
        chip.stop(0)
        chip.stop(1)
        for p in range(8):                                       # release every pin
            chip.write(C.pad_addr(p), 0)
        if chip.status().err:
            chip.clear_err()

        def capture_while_polling(job):
            while not job.done():                                # SPI traffic for the capture to see
                chip.read(C.ID_ADDR)
            return job.result()

        try:
            print("A. released pins")
            shot = capture_while_polling(Capture.arm("mgmt_cs_n", "falling edge", name="a_released"))[0]
            check("no pin is driven", set(shot.bus("uio_oe")) == {0}, f"uio_oe values {sorted(set(shot.bus('uio_oe')))}")
            check("all pins high (weak pull-ups)", set(shot.bus("pad")) == {0xFF}, f"pad values {[hex(v) for v in sorted(set(shot.bus('pad')))]}")

            for p in range(8):
                chip.claim_pad(p, 0)
            print("B. eight pins, exact timing")
            chip.start(0, S.Image.from_asm("marker", marker_prog(), origin=0))
            shot = Capture.arm("pad[0]", "rising edge", name="b_marker").result()[0]
            probs = judge_marker(shot)
            check(f"{shot.n} samples: widths {[width(p) for p in range(8)]} clocks, loop {PERIOD} clocks", not probs,
                  "; ".join(probs) if probs else f"{len(shot.pulses(0))} loops on pin 0")

            print("C. the same check on a wrong waveform (pin 5 one clock too long)")
            chip.start(0, S.Image.from_asm("marker_bad", marker_prog(wrong_pin=5), origin=0))
            probs = judge_marker(Capture.arm("pad[0]", "rising edge", name="c_wrong").result()[0])
            check("rejected, and pin 5 is named", any(p.startswith("pin 5:") for p in probs), "; ".join(probs[:2]) or "NOT REJECTED")

            print("E. repeatability")
            chip.start(0, S.Image.from_asm("marker", marker_prog(), origin=0))
            try:
                shots = Capture.arm("pad[3]", "rising edge", count=a.repeat, name="e_repeat").result()
                bad = [i for i, s in enumerate(shots) if judge_marker(s)]
                check(f"{len(shots)} captures, trigger on pin 3: all exact, no JTAG integrity error", not bad, f"wrong: {bad}" if bad else "")
            except CaptureError as e:
                check(f"{a.repeat} captures", False, str(e))
            chip.stop(0)
            for p in range(8):
                chip.write(C.pad_addr(p), 0)

            print("D. a chip reply decoded from the SPI wires")
            sent.clear()
            shots = capture_while_polling(Capture.arm("mgmt_cs_n", "falling edge", count=6, name="d_reply"))
            record = {q: r for q, r in sent}
            frames = [f for s in shots for f in s.spi_frames()]
            crc_ok = [f for f in frames if len(f[0]) == 12 and all(C.crc16(x[:10]) == int.from_bytes(x[10:], "big") for x in f)]
            check(f"{len(frames)} complete frames on the wires, CRC right in both directions", frames and len(crc_ok) == len(frames))
            same = sum(record.get(q) == r for q, r in frames)
            check("each is byte for byte what the PC sent and received", same == len(frames), f"{same} of {len(frames)}")
            ids = [r for q, r in crc_ok if int.from_bytes(r[6:10], "little") == 0x50454D31]
            check("the ID 'PEM1' is read from the MISO wire", bool(ids), f"MISO {ids[0].hex(' ')}" if ids else "no reply with the ID among the captured frames")
        except CaptureError as e:
            check("capture", False, str(e))
        finally:
            chip.stop(0)
    print("RESULT hw_stage0:", "PASS" if not errs else f"FAIL ({errs})")
    return 1 if errs else 0


if __name__ == "__main__":
    sys.exit(main())
