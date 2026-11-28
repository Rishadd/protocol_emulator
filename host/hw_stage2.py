#!/usr/bin/env python3
"""Stage 2 of the transmit tests (docs/HARDWARE_TEST_PLAN.md 1.4): JTAG, SWD, I2C master, SMBus PEC, on BOTH engines; the Stage 1
cases again on both engines; and both engines transmitting at the same time.
quartus/chip_pico on the board, Pico bridge, nothing wired, SignalTap window of Quartus closed.

    python host/hw_stage2.py --port COM7 [--only jtag,swd,i2c,smbus,stage1,both] [--engines 0,1] [--case tag,...]

PASS / FAIL OF A TRANSMISSION COMES FROM THE SIGNALTAP SAMPLES ONLY. Lines marked "PC-checked" additionally compare words the chip
returned. Cases "with partner": the other engine answers (I2C slave of host/i2c_prog.py; a small SWD target below), joined to the
sender by a virtual wire inside the FPGA, so that acknowledges and read data exist; the bus is then the wired-AND of both pads.
Engine 1 uses other physical pads than engine 0 (pad = logical pin XOR 4): pin remap and input selection are part of every such test.
"""
import argparse
import os
import sys
import time

os.environ["PROTO_FCLK"] = "40e6"
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import asm as A                                               # noqa: E402
import chip_host as C                                         # noqa: E402
import crc_model as CRC                                       # noqa: E402
import hw_stage1 as ST1                                       # noqa: E402
import i2c_prog as I2C                                        # noqa: E402
import i2c_test                                               # noqa: E402
import jtag_prog as JT                                        # noqa: E402
import jtag_test                                              # noqa: E402
import shmem_host as S                                        # noqa: E402
import swd_prog as SWD                                        # noqa: E402
from hw_common import HALT, image, drain, release_all, flush, place    # noqa: E402
from hw_link import HardwareCtl                               # noqa: E402
from serial_link import SerialLink                            # noqa: E402
from stap import Capture, CaptureError, CLOCK_NS              # noqa: E402

results = []                                                   # (name, ok, line)
ORIGIN = {0: 0, 1: 256}


def perm(v, swap):
    """Physical pad byte -> logical byte of an engine with pad = logical XOR swap."""
    return sum((v >> (k ^ swap) & 1) << k for k in range(8)) if swap else v


class View:
    """A capture as one engine sees it: pin numbers are the engine's logical pins. `partner_swap` set: the bus of a virtual wire,
    the AND of the sender's and the partner's pad for every pin of `wired` (a released pad reads high through the pull-up)."""

    def __init__(self, shot, swap, partner_swap=None, wired=()):
        self.shot, self.swap, self.n, self.path = shot, swap, shot.n, shot.path
        pads = shot.bus("pad")
        own = [perm(v, swap) for v in pads]
        if partner_swap is not None:
            other = [perm(v, partner_swap) for v in pads]
            mask = sum(1 << k for k in wired)
            own = [(a & ~mask) | (a & b & mask) for a, b in zip(own, other)]
        self._pad = own
        self._oe = [perm(v, swap) for v in shot.bus("uio_oe")]

    def bus(self, base, width=8):
        return self._pad if base == "pad" else self._oe

    def pad_timeline(self):
        out = []
        for t, v in enumerate(self._pad):
            if not out or v != out[-1][1]:
                out.append((t * CLOCK_NS, v))
        return out

    def pulses(self, pin):
        out, start = [], None
        for t in range(1, self.n):
            a, b = self._pad[t - 1] >> pin & 1, self._pad[t] >> pin & 1
            if b and not a:
                start = t
            elif a and not b and start is not None:
                out.append((start, t))
                start = None
        return out


# ------------------------------------------------------------------------------------------------ running a case
class Side:
    """One engine's part in a case: its program, logical pins to claim, pad swap, open-drain pins, input selection, TX words."""

    def __init__(self, eng, words, pads, swap, data=(), od=(), inputs=None):
        self.eng, self.words, self.pads, self.swap = eng, list(words), list(pads), swap
        self.data, self.od, self.inputs = list(data), set(od), inputs

    def phys(self):
        return [p ^ self.swap for p in self.pads]


def run_once(chip, sides, imgs, settle=0.01):
    """Stop, queue, start (in the order given: a partner or a waiting engine first), let it run, stop; returns {engine: RX words}."""
    for s in sides:
        chip.stop(s.eng)
    got = {s.eng: [] for s in sides}
    for s in sides:
        drain(chip, s.eng)
        for w in s.data:
            if not chip.push_tx(s.eng, w):
                flush(chip, s.eng)
                raise C.HostError(f"engine {s.eng}: the TX FIFO did not take a word")
    for s in sides:
        chip.run(s.eng, True)
        chip._win[s.eng] = imgs[s.eng].window
    end = time.time() + settle
    while True:
        busy = False
        for s in sides:
            w = chip.pop_rx(s.eng)
            if w is not None:
                got[s.eng].append(w)
                busy = True
        if not busy and time.time() > end:
            break
    for s in sides:
        chip.stop(s.eng)
    return got


