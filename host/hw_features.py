#!/usr/bin/env python3
"""Every feature of the chip on the board (quartus/chip_pico + Pico bridge; nothing wired; SignalTap window closed).

    python host/hw_features.py --port COM7 [--only 1,2,...] [--programs 300]

These are PC-CHECKED tests: the PC compares the chip's replies and, through the FPGA's JTAG controls, the chip's pins with
expectations taken from docs/HOST_INTERFACE.md, instructions.md, host/isa_model.py, host/crc_model.py and the protocol rules, not from
the chip itself. (Protocol transmissions are judged on SignalTap by host/hw_stage1.py and hw_stage2.py.)
Receivers and slaves get their partner INSIDE the FPGA: input selection (one engine reads the other's pad) or a virtual wire
between pad k and k+4. Nothing outside the FPGA is involved.
"""
import argparse
import collections
import os
import random
import sys
import time

os.environ["PROTO_FCLK"] = "40e6"
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import asm as A                                          # noqa: E402
import can_prog as CAN                                   # noqa: E402
import chip_host as C                                    # noqa: E402
import crc_model as CRC                                  # noqa: E402
import i2c_prog as I2C                                   # noqa: E402
import isa_diff_test as DIFF                             # noqa: E402
import isa_model as M                                    # noqa: E402
import la_host as L                                      # noqa: E402
import la_model as LM                                    # noqa: E402
import modbus_prog as MB                                 # noqa: E402
import shmem_host as S                                   # noqa: E402
import spi_prog as SP                                    # noqa: E402
import uart_rx_prog as URX                               # noqa: E402
import uart_workload as UTX                              # noqa: E402
from hw_common import HALT, FCLK, image, drain, release_all, flush, place, go, run_stream   # noqa: E402
from hw_link import HardwareLink                         # noqa: E402

CTRL, TXD, RXD = 0x000, 0x200, 0x204
E = C.ENG_BASE
OP_W, OP_R, OP_N = C.OP2_WRITE, C.OP2_READ, C.OP2_NOP
passed = collections.Counter()
failed = []
section = ""


def check(name, cond, detail=""):
    if cond:
        passed[section] += 1
    else:
        failed.append(f"{section}: {name}  {detail}")
        print(f"    FAIL {name}   {detail}", flush=True)


def asm(build):
    a = A.Asm()
    a.REGION()
    build(a)
    return a


def img_of(build, origin=0, name="t"):
    return S.Image.from_asm(name, asm(build), origin=origin)


def run_prog(chip, eng, build, origin=None, tx=(), want=None, timeout=2.0):
    """Load a program written for the test, start it, collect its RX words until it halts."""
    flush(chip, eng)
    img = img_of(build, origin=(0 if eng == 0 else 300) if origin is None else origin)
    chip.stop(eng)
    chip.load_image(img)
    chip.write(E[eng] + S.START, img.origin, check=True)
    go(chip, eng, img, tx[:4])
    got, rest, t0 = [], list(tx[4:]), time.time()
    while time.time() - t0 < timeout:
        if rest and chip.push_tx(eng, rest[0]):
            rest.pop(0)
        w = chip.pop_rx(eng)
        if w is not None:
            got.append(w)
            continue
        c = chip.ctrl(eng)
        if c["halted"] and not chip.status().rx_avail[eng]:
            break
        if want is not None and len(got) >= want and not rest:
            break
    c = chip.ctrl(eng)
    chip.stop(eng)
    return got, c


# =============================================================================================== 1 link and exactly-once on shared memory
def t_link(chip, link, a):
    cap = chip.read(C.CAP_ADDR)
    check("CAPABILITY: 2 engines, 512 shared words, FIFO depth 4", (cap & 0xFF, cap >> 8 & 0xFFFF, cap >> 28) == (2, 512, 4), hex(cap))
    check("ID and VERSION", chip.read(C.ID_ADDR) == 0x50454D31 and chip.read(C.VERSION_ADDR) == 0x201)

    def echo(a_):
        a_.label("l")
        a_.RGET(0, "TXF")
        a_.ALU("ADD", 0, imm=1)
        a_.RPUT("RXF", 0)
        a_.JMP("l")
    for eng in (0, 1):
        flush(chip, eng)
        img = img_of(echo, origin=eng * 300)
        chip.start(eng, img)
        seq = chip.new_seq2()
        push = C.ChipHost.frame2_bytes(OP_W, seq, E[eng] + TXD, 100)
        chip.cmd_seq = seq
        for _ in range(3):
            chip.exchange2(push)                                    # the reply was "lost" twice: the identical frame again
        r = chip.fetch2(seq)
        time.sleep(0.01)
        got = drain(chip, eng)
        check(f"engine {eng}: a push sent three times runs once", r is not None and r.code == 0 and got == [101], str(got))
        chip.write2(E[eng] + TXD, 20)
        chip.write2(E[eng] + TXD, 30)
        time.sleep(0.01)
        chip.write2(C.SCRATCH_ADDR, 0x600DF00D)
        s0 = chip.new_seq2()
        chip.cmd_seq = s0
        chip.exchange2(C.ChipHost.frame2_bytes(OP_R, s0, C.SCRATCH_ADDR))
        seq = chip.new_seq2()
        pop = C.ChipHost.frame2_bytes(OP_R, seq, E[eng] + RXD)
        chip.cmd_seq = seq
        r_a, r_b = chip.exchange2(pop), chip.exchange2(pop)
        check(f"engine {eng}: each reply shows the previous command's result", r_a.seq == s0 and r_a.data == 0x600DF00D, repr(r_a))
        check(f"engine {eng}: a retried frame shows the same older result", (r_b.seq, r_b.data) == (r_a.seq, r_a.data) and r_b.last_seq == seq)
        r_c = chip.fetch2(seq)
        r_n = chip.exchange2(chip.nop2())
        check(f"engine {eng}: the pop ran once (21), NOPs repeat it", r_c is not None and r_c.data == 21 and r_n.data == 21)
        check(f"engine {eng}: the next pop is 31", chip.read2(E[eng] + RXD) == 31)
        code = chip.cmd2(OP_W, 0x0400 + 4 * img.origin, 0).code
        check(f"engine {eng}: writing into its running window is refused (code 4)", code == 4, str(code))
        # a pipelined stream: one frame per word
        chip.pipeline2([(OP_W, E[eng] + TXD, k) for k in range(4)])
        time.sleep(0.01)
        res = chip.pipeline2([(OP_R, E[eng] + RXD, 0) for _ in range(4)])
        check(f"engine {eng}: pipelined stream in order", [r.data for r in res] == [1, 2, 3, 4], str([r.data for r in res]))
        chip.stop(eng)
        chip.clear_err()
    check("no error flag left", not chip.status().err)


