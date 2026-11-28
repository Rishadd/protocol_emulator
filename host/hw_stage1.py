#!/usr/bin/env python3
"""Stage 1 of the transmit tests (docs/HARDWARE_TEST_PLAN.md 1.4): UART, Modbus RTU, WS2812, SPI master in four modes.
quartus/chip_pico on the board, Pico bridge, nothing wired to the protocol pins, SignalTap window of Quartus closed.

    python host/hw_stage1.py --port COM7 [--only uart,modbus,ws2812,spi]

PASS / FAIL COMES FROM THE SIGNALTAP SAMPLES ONLY. The PC loads the program, queues the data (at most 4 words, the TX FIFO) and
starts the engine; it does so again and again until SignalTap has its capture. The capture triggers when the engine begins to drive
the transmit pin, which happens once per start, so it always begins at the beginning of a transmission.
Every group ends with a deliberately wrong transmission that the same check has to reject.
"""
import argparse
import os
import sys
import time

os.environ["PROTO_FCLK"] = "40e6"                              # the firmware tables and the decoders must know the chip clock
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import asm as A                                               # noqa: E402
import chip_host as C                                         # noqa: E402
import crc_model as CRC                                       # noqa: E402
import modbus_prog as MB                                      # noqa: E402
import proto_lib as PL                                        # noqa: E402
import shmem_host as S                                        # noqa: E402
import spi_prog as SP                                         # noqa: E402
import spi_test                                               # noqa: E402
import uart_workload as UW                                    # noqa: E402
import ws2812_prog as WS                                      # noqa: E402
import ws2812_test                                            # noqa: E402
from serial_link import SerialLink                            # noqa: E402
from stap import Capture, CaptureError, CLOCK_NS              # noqa: E402

FCLK = 40_000_000
FLUSH_AT = 200                                                 # where the little FIFO-emptying program goes
results = []                                                   # (name, passed, text)


# ------------------------------------------------------------------------------------------------ running the chip
def flush_fifos(chip):
    """An interrupted run may have left words in the FIFOs (stopping an engine keeps them). A tiny program takes all TX words."""
    chip.stop(0)
    a = A.Asm()
    a.REGION()
    a.label("l")
    a.PULL()
    a.JMP("l")
    chip.start(0, S.Image.from_asm("flush", a, origin=FLUSH_AT), verify=False)
    time.sleep(0.02)
    chip.stop(0)
    while chip.pop_rx(0) is not None:
        pass


def transmit(chip, tag, words, pads, data, trigger_pin):
    """Load the program, claim the pads, arm SignalTap, restart the transmission until the capture is taken. -> Shot"""
    flush_fifos(chip)
    for p in range(8):
        chip.write(C.pad_addr(p), 0)
    words = list(words)
    while words and words[-1] == A.word("HALT"):
        words.pop()
    chip.load_imem(0, words + [A.word("HALT")])
    chip.write(C.ENG_BASE[0] + S.START, 0)
    for p in pads:
        chip.claim_pad(p, 0)
    with Capture.arm(f"uio_oe[{trigger_pin}]", "rising edge", name=tag) as job:
        deadline = time.time() + 60
        while not job.done() and time.time() < deadline:
            for w in data:
                if not chip.push_tx(0, w):
                    raise C.HostError("the TX FIFO did not take a word")
            chip.run(0, True)
            time.sleep(0.01)                                   # far longer than any transmission here
            chip.run(0, False)
            while chip.pop_rx(0) is not None:                  # SPI receives while it sends: empty the RX FIFO
                pass
        return job.result()[0]


# ------------------------------------------------------------------------------------------------ judging a capture
def pin_problems(shot, pads):
    """Only the claimed pins may ever be driven, and each of them must be."""
    oe = shot.bus("uio_oe")
    mask = sum(1 << p for p in pads)
    out = []
    if any(v & ~mask for v in oe):
        out.append(f"a pin that was not claimed is driven (drive enables seen: {sorted(set(map(hex, oe)))})")
    if not any(v & mask == mask for v in oe):
        out.append("not all transmit pins are driven")
    return out