def transmit(chip, tag, sides, trigger_pad, join=0):
    """-> (Shot, {engine: RX words of one more, complete run})."""
    release_all(chip)
    for s in sides:
        flush(chip, s.eng)
    release_all(chip)
    ctl = HardwareCtl()                                        # the virtual wires; the session closes before SignalTap uses JTAG
    ctl.set(ui=0, follow=0, stim_en=0, stim_val=0, reset=0, isolate=0, join=join, join_down=0)
    ctl.close()
    imgs = {}
    for s in sides:
        imgs[s.eng] = image(s.words, ORIGIN[s.eng], name=f"{tag}_{s.eng}")
        place(chip, s.eng, imgs[s.eng], pads=s.pads, swap=s.swap, od=s.od, inputs=s.inputs)
    try:
        with Capture.arm(f"uio_oe[{trigger_pad}]", "rising edge", name=tag) as job:
            deadline = time.time() + 90
            while not job.done() and time.time() < deadline:
                run_once(chip, sides, imgs)
            shot = job.result()[0]
        rx = run_once(chip, sides, imgs, settle=0.05)
    finally:
        if join:
            ctl = HardwareCtl()
            ctl.set(join=0)
            ctl.close()
    return shot, rx


def pin_problems(shot, sides):
    allowed = sum(1 << p for s in sides for p in s.phys())
    oe = shot.bus("uio_oe")
    if any(v & ~allowed for v in oe):
        return [f"a pad that was not claimed is driven (drive enables seen: {sorted({hex(v) for v in oe})[:6]})"]
    if not any(v for v in oe):
        return ["no pad is ever driven"]
    return []


# ------------------------------------------------------------------------------------------------ JTAG
def jtag_expect(words):
    """(TMS, TDI) at every rising TCK edge, and the words the engine must return when TDO is wired to TDI -- from the command format
    in host/jtag_prog.py's description (not from its code)."""
    edges, rx, i = [], [], 0
    while i < len(words):
        w = words[i]
        i += 1
        op = w >> 28
        if op == 1:                                            # TMS sequence, bit 0 first, TDI = 0
            edges += [((w >> k) & 1, 0) for k in range(w >> 24 & 15)]
        elif op == 3:                                          # idle clocks
            edges += [(0, 0)] * (w & 0xFFFF)
        elif op == 2:                                          # scan: TDI bits first bit first; TMS = 1 on the very last bit of a "last" scan
            n, last = w & 0xFFFF, w >> 16 & 1
            done = 0
            while done < n:
                chunk, m = words[i], min(32, n - done)
                i += 1
                for k in range(m):
                    edges.append((1 if last and done + k == n - 1 else 0, chunk >> k & 1))
                rx.append(chunk & ((1 << m) - 1))             # TDO = TDI: the chunk comes back right-aligned
                done += m
    return edges, rx


def judge_jtag(words):
    def judge(v):
        want, _ = jtag_expect(words)
        pads = v.bus("pad")
        oe = v.bus("uio_oe")
        need = 1 << JT.TCK | 1 << JT.TMS | 1 << JT.TDI
        first = next((t for t in range(v.n) if oe[t] & need == need), None)
        if first is None:
            return ["TCK, TMS and TDI are never all driven"], ""
        tl = [(t * CLOCK_NS, pads[t]) for t in range(first, v.n) if t == first or pads[t] != pads[t - 1]]
        got, periods = jtag_test.decode_pads(tl)
        probs = []
        seen = [(m, d) for m, d, _ in got]
        if seen != want:
            k = next((j for j, (x, y) in enumerate(zip(seen, want)) if x != y), min(len(seen), len(want)))
            probs.append(f"{len(seen)} TCK edges, expected {len(want)}; first difference at edge {k}: (TMS, TDI) {seen[k:k + 3]} want {want[k:k + 3]}")
        highs, changes_high = [], 0
        rise = None
        for t in range(first + 1, v.n):
            tck, prev = pads[t] >> JT.TCK & 1, pads[t - 1] >> JT.TCK & 1
            if tck and prev and (pads[t] ^ pads[t - 1]) & (1 << JT.TMS | 1 << JT.TDI):
                changes_high += 1
            if tck and not prev:
                rise = t
            if prev and not tck and rise is not None:
                highs.append(t - rise)
        if changes_high:
            probs.append(f"TMS or TDI changed {changes_high} times while TCK was high")
        return probs, (f"{len(seen)} TCK edges with the right TMS/TDI; TCK high {min(highs, default=0)}..{max(highs, default=0)} clocks, "
                       f"shortest period {min(periods, default=0)} ns")
    return judge