# =============================================================================================== 2 STATUS, error flag, error counters
def t_status(chip, link, a):
    st = chip.status()
    check("idle STATUS: alive only", st.raw == 0x80, hex(st.raw))

    def hold_loop(a_):
        a_.label("l")
        a_.JMP("l")
    for e in (0, 1):
        flush(chip, e)
        chip.start(e, img_of(hold_loop, origin=e * 300))
        check(f"RUN bit of engine {e}", chip.status().run[e] == 1 and chip.status().run[1 - e] == 0)
        chip.stop(e)
        for k in range(4):
            check(f"push {k + 1} into engine {e}'s TX FIFO accepted", chip.push_tx(e, k))
        check(f"tx_full bit of engine {e} after 4 words", chip.status().tx_full[e] == 1 and chip.status().tx_full[1 - e] == 0)
        check(f"a fifth push is not taken, and is not an error", not chip.push_tx(e, 9) and not chip.status().err)
        flush(chip, e)
        check(f"pop from engine {e}'s empty RX FIFO: nothing, not an error", chip.pop_rx(e) is None and not chip.status().err)

        def one(a_):
            a_.PUSHI(7)
            a_.HALT()
        chip.start(e, img_of(one, origin=e * 300))
        time.sleep(0.01)
        check(f"rx_data bit of engine {e}", chip.status().rx_avail[e] == 1 and chip.status().rx_avail[1 - e] == 0)
        check(f"... and it clears after the pop", chip.pop_rx(e) == 7 and chip.status().rx_avail[e] == 0)
        chip.stop(e)

    def raw7(op, addr, data):
        link.transfer(bytes([op, addr >> 8 & 255, addr & 255]) + data.to_bytes(4, "big"))

    chip.clear_err()
    running = img_of(hold_loop, origin=0)
    sources = [("unknown operation (7-byte frame)", lambda: raw7(0x07, 0, 0)),
               ("wrong length (6 bytes)", lambda: link.transfer(bytes([1, 0, 12, 0, 0, 0]))),
               ("unmapped address", lambda: raw7(0x02, 0x0F00, 0)),
               ("unaligned address", lambda: raw7(0x02, 0x000D, 0)),
               ("reserved bit set in a CTRL write", lambda: raw7(0x01, 0x1000, 2)),
               ("write to a read-only register", lambda: raw7(0x01, 0x0000, 1)),
               ("pad owner code 3", lambda: raw7(0x01, C.pad_addr(2), 3)),
               ("frame cut in the middle of a byte (51 bits)", lambda: link.transfer_bits(51, 1))]
    for name, action in sources:
        before = chip.read(C.SCRATCH_ADDR)
        action()
        st = chip.status()
        check(f"error flag set by: {name}", st.err, hex(st.raw))
        chip.write(C.IRQ, 1 << 6)
        check(f"... cleared by writing IRQ bit 6, nothing else changed", not chip.status().err and chip.read(C.SCRATCH_ADDR) == before)
    chip.start(0, running)
    chip.claim_pad(3, 0)
    raw7(0x01, 0x0400, 0)
    check("error flag set by: instruction write into a running window", chip.status().err)
    chip.clear_err()
    raw7(0x01, C.pad_addr(3), 0)
    check("error flag set by: reconfiguring a pad of a running engine", chip.status().err and chip.pad(3)["owner"] == 1)
    chip.clear_err()
    chip.stop(0)
    chip.write(C.pad_addr(3), 0)
    link.ctl.set(ui=0b00001)                                        # HOLD high
    raw7(0x01, 0x1000, 1)
    check("error flag set by: RUN = 1 while HOLD", chip.status().err and chip.status().run[0] == 0)
    link.ctl.set(ui=0)
    chip.clear_err()
    link.s.write(b"F \n")                                           # an empty CS_N pulse
    link.s.readline()
    check("an empty CS_N pulse is not an error", not chip.status().err)
    # error counters: each kind, saturation, clear
    chip.write(C.ERRCNT_ADDR, 0)
    chip.resync2()
    bad = bytearray(chip.frame2_bytes(OP_W, chip.new_seq2(), C.SCRATCH_ADDR, 0xDEAD))
    bad[5] ^= 1
    for _ in range(300):
        link.transfer(bytes(bad))
    v = chip.read(C.ERRCNT_ADDR)
    check("CRC error counter saturates at 255 after 300 damaged frames", v & 255 == 255, hex(v))
    check("none of them executed", chip.read(C.SCRATCH_ADDR) != 0xDEAD)
    for _ in range(3):
        link.transfer(bytes(bad[:11]))
    v = chip.read(C.ERRCNT_ADDR)
    check("length error counter counts short frames", v >> 8 & 255 == 3, hex(v))
    chip.write(C.ERRCNT_ADDR, 12345)
    check("any write to ERRCNT clears all counters", chip.read(C.ERRCNT_ADDR) == 0)
    chip.clear_err()
    chip.resync2()


# =============================================================================================== 3 engine control, windows, faults
def t_engine(chip, link, a):
    full = (0, 512)
    for e in (0, 1):
        o = e * 300
        flush(chip, e)

        def halts(a_):
            a_.NOP()
            a_.NOP()
            a_.HALT()
        img = img_of(halts, origin=o)
        chip.start(e, img)
        c = chip.wait_halt(e)
        check(f"engine {e}: HALT -> halted, no fault, PC on the HALT", c["halted"] and not c["fault"] and c["pc"] == (o + 3) & 255, str(c))
        check(f"engine {e}: REGION register = window of the image", chip.region(e) == img.window, str(chip.region(e)))
        check(f"engine {e}: START refused while running", chip.cmd2(OP_W, E[e] + S.START, 0).code == 4)
        chip.stop(e)
        check(f"engine {e}: held -> REGION = whole memory, halted flag gone", chip.region(e) == full and not chip.ctrl(e)["halted"])
        traps = [("reserved opcode 31", [31 << 27]), ("ALU function 13", [A.word("ALU", 13 << 23)]),
                 ("CRC operation 7", [A.word("CRC", 7 << 24)]), ("LINE operation 6", [A.word("LINE", 6 << 24)]),
                 ("RPUT destination 7", [A.word("RPUT", 7 << 4)]), ("second REGION", [A.word("REGION", 0 | 512 << 9)])]
        for name, words in traps:
            flush(chip, e)
            got = S.Image("trap", [A.word("REGION", o | (o + 3) << 9), *words, HALT], o)
            chip.start(e, got, verify=False)
            c = chip.wait_halt(e)
            time.sleep(0.005)
            again = chip.ctrl(e)
            check(f"engine {e}: {name} faults and freezes the PC", c["halted"] and c["fault"] and again["pc"] == c["pc"] == (o + 1) & 255, str(c))
            chip.stop(e)
        chip.stop(e)
        chip.load_imem(o, [A.word("REGION", o | (o + 2) << 9), A.word("NOP"), A.word("NOP")])
        chip.write(E[e] + S.START, o, check=True)
        chip.run(e)
        c = chip.wait_halt(e)
        check(f"engine {e}: a fetch past its window faults", c["fault"], str(c))
        chip.stop(e)
        chip.load_imem(o, [A.word("REGION", 0 | 513 << 9), HALT])
        chip.run(e)
        c = chip.wait_halt(e)
        check(f"engine {e}: a window beyond word 512 faults", c["fault"], str(c))
        chip.stop(e)
    spin = lambda a_: (a_.label("l"), a_.JMP("l"))
    chip.start(0, img_of(spin, origin=0))
    chip.start(1, img_of(spin, origin=300))
    r1 = chip.cmd2(OP_R, 0x0400 + 4 * 100).code
    r2 = chip.cmd2(OP_W, 0x0400 + 4 * 100, 0).code
    check("both engines running: memory read and write refused", r1 != 0 and r2 != 0, f"{r1} {r2}")
    chip.stop(0)
    chip.stop(1)
    chip.clear_err()


# =============================================================================================== 4 FIFO behaviour
def t_fifo(chip, link, a):
    for e in (0, 1):
        flush(chip, e)

        def take(a_):
            a_.PULL()
            a_.HALT()
        chip.start(e, img_of(take, origin=e * 300))
        time.sleep(0.01)
        c1 = chip.ctrl(e)
        check(f"engine {e}: PULL on an empty TX FIFO stalls", not c1["halted"] and c1["pc"] == (e * 300 + 1) & 255, str(c1))
        chip.push_tx(e, 1)
        check(f"engine {e}: ... and goes on when a word arrives", chip.wait_halt(e)["halted"])
        chip.stop(e)

        def five(a_):
            for k in range(5):
                a_.PUSHI(10 + k)
            a_.HALT()
        chip.start(e, img_of(five, origin=e * 300))
        time.sleep(0.01)
        c1 = chip.ctrl(e)
        check(f"engine {e}: the 5th PUSH into a full RX FIFO stalls", not c1["halted"] and c1["pc"] == (e * 300 + 5) & 255, str(c1))
        got = [chip.pop_rx(e)]
        check(f"engine {e}: ... one pop frees it", chip.wait_halt(e)["halted"])
        got += drain(chip, e)
        check(f"engine {e}: all five in order (depth 4)", got == [10, 11, 12, 13, 14], str(got))
        chip.stop(e)

        def levels(a_):
            a_.WAIT(400000)
            a_.RGET(0, "FIFO")
            a_.RPUT("RXF", 0)
            a_.HALT()
        chip.stop(e)
        img = img_of(levels, origin=e * 300)
        chip.load_image(img)
        chip.write(E[e] + S.START, img.origin, check=True)
        go(chip, e, img, [1, 2, 3])
        chip.wait_halt(e)
        v = chip.pop_rx(e)
        check(f"engine {e}: RGET FIFO reports 3 words queued", v is not None and v & 7 == 3, str(v))
        flush(chip, e)


