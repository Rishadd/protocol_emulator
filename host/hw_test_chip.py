#!/usr/bin/env python3
"""Deeper checks of the whole chip after host/fpga_bringup.py: the same script on the DE0-Nano and in simulation. No external wiring needed.

    python host/hw_test_chip.py --port COM7          # board: quartus/chip_pico + the Pico bridge
    python host/hw_test_chip.py --sim                # RTL with the FPGA memory model and the logic analyser, smaller counts
    python host/hw_test_chip.py --port COM7 --hold-id 30      # only read the ID for 30 s (to watch on SignalTap)

1 ID and scratch register, many times        2 all 512 words of the instruction memory, written and read back
3 memory through each engine's port while the other engine runs        4 both engines run programs, many rounds
5 chip clock measured against the PC (board only)        6 a pad toggled by an engine, seen in the INPUTS register
7 the logic analyser captures that pad: each level must last exactly what the instruction timing says
"""
import argparse
import os
import random
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import asm as A                                               # noqa: E402
import la_host as L                                           # noqa: E402
import shmem_host as S                                        # noqa: E402
from chip_host import SimLink, HostError, ID_ADDR, SCRATCH_ADDR, ERRCNT_ADDR    # noqa: E402
from fpga_bringup import count_prog, blink_prog               # noqa: E402

errs = 0
FCLK = 40_000_000


def check(name, cond, detail=""):
    global errs
    errs += not cond
    print(("  OK   " if cond else "  FAIL ") + name + (f"   {detail}" if detail else ""), flush=True)


def wait_prog(clocks):
    """Wait, push 1, halt."""
    a = A.Asm()
    a.REGION()
    a.WAIT(clocks - 1)
    a.LDI(0, 1)
    a.RPUT("RXF", 0)
    a.HALT()
    return a


class CountingHost(S.ShmemHost):
    """ShmemHost that counts the v2 replies arriving with a bad CRC (ChipHost resends and carries on, so they would be invisible)."""
    bad_replies = 0

    def exchange2(self, raw12):
        r = super().exchange2(raw12)
        self.bad_replies += not r.crc_ok
        return r


def link_counters(chip):
    v = chip.read(ERRCNT_ADDR)
    return f"replies with a bad CRC {chip.bad_replies}; frames the chip rejected as damaged: CRC {v & 255}, length {v >> 8 & 255}, sequence {v >> 16 & 255}"


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--sim", action="store_true")
    g.add_argument("--port")
    ap.add_argument("--seed", type=int, default=1)
    ap.add_argument("--hold-id", type=float, help="only read the ID for this many seconds")
    a = ap.parse_args()
    rnd = random.Random(a.seed)
    if a.sim:
        link = SimLink(fpga=True, la=True)
    else:
        from serial_link import SerialLink
        link = SerialLink(a.port)
    n_id, n_scratch, n_mem, n_rounds = (20, 10, 48, 2) if a.sim else (1000, 1000, 512, 50)
    t_start = time.time()
    with link:
        chip = CountingHost(link)
        chip.resync2()                       # another host process may have talked to the chip before
        chip.stop(0)
        chip.stop(1)
        stale = 0
        for e in (0, 1):                     # an earlier, interrupted run may have left results: stopping an engine keeps its RX FIFO
            while chip.pop_rx(e) is not None:
                stale += 1
        if stale:
            print(f"   ({stale} old word(s) removed from the RX FIFOs)")
        chip.write(ERRCNT_ADDR, 0)
        if chip.status().err:
            chip.clear_err()
        chip.bad_replies = 0
        try:
            return tests(chip, a, rnd, n_id, n_scratch, n_mem, n_rounds, t_start)
        except HostError as e:
            print(f"  STOPPED: {e}")
            print(f"  link: {link_counters(chip)}")
            print("RESULT hw_test_chip: FAIL (stopped)")
            return 1