def jtag_cases():
    cases = [
        ("reset, to Shift-DR, 32-bit scan", "j_a", [JT.tms_word(JT.TMS_RESET), JT.tms_word(JT.TMS_TO_SHIFT_DR), *JT.scan_words(JT.bits_of(0xA5C3F00D, 32))], False),
        ("to Shift-IR, 8-bit scan, 5 idle clocks", "j_b", [JT.tms_word(JT.TMS_TO_SHIFT_IR), *JT.scan_words(JT.bits_of(0x5B, 8)), JT.idle_word(5)], False),
        ("40-bit scan over two words, 3 idle clocks", "j_c", [*JT.scan_words(JT.bits_of(0x123456789A, 40)), JT.idle_word(3)], False),
        ("17 bits, not last (TMS stays low), then TMS", "j_d", [*JT.scan_words(JT.bits_of(0x1ABCD, 17), last=False), JT.tms_word([1, 0, 1, 1])], False),
        ("WRONG: no TMS = 1 on the last bit", "j_x", [JT.tms_word(JT.TMS_TO_SHIFT_DR), *JT.scan_words(JT.bits_of(0xCAFE, 16)), JT.idle_word(2)], True),
    ]
    out = []
    for name, tag, words, wrong in cases:
        def build(e, swap, words=words, wrong=wrong):
            prog = JT.jtag_master(10, ("no_last",) if wrong else ())
            # TDO (logical 6) reads the engine's own TDI pad, so the words it returns can be checked as well
            inputs = {i: i ^ swap for i in range(8)}
            inputs[JT.TDO] = JT.TDI ^ swap
            return [Side(e, prog, [JT.TCK, JT.TMS, JT.TDI], swap, words, inputs=inputs)]

        def rx_check(rx, words=words):
            want = jtag_expect(words)[1]
            return rx == want, f"TDO (looped from TDI) returned {[hex(x) for x in rx]}, want {[hex(x) for x in want]}"
        out.append(dict(group="jtag", name=name, tag=tag, build=build, trigger=JT.TCK, judge=judge_jtag(words), wrong=wrong,
                        rx=None if wrong else rx_check))
    return out


# ------------------------------------------------------------------------------------------------ SWD
def request_bits(apndp, rnw, addr):
    """ARM Debug Interface v5, request phase: start, APnDP, RnW, A[2], A[3], even parity of those four, stop 0, park 1."""
    a2, a3 = addr >> 2 & 1, addr >> 3 & 1
    return [1, apndp, rnw, a2, a3, (apndp + rnw + a2 + a3) & 1, 0, 1]


def lsb(v, n):
    return [v >> k & 1 for k in range(n)]


def swd_expect(items, target=None):
    """[(driven by the host, level on SWDIO)] at every rising SWCLK edge. items: ("reset", switch) / ("idle", n) / ("xfer", apndp, rnw,
    addr[, data]). target None: nobody answers (the pull-up gives ACK 111 and the host must skip the data phase). A turnaround clock has
    level None: nobody samples the line then (ADIv5 B4.1), and a just-released line may still be on its way up through the pull-up."""
    out = []
    host = lambda bits: out.extend((1, b) for b in bits)                       # noqa: E731
    line = lambda bits: out.extend((0, b) for b in bits)                       # noqa: E731
    for it in items:
        if it[0] == "reset":
            host([1] * 56)
            if it[1]:
                host(lsb(0xE79E, 16))
                host([1] * 56)
            host([0] * 8)
        elif it[0] == "idle":
            host([0] * it[1])
        else:
            _, apndp, rnw, addr, *data = it
            host(request_bits(apndp, rnw, addr))
            line([None])                                                       # turnaround
            if target is None:
                line([1, 1, 1])
                line([None])
            else:
                line([1, 0, 0])                                                # ACK OK, first bit first
                if rnw:
                    line(lsb(target, 32) + [bin(target).count("1") & 1])
                    line([None])
                else:
                    line([None])
                    host(lsb(data[0], 32) + [bin(data[0]).count("1") & 1])
            host([0] * 8)
    return out


def judge_swd(expected):
    def judge(v):
        pads, oe = v.bus("pad"), v.bus("uio_oe")
        need = 1 << SWD.CLK | 1 << SWD.DIO
        first = next((t for t in range(v.n) if oe[t] & need == need), None)
        if first is None:
            return ["SWCLK and SWDIO are never both driven"], ""
        got, rises, unstable = [], [], 0
        for t in range(first + 1, v.n):
            if pads[t] >> SWD.CLK & 1 and not pads[t - 1] >> SWD.CLK & 1:
                got.append((oe[t - 1] >> SWD.DIO & 1, pads[t - 1] >> SWD.DIO & 1))
                rises.append(t)
                k = len(got) - 1
                if k < len(expected) and expected[k][1] is not None:
                    unstable += (pads[t] ^ pads[t - 1]) >> SWD.DIO & 1
        probs = []
        if len(got) != len(expected):
            probs.append(f"{len(got)} clock edges, expected {len(expected)}")
        # wrong: another level (where one is defined), or the host driving when it must not / not driving when it must
        diff = [k for k, (g, w) in enumerate(zip(got, expected)) if (w[1] is not None and g[1] != w[1]) or g[0] != w[0]]
        if diff:
            k = diff[0]
            probs.append(f"first wrong bit at clock {k}: (host drives, level) {got[k:k + 4]} expected {expected[k:k + 4]}")
        if unstable:
            probs.append(f"SWDIO changed at {unstable} rising clock edges")
        gaps = sorted({b - a for a, b in zip(rises, rises[1:])})
        return probs, f"{len(got)} SWCLK edges with the right bits and drive direction; clock period {min(gaps, default=0)}..{max(gaps, default=0)} clocks"
    return judge