# =============================================================================================== 5 CRC unit: the published catalogue
def load32(a_, r, v):
    a_.LDI(r, v >> 16 & 0xFFFF)
    a_.ALU("SHL", r, imm=16)
    a_.ALU("OR", r, imm=v & 0xFFFF)


def t_crc(chip, link, a):
    names = list(CRC.CATALOGUE)
    for k, name in enumerate(names):
        width, poly, init, refin, refout, xorout, want = CRC.CATALOGUE[name]
        e = k % 2

        def prog(a_):
            for op, v in (("POLY", poly), ("INIT", init), ("XOR", xorout), ("FMT", (width - 1) | refin << 5 | refout << 6)):
                load32(a_, 1, v)
                a_.CRC(op, 1)
            a_.CRC("RST")
            for ch in b"123456789":
                a_.LDI(2, ch)
                a_.CRC("BYTE", 2)
            a_.RGET(3, "CRC")
            a_.RPUT("RXF", 3)
            a_.HALT()
        got, c = run_prog(chip, e, prog)
        check(f"{name} on engine {e}: check value 0x{want:X}", got == [want] and not c["fault"], f"got {[hex(g) for g in got]}")
    # the bit-by-bit operation must agree with the byte operation
    width, poly, init, refin, refout, xorout, want = CRC.CATALOGUE["CRC-16/MODBUS"]
    for e in (0, 1):
        def bits(a_):
            for op, v in (("POLY", poly), ("INIT", init), ("XOR", xorout), ("FMT", (width - 1) | refin << 5 | refout << 6)):
                load32(a_, 1, v)
                a_.CRC(op, 1)
            a_.CRC("RST")
            for ch in b"123456789":
                a_.LDI(2, ch)
                for _ in range(8):
                    a_.CRC("BIT", 2)
                    a_.ALU("SHR", 2, imm=1)
            a_.RGET(3, "CRC")
            a_.RPUT("RXF", 3)
            a_.HALT()
        got, _ = run_prog(chip, e, bits)
        check(f"CRC BIT operation on engine {e} (CRC-16/MODBUS, 72 single bits)", got == [want], f"got {[hex(g) for g in got]}")


# =============================================================================================== 6 instruction set: random programs
DUMP_SRC = ("OSR", "ISR", "LC", "CRC")


def isa_program(rnd, L_):
    """A random body (the generator of host/isa_diff_test.py, without the instructions whose result depends on wall-clock time), then
    an epilogue that hands every register and the shifters, loop counter and CRC value to the PC."""
    body = []
    while len(body) < L_:
        w = DIFF.rnd_word(rnd, L_ + 1)
        op, operand = w >> 27, w & 0x7FFFFFF
        name = A.NAME.get(op)
        if name in ("LINE", "TSTAMP", "REGION"):
            continue                                  # bus timing, free-running counter, windows: tested separately
        if name == "RGET" and operand >> 4 & 7 in (6, 7):
            continue                                  # line coder status, FIFO levels (depend on when the PC reads)
        if name == "WAITR":
            continue                                  # a random register can mean a wait of seconds
        if name == "HALT":
            w = A.word("JMP", L_)                     # leave through the epilogue
        body.append(w)
    end = [A.enc_rput("RXF", r) for r in range(8)]
    for src in DUMP_SRC:
        end += [A.enc_rget(0, src), A.enc_rput("RXF", 0)]
    return body + end + [HALT]


def t_isa(chip, link, a):
    rnd = random.Random(a.seed)
    cover = collections.Counter()
    n_done = n_try = n_trap = 0
    per_engine = collections.Counter()
    bad = []
    while n_done < a.programs and n_try < a.programs * 20:
        n_try += 1
        e = n_done % 2
        origin = e * 256
        words = isa_program(rnd, rnd.randint(12, 40))
        tx = [rnd.getrandbits(32) for _ in range(4)]
        pins = rnd.getrandbits(8)
        img = image(words, origin)
        mem = M.SharedImem()
        mem.load(origin, img.words)
        model = M.Engine([], shared=mem, start=origin)
        model.tx = list(tx)
        want = []
        for _ in range(4000):
            drain_now = bool(model.rx)
            if drain_now:
                want.append(model.rx[0])
            model.step(pin_in=pins, rx_rd=drain_now)
            if model.halted and not model.rx:
                break
        if not model.halted:
            continue                                  # loops for ever or waits for something that never comes: not a usable test
        flush(chip, e)
        link.ctl.set(isolate=1, stim_val=pins, stim_en=0)       # the chip's pin inputs are exactly `pins`, as in the model
        chip.stop(e)
        chip.load_image(img, verify=False)
        chip.write(E[e] + S.START, origin, check=True)
        go(chip, e, img, tx)
        got, t0 = [], time.time()
        while time.time() - t0 < 3:
            w = chip.pop_rx(e)
            if w is not None:
                got.append(w)
                continue
            c = chip.ctrl(e)
            if c["halted"] and not chip.status().rx_avail[e]:
                break
        c = chip.ctrl(e)
        chip.stop(e)
        good = got == want and bool(c["halted"]) and bool(c["fault"]) == bool(model.fault) and c["pc"] == model.pc & 255
        if not good:
            bad.append((n_try, e, [hex(x) for x in got[:6]], [hex(x) for x in want[:6]], c, model.fault, model.pc))
        cover.update(model.cov)
        per_engine[e] += 1
        n_trap += model.fault
        n_done += 1
    link.ctl.set(isolate=0, stim_val=0)
    check(f"{n_done} random programs (engine 0: {per_engine[0]}, engine 1: {per_engine[1]}; {n_trap} end in a trap): RX words, fault flag and "
          f"final PC equal the instruction-set model", n_done >= a.programs and not bad, f"{len(bad)} differ, first: {bad[:2]}")
    ops = sorted(k for k in cover if isinstance(k, str))
    print(f"    coverage keys executed by the model: {len(cover)}")
    print("    " + ", ".join(f"{k}:{v}" for k, v in sorted(cover.items(), key=lambda kv: str(kv[0]))))


# =============================================================================================== 7 timestamp, trigger line
def t_tstamp(chip, link, a):
    for e in (0, 1):
        def ts(a_):
            a_.TSTAMP(0)
            for _ in range(10):
                a_.NOP()
            a_.TSTAMP(1)
            a_.ALU("SUB", 1, rs=0)
            a_.RPUT("RXF", 1)
            a_.TSTAMP(2)
            a_.WAIT(999)
            a_.TSTAMP(3)
            a_.ALU("SUB", 3, rs=2)
            a_.RPUT("RXF", 3)
            a_.HALT()
        got, _ = run_prog(chip, e, ts)
        check(f"engine {e}: TSTAMP counts clocks (10 NOPs apart = 11, WAIT 999 apart = 1001)", got == [11, 1001], str(got))
    for e in (0, 1):
        # WAITR rs holds the PC for R[rs] + 1 clocks
        def waitr(a_):
            for n in (0, 1, 7, 5000):
                a_.LDI(3, n)
                a_.TSTAMP(0)
                a_.WAITR(3)
                a_.TSTAMP(1)
                a_.ALU("SUB", 1, rs=0)
                a_.RPUT("RXF", 1)
            a_.HALT()
        got, _ = run_prog(chip, e, waitr)
        check(f"engine {e}: WAITR rs lasts R[rs]+1 clocks (0, 1, 7, 5000)", got == [n + 2 for n in (0, 1, 7, 5000)], str(got))
        # every JCC condition, taken and not taken, after CMP a, b: the rules of instructions.md
        pairs = [(5, 5), (7, 3), (3, 7), (0, 1), (0x8000, 1), (1, 0x8000)]
        rules = {"Z": lambda z, n, c: z, "NZ": lambda z, n, c: not z, "C": lambda z, n, c: c, "NC": lambda z, n, c: not c,
                 "N": lambda z, n, c: n, "NN": lambda z, n, c: not n, "GTU": lambda z, n, c: c and not z, "LEU": lambda z, n, c: z or not c}
        outcomes, wrong = set(), []
        for x, y in pairs:
            def conds(a_):
                a_.LDI(0, x)
                a_.LDI(1, y)
                a_.LDI(2, 0)
                for bit, name in enumerate(rules):
                    a_.ALU("CMP", 0, rs=1)
                    a_.JCC(name, f"t{bit}")
                    a_.JMP(f"n{bit}")
                    a_.label(f"t{bit}")
                    a_.ALU("OR", 2, imm=1 << bit)
                    a_.label(f"n{bit}")
                a_.RPUT("RXF", 2)
                a_.HALT()
            got, _ = run_prog(chip, e, conds)
            diff = (x - y) & 0xFFFFFFFF
            z, n_, c = diff == 0, diff >> 31 == 1, x >= y
            want = 0
            for bit, rule in enumerate(rules.values()):
                taken = bool(rule(z, n_, c))
                want |= taken << bit
                outcomes.add((bit, taken))
            if got != [want]:
                wrong.append((x, y, got, want))
        check(f"engine {e}: all 8 branch conditions, each both taken and not taken", not wrong and len(outcomes) == 16, f"{wrong[:3]} outcomes {len(outcomes)}")
    t1 = chip.read2(L.TS)
    time.sleep(0.5)
    t2 = chip.read2(L.TS)
    rate = (t2 - t1) % 2 ** 32 / 0.5
    check("free-running counter runs at the chip clock", 36e6 < rate < 46e6, f"about {rate / 1e6:.1f} MHz")


