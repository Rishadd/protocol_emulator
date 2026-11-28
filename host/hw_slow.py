#!/usr/bin/env python3
"""Slow and long transmissions on both engines, judged by SignalTap sampling at 1 MHz (quartus/chip_pico_slow, 16 ms per capture).

    (program quartus/chip_pico_slow/chip_pico_slow.sof first)
    python host/hw_slow.py --port COM7
Slow baud rates do not fit the 410 us window of the 40 MHz capture; messages longer than the 4-word TX FIFO are fed by the PC while
the engine sends (one word per management frame, about 1.4 ms). Resolution is 1 us: bytes and bit order are checked here, exact
clock counts are checked at 25 ns by hw_stage1.py and hw_stage2.py.
"""
import os
import sys
import time

os.environ["PROTO_FCLK"] = "40e6"
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import stap                                                   # noqa: E402

SLOW = os.path.abspath(os.path.join(HERE, "..", "quartus", "chip_pico_slow"))
_write = stap.write_stp
stap.PROJECT = SLOW
stap.OUT = os.path.join(SLOW, "logs", "stap")
stap.CLOCK_NS = 1000
stap.write_stp = lambda path, net, edge: _write(path, net, edge, clock="clk_1m_reg", sof="chip_pico_slow.sof")

import chip_host as C                                         # noqa: E402
import crc_model as CRC                                       # noqa: E402
import hw_stage1 as ST1                                       # noqa: E402
import hw_stage2 as ST2                                       # noqa: E402
import i2c_prog as I2C                                        # noqa: E402
import i2c_test                                               # noqa: E402
import jtag_prog as JT                                        # noqa: E402
import modbus_prog as MB                                      # noqa: E402
import proto_lib as PL                                        # noqa: E402
import shmem_host as S                                        # noqa: E402
import spi_prog as SP                                         # noqa: E402
import uart_workload as UW                                    # noqa: E402
from hw_common import release_all, flush, place, image        # noqa: E402
from serial_link import SerialLink                            # noqa: E402

for module in (ST1, ST2):
    module.CLOCK_NS = 1000                                    # their judges turn sample numbers into time with this
FCLK = 40_000_000
results = []


def record(name, ok, line):
    results.append((name, ok))
    print(f"  {'OK  ' if ok else 'FAIL'}  {name:62s} {line}", flush=True)


def judge_uart(data, cpb, line_pin=0):
    def judge(v):
        bit_ns = cpb * 25
        frames = PL.uart_decode(PL.timeline(v.pad_timeline(), line_pin), bit_ns, tol_ns=1500)
        got = bytes(b for _, b, ok, _ in frames if ok)
        probs = [] if got == bytes(data) else [f"decoded {got.hex(' ')}, expected {bytes(data).hex(' ')}"]
        if any(not ok for _, _, ok, _ in frames):
            probs.append("a stop bit is missing")
        span = (frames[-1][0] - frames[0][0]) / 1e6 if frames else 0
        return probs, f"{len(got)} bytes {got.hex(' ')} over {span:.2f} ms at {FCLK / cpb:.0f} baud"
    return judge


def judge_spi(values):
    """Mode 0: MOSI read at every rising SCLK edge while CS is low, eight bits per byte. Frames are not separated by CS here: the CS high
    time between queued frames (about 125 ns) is shorter than the 1 us sample; CS timing is checked at 25 ns in hw_stage1.py."""
    def judge(v):
        pads, oe = v.bus("pad"), v.bus("uio_oe")
        need = 1 << 2 | 1 << 3 | 1 << 5
        first = next((t for t in range(v.n) if oe[t] & need == need), None)
        if first is None:
            return ["SCLK, MOSI and CS are never all driven"], ""
        bits, times = [], []
        for t in range(first + 1, v.n):
            if pads[t] >> 2 & 1 and not pads[t - 1] >> 2 & 1 and not pads[t] >> 5 & 1:
                bits.append(pads[t] >> 3 & 1)
                times.append(t)
        got = [int("".join(map(str, bits[i:i + 8])), 2) for i in range(0, len(bits) - len(bits) % 8, 8)]
        probs = [] if got == values and len(bits) % 8 == 0 else [f"decoded {[hex(x) for x in got]} ({len(bits)} clock edges), expected {[hex(x) for x in values]}"]
        span = (times[-1] - times[0]) / 1000 if times else 0
        return probs, f"{len(got)} bytes {' '.join(f'{x:02X}' for x in got)} over {span:.2f} ms"
    return judge


def judge_i2c(bytes_want):
    def judge(v):
        pads = v.bus("pad")
        P, last = [], None
        for t in range(v.n):
            s = f"{pads[t] >> I2C.SDA & 1}{pads[t] >> I2C.SCL & 1}"
            if s != last:
                P.append((t * 1000, s))
                last = s
        trans, viol, T = i2c_test.decode(P)
        probs = [x for x in viol if "same time" not in x][:3]      # at 1 us two edges can fall into one sample
        want = [("S", [(b, 1) for b in bytes_want], True)]
        got = [(a, list(b), c) for a, b, c in trans]
        if got != want:
            probs.append(f"bus shows {got}, expected {want}")
        longest = max(T["low"], default=0) / 1000
        return probs, f"{len(bytes_want)} bytes " + " ".join(f"{b:02X}" for b in bytes_want) + f"; longest SCL low (waiting for the PC) {longest:.0f} us"
    return judge