def swd_target(read):
    """A minimal SWD target for ONE transaction, for tests only. Logical pin 0 = SWCLK (read), 1 = SWDIO. It collects the 8 request bits
    (pushed to its host), answers ACK OK after the turnaround, then sends 32 data bits and parity (read; TX words: ACK | data[28:0] << 3,
    data[31:29] | parity << 3) or takes 32 data bits and parity (write; pushed to its host). Bits change after the falling clock edge."""
    a = A.Asm()
    a.CFG(out_pin=SWD.DIO, in_pin=SWD.DIO)                 # LSB first both ways
    # before the sender drives the clock, the pull-up holds it high: wait until it is really driven low (the input synchroniser
    # restarts at 0 with the engine, so look only after a few clocks)
    a.WAIT(8)
    a.WAITL(SWD.CLK)
    a.SETL(8)
    a.label("q")
    a.WAITH(SWD.CLK)
    a.IN1(0)
    a.WAITL(SWD.CLK)
    a.DJNZ("q")
    a.PUSH()                                               # request byte in [31:24]
    a.WAITH(SWD.CLK)
    a.WAITL(SWD.CLK)                                       # end of the turnaround clock: take the line
    a.PULL()
    a.OUT1(0)
    a.DIRO(SWD.DIO)
    if read:
        a.SETL(31)
        a.label("d")
        a.WAITH(SWD.CLK)
        a.WAITL(SWD.CLK)
        a.OUT1(0)
        a.DJNZ("d")                                        # 32 bits out: ACK and data[28:0]
        a.PULL()
        a.SETL(4)
        a.label("e")
        a.WAITH(SWD.CLK)
        a.WAITL(SWD.CLK)
        a.OUT1(0)
        a.DJNZ("e")                                        # data[31:29] and parity
        a.WAITH(SWD.CLK)
        a.WAITL(SWD.CLK)
        a.DIRI(SWD.DIO)
    else:
        a.SETL(2)
        a.label("k")
        a.WAITH(SWD.CLK)
        a.WAITL(SWD.CLK)
        a.OUT1(0)
        a.DJNZ("k")                                        # ACK bits 1 and 2
        a.WAITH(SWD.CLK)
        a.WAITL(SWD.CLK)
        a.DIRI(SWD.DIO)                                    # release
        a.WAITH(SWD.CLK)
        a.WAITL(SWD.CLK)                                   # turnaround back to the host
        a.SETL(32)
        a.label("w")
        a.WAITH(SWD.CLK)
        a.IN1(0)
        a.WAITL(SWD.CLK)
        a.DJNZ("w")
        a.PUSH()                                           # the data word
        a.WAITH(SWD.CLK)
        a.IN1(0)
        a.PUSH()                                           # parity bit in [31]
    a.HALT()
    return a.words()


def swd_words(items):
    out = []
    for it in items:
        if it[0] == "reset":
            out.append(SWD.cmd_reset(bool(it[1])))
        elif it[0] == "idle":
            out.append(SWD.cmd_idle(it[1]))
        else:
            out.append(SWD.cmd_xfer(it[1], it[2], it[3]))
            out += it[4:]
    return out