# =============================================================================================== 8 pin manager
def t_pins(chip, link, a):
    ctl = link.ctl
    release_all(chip)
    check("nothing is driven when nothing is claimed", ctl.probe()["uio_oe"] == 0)

    def drive(pattern_oe, pattern_out):
        def p(a_):
            for i in range(8):
                if pattern_out >> i & 1:
                    a_.SETH(i)
                else:
                    a_.SETLO(i)
            for i in range(8):
                if pattern_oe >> i & 1:
                    a_.DIRO(i)
            a_.label("l")
            a_.JMP("l")
        return p
    for e in (0, 1):
        for swap in (0, 5):
            flush(chip, e)
            release_all(chip)
            for p_ in range(8):
                chip.claim_pad(p_, e, logical=p_ ^ swap)
            out = 0xB4 if swap == 0 else 0x2D
            chip.start(e, img_of(drive(0xFF, out), origin=e * 300))
            pr = ctl.probe()
            want = sum((out >> (p_ ^ swap) & 1) << p_ for p_ in range(8))
            check(f"engine {e}, remap XOR {swap}: pads carry its logical pins", pr["uio_oe"] == 0xFF and pr["pad"] == want, f"{pr['pad']:02X} want {want:02X}")
            check(f"engine {e}: PAD registers read back", all(chip.pad(p_)["owner"] == e + 1 and chip.pad(p_)["remap"] == swap for p_ in range(8)))
            chip.stop(e)
            check(f"engine {e}: stopping it releases every pad", ctl.probe()["uio_oe"] == 0)
        # open drain: a 1 releases the pad, a 0 drives it low
        release_all(chip)
        for p_ in range(8):
            chip.claim_pad(p_, e, od=True)
        chip.start(e, img_of(drive(0xFF, 0x5A), origin=e * 300))
        pr = ctl.probe()
        check(f"engine {e}: open-drain drives only the zeros", pr["uio_oe"] == 0xA5 and pr["uio_out"] & 0xA5 == 0 and pr["pad"] == 0x5A, str(pr))
        chip.stop(e)
        # violations: the engine enables pins it does not own
        release_all(chip)
        chip.claim_pad(0, e)
        chip.start(e, img_of(drive(0x0F, 0), origin=e * 300))
        v = chip.violations()
        check(f"engine {e}: VIOL records logical pins 1..3 it enabled without a pad", v[e] == 0x0E and v[1 - e] == 0, str(v))
        check(f"engine {e}: the violation raises IRQ bit 7", chip.read(C.IRQ) >> 7 & 1 == 1)
        chip.stop(e)
        chip.write(C.VIOL, 0xFFFF)
        check(f"engine {e}: VIOL cleared by writing ones", chip.violations() == (0, 0))
        # claim refused while the owner runs; allowed for another pad
        chip.start(e, img_of(drive(0x01, 1), origin=e * 300))
        code = chip.cmd2(OP_W, C.pad_addr(0), 0).code
        check(f"engine {e}: releasing a pad of the running owner is refused", code == 4 and chip.pad(0)["owner"] == e + 1, str(code))
        check(f"engine {e}: ... a free pad can still be claimed by the other engine", chip.cmd2(OP_W, C.pad_addr(6), 2 - e).code == 0)
        check(f"engine {e}: input selection refused while it runs", chip.cmd2(OP_W, C.isel_addr(e, 0), 3).code == 4)
        chip.stop(e)
        # uo_out[1..7] carrying engine pins
        release_all(chip)
        for k in range(1, 8):
            chip.claim_uo(k, e, logical=k)
        chip.start(e, img_of(drive(0xFF, 0x96), origin=e * 300))
        uo = ctl.probe()["uo_out"]
        check(f"engine {e}: uo_out[7:1] show its pins when claimed", uo & 0xFE == 0x96 & 0xFE, f"{uo:02X}")
        chip.stop(e)
    # input selection: every logical input of each engine from every physical input (pads and ui_in[7:3])
    release_all(chip)
    wrong = 0
    for e in (0, 1):
        for i in range(8):
            for phys in range(13):
                if (i + phys) % 3 and not (i == 0 or phys == 12):
                    continue
                chip.select_input(e, i, phys)

                def rd(a_):
                    a_.WAIT(4)                          # the input synchroniser restarts at 0 with the engine (instructions.md)
                    a_.RGET(0, "PIN")
                    a_.RPUT("RXF", 0)
                    a_.HALT()
                bit = 1 << phys
                for level in (1, 0):
                    pat = bit if level else 0x1FFF & ~bit
                    ctl.set(isolate=1, stim_val=pat & 255, ui=pat >> 8 & 31)
                    chip.set_misc(hold_en=0)           # ui_in[3] is HOLD: the patterns drive it high, so HOLD is switched off here
                    got, _ = run_prog(chip, e, rd)
                    if not got or got[0] >> i & 1 != level:
                        wrong += 1
                    ctl.set(isolate=0, stim_val=0, ui=0)
                    chip.set_misc()
                chip.select_input(e, i, i)
    check("input selection: logical inputs of both engines read the chosen pad or ui_in[7:3] pin", wrong == 0, f"{wrong} wrong readings")
    release_all(chip)


# =============================================================================================== 9 MISC and interrupts
def t_irq(chip, link, a):
    ctl = link.ctl
    release_all(chip)
    chip.write(C.IRQ, 0x1FF)
    check("MISC after release: hold, trigger and debug enables on", chip.read(C.MISC) & 7 == 7, hex(chip.read(C.MISC)))

    def irq_pin():
        return ctl.probe()["uo_out"] >> 1 & 1

    def spin(a_):
        a_.label("l")
        a_.JMP("l")

    def pushes(a_):
        a_.PUSHI(1)
        a_.label("l")
        a_.JMP("l")

    def halts(a_):
        a_.HALT()

    for e in (0, 1):
        for bit, name in ((e, "RX data"), (2 + e, "halted"), (4 + e, "fault")):
            flush(chip, e)
            chip.set_misc(irq_mask=1 << bit)
            chip.write(C.IRQ, 0xFF)
            check(f"{name} e{e}: source quiet, IRQ pin low", not chip.read(C.IRQ) >> bit & 1 and irq_pin() == 0)
            if name == "RX data":
                chip.start(e, img_of(pushes, origin=e * 300))
            elif name == "halted":
                chip.start(e, img_of(halts, origin=e * 300))
            else:
                chip.start(e, S.Image("f", [A.word("REGION", e * 300 | (e * 300 + 3) << 9), 31 << 27, HALT], e * 300), verify=False)
            time.sleep(0.005)
            check(f"{name} e{e}: IRQ bit {bit} set and uo_out[1] high", chip.read(C.IRQ) >> bit & 1 == 1 and irq_pin() == 1)
            chip.stop(e)
            drain(chip, e)
            chip.write(C.IRQ, 1 << bit)
            check(f"{name} e{e}: cleared by writing one, pin low again", not chip.read(C.IRQ) >> bit & 1 and irq_pin() == 0, hex(chip.read(C.IRQ)))
    chip.set_misc(irq_mask=1 << 6)
    chip.clear_err()
    check("management error: quiet", irq_pin() == 0)
    link.transfer(bytes([7, 0, 0, 0, 0, 0, 0]))
    check("management error: IRQ bit 6 and pin", chip.read(C.IRQ) >> 6 & 1 == 1 and irq_pin() == 1)
    chip.write(C.IRQ, 1 << 6)
    check("management error: cleared", irq_pin() == 0 and not chip.status().err)
    chip.set_misc(irq_mask=0)
    link.transfer(bytes([7, 0, 0, 0, 0, 0, 0]))
    check("with the mask at 0 a pending source does not reach the pin", chip.read(C.IRQ) >> 6 & 1 == 1 and irq_pin() == 0)
    chip.clear_err()
    chip.start(0, img_of(spin, origin=0))
    code = chip.cmd2(OP_W, C.MISC, 0).code
    check("MISC enable bits cannot change while an engine runs", code != 0 or chip.read(C.MISC) & 7 == 7, f"code {code}, MISC {chip.read(C.MISC):X}")
    check("the IRQ mask can change while an engine runs", chip.cmd2(OP_W, C.MISC, 7 | 0x04 << 16).code == 0 and chip.read(C.MISC) >> 16 == 4)
    chip.stop(0)
    release_all(chip)
    chip.clear_err()