def uart_frames(shot, cpb):
    """Decode pin 0 as 8N1 with the nominal bit time. -> (frames [(start clock, byte)], problems)"""
    tl = shot.pad_timeline()
    line = PL.timeline(tl, 0)
    frames = PL.uart_decode(line, cpb * CLOCK_NS, tol_ns=CLOCK_NS)
    probs, out = [], []
    edges = [t for t, _ in line[1:]]
    for t0, byte, stop_ok, _ in frames:
        if not stop_ok:
            probs.append(f"stop bit missing after byte 0x{byte:02X}")
        off = sorted({(te - t0) // CLOCK_NS for te in edges if t0 < te <= t0 + 9 * cpb * CLOCK_NS + CLOCK_NS and ((te - t0) // CLOCK_NS) % cpb})
        if off:
            probs.append(f"byte 0x{byte:02X}: edges {off[:3]} clocks after the start edge are not multiples of {cpb}")
        out.append((t0 // CLOCK_NS, byte))
    return out, probs


def judge_uart(data, cpb):
    def judge(shot):
        frames, probs = uart_frames(shot, cpb)
        got = bytes(b for _, b in frames)
        if got != bytes(data):
            probs.append(f"decoded {got.hex(' ') or 'nothing'}, expected {bytes(data).hex(' ')}")
        return probs, f"decoded {got.hex(' ')}; bit = {cpb} clocks = {cpb * CLOCK_NS / 1000:.3f} us ({FCLK / cpb:.0f} baud)"
    return judge


def judge_modbus(frames_sent, cpb):
    """frames_sent: payloads. On the wire: payload + CRC-16 (low byte first) from the independent CRC model; characters of one frame
    at most 1.5 characters apart in silence; at least 3.5 characters of silence between frames."""
    def judge(shot):
        chars, probs = uart_frames(shot, cpb)
        want = [bytes(p) + CRC.make("CRC-16/MODBUS").of(bytes(p)).to_bytes(2, "little") for p in frames_sent]
        got, silences, inside = [], [], []
        for k, (start, byte) in enumerate(chars):
            silence = None if k == 0 else start - (chars[k - 1][0] + 10 * cpb)
            if k == 0 or silence > 1.5 * 10 * cpb:
                got.append(bytearray())
                if k:
                    silences.append(silence)
            else:
                inside.append(silence)
            got[-1].append(byte)
        if [bytes(g) for g in got] != want:
            probs.append(f"frames on the wire {[g.hex(' ') for g in got]}, expected {[w.hex(' ') for w in want]}")
        if any(s < 3.5 * 10 * cpb for s in silences):
            probs.append(f"silence between frames {silences} clocks is under 3.5 characters ({int(35 * cpb)})")
        text = f"frames {' | '.join(g.hex(' ') for g in got)}; longest pause inside a frame {max(inside, default=0) * CLOCK_NS / 1000:.2f} us"
        if silences:
            text += (f"; silence between frames {silences[0] / (10 * cpb):.2f} characters = {silences[0] * CLOCK_NS / 1000:.1f} us"
                     f" (spec recommends 1750 us above 19200 baud)")
        return probs, text
    return judge


def judge_ws2812(groups):
    """groups: lists of 24-bit pixels, a latch between groups. Datasheet windows (existing decoder) and the exact clock counts."""
    def judge(shot):
        tl = shot.pad_timeline()
        frames, probs = ws2812_test.decode(tl, shot.n * CLOCK_NS)
        if frames != groups:
            probs.append(f"pixels {[[f'{x:06X}' for x in f] for f in frames]}, expected {[[f'{x:06X}' for x in f] for f in groups]}")
        pulses = shot.pulses(0)
        pulses = pulses[1:] if pulses and pulses[0][0] < 2 else pulses
        highs = sorted({b - a for a, b in pulses})
        lows = sorted({pulses[i + 1][0] - b for i, (a, b) in enumerate(pulses[:-1]) if i % 24 != 23})
        if not set(highs) <= {16, 32}:
            probs.append(f"high widths {highs} clocks, expected only 16 (400 ns) and 32 (800 ns)")
        if not set(lows) <= {34, 18}:
            probs.append(f"low widths inside a pixel {lows} clocks, expected only 34 (850 ns) and 18 (450 ns)")
        gaps = [pulses[i + 1][0] - b for i, (a, b) in enumerate(pulses[:-1]) if pulses[i + 1][0] - b > 2000]
        return probs[:4], (f"pixels {' | '.join(' '.join(f'{x:06X}' for x in f) for f in frames)}; high {highs} / low {lows} clocks"
                           + (f"; latch {gaps[0] * CLOCK_NS / 1000:.1f} us" if gaps else ""))
    return judge


def judge_spi(values, mode, bits, lsb, h):
    def judge(shot):
        pads, oe = shot.bus("pad"), shot.bus("uio_oe")
        need = 1 << 2 | 1 << 3 | 1 << 5                        # SCLK, MOSI, CS
        first = next((t for t in range(shot.n) if oe[t] & need == need), None)
        if first is None:
            return ["SCLK, MOSI and CS are never all driven"], ""
        P, last = [], None                                     # the decoder's form: "CS SCLK MOSI MISO"
        for t in range(first, shot.n):
            s = "".join(str(pads[t] >> p & 1) for p in (5, 2, 3, 4))
            if s != last:
                P.append((t * CLOCK_NS, s))
                last = s
        frames, viol, _ = spi_test.decode(P, mode, bits, lsb)
        probs = list(viol[:3])
        got = [f["mosi"] for f in frames]
        if got != values or any(f["n"] != bits for f in frames):
            probs.append(f"decoded {[hex(v) for v in got]} ({[f['n'] for f in frames]} bits), expected {[hex(v) for v in values]}")
        lead, idle, setup = set(), set(), set()
        for f in frames:
            e = f["edges"]
            for (t, is_lead), (t2, _) in zip(e, e[1:]):
                (lead if is_lead else idle).add((t2 - t) // CLOCK_NS)
            if e:
                setup.add((e[0][0] - f["t0"]) // CLOCK_NS)
        # from the instruction timing (host/spi_prog.py): lead phase h+2, idle phase h+3, CS to first edge h+2 clocks
        if frames and (lead != {h + 2} or idle != {h + 3} or setup != {h + 2}):
            probs.append(f"SCLK phases {sorted(lead)} / {sorted(idle)}, CS to first edge {sorted(setup)} clocks; expected {h + 2} / {h + 3} / {h + 2}")
        return probs, (f"MOSI {' '.join(f'{v:0{(bits + 3) // 4}X}' for v in got)}; SCLK {FCLK / (2 * h + 5) / 1e6:.2f} MHz "
                       f"(phases {sorted(lead)} / {sorted(idle)} clocks)")
    return judge


# ------------------------------------------------------------------------------------------------ the cases
def uart_case(name, tag, data, baud, program_cpb=None, wrong=False):
    cpb = round(FCLK / baud)
    return dict(group="uart", name=name, tag=tag, words=UW.uart_tx_program((program_cpb or cpb) - 2), pads=[0], trigger=0,
                data=list(data), judge=judge_uart(data, cpb), wrong=wrong)


def modbus_case(name, tag, payloads, baud, wrong=False):
    cpb = round(FCLK / baud)
    data = [w for p in payloads for w in [len(p), *p]]
    assert len(data) <= 4
    return dict(group="modbus", name=name, tag=tag, words=MB.modbus_tx(cpb, swap_crc=wrong), pads=[0], trigger=0, data=data,
                judge=judge_modbus(payloads, cpb), wrong=wrong)


def ws_case(name, tag, items, wrong=False):
    """items: 24-bit pixels (as sent on the wire: G R B) and 'latch'."""
    groups = [[]]
    data = []
    for it in items:
        if it == "latch":
            data.append(WS.LATCH_WORD)
            groups.append([])
        else:
            data.append(it << 8)
            groups[-1].append(it)
    assert len(data) <= 4
    return dict(group="ws2812", name=name, tag=tag, words=WS.ws2812(("long_t0h",) if wrong else ()), pads=[0], trigger=0, data=data,
                judge=judge_ws2812([g for g in groups if g]), wrong=wrong)


def spi_case(name, tag, mode, values, bits=8, lsb=False, h=4, program_mode=None):
    pm = mode if program_mode is None else program_mode
    return dict(group="spi", name=name, tag=tag, words=SP.master(pm, bits, lsb, h), pads=[2, 3, 5], trigger=2,
                data=[SP.tx_word(v, bits, lsb) for v in values], judge=judge_spi(values, mode, bits, lsb, h), wrong=program_mode is not None)


def cases():
    out = [
        uart_case("115200 baud, 55 A5 00 FF", "uart_a", [0x55, 0xA5, 0x00, 0xFF], 115200),
        uart_case("115200 baud, 41 80 01 7E", "uart_b", [0x41, 0x80, 0x01, 0x7E], 115200),
        uart_case("1000000 baud, DE AD BE EF", "uart_c", [0xDE, 0xAD, 0xBE, 0xEF], 1_000_000),
        uart_case("WRONG: bit time 3 % too long", "uart_x", [0x55, 0xA5, 0x00, 0xFF], 115200, program_cpb=357, wrong=True),
        modbus_case("115200 baud, payload 11 03", "mb_a", [[0x11, 0x03]], 115200),
        modbus_case("230400 baud, payload 01 03 6B", "mb_b", [[0x01, 0x03, 0x6B]], 230400),
        modbus_case("460800 baud, two frames back to back", "mb_c", [[0x0A], [0xF5]], 460800),
        modbus_case("WRONG: CRC bytes swapped", "mb_x", [[0x01, 0x03, 0x6B]], 230400, wrong=True),
        ws_case("four LEDs", "ws_a", [0xFF0000, 0x00FF00, 0x0000FF, 0xA55A3C]),
        ws_case("two LEDs, latch, one LED", "ws_b", [0x123456, 0x800001, "latch", 0x7FFFFE]),
        ws_case("WRONG: the high time of a 0 too long", "ws_x", [0x00FF00, 0x000000], wrong=True),
    ]
    for mode in range(4):
        out.append(spi_case(f"mode {mode}, 8 bits, A5 3C 01 FE", f"spi_m{mode}", mode, [0xA5, 0x3C, 0x01, 0xFE]))
    out += [
        spi_case("mode 0, 16 bits, least significant bit first", "spi_16", 0, [0x1234, 0x8001, 0xF0A5], bits=16, lsb=True),
        spi_case("mode 3, 32 bits", "spi_32", 3, [0xDEADBEEF, 0x00000001], bits=32),
        spi_case("mode 0, 8 bits, fastest setting h=0", "spi_fast", 0, [0x96, 0x69, 0xC3, 0x5A], h=0),
        spi_case("WRONG: program for mode 1, judged as mode 0", "spi_x", 0, [0xA5, 0x3C, 0x01, 0xFE], program_mode=1),
    ]
    return out


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--port", required=True)
    ap.add_argument("--only", help="comma-separated groups: uart,modbus,ws2812,spi")
    ap.add_argument("--case", help="only the cases with these tags (comma-separated)")
    a = ap.parse_args()
    todo = cases()
    if a.only:
        todo = [c for c in todo if c["group"] in a.only.split(",")]
    if a.case:
        todo = [c for c in todo if c["tag"] in a.case.split(",")]
    with SerialLink(a.port) as link:
        chip = S.ShmemHost(link)
        chip.resync2()
        chip.stop(0)
        chip.stop(1)
        if chip.status().err:
            chip.clear_err()
        group = None
        try:
            for c in todo:
                if c["group"] != group:
                    group = c["group"]
                    print(group.upper())
                try:
                    shot = transmit(chip, c["tag"], c["words"], c["pads"], c["data"], c["trigger"])
                    probs = pin_problems(shot, c["pads"])
                    more, text = c["judge"](shot)
                    probs += more
                    capture = os.path.basename(shot.path)
                except (CaptureError, C.HostError) as e:
                    probs, text, capture = [f"NO RESULT: {e}"], "", "-"
                    results.append((c["name"], False, probs[0]))
                    print(f"  FAIL  {c['name']:46s} {probs[0]}", flush=True)
                    continue
                if c["wrong"]:
                    ok = bool(probs)
                    line = f"  {'OK  ' if ok else 'FAIL'}  {c['name']:46s} {'rejected: ' + probs[0] if ok else 'NOT REJECTED'}"
                else:
                    ok = not probs
                    line = f"  {'OK  ' if ok else 'FAIL'}  {c['name']:46s} {text if ok else '; '.join(probs[:3])}"
                results.append((c["name"], ok, capture))
                print(line + f"   [{capture}]", flush=True)
        finally:
            chip.stop(0)
            for p in range(8):
                chip.write(C.pad_addr(p), 0)
    bad = sum(not ok for _, ok, _ in results)
    print(f"RESULT hw_stage1: {'PASS' if results and not bad else 'FAIL'}   ({len(results) - bad} of {len(results)} cases as expected)")
    return 1 if bad or not results else 0


if __name__ == "__main__":
    sys.exit(main())