def tests(chip, a, rnd, n_id, n_scratch, n_mem, n_rounds, t_start):
    link = chip.link
    if a.hold_id:
        end, n, bad = time.time() + a.hold_id, 0, 0
        while time.time() < end:
            bad += chip.read(ID_ADDR) != 0x50454D31
            n += 1
        check(f"{n} ID reads", bad == 0, f"{bad} wrong")
        return 1 if errs else 0

    print("1. ID and scratch register")
    bad = sum(chip.read(ID_ADDR) != 0x50454D31 for _ in range(n_id))
    check(f"ID read {n_id} times", bad == 0, f"{bad} wrong")
    bad = 0
    for _ in range(n_scratch):
        v = rnd.getrandbits(32)
        chip.write(SCRATCH_ADDR, v)
        bad += chip.read(SCRATCH_ADDR) != v
    check(f"{n_scratch} random values through the scratch register", bad == 0, f"{bad} wrong")

    print("2. instruction memory, both engines held")
    for label, words in (("random words", [rnd.getrandbits(32) for _ in range(n_mem)]), ("their complements", None)):
        if words is None:
            words = [w ^ 0xFFFFFFFF for w in first]
        first = words
        origin = 0 if n_mem == 512 else 512 - n_mem
        chip.load_imem(origin, words, verify=False)
        back = chip.read_imem(origin, len(words))
        diff = [origin + i for i, (x, y) in enumerate(zip(back, words)) if x != y]
        check(f"{len(words)} words, {label}: written and read back", not diff, f"differ at {diff[:8]}" if diff else "")

    print("3. memory access while the other engine runs")
    for eng, origin, test_at in ((0, 0, 200), (1, 300, 100)):
        img = S.Image.from_asm("blink", blink_prog(1000), origin=origin)
        chip.start(eng, img)
        words = [rnd.getrandbits(32) for _ in range(16 if a.sim else 100)]
        chip.load_imem(test_at, words, verify=False)
        back = chip.read_imem(test_at, len(words))
        still = chip.ctrl(eng)
        check(f"engine {eng} runs at word {origin}: {len(words)} words through the other port", back == words and not (still["halted"] or still["fault"]))
        chip.stop(eng)

    print("4. both engines run programs")
    bad = 0
    for _ in range(n_rounds):
        n0, n1 = rnd.randint(1, 60), rnd.randint(1, 60)
        i0 = S.Image.from_asm("c0", count_prog(n0), origin=rnd.randrange(0, 200))
        i1 = S.Image.from_asm("c1", count_prog(n1), origin=rnd.randrange(256, 460))
        chip.start(0, i0)
        chip.start(1, i1)
        c0, c1 = chip.wait_halt(0), chip.wait_halt(1)
        bad += not (c0["halted"] and c1["halted"] and not c0["fault"] and not c1["fault"]
                    and (chip.pop_rx(0), chip.pop_rx(1)) == (n0, n1))
        chip.stop(0)
        chip.stop(1)
    check(f"{n_rounds} rounds, random counts and load addresses", bad == 0, f"{bad} wrong rounds")

    if not a.sim:
        print("5. chip clock against the PC clock")
        clocks = 3 * FCLK
        chip.start(0, S.Image.from_asm("wait", wait_prog(clocks), origin=0))
        t0 = time.perf_counter()
        while not chip.ctrl(0)["halted"]:
            pass
        secs = time.perf_counter() - t0
        mhz = clocks / secs / 1e6
        check(f"WAIT of {clocks} clocks", abs(mhz - 40) < 0.4, f"took {secs:.3f} s -> {mhz:.2f} MHz (expected 40 MHz within 1 %)")
        chip.pop_rx(0)
        chip.stop(0)

    print("6. pad uio[0] toggled by engine 0, read back through INPUTS")
    chip.claim_pad(0, 0)
    chip.start(0, S.Image.from_asm("blink", blink_prog(2000 if a.sim else 400_000), origin=0))
    seen = {chip.inputs()["uio_in"] & 1 for _ in range(60)}
    check("both levels seen on the pad", seen == {0, 1}, str(sorted(seen)))
    chip.stop(0)

    print("7. logic analyser on that pad")
    la = L.LogicAnalyserHost(chip)
    for half in ((100,) if a.sim else (100, 1000, 20000)):
        chip.start(0, S.Image.from_asm("blink", blink_prog(half), origin=0))
        la.configure(trig="rise", chan=0, post_words=20)
        la.arm()
        if not la.wait_done(max_polls=20000):
            check(f"capture with half period {half}", False, f"never completed: {la.status()}")
            chip.stop(0)
            continue
        changes, _ = la.waveform()
        chip.stop(0)
        edges = []                                       # (clock, level of channel 0) at each change of channel 0
        for t, v in changes:
            if not edges or edges[-1][1] != v & 1:
                edges.append((t, v & 1))
        widths = [(lvl, edges[i + 1][0] - t) for i, (t, lvl) in enumerate(edges[:-1])][1:]    # the first level began before the buffer
        high = sorted({w for lvl, w in widths if lvl})
        low = sorted({w for lvl, w in widths if not lvl})
        # from the instruction timing: high = SETH (1) + WAIT d (d+1); low = SETLO (1) + WAIT d (d+1) + JMP (1)
        check(f"half period {half}: {len(widths)} levels, high must be {half + 2} clocks, low {half + 3}",
              len(widths) >= 8 and high == [half + 2] and low == [half + 3], f"measured high {high}, low {low}")

    st = chip.status()
    check("no management error flag at the end", not st.err, repr(st))
    print(f"link: {link_counters(chip)}")
    print(f"{chip.frames} SPI frames in {time.time() - t_start:.1f} s")
    print("RESULT hw_test_chip:", "PASS" if not errs else f"FAIL ({errs})")
    return 1 if errs else 0


if __name__ == "__main__":
    sys.exit(main())