# =============================================================================================== 10 HOLD, INPUTS, debug views
def t_hold_debug(chip, link, a):
    ctl = link.ctl
    release_all(chip)

    def drv(a_):
        a_.SETH(0)
        a_.DIRO(0)
        a_.label("l")
        a_.JMP("l")
    chip.claim_pad(0, 0)
    chip.claim_pad(4, 1, logical=0)
    chip.start(0, img_of(drv, origin=0))
    chip.start(1, img_of(drv, origin=300))
    check("both engines drive their pads", ctl.probe()["uio_oe"] == 0x11)
    ctl.set(ui=1)
    st = chip.status()
    check("HOLD: both RUN bits clear and every pad released", st.run == (0, 0) and ctl.probe()["uio_oe"] == 0, repr(st))
    check("HOLD: INPUTS shows it (bit 13 and ui_in[3])", chip.read(C.INPUTS) >> 13 & 1 == 1 and chip.read(C.INPUTS) >> 8 & 1 == 1)
    check("HOLD: RUN = 1 refused with code 4", chip.cmd2(OP_W, E[0], 1).code == 4)
    ctl.set(ui=0)
    time.sleep(0.01)
    check("HOLD released: engines stay held until RUN is written again", chip.status().run == (0, 0))
    chip.clear_err()
    chip._win = {0: None, 1: None}
    chip.set_misc(hold_en=0)
    chip.start(0, img_of(drv, origin=0))
    ctl.set(ui=1)
    check("hold_en = 0: the HOLD pin is ignored", chip.status().run[0] == 1 and ctl.probe()["uio_oe"] == 0x01)
    ctl.set(ui=0)
    chip.stop(0)
    release_all(chip)
    for pat, ui in ((0xA5, 0b01010), (0x5A, 0b10100)):
        chip.set_misc(hold_en=0)
        ctl.set(stim_en=0xFF, stim_val=pat, ui=ui)
        v = chip.read(C.INPUTS)
        check(f"INPUTS reads the pads and ui_in[7:3] ({pat:02X}, {ui:05b})", v & 255 == pat and v >> 8 & 31 == ui, hex(v))
    ctl.set(stim_en=0, stim_val=0, ui=0)
    chip.set_misc()

    def view():
        return ctl.probe()["uo_out"] >> 2

    def spin(a_):
        a_.label("l")
        a_.JMP("l")
    # view 0: heartbeat, error, RUN, halted-or-fault
    chip.clear_err()
    samples = [view() for _ in range(25)]
    time.sleep(0.45)
    samples += [view() for _ in range(5)]
    check("view 0: heartbeat bit toggles", {s & 1 for s in samples} == {0, 1})
    check("view 0: no error, nothing running", view() >> 1 == 0, f"{view():06b}")
    chip.start(0, img_of(spin, origin=0))
    check("view 0: RUN e0", view() >> 2 & 3 == 0b01, f"{view():06b}")
    chip.stop(0)

    def halts(a_):
        a_.HALT()
    chip.start(1, img_of(halts, origin=300))
    check("view 0: engine 1 running and halted", view() >> 2 == 0b1010, f"{view():06b}")
    chip.stop(1)
    link.transfer(bytes([7, 0, 0, 0, 0, 0, 0]))
    check("view 0: management error bit", view() >> 1 & 1 == 1)
    chip.clear_err()

    def sel(v):                                       # DBG_SEL = ui_in[7:5] = ui bits 4:2
        ctl.set(ui=v << 2)
    # views 1 / 2: the last SPI byte received (the last CRC byte of a v2 NOP)
    for v, shift in ((1, 0), (2, 4)):
        sel(v)
        frame = chip.nop2()
        link.transfer(frame)
        nib = view() & 15 if v == 1 else view() & 15
        check(f"view {v}: shows bits {'3:0' if v == 1 else '7:4'} of the last SPI byte received", nib == frame[-1] >> shift & 15, f"{view():06b}, byte {frame[-1]:02X}")
    chip.set_misc(hold_en=0)
    sel(3)
    ctl.set(stim_en=0xFF, stim_val=0x01)
    check("view 3: loopback of ui_in[7:3] and uio[0]", view() == (1 << 5 | (3 << 2)), f"{view():06b}")
    sel(5)
    ctl.set(stim_val=0x2D)
    check("view 5: uio[5:0]", view() == 0x2D, f"{view():06b}")
    for v in (4, 7):
        sel(v)
        check(f"view {v}: reads 0 (not built)", view() == 0, f"{view():06b}")
    ctl.set(stim_en=0, stim_val=0, ui=0)
    chip.set_misc(dbg_en=0, view=5)
    ctl.set(stim_en=0xFF, stim_val=0x13)
    check("dbg_en = 0: the view comes from MISC instead of the pins", view() == 0x13, f"{view():06b}")
    ctl.set(stim_en=0, stim_val=0)
    release_all(chip)
    chip.clear_err()


# =============================================================================================== 11 reset
def t_reset(chip, link, a):
    release_all(chip)
    marker = [0xC0DE0000 + i for i in range(4)]
    chip.load_imem(480, marker)
    chip.write(C.SCRATCH_ADDR, 0x77777777)
    chip.set_misc(irq_mask=0x55, hold_en=0)
    chip.claim_pad(2, 0)
    chip.select_input(1, 3, 9)
    chip.push_tx(0, 1)

    def drv(a_):
        a_.DIRO(2)
        a_.label("l")
        a_.JMP("l")
    chip.start(0, img_of(drv, origin=0))
    link.transfer(bytes([7, 0, 0, 0, 0, 0, 0]))              # leave the error flag set, for the reset to clear
    check("before reset: error flag set, a pad driven", chip.status().err and link.ctl.probe()["uio_oe"] == 0x04)
    link.reset()
    chip._win = {0: None, 1: None}
    chip.resync2()
    st = chip.status()
    check("after reset: STATUS 0x80 (engines held, FIFOs empty, no error)", st.raw == 0x80, hex(st.raw))
    check("after reset: no pad driven", link.ctl.probe()["uio_oe"] == 0)
    check("after reset: scratch, ERRCNT, VIOL zero", (chip.read(C.SCRATCH_ADDR), chip.read(C.ERRCNT_ADDR), chip.read(C.VIOL)) == (0, 0, 0))
    check("after reset: MISC = 7, pads unowned, input selection identity", chip.read(C.MISC) == 7 and chip.pad(2)["owner"] == 0
          and chip.read(C.isel_addr(1, 3)) == 3, f"{chip.read(C.MISC):X} {chip.read(C.isel_addr(1, 3))}")
    check("after reset: no interrupt pending, logic analyser idle", chip.read(C.IRQ) == 0 and chip.read2(L.CTRL) & 3 == 0, hex(chip.read(C.IRQ)))
    check("the instruction memory keeps its content (it is SRAM, not reset)", chip.read_imem(480, 4) == marker)


