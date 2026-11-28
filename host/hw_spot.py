#!/usr/bin/env python3
"""SignalTap spot checks of chip features that show on signals (the PC-checked suite is host/hw_features.py).

    python host/hw_spot.py --port COM7
1 HOLD: from the HOLD input rising to every driven pad released     2 IRQ: from an engine halting to uo_out[1]
3 uo_out remap: uo_out[5] follows an engine pin clock for clock    4 open-drain: only zeros are driven
5 the on-chip logic analyser against SignalTap: same changes, same clock distances, on the same run
6 the error flag and error counter read from the SPI wires after a damaged frame
Pass / fail comes from the SignalTap samples (for 5: SignalTap is the reference the chip's analyser is compared with).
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
import la_host as L                                           # noqa: E402
import la_model as LM                                         # noqa: E402
import shmem_host as S                                        # noqa: E402
from hw_common import release_all, flush, drain               # noqa: E402
from hw_link import HardwareCtl                               # noqa: E402
from serial_link import SerialLink                            # noqa: E402
from stap import Capture, CaptureError                        # noqa: E402

results = []


def check(name, ok, detail=""):
    results.append((name, ok))
    print(f"  {'OK  ' if ok else 'FAIL'}  {name:70s} {detail}", flush=True)


def controls(**kw):
    ctl = HardwareCtl()
    ctl.set(ui=0, follow=0, stim_en=0, stim_val=0, reset=0, isolate=0, join=0, join_down=0)
    if kw:
        ctl.set(**kw)
    ctl.close()


def prog(build, origin=0, name="s"):
    a = A.Asm()
    a.REGION()
    build(a)
    return S.Image.from_asm(name, a, origin=origin)


def capture_runs(chip, job, start, stop):
    """Restart the engines until SignalTap has its capture."""
    deadline = time.time() + 60
    while not job.done() and time.time() < deadline:
        start()
        time.sleep(0.01)
        stop()
    return job.result()[0]


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--port", required=True)
    a = ap.parse_args()
    with SerialLink(a.port) as link:
        chip = S.ShmemHost(link)
        chip.resync2()
        controls()
        release_all(chip)

        def start(*pairs):
            for e, img in pairs:
                chip.run(e, True)
                chip._win[e] = img.window

        def stop():
            chip.stop(0)
            chip.stop(1)

        def load(e, img):
            chip.stop(e)
            chip.load_image(img)
            chip.write(C.ENG_BASE[e] + S.START, img.origin, check=True)
        try:
            # 1 HOLD: engine 0 drives pads 0..2; engine 1 later drives pad 3 high, which the FPGA wires to ui_in[3] (HOLD)
            release_all(chip)
            for p in (0, 1, 2):
                chip.claim_pad(p, 0)
            chip.claim_pad(3, 1)

            def drive3(a_):
                for p in (0, 1, 2):
                    a_.SETH(p)
                    a_.DIRO(p)
                a_.label("l")
                a_.JMP("l")

            def raise_hold(a_):
                a_.SETLO(3)
                a_.DIRO(3)
                a_.WAIT(400)
                a_.SETH(3)
                a_.label("l")
                a_.JMP("l")
            i0, i1 = prog(drive3, 0), prog(raise_hold, 300)
            load(0, i0)
            load(1, i1)
            # ui_in[3] copies pad[3]; while no engine drives pad 3 the FPGA holds it low (else the pull-up would mean HOLD from the start)
            controls(follow=0b00001, stim_en=0x08, stim_val=0x00)
            try:
                with Capture.arm("ui_hi[0]", "rising edge", name="spot_hold") as job:
                    deadline = time.time() + 60
                    while not job.done() and time.time() < deadline:
                        # HOLD latches itself (the releasing engine's pad floats high): clear it before each attempt
                        chip.stop(0)
                        chip.stop(1)
                        chip._win = {0: None, 1: None}
                        time.sleep(0.01)
                        try:
                            chip.run(0, True)
                            chip.run(1, True)
                        except C.HostError:
                            chip.clear_err()
                        time.sleep(0.01)
                    shot = job.result()[0]
                oe, hold = shot.bus("uio_oe"), shot.net["ui_hi[0]"]
                rise = next(t for t in range(1, shot.n) if hold[t] and not hold[t - 1])
                released = next((t for t in range(rise, shot.n) if oe[t] & 0x07 == 0), None)
                before = all(oe[t] & 0x07 == 0x07 for t in range(max(0, rise - 5), rise))
                n = None if released is None else released - rise
                check("HOLD: three driven pads released 2 to 3 clocks after HOLD rises (2-flop synchroniser)", before and n is not None and 1 <= n <= 3,
                      f"released after {n} clocks ({(n or 0) * 25} ns)   [{os.path.basename(shot.path)}]")
            except CaptureError as e:
                check("HOLD release", False, str(e))
            controls()
            chip.stop(0)
            chip.stop(1)
            chip.clear_err()

            # 2 IRQ: SETH 0 then HALT: uo_out[1] (IRQ, mask = halted e0) must follow the HALT by a fixed few clocks
            release_all(chip)
            chip.claim_pad(0, 0)
            chip.set_misc(irq_mask=1 << 2)

            def halt_mark(a_):
                a_.SETLO(0)
                a_.DIRO(0)
                a_.WAIT(100)
                a_.SETH(0)
                a_.HALT()
            img = prog(halt_mark, 0)
            load(0, img)

            def go_irq():
                chip.stop(0)
                chip.write(C.IRQ, 1 << 2)
                chip.run(0, True)
            try:
                with Capture.arm("uo_out[1]", "rising edge", name="spot_irq") as job:
                    shot = capture_runs(chip, job, go_irq, lambda: None)
                irq, pads = shot.net["uo_out[1]"], shot.bus("pad")
                t_irq = next(t for t in range(1, shot.n) if irq[t] and not irq[t - 1])
                t_pin = max(t for t in range(1, t_irq + 1) if pads[t] & 1 and not pads[t - 1] & 1)
                d = t_irq - t_pin
                check("IRQ: uo_out[1] rises within a few clocks of the engine's HALT", 1 <= d <= 4, f"{d} clocks after the instruction before HALT   [{os.path.basename(shot.path)}]")
            except (CaptureError, StopIteration, ValueError) as e:
                check("IRQ pin", False, repr(e))
            chip.stop(0)
            chip.write(C.IRQ, 0xFF)
            chip.set_misc()

            # 3 + 4: uo_out remap and open drain, engine 0 and 1
            for e in (0, 1):
                release_all(chip)
                chip.claim_pad(2, e)
                chip.claim_uo(5, e, logical=2)
                chip.claim_pad(6, e, od=True)

                def wave(a_):
                    a_.SETLO(2)
                    a_.DIRO(2)
                    a_.SETLO(6)
                    a_.DIRO(6)
                    a_.label("l")
                    for k in (203, 309, 255, 417):        # long enough for the weak pull-up to raise a released pad
                        a_.SETH(2)
                        a_.SETH(6)
                        a_.WAIT(k)
                        a_.SETLO(2)
                        a_.SETLO(6)
                        a_.WAIT(k + 2)
                    a_.JMP("l")
                img = prog(wave, e * 300)
                load(e, img)
                start((e, img))
                try:
                    shot = Capture.arm("pad[2]", "rising edge", name=f"spot_uo_od_e{e}").result()[0]
                    pads, oe, uo5 = shot.bus("pad"), shot.bus("uio_oe"), shot.net["uo_out[5]"]
                    same = sum(uo5[t] == pads[t] >> 2 & 1 for t in range(shot.n))
                    edges = sum(pads[t] >> 2 & 1 != pads[t - 1] >> 2 & 1 for t in range(1, shot.n))
                    check(f"engine {e}: uo_out[5] equals pad 2 in every sample ({edges} edges)", same == shot.n and edges >= 40,      # the slow waveform has fewer edges
                          f"{same} of {shot.n}   [{os.path.basename(shot.path)}]")
                    drives_low = all(not (pads[t] >> 6 & 1) for t in range(shot.n) if oe[t] >> 6 & 1)
                    # the program writes pin 6 one clock after pin 2 with the same value: as open drain, pad 6 is driven exactly when pin 2 was 0
                    follows = all((oe[t] >> 6 & 1) == 1 - (pads[t - 1] >> 2 & 1) for t in range(1, shot.n) if oe[t] >> 2 & 1)
                    rises = []
                    for t in range(1, shot.n):
                        if oe[t - 1] >> 6 & 1 and not oe[t] >> 6 & 1:                      # released
                            up = next((u for u in range(t, shot.n) if pads[u] >> 6 & 1), None)
                            if up is not None:
                                rises.append(up - t)
                    check(f"engine {e}: open-drain pad 6 is driven exactly when the engine writes 0, only ever low, and rises when released",
                          follows and drives_low and len(rises) >= 8 and max(rises) < 150,
                          f"{len(rises)} releases; weak pull-up rise {min(rises, default=-1)}..{max(rises, default=-1)} clocks "
                          f"({min(rises, default=0) * 25}..{max(rises, default=0) * 25} ns)")
                except CaptureError as err:
                    check(f"engine {e}: uo_out / open drain", False, str(err))
                chip.stop(e)

            # 5 the chip's logic analyser against SignalTap on the same run
            for e in (0, 1):
                release_all(chip)
                for p in range(4):
                    chip.claim_pad(p, e)

                def steps(a_):
                    for p in range(4):
                        a_.SETLO(p)
                        a_.DIRO(p)
                    a_.WAIT(400)                                # the pins rest at 0 before the pattern
                    for pin, gap in ((0, 31), (1, 7), (2, 113), (3, 2), (0, 50), (2, 11), (1, 200), (3, 64)):
                        a_.SETH(pin)
                        a_.WAIT(gap)
                        a_.SETLO(pin)
                        a_.WAIT(gap + 1)
                    a_.label("l")
                    a_.JMP("l")
                img = prog(steps, e * 300)
                load(e, img)
                la = L.LogicAnalyserHost(chip)
                la.configure(trig="rise", chan=0, post_words=40)
                try:
                    with Capture.arm("uio_oe[3]", "rising edge", name=f"spot_la_e{e}") as job:
                        deadline = time.time() + 60
                        words = None
                        while not job.done() and time.time() < deadline:
                            chip.stop(e)
                            la.arm()
                            start((e, img))
                            if la.wait_done(max_polls=200):
                                words = la.read_buffer()
                            chip.stop(e)
                        shot = job.result()[0]
                    changes, _ = LM.decode_change(words)
                    pads = shot.bus("pad")

                    def from_pattern_start(seq):
                        """[(clocks, pins 3:0)] from the first step (all four pins 0, then pin 0 high), repeats of a value removed."""
                        out = []
                        for t, v in seq:
                            if not out or v != out[-1][1]:
                                out.append((t, v))
                        k = next(i for i in range(1, len(out)) if out[i - 1][1] == 0 and out[i][1] == 1)
                        return [(t - out[k][0], v) for t, v in out[k:k + 14]]
                    la_seq = from_pattern_start([(t, v & 15) for t, v in changes])
                    st_seq = from_pattern_start([(t, pads[t] & 15) for t in range(shot.n)])
                    check(f"engine {e}: the chip's logic analyser and SignalTap see the same {len(la_seq)} changes at the same clock distances",
                          len(la_seq) >= 12 and la_seq == st_seq, "identical" if la_seq == st_seq else f"LA {la_seq[:6]} SignalTap {st_seq[:6]}")
                except (CaptureError, StopIteration, TypeError) as err:
                    check(f"engine {e}: analyser vs SignalTap", False, repr(err))
                chip.stop(e)
            release_all(chip)

            # 6 the error flag and counter, read from the wires
            chip.write(C.ERRCNT_ADDR, 0)
            chip.clear_err()
            bad = bytearray(chip.frame2_bytes(C.OP2_WRITE, chip.new_seq2(), C.SCRATCH_ADDR, 1))
            bad[7] ^= 0x10
            try:
                with Capture.arm("mgmt_cs_n", "falling edge", count=8, name="spot_err") as job:
                    while not job.done():
                        link.transfer(bytes(bad))
                        chip.read(C.ERRCNT_ADDR)
                        chip.clear_err()
                        chip.write(C.ERRCNT_ADDR, 0)
                    shots = job.result()
                frames = [f for s in shots for f in s.spi_frames() if len(f[0]) == 12]
                flagged = [r for q, r in frames if r[0] & 0x40]
                counted = [r for q, r in frames if q[0] == 0x80 and r[3] == 0 and r[4] | r[5] << 8 == C.ERRCNT_ADDR and int.from_bytes(r[6:10], "little") & 255 >= 1]
                crc_ok = all(C.crc16(r[:10]) == int.from_bytes(r[10:12], "big") for q, r in frames)
                check("after a damaged frame the error flag (STATUS bit 6) is on the MISO wire", bool(flagged), f"{len(flagged)} of {len(frames)} captured replies, CRC good: {crc_ok}")
                check("... and the CRC error count read back on the wire is non-zero", bool(counted) and crc_ok, f"{len(counted)} reply(s) with a count")
            except CaptureError as e:
                check("error flag on the wire", False, str(e))
            chip.clear_err()
        finally:
            controls()
            release_all(chip)
    bad_n = sum(not ok for _, ok in results)
    print(f"RESULT hw_spot: {'PASS' if results and not bad_n else 'FAIL'}   ({len(results) - bad_n} of {len(results)} as expected)")
    return 1 if bad_n else 0


if __name__ == "__main__":
    sys.exit(main())