def swd_cases():
    out = []

    def add(name, tag, items, wrong=(), target=None, rx_want=None, partner_rx=None):
        expected = swd_expect(items, target if target is not None else None) if not isinstance(target, str) else swd_expect(items, 0)

        def build(e, swap, items=items, wrong=wrong, target=target):
            master = Side(e, SWD.swd_host(wrong).words(), [SWD.CLK, SWD.DIO], swap, swd_words(items),
                          inputs={i: i ^ swap for i in range(8)})
            if target is None:
                return [master]
            other, oswap = 1 - e, swap ^ 4
            read = items[-1][2] == 1
            data = []
            if read:
                value = target
                data = [1 | (value & 0x1FFFFFFF) << 3, value >> 29 | (bin(value).count("1") & 1) << 3]
            else:
                data = [1]                                      # ACK = 001
            inputs = {i: i ^ oswap for i in range(8)}
            inputs[SWD.CLK] = SWD.CLK ^ swap                    # the target listens to the sender's clock pad
            partner = Side(other, swd_target(read), [SWD.DIO], oswap, data, inputs=inputs)
            return [partner, master]

        def rx_check(rx, partner=None, rx_want=rx_want, partner_want=partner_rx):
            ok = rx == rx_want and (partner_want is None or partner == partner_want)
            return ok, f"host engine returned {[hex(x) for x in rx]} (want {[hex(x) for x in rx_want]})" + \
                (f", target received {[hex(x) for x in partner]} (want {[hex(x) for x in partner_want]})" if partner_want is not None else "")
        out.append(dict(group="swd", name=name, tag=tag, build=build, trigger=SWD.DIO, judge=judge_swd(expected), wrong=bool(wrong),
                        rx=None if wrong else rx_check, join=(1 << SWD.DIO) if target is not None else 0, partner=target is not None,
                        wired=(SWD.DIO,)))
    add("line reset with JTAG-to-SWD switch", "s_a", [("reset", 1)], rx_want=[])
    add("short reset, read DP IDCODE, no target: ACK 111, no data phase", "s_b", [("reset", 0), ("xfer", 0, 1, 0)], rx_want=[7])
    add("write DP, read AP, no target; idle clocks", "s_c", [("xfer", 0, 0, 4), ("xfer", 1, 1, 0xC), ("idle", 9)], rx_want=[7, 7])
    rq = lambda *x: sum(b << i for i, b in enumerate(request_bits(*x)))          # noqa: E731
    add("with partner: read DP IDCODE 0x2BA01477", "s_d", [("xfer", 0, 1, 0)], target=0x2BA01477,
        rx_want=[0x11, 0x2BA01477], partner_rx=[rq(0, 1, 0) << 24])
    add("with partner: read AP, data 0xDEADBEEF", "s_e", [("xfer", 1, 1, 8)], target=0xDEADBEEF,
        rx_want=[0x11, 0xDEADBEEF], partner_rx=[rq(1, 1, 8) << 24])
    w = 0x50000F5A
    add("with partner: write DP CTRL/STAT", "s_f", [("xfer", 0, 0, 4, w)], target="w", rx_want=[0x11],
        partner_rx=[rq(0, 0, 4) << 24, w, (bin(w).count("1") & 1) << 31])
    add("WRONG: bits sent most significant first", "s_x", [("reset", 1)], wrong=("msb_first",))
    add("WRONG: with partner, host sends bad write parity", "s_y", [("xfer", 0, 0, 4, 0x12345678)], target="w", wrong=("wrong_parity",))
    # the write cases: expected waveform with the data of the item
    for c in out:
        if c["tag"] in ("s_f", "s_y"):
            data = 0x50000F5A if c["tag"] == "s_f" else 0x12345678
            c["judge"] = judge_swd(swd_expect([("xfer", 0, 0, 4, data)], 0))
    return out


# ------------------------------------------------------------------------------------------------ I2C and SMBus
def judge_i2c(bus_want, khz):
    def judge(v):
        pads = v.bus("pad")
        P, last = [], None
        for t in range(v.n):
            s = f"{pads[t] >> I2C.SDA & 1}{pads[t] >> I2C.SCL & 1}"
            if s != last:
                P.append((t * CLOCK_NS, s))
                last = s
        trans, viol, T = i2c_test.decode(P)
        probs = list(viol[:3]) + i2c_test.timing_errors(T, khz)
        got = [(st, list(b), stop) for st, b, stop in trans]
        want = [(st, list(b), stop) for st, b, stop in bus_want]
        if got != want:
            show = lambda tr: " ".join(st + " " + " ".join(f"{x:02X}{'a' if k == 0 else 'n'}" for x, k in b) + (" P" if p else "")    # noqa: E731
                                       for st, b, p in tr) or "nothing"
            probs.append(f"bus shows [{show(got)}], expected [{show(want)}]")
        text = " ".join(st + " " + " ".join(f"{x:02X}{'a' if k == 0 else 'n'}" for x, k in b) + (" P" if p else "") for st, b, p in got)
        if T["low"] and T["high"]:
            text += f"; SCL low >= {min(T['low'])} ns, high >= {min(T['high'])} ns"
        return probs[:4], text
    return judge


def i2c_side(e, swap, words, data, khz, pec=False, mut=()):
    prog = I2C.master_pec(khz, mut=mut) if pec else I2C.master(khz, mut=mut)
    return Side(e, prog, [I2C.SDA, I2C.SCL], swap, data, od=[I2C.SDA, I2C.SCL], inputs={i: i ^ swap for i in range(8)})


def i2c_case(group, name, tag, khz, data, bus, wrong=(), pec=False, slave=None, rx_want=None, partner_want=None):
    """slave: None, or the TX words of the partner I2C slave (its own address first, then the bytes it sends)."""
    def build(e, swap):
        master = i2c_side(e, swap, None, data, khz, pec=pec, mut=wrong)
        if slave is None:
            return [master]
        oswap = swap ^ 4
        partner = Side(1 - e, I2C.slave(), [I2C.SDA, I2C.SCL], oswap, slave, od=[I2C.SDA, I2C.SCL], inputs={i: i ^ oswap for i in range(8)})
        return [partner, master]

    def rx_check(rx, partner=None):
        ok = rx == rx_want and (partner_want is None or partner[:len(partner_want)] == partner_want)
        text = f"master returned {[hex(x) for x in rx]} (want {[hex(x) for x in rx_want]})"
        if partner_want is not None:
            text += f", slave reported {[hex(x) for x in partner]} (want {[hex(x) for x in partner_want]})"
        return ok, text
    return dict(group=group, name=name, tag=tag, build=build, trigger=I2C.SDA, judge=judge_i2c(bus, khz), wrong=bool(wrong),
                rx=None if wrong or rx_want is None else rx_check, join=(1 << (I2C.SDA & 3) | 1 << (I2C.SCL & 3)) if slave is not None else 0,
                partner=slave is not None, wired=(I2C.SDA, I2C.SCL))