# =============================================================================================== 12 logic analyser
def t_la(chip, link, a):
    release_all(chip)
    la = L.LogicAnalyserHost(chip)
    r = lambda addr: chip.read2(addr)                                            # noqa: E731
    check("registers: DIV resets to 1", r(L.DIV) == 1)
    la.configure(trig="rise", chan=3, post_words=3, mask=0x00FF, value=0x5A)
    check("CONFIG / PATTERN / POST read back", r(L.CONFIG) == (2 << 2 | 3 << 5) and r(L.PATTERN) == 0x5A00FF and r(L.POST) == 3)
    check("refusals: reserved CONFIG bit, trigger type 5, CTRL reserved bit, bad address, TS read-only",
          [chip.cmd2(OP_W, L.CONFIG, 1 << 9).code, chip.cmd2(OP_W, L.CONFIG, 5 << 2).code, chip.cmd2(OP_W, L.CTRL, 4).code,
           chip.cmd2(OP_W, L.LA_BASE + 36, 0).code, chip.cmd2(OP_W, L.TS, 0).code] == [4, 4, 4, 2, 4])
    chip.frame(C.OP_READ, L.DATA)
    check("a 7-byte read of LA DATA is refused", chip.status().err)
    chip.clear_err()
    chip.resync2()

    def pattern(values, gaps, pins=8):
        """An engine program that puts `values` on uio[7:0] one after another; between two changes the instruction timing gives
        exactly len(writes) + WAIT + 1 clocks."""
        def p(a_):
            for i in range(pins):
                a_.SETLO(i)
            for i in range(pins):
                a_.DIRO(i)
            a_.WAIT(6_000_000)                          # 150 ms: the PC arms the analyser while the pins rest at 0
            prev = 0
            for v, g in zip(values, gaps):
                changed = [i for i in range(pins) if (v ^ prev) >> i & 1]
                assert len(changed) == 1
                if v >> changed[0] & 1:
                    a_.SETH(changed[0])
                else:
                    a_.SETLO(changed[0])
                a_.WAIT(g - 2)
                prev = v
            a_.label("l")
            a_.JMP("l")
        return p
    values, gaps = [0x08, 0x09, 0x0B, 0x0A, 0x8A, 0x82], [30, 20, 41, 100, 2, 77]
    want_gaps = gaps[:5]
    for e in (0, 1):
        for p_ in range(8):
            chip.claim_pad(p_, e)
        for trig, kw in (("rise", dict(chan=3)), ("pattern", dict(mask=0xFF, value=0x08)), ("fall", dict(chan=0))):
            post = 6 if trig != "fall" else 3
            la.configure(trig=trig, post_words=post, **kw)
            chip.start(e, img_of(pattern(values, gaps), origin=e * 300))
            la.arm()                                       # after the start: taking over the pins (pulled high before) is an edge too
            done = la.wait_done()
            chip.stop(e)
            changes, end = LM.decode_change(la.read_buffer())
            vals = [v & 255 for _, v in changes]
            seq = [i for i in range(len(vals)) if vals[i] in values]
            first = next((i for i, v in enumerate(vals) if v == 0x08), None)
            got_vals = vals[first:first + 6] if first is not None else []
            got_gaps = [changes[first + k + 1][0] - changes[first + k][0] for k in range(min(5, len(changes) - first - 1))] if first is not None else []
            check(f"engine {e}, trigger {trig}: values and clock distances exact", done and got_vals == values[:len(got_vals)] and len(got_vals) >= 4
                  and got_gaps[:3] == want_gaps[:3], f"values {[hex(v) for v in got_vals]} gaps {got_gaps}")
        for p_ in range(8):
            chip.write(C.pad_addr(p_), 0)
    # sample mode, divider, upper byte select, software trigger of the PC
    link.ctl.set(isolate=1, stim_val=0xA5)
    la.configure(mode="sample", div=4, sel=0, trig="manual", post_words=2)
    la.arm()
    time.sleep(0.01)
    la.trigger()
    ok = la.wait_done()
    w = la.read_buffer()
    check("sample mode, channels 7:0: every sample is the pin value", ok and len(w) >= 3 and all(x == 0xA5A5A5A5 for x in w), str([hex(x) for x in w[:4]]))
    chip.set_misc(hold_en=0)
    link.ctl.set(isolate=1, stim_val=0x00, ui=0b01011)
    la.configure(mode="sample", div=1000, sel=1, trig="manual", post_words=2)
    la.arm()
    time.sleep(0.01)
    la.trigger()
    la.wait_done()
    w = la.read_buffer()
    check("sample mode, channels 15:8: ui_in[7:3] on channels 8..12", w and all(x == 0x0B0B0B0B for x in w[-2:]), str([hex(x) for x in w[-3:]]))
    link.ctl.set(isolate=0, stim_val=0, ui=0)
    chip.set_misc(irq_mask=0x100)
    # full ring, wrap, post_clk, done interrupt, abort
    la.configure(mode="sample", div=1, trig="manual", post_words=0, post_clk=2000)
    la.arm()
    time.sleep(0.01)
    check("armed state is reported", la.status()["state"] == "armed")
    check("reading DATA while armed: BUSY", chip.cmd2(OP_R, L.DATA).code == 1)
    check("writing CONFIG while armed: refused", chip.cmd2(OP_W, L.CONFIG, 0).code == 4)
    la.trigger()
    ok = la.wait_done()
    st = la.status()
    check("ring of 256 words: full and wrapped, ended by the clock limit", ok and st["full"] == 1 and st["wrapped"] == 1, str(st))
    check("256 words read back through the window", len(la.read_buffer()) == 256)
    check("done interrupt: IRQ bit 8 and uo_out[1]", chip.read(C.IRQ) >> 8 & 1 == 1 and link.ctl.probe()["uo_out"] >> 1 & 1 == 1)
    chip.write(C.IRQ, 0x100)
    check("done interrupt cleared", chip.read(C.IRQ) >> 8 & 1 == 0 and link.ctl.probe()["uo_out"] >> 1 & 1 == 0)
    # engine trigger line as software trigger and channel 15; RUN bits on channels 13 / 14; debug view 6
    chip.set_misc(dbg_en=0, view=6)
    for e in (0, 1):
        def trig(a_):
            a_.WAIT(40)
            a_.LDI(0, 1)
            a_.RPUT("TRIG", 0)
            a_.WAIT(30)
            a_.LDI(0, 0)
            a_.RPUT("TRIG", 0)
            a_.HALT()
        la.configure(trig="sw", post_words=2)
        la.arm()
        v6a = link.ctl.probe()["uo_out"] >> 2
        chip.start(e, img_of(trig, origin=e * 300))
        ok = la.wait_done()
        v6b = link.ctl.probe()["uo_out"] >> 2
        changes, _ = LM.decode_change(la.read_buffer())
        vals = [v for _, v in changes]
        run_bit = 0x2000 << e
        check(f"engine {e}: RUN on channel {13 + e}, trigger line on channel 15", ok and [v & 0xE000 for v in vals] == [0, run_bit, run_bit | 0x8000, run_bit], str([hex(v) for v in vals]))
        high = changes[3][0] - changes[2][0] if len(changes) > 3 else None
        check(f"engine {e}: the trigger line is high for exactly 33 clocks", high == 33, str(high))
        check(f"engine {e}: debug view 6 shows armed, then done", v6a == 1 and v6b & 0b110 == 0b110, f"{v6a:06b} {v6b:06b}")
        chip.stop(e)
    chip.set_misc()
    release_all(chip)