def cases():
    out = []
    for baud in (9600, 19200):
        cpb = round(FCLK / baud)
        data = [0x55, 0x00, 0xFF, 0xA7]
        out.append((f"UART {baud} baud, 4 bytes", f"sl_u{baud}", UW.uart_tx_program(cpb - 2), [0], 0, data, (), judge_uart(data, cpb)))
    data = [0x48, 0x65, 0x6C, 0x6C, 0x6F, 0x21]                 # 4 queued, 2 sent while the engine runs
    out.append(("UART 115200, 6 bytes fed while sending", "sl_ulong", UW.uart_tx_program(round(FCLK / 115200) - 2), [0], 0, data, (),
                judge_uart(data, round(FCLK / 115200))))
    vals = [0x10, 0x32, 0x54, 0x76, 0x98, 0xBA]
    out.append(("SPI mode 0, 6 frames fed while sending (slow clock)", "sl_spi", SP.master(0, 8, False, 99), [2, 3, 5], 2,
                [SP.tx_word(x, 8, False) for x in vals], (), judge_spi(vals)))
    payload = [0xA0, 0x00, 0x11, 0x22, 0x33, 0x44]
    words = [I2C.word(b << 1 | 1, s=int(k == 0), p=int(k == len(payload) - 1)) for k, b in enumerate(payload)]
    out.append(("I2C 100 kHz, 6-byte write fed while sending", "sl_i2c", I2C.master(100), [I2C.SDA, I2C.SCL], I2C.SDA, words,
                (I2C.SDA, I2C.SCL), judge_i2c(payload)))
    jt = [*JT.scan_words(JT.bits_of(0x0123456789ABCDEF0011223344556677, 128)), JT.idle_word(4)]
    out.append(("JTAG 128-bit scan over 4 data words", "sl_jtag", JT.jtag_master(100), [JT.TCK, JT.TMS, JT.TDI], JT.TCK, jt, (), ST2.judge_jtag(jt)))
    cpb = round(FCLK / 19200)
    mpay = [0x11, 0x03, 0x6B]
    want = bytes(mpay) + CRC.make("CRC-16/MODBUS").of(bytes(mpay)).to_bytes(2, "little")
    out.append(("Modbus RTU 19200 baud, 3 bytes + CRC", "sl_mb", MB.modbus_tx(cpb), [0], 0, [len(mpay), *mpay], (), judge_uart(want, cpb)))
    out.append(("WRONG: UART 9600 sent, judged as 19200", "sl_x", UW.uart_tx_program(round(FCLK / 9600) - 2), [0], 0, [0x55, 0xA7], (),
                judge_uart([0x55, 0xA7], round(FCLK / 19200))))
    return out


def feed(chip, e, img, data):
    """Queue what fits, start, and send the rest while the engine works (a push into a full FIFO is refused as BUSY and repeated)."""
    chip.stop(e)
    for w in data[:4]:
        if not chip.push_tx(e, w):
            flush(chip, e)
            raise C.HostError("the TX FIFO did not take a word")
    chip.run(e, True)
    chip._win[e] = img.window
    # one push and one pop per word: programs that reply to every byte (SPI, I2C, JTAG) would otherwise stall on a full RX FIFO
    cmds = []
    for w in data[4:]:
        cmds += [(C.OP2_READ, C.ENG_BASE[e] + C.RX_DATA, 0), (C.OP2_WRITE, C.ENG_BASE[e] + C.TX_DATA, w)]
    if cmds:
        res = chip.pipeline2(cmds)
        codes = [r.code for r in res[1::2]]                       # the pushes; a pop of an empty RX FIFO may answer BUSY
        if any(codes):
            raise C.HostError(f"a word was not accepted while sending (codes {codes})")
    time.sleep(0.03)
    chip.stop(e)
    while chip.pop_rx(e) is not None:
        pass


def main():
    port = sys.argv[sys.argv.index("--port") + 1]
    todo = cases()
    done, t0, total = 0, time.time(), 2 * len(todo)
    with SerialLink(port) as link:
        chip = S.ShmemHost(link)
        chip.resync2()
        release_all(chip)
        for name, tag, words, pads, trig, data, od, judge in todo:
            for e in (0, 1):
                swap = 4 * e
                label = f"engine {e}: {name}"
                try:
                    release_all(chip)
                    flush(chip, e)
                    release_all(chip)
                    img = image(words, ST2.ORIGIN[e])
                    place(chip, e, img, pads=pads, swap=swap, od=set(od), inputs={i: i ^ swap for i in range(8)})
                    with stap.Capture.arm(f"uio_oe[{trig ^ swap}]", "rising edge", name=f"{tag}_e{e}") as job:
                        deadline = time.time() + 90
                        while not job.done() and time.time() < deadline:
                            feed(chip, e, img, data)
                        shot = job.result()[0]
                    probs, text = judge(ST2.View(shot, swap))
                    wrong = tag == "sl_x"
                    record(label, bool(probs) == wrong, (("rejected: " + probs[0]) if probs else "NOT REJECTED") if wrong
                           else (text if not probs else "; ".join(probs[:2])) + f"   [{os.path.basename(shot.path)}]")
                except (stap.CaptureError, C.HostError, IOError) as ex:
                    record(label, False, f"NO RESULT: {type(ex).__name__}: {ex}")
                    chip.resync2()
                done += 1
                print(f"PROGRESS {done}/{total}, about {(time.time() - t0) / done * (total - done) / 60:.1f} min left", flush=True)
        release_all(chip)
    bad = sum(not ok for _, ok in results)
    print(f"RESULT hw_slow: {'PASS' if results and not bad else 'FAIL'}   ({len(results) - bad} of {len(results)} as expected)")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