def W(slot_byte, ack=1, **kw):
    return I2C.word(slot_byte << 1 | ack, **kw)


def i2c_cases():
    A50W, A50R = 0x50 << 1, 0x50 << 1 | 1
    ADR = 0x4C
    AW, AR = ADR << 1, ADR << 1 | 1
    ev = I2C.EV
    out = [
        i2c_case("i2c", "400 kHz write 0x50: A5 3C (ACK not checked)", "i_a", 400,
                 [W(A50W, s=1), W(0xA5), W(0x3C, p=1)], [("S", [(A50W, 1), (0xA5, 1), (0x3C, 1)], True)],
                 rx_want=[A50W << 1 | 1, 0xA5 << 1 | 1, 0x3C << 1 | 1]),
        i2c_case("i2c", "100 kHz write 0x50: 96", "i_b", 100, [W(A50W, s=1), W(0x96, p=1)], [("S", [(A50W, 1), (0x96, 1)], True)],
                 rx_want=[A50W << 1 | 1, 0x96 << 1 | 1]),
        i2c_case("i2c", "1 MHz write 0x50: 00 FF 55", "i_c", 1000, [W(A50W, s=1), W(0x00), W(0xFF), W(0x55, p=1)],
                 [("S", [(A50W, 1), (0x00, 1), (0xFF, 1), (0x55, 1)], True)], rx_want=[A50W << 1 | 1, 1, 0xFF << 1 | 1, 0x55 << 1 | 1]),
        i2c_case("i2c", "400 kHz repeated START, 2-byte read (ACK then NACK)", "i_d", 400,
                 [W(A50W, s=1), W(A50R, s=1), I2C.word(0xFF << 1 | 0), I2C.word(0xFF << 1 | 1, p=1)],
                 [("S", [(A50W, 1)], False), ("Sr", [(A50R, 1), (0xFF, 0), (0xFF, 1)], True)],
                 rx_want=[A50W << 1 | 1, A50R << 1 | 1, 0xFF << 1, 0xFF << 1 | 1]),
        i2c_case("i2c", "400 kHz ACK checked, nobody answers: STOP after the address", "i_e", 400,
                 [W(A50W, s=1, c=1), W(0x11, c=1), W(0x22, c=1, p=1)], [("S", [(A50W, 1)], True)], rx_want=[A50W << 1 | 1, I2C.EV_NACK]),
        i2c_case("i2c", "with slave, 400 kHz write 0x4C: 5A C3, ACK checked", "i_f", 400,
                 [W(AW, s=1, c=1), W(0x5A, c=1), W(0xC3, c=1, p=1)], [("S", [(AW, 0), (0x5A, 0), (0xC3, 0)], True)],
                 slave=[ADR], rx_want=[AW << 1, 0x5A << 1, 0xC3 << 1], partner_want=[I2C.EV_ADDR | AW, 0x5A, 0xC3, I2C.EV_STOP]),
        i2c_case("i2c", "with slave, 100 kHz write 0x4C: 81", "i_g", 100,
                 [W(AW, s=1, c=1), W(0x81, c=1, p=1)], [("S", [(AW, 0), (0x81, 0)], True)],
                 slave=[ADR], rx_want=[AW << 1, 0x81 << 1], partner_want=[I2C.EV_ADDR | AW, 0x81, I2C.EV_STOP]),
        i2c_case("i2c", "with slave, 400 kHz read 2 bytes from the slave", "i_h", 400,
                 [W(AR, s=1, c=1), I2C.word(0xFF << 1 | 0), I2C.word(0xFF << 1 | 1, p=1)], [("S", [(AR, 0), (0xB7, 0), (0x2E, 1)], True)],
                 slave=[ADR, 0xB7, 0x2E], rx_want=[AR << 1, 0xB7 << 1, 0x2E << 1 | 1],
                 partner_want=[I2C.EV_ADDR | AR, I2C.EV_RACK, I2C.EV_RACK | 1, I2C.EV_STOP]),
        i2c_case("i2c", "with slave, repeated START write then read", "i_i", 400,
                 [W(AW, s=1, c=1), W(AR, s=1, c=1), I2C.word(0xFF << 1 | 1, p=1)],
                 [("S", [(AW, 0)], False), ("Sr", [(AR, 0), (0x69, 1)], True)],
                 slave=[ADR, 0x69], rx_want=[AW << 1, AR << 1, 0x69 << 1 | 1], partner_want=[I2C.EV_ADDR | AW, I2C.EV_SR, I2C.EV_ADDR | AR, I2C.EV_RACK | 1]),
        i2c_case("i2c", "WRONG: SCL low phase too short", "i_x", 400, [W(A50W, s=1), W(0xA5, p=1)],
                 [("S", [(A50W, 1), (0xA5, 1)], True)], wrong=("short_low",)),
    ]
    # ---- SMBus with PEC: the check byte comes from the independent CRC model
    pec = lambda bs: CRC.make("CRC-8/SMBUS").of(bytes(bs))                          # noqa: E731
    PW = I2C.pec_word
    p1 = pec([AW, 0x10, 0xAB])
    p2 = pec([AW, 0x42])
    p3 = pec([AW, 0x07, 0x99])
    out += [
        i2c_case("smbus", "400 kHz Write Byte + PEC (ACK not checked)", "m_a", 400,
                 [PW(AW << 1 | 1, s=1, crc_rst=1), PW(0x10 << 1 | 1), PW(0xAB << 1 | 1), PW(1, p=1, pec_send=1)],
                 [("S", [(AW, 1), (0x10, 1), (0xAB, 1), (p1, 1)], True)], pec=True),
        i2c_case("smbus", "100 kHz Send Byte + PEC", "m_b", 100,
                 [PW(AW << 1 | 1, s=1, crc_rst=1), PW(0x42 << 1 | 1), PW(1, p=1, pec_send=1)],
                 [("S", [(AW, 1), (0x42, 1), (p2, 1)], True)], pec=True),
        i2c_case("smbus", "with slave, 400 kHz Write Byte + PEC, all acknowledged", "m_c", 400,
                 [PW(AW << 1 | 1, s=1, c=1, crc_rst=1), PW(0x07 << 1 | 1, c=1), PW(0x99 << 1 | 1, c=1), PW(1, c=1, p=1, pec_send=1)],
                 [("S", [(AW, 0), (0x07, 0), (0x99, 0), (p3, 0)], True)], pec=True, slave=[ADR],
                 rx_want=[AW << 1, 0x07 << 1, 0x99 << 1, p3 << 1], partner_want=[I2C.EV_ADDR | AW, 0x07, 0x99, p3]),
        i2c_case("smbus", "WRONG: the PEC byte is not the CRC", "m_x", 400,
                 [PW(AW << 1 | 1, s=1, crc_rst=1), PW(0x10 << 1 | 1), PW(0xAB << 1 | 1), PW(1, p=1, pec_send=1)],
                 [("S", [(AW, 1), (0x10, 1), (0xAB, 1), (p1, 1)], True)], pec=True, wrong=("no_send",)),
    ]
    return out