# =============================================================================================== 13 line coder, one engine to the other
def t_line(chip, link, a):
    release_all(chip)
    rnd = random.Random(7)
    link.ctl.set(join=0b0011, join_down=0b0001)          # D+ = pads 0/4 (pull-down), D- = pads 1/5 (pull-up): idle J
    period = round(FCLK / 1_500_000 * 256)

    def tx(a_):
        a_.LDI(1, 0 | 1 << 3 | 1 << 6 | 1 << 7 | 6 << 8)        # D+ pin0, D- pin1, NRZI, stuffing after 6, low speed
        a_.LINE("CFG", 1)
        a_.LDI(1, period)
        a_.LINE("PERIOD", 1)
        a_.label("next")
        a_.RGET(2, "TXF")
        a_.ALU("CMP", 2, imm=0x100)
        a_.JCC("Z", "eop")
        a_.LINE("TXB", 2)
        a_.JMP("next")
        a_.label("eop")
        a_.LINE("TXE", 0)
        a_.JMP("next")

    def rx(a_):
        a_.LDI(1, 0 | 1 << 3 | 1 << 6 | 1 << 7 | 6 << 8)
        a_.LINE("CFG", 1)
        a_.LDI(1, period)
        a_.LINE("PERIOD", 1)
        a_.LDI(1, 3)
        a_.LINE("RXCTL", 1)
        a_.label("l")
        a_.RGET(2, "LINE")
        a_.ALU("TST", 2, imm=0x100)
        a_.JCC("Z", "noval")
        a_.ALU("MOV", 3, rs=2)
        a_.ALU("AND", 3, imm=0xFF)
        a_.RPUT("RXF", 3)
        a_.JMP("l")
        a_.label("noval")
        a_.ALU("TST", 2, imm=0x200)
        a_.JCC("Z", "l")
        a_.RPUT("RXF", 2)                                      # end of packet: the whole status word
        a_.LDI(1, 3)
        a_.LINE("RXCTL", 1)
        a_.JMP("l")
    for txe, rxe in ((0, 1), (1, 0)):
        packets = [[0x80, 0xC3], [0x80, 0xFF], [0x80, 0x00], [0x80, 0x5A]]
        flush(chip, 0)
        flush(chip, 1)
        release_all(chip)
        for logical in (0, 1):
            chip.claim_pad(logical ^ (4 * txe), txe, logical=logical)
        for i in range(8):
            chip.select_input(txe, i, i ^ (4 * txe))
            chip.select_input(rxe, i, i ^ (4 * rxe))
        chip.start(rxe, img_of(rx, origin=rxe * 300))
        chip.start(txe, img_of(tx, origin=txe * 300))
        ok_n = 0
        for pk in packets:
            got = []
            words = list(pk) + [0x100]
            t0 = time.time()
            for wv in words:                                   # at most 3 words + the EOP command: queued faster than the line sends
                pass
            # stop the sender, queue the packet, start it again, so that the bytes are there when it needs them
            chip.stop(txe)
            for wv in words:
                chip.push_tx(txe, wv)
            chip.run(txe)
            while time.time() - t0 < 1.0:
                v = chip.pop_rx(rxe)
                if v is not None:
                    got.append(v)
                    if v > 0xFF:
                        break
            data = [v for v in got if v <= 0xFF]
            status = got[-1] if got and got[-1] > 0xFF else 0
            good = data == pk[1:] and status >> 9 & 1 and status >> 10 & 1 and not status >> 11 & 1 and not (status >> 17 & 7)
            ok_n += bool(good)
            if not good:
                print(f"      sent {pk} received {data} status {status:06X}")
        check(f"line coder: engine {txe} sends, engine {rxe} receives {len(packets)} packets (SYNC, bit stuffing, end of packet)", ok_n == len(packets), f"{ok_n} of {len(packets)}")
        chip.stop(0)
        chip.stop(1)
    # LINE RESET: queued bytes and the packet in progress are dropped
    for e in (0, 1):
        def reset_line(a_):
            a_.LDI(1, 0xFFFF)
            a_.LINE("PERIOD", 1)                                # a slow bit clock: the packet is still going out
            a_.LDI(2, 0x80)
            a_.LINE("TXB", 2)
            a_.LINE("TXB", 2)
            a_.RGET(3, "LINE")
            a_.RPUT("RXF", 3)
            a_.LINE("RESET", 0)
            a_.NOP()
            a_.RGET(3, "LINE")
            a_.RPUT("RXF", 3)
            a_.HALT()
        got, _ = run_prog(chip, e, reset_line)
        busy = [v >> 13 & 1 for v in got]
        check(f"engine {e}: LINE RESET empties the transmitter (tx_busy 1 -> 0)", busy == [1, 0], str([hex(v) for v in got]))
    link.ctl.set(join=0, join_down=0)
    release_all(chip)