# ------------------------------------------------------------------------------------------------ Stage 1 again, on either engine
def stage1_cases():
    out = []
    for c in ST1.cases():
        def build(e, swap, c=c):
            return [Side(e, c["words"], c["pads"], swap, c["data"])]
        out.append(dict(group="stage1", name=f"{c['group']}: {c['name']}", tag=c["tag"], build=build, trigger=c["trigger"],
                        judge=c["judge"], wrong=c["wrong"], rx=None))
    return out


# ------------------------------------------------------------------------------------------------ both engines at once
def with_prefix(words, prefix):
    jumps = {A.OPCODE[j] for j in A.JUMP_OPS}
    moved = [(w & ~0xFF) | ((w & 0xFF) + len(prefix)) if w >> 27 in jumps else w for w in words if w != HALT]
    return list(prefix) + moved


def both_cases(table):
    """Engine 1 waits for a pad that engine 0 pulls low as its first action, so both transmissions start within a few clocks."""
    def pick(tag):
        return next(c for c in table if c["tag"] == tag)
    pairs = [("uart_a", 0, "spi_m0", 4, 2, 0), ("spi_m3", 0, "uart_b", 4, 0, 7), ("i_a", 0, "ws_a", 4, 0, 1), ("s_a", 0, "j_a", 0, 2, 0)]
    out = []
    for tag0, sw0, tag1, sw1, sync_pad, wait_pin in pairs:
        c0, c1 = pick(tag0), pick(tag1)

        def build(c0=c0, c1=c1, sw0=sw0, sw1=sw1, sync_pad=sync_pad, wait_pin=wait_pin):
            s0 = c0["build"](0, sw0)[0]
            s1 = c1["build"](1, sw1)[0]
            s0.words = with_prefix(s0.words, [A.word("DIRO", sync_pad ^ sw0)])      # drives low: the "go" signal
            s0.pads = s0.pads + [sync_pad ^ sw0]
            s1.words = with_prefix(s1.words, [A.word("WAIT", 4), A.word("WAITL", wait_pin)])
            inputs = s1.inputs or {i: i ^ sw1 for i in range(8)}
            inputs = dict(inputs)
            inputs[wait_pin] = sync_pad
            s1.inputs = inputs
            assert not set(s0.phys()) & set(s1.phys()), "the two engines would share a pad"
            return [s1, s0]
        out.append(dict(group="both", name=f"{c0['name'][:34]}  +  {c1['name'][:34]}", tag=f"two_{tag0}_{tag1}", build2=build,
                        sync=sync_pad, parts=[(0, c0, sw0), (1, c1, sw1)], wrong=False))
    return out