# =============================================================================================== 14 receivers and slaves
def t_receivers(chip, link, a):
    rnd = random.Random(11)
    # ---- UART: engine TX -> the other engine's RX, through input selection only
    for txe, rxe in ((0, 1), (1, 0)):
        for baud in (115200, 1_000_000):
            cpb = round(FCLK / baud)
            data = [rnd.randrange(256) for _ in range(24)] + [0x00, 0xFF]
            flush(chip, 0)
            flush(chip, 1)
            release_all(chip)
            rx_img = image([w for w, _text in URX.uart_rx_program(cpb - 2)], rxe * 300)
            place(chip, rxe, rx_img, inputs={1: 4 * txe})          # its logical pin 1 reads the sender's pad
            tx_img = image(UTX.uart_tx_program(cpb - 2), txe * 300)
            place(chip, txe, tx_img, pads=[0], swap=4 * txe)
            go(chip, rxe, rx_img)
            go(chip, txe, tx_img)
            got, pending, t0 = [], list(data), time.time()
            while time.time() - t0 < 4 and len(got) < len(data):
                if pending and chip.push_tx(txe, pending[0]):
                    pending.pop(0)
                v = chip.pop_rx(rxe)
                if v is not None:
                    got.append(v)
            # a received byte arrives in [31:24] with the rest zero; a framing event would be an extra word with low bits set
            check(f"UART {baud} baud, engine {txe} -> engine {rxe}: {len(data)} bytes, no framing error",
                  [v >> 24 for v in got] == data and all(v & 0xFFFFFF == 0 for v in got), f"received {[hex(v) for v in got[:8]]}... of {len(got)}")
    # ---- SPI: engine 0 master, engine 1 slave, all four modes, both directions
    for me, se in ((0, 1), (1, 0)):
        for mode in range(4):
            flush(chip, 0)
            flush(chip, 1)
            release_all(chip)
            mpad = lambda logical, e: logical ^ (4 * e)                                       # noqa: E731
            m_img = image(SP.master(mode, 8, False, 12), me * 300)
            s_img = image(SP.slave(mode, 8, False), se * 300)
            place(chip, me, m_img, pads=[SP.SCLK, SP.MOSI, SP.CS], swap=4 * me, inputs={SP.MISO: mpad(SP.MISO, se)})
            place(chip, se, s_img, pads=[SP.MISO], swap=4 * se,
                  inputs={SP.SCLK: mpad(SP.SCLK, me), SP.MOSI: mpad(SP.MOSI, me), SP.CS: mpad(SP.CS, me)})
            down = [rnd.randrange(256) for _ in range(6)]
            up = [rnd.randrange(256) for _ in range(6)]
            chip.push_tx(se, SP.tx_word(up[0], 8, False))
            chip.run(se)
            go(chip, me, m_img)
            m_got, s_got = [], []
            for k in range(6):
                if k + 1 < 6:
                    t0 = time.time()
                    while not chip.push_tx(se, SP.tx_word(up[k + 1], 8, False)) and time.time() - t0 < 1:
                        pass
                time.sleep(0.003)
                chip.push_tx(me, SP.tx_word(down[k], 8, False))
                t0 = time.time()
                while time.time() - t0 < 1:
                    v = chip.pop_rx(me)
                    if v is not None:
                        m_got.append(SP.rx_value(v, 8, False))
                        break
                v = chip.pop_rx(se)
                if v is not None:
                    s_got.append(SP.rx_value(v, 8, False))
            s_got += [SP.rx_value(v, 8, False) for v in drain(chip, se)]
            check(f"SPI mode {mode}: master engine {me}, slave engine {se}: 6 bytes each way", s_got == down and m_got == up,
                  f"slave got {s_got} want {down}; master got {m_got} want {up}")
    # ---- I2C: master and slave on a virtual open-drain wire (SDA = pads 6/2, SCL = pads 7/3)
    link.ctl.set(join=0b1100)
    for me, se in ((0, 1), (1, 0)):
        for khz in (100, 400):
            flush(chip, 0)
            flush(chip, 1)
            release_all(chip)
            addr = 0x4C
            m_img = image(I2C.master(khz), me * 200)
            s_img = image(I2C.slave(), se * 200)
            place(chip, se, s_img, pads=[6, 7], swap=4 * se, od=[6, 7])
            place(chip, me, m_img, pads=[6, 7], swap=4 * me, od=[6, 7])
            go(chip, se, s_img, [addr])
            go(chip, me, m_img)
            payload = [rnd.randrange(256) for _ in range(5)]
            words = I2C.transaction(addr, payload, stop=True)
            m_got, s_got, pending, t0 = [], [], list(words), time.time()
            while time.time() - t0 < 3:
                if pending and chip.push_tx(me, pending[0]):
                    pending.pop(0)
                for eng, store in ((me, m_got), (se, s_got)):
                    v = chip.pop_rx(eng)
                    if v is not None:
                        store.append(v)
                if len(m_got) >= len(words) and I2C.EV_STOP in s_got:
                    break
            want_slave = [I2C.EV_ADDR | addr << 1] + payload + [I2C.EV_STOP]
            check(f"I2C {khz} kHz write, master engine {me}, slave engine {se}: every byte acknowledged and delivered",
                  [v >> 1 for v in m_got] == [addr << 1] + payload and all(v & 1 == 0 for v in m_got) and s_got == want_slave,
                  f"master {[hex(v) for v in m_got]} slave {[hex(v) for v in s_got]}")
            # read: the slave's host supplies the bytes
            reply = [rnd.randrange(256) for _ in range(3)]
            for b in reply:
                chip.push_tx(se, b)
            words = I2C.transaction(addr, rd=3)
            m_got, s_got, pending, t0 = [], [], list(words), time.time()
            while time.time() - t0 < 3:
                if pending and chip.push_tx(me, pending[0]):
                    pending.pop(0)
                for eng, store in ((me, m_got), (se, s_got)):
                    v = chip.pop_rx(eng)
                    if v is not None:
                        store.append(v)
                if len(m_got) >= len(words) and I2C.EV_STOP in s_got:
                    break
            check(f"I2C {khz} kHz read, master engine {me}, slave engine {se}: data from the slave, NACK on the last byte",
                  [v >> 1 for v in m_got[1:]] == reply and [v & 1 for v in m_got] == [0, 0, 0, 1],
                  f"master {[hex(v) for v in m_got]} slave {[hex(v) for v in s_got]}")
            # a wrong address is not acknowledged: the master reports it
            words = I2C.transaction(addr + 1, [0x11])
            m_got = run_stream(chip, me, words, want=2, timeout=1.5)
            drain(chip, se)
            check(f"I2C {khz} kHz: wrong address -> NACK and the NACK event", len(m_got) >= 2 and m_got[0] & 1 == 1 and I2C.EV_NACK in m_got,
                  str([hex(v) for v in m_got]))
            chip.stop(0)
            chip.stop(1)
    link.ctl.set(join=0)
    release_all(chip)
    # ---- Modbus RTU: engine 0 sends frames, engine 1 receives and checks the CRC
    for txe, rxe in ((0, 1), (1, 0)):
        cpb = round(FCLK / 115200)
        flush(chip, 0)
        flush(chip, 1)
        release_all(chip)
        rx_img = image(MB.modbus_rx(cpb, rx_pin=1), rxe * 200)
        tx_img = image(MB.modbus_tx(cpb), txe * 200)
        place(chip, rxe, rx_img, inputs={1: 4 * txe})
        place(chip, txe, tx_img, pads=[0], swap=4 * txe)
        go(chip, rxe, rx_img)
        payload = [0x11, 0x03, 0x00]
        # all four words queued before RUN: words sent afterwards arrive 1.4 ms apart, which on the wire ends the Modbus frame
        go(chip, txe, tx_img, [len(payload), *payload])
        got, t0 = [], time.time()
        while time.time() - t0 < 2:
            v = chip.pop_rx(rxe)
            if v is not None:
                got.append(v)
                if v >= 1 << 26:
                    break
        want = payload + list(CRC.make("CRC-16/MODBUS").of(bytes(payload)).to_bytes(2, "little"))
        check(f"Modbus RTU, engine {txe} -> engine {rxe}: 5 bytes, end of frame with CRC good",
              got[:-1] == want and got[-1] == (1 << 26 | 1 << 8 | 5), str([hex(v) for v in got]))
    # ---- CAN 2.0A: sender and receiver on a virtual bus (open drain, pads 0 / 4), the receiver acknowledges
    link.ctl.set(join=0b0001)
    for txe, rxe in ((0, 1), (1, 0)):
        for ident, payload in ((0x123, [0xDE, 0xAD, 0xBE, 0xEF]), (0x7F0, [1, 2, 3, 4, 5, 6, 7, 8])):
            cpb = 80                                                        # 500 kbit/s at 40 MHz
            flush(chip, 0)
            flush(chip, 1)
            release_all(chip)
            rx_img = image(CAN.can_rx(cpb), rxe * 256)
            tx_img = image(CAN.can_tx(cpb), txe * 256)
            place(chip, rxe, rx_img, pads=[0], swap=4 * rxe, od=[0])
            place(chip, txe, tx_img, pads=[0], swap=4 * txe, od=[0])
            go(chip, rxe, rx_img)
            time.sleep(0.01)
            go(chip, txe, tx_img, CAN.host_words(ident, payload))
            tx_got, rx_got, t0 = [], [], time.time()
            n_words = 2 + (len(payload) + 3) // 4
            while time.time() - t0 < 2 and (len(rx_got) < n_words or not tx_got):
                v = chip.pop_rx(rxe)
                if v is not None:
                    rx_got.append(v)
                v = chip.pop_rx(txe)
                if v is not None:
                    tx_got.append(v)
            data_words = [int.from_bytes(bytes(payload[i:i + 4]).ljust(4, b"\0"), "big") for i in range(0, len(payload), 4)]
            header = CAN.EV | len(payload) << 12 | ident
            status = CAN.EV | 1 << 25 | 1
            check(f"CAN id 0x{ident:03X}, {len(payload)} bytes, engine {txe} -> engine {rxe}: received intact and acknowledged",
                  rx_got == [header, *data_words, status] and tx_got == [CAN.EV | 1], f"rx {[hex(v) for v in rx_got]} tx {[hex(v) for v in tx_got]}")
    link.ctl.set(join=0)
    release_all(chip)


SECTIONS = [(1, "shared-memory link behaviour, exactly once", t_link), (2, "STATUS bits, error flag, error counters", t_status),
            (3, "engine control, windows, faults", t_engine), (4, "FIFOs", t_fifo), (5, "CRC unit: published catalogue", t_crc),
            (6, "instruction set: random programs against the model", t_isa), (7, "timestamp counter", t_tstamp),
            (8, "pin manager, input selection", t_pins), (9, "MISC and interrupts", t_irq), (10, "HOLD, inputs, debug views", t_hold_debug),
            (11, "reset", t_reset), (12, "logic analyser", t_la), (13, "line coder", t_line), (14, "receivers and slaves (partner inside the FPGA)", t_receivers)]


def main():
    global section
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--port", required=True)
    ap.add_argument("--only", help="section numbers, comma separated")
    ap.add_argument("--programs", type=int, default=200)
    ap.add_argument("--seed", type=int, default=1)
    a = ap.parse_args()
    only = {int(x) for x in a.only.split(",")} if a.only else None
    with HardwareLink(a.port, like_sim=False) as link:
        link.ctl.set(ui=0, follow=0, stim_en=0, stim_val=0, reset=0, isolate=0, join=0, join_down=0)
        link.reset()
        for number, title, fn in SECTIONS:
            if only and number not in only:
                continue
            section = f"{number} {title}"
            n0, f0, t0 = passed[section], len(failed), time.time()
            print(f"{section}", flush=True)
            chip = S.ShmemHost(link)
            try:
                link.ctl.set(ui=0, follow=0, stim_en=0, stim_val=0, reset=0, isolate=0, join=0, join_down=0)
                link.reset()
                chip.resync2()
                fn(chip, link, a)
            except Exception as ex:                                       # a section that stops is a failure; the others still run
                failed.append(f"{section}: stopped: {type(ex).__name__}: {ex}")
                print(f"    FAIL stopped: {type(ex).__name__}: {ex}", flush=True)
            print(f"    {passed[section] - n0} checks passed, {len(failed) - f0} failed   ({time.time() - t0:.0f} s)", flush=True)
    total = sum(passed.values())
    print(f"JTAG control session restarts: {link.ctl.restarts}")
    print(f"TOTAL {total} passed, {len(failed)} failed")
    for line in failed:
        print("  FAILED", line[:300])
    print("RESULT hw_features:", "PASS" if not failed else "FAIL")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