# ------------------------------------------------------------------------------------------------ main
def record(name, ok, line):
    results.append((name, ok, line))
    print(f"  {'OK  ' if ok else 'FAIL'}  {name:78s} {line}", flush=True)


def run_case(chip, c, e):
    swap = 4 if e else 0
    label = f"engine {e}: {c['name']}"
    tag = f"{c['tag']}_e{e}"
    sides = c["build"](e, swap)
    master = sides[-1]
    shot, rx = transmit(chip, tag, sides, c["trigger"] ^ master.swap, join=c.get("join", 0))
    probs = pin_problems(shot, sides)
    view = View(shot, master.swap, partner_swap=sides[0].swap if c.get("partner") else None, wired=c.get("wired", ()) if c.get("partner") else ())
    more, text = c["judge"](view)
    probs += more
    capture = os.path.basename(shot.path)
    if c["wrong"]:
        record(label, bool(probs), (f"rejected: {probs[0]}" if probs else "NOT REJECTED") + f"   [{capture}]")
        return
    record(label, not probs, (text if not probs else "; ".join(probs[:3])) + f"   [{capture}]")
    if c.get("rx"):
        got = rx[master.eng]
        ok, why = c["rx"](got, rx[sides[0].eng]) if c.get("partner") else c["rx"](got)
        record(label + " (PC-checked)", ok, why)


def run_both(chip, c):
    sides = c["build2"]()
    s1, s0 = sides
    shot, _ = transmit(chip, c["tag"], sides, c["sync"])
    probs = pin_problems(shot, sides)
    texts = []
    for eng, part, swap in c["parts"]:
        v = View(shot, swap)
        if eng == 0:                                            # the sync pad is not part of engine 0's protocol
            keep = ~(1 << (c["sync"] ^ swap)) & 0xFF
            v._oe = [x & keep for x in v._oe]
        more, text = part["judge"](v)
        probs += [f"engine {eng}: {m}" for m in more]
        texts.append(f"e{eng} {text[:70]}")
    # did the two really overlap in time?
    spans = []
    for s in (s0, s1):
        mask = sum(1 << p for p in s.phys() if p != c["sync"])
        pads = shot.bus("pad")
        edges = [t for t in range(1, shot.n) if (pads[t] ^ pads[t - 1]) & mask]
        spans.append((edges[0], edges[-1]) if edges else (0, 0))
    overlap = min(spans[0][1], spans[1][1]) - max(spans[0][0], spans[1][0])
    if overlap <= 0:
        probs.append(f"the two transmissions did not overlap in time (spans {spans})")
    record("both engines: " + c["name"], not probs,
           ("; ".join(texts) + f"; overlap {overlap * CLOCK_NS / 1000:.1f} us" if not probs else "; ".join(probs[:3])) + f"   [{os.path.basename(shot.path)}]")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--port", required=True)
    ap.add_argument("--only", help="comma-separated groups: jtag,swd,i2c,smbus,stage1,both")
    ap.add_argument("--engines", default="0,1")
    ap.add_argument("--case", help="only these tags")
    a = ap.parse_args()
    table = jtag_cases() + swd_cases() + i2c_cases() + stage1_cases()
    groups = a.only.split(",") if a.only else ["jtag", "swd", "i2c", "smbus", "stage1", "both"]
    todo = [c for c in table if c["group"] in groups]
    if "both" in groups:
        todo += both_cases(table)
    if a.case:
        todo = [c for c in todo if c["tag"] in a.case.split(",")]
    engines = [int(x) for x in a.engines.split(",")]
    total = sum(1 if c["group"] == "both" else len(engines) for c in todo)
    done, t0 = 0, time.time()
    with SerialLink(a.port) as link:
        chip = S.ShmemHost(link)
        chip.resync2()
        release_all(chip)
        try:
            group = None
            for c in todo:
                for e in ([None] if c["group"] == "both" else engines):
                    if c["group"] != group:
                        group = c["group"]
                        print(group.upper(), flush=True)
                    done += 1
                    try:
                        run_both(chip, c) if e is None else run_case(chip, c, e)
                    except (CaptureError, C.HostError, IOError) as ex:
                        record(("both engines: " if e is None else f"engine {e}: ") + c["name"], False, f"NO RESULT: {type(ex).__name__}: {ex}")
                        chip.resync2()
                    left = (time.time() - t0) / done * (total - done)
                    print(f"PROGRESS {done}/{total}, about {left / 60:.1f} min left", flush=True)
        finally:
            release_all(chip)
    bad = [r for r in results if not r[1]]
    cap = sum(1 for r in results if "(PC-checked)" not in r[0])
    print(f"RESULT hw_stage2: {'PASS' if results and not bad else 'FAIL'}   ({len(results) - len(bad)} of {len(results)} checks as expected; "
          f"{cap} judged on SignalTap, {len(results) - cap} PC-checked)")
    for r in bad:
        print("  NOT AS EXPECTED:", r[0], "|", r[2][:250])
    return 1 if bad or not results else 0


if __name__ == "__main__":
    sys.exit(main())
