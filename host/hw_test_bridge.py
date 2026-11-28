#!/usr/bin/env python3
"""Hardware check of the path PC -> USB -> Pico bridge -> SPI -> FPGA and back, through the unchanged host/serial_link.py.

Needs: host/pico_bridge.py saved on the Pico as main.py, and quartus/spi_multi loaded on the DE0-Nano.
    python -m mpremote connect COM7 cp host/pico_bridge.py :main.py + reset
    python host/hw_test_bridge.py --port COM7                  # echo test
    python host/hw_test_bridge.py --port COM7 --probe          # also try to upset the bridge, then recover it
    python host/hw_test_bridge.py --port COM7 --hold 20        # only send 12-byte frames for 20 s (to watch on SignalTap)

The FPGA answers byte i of a frame with byte i of the previous frame, or 0x00 if that frame was shorter (frames of 1..32 bytes).
ChipHost cannot run against this design (it expects a chip's status and CRC), so only its frame builder is used here.
"""
import argparse
import os
import random
import statistics
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from chip_host import ChipHost                      # noqa: E402
from serial_link import SerialLink                  # noqa: E402


def expected(prev, n):
    return (prev + bytes(n))[:n]


class Echo:
    """Sends frames, checks every reply against the frame before it, and keeps what was sent."""

    def __init__(self, link, log):
        self.link, self.log, self.prev = link, log, None
        self.errors = self.frames = self.bytes = 0
        self.times = []

    def send(self, tx):
        t0 = time.perf_counter()
        rx = self.link.transfer(tx)
        self.times.append(time.perf_counter() - t0)
        if self.log:
            self.log.write(tx.hex() + "\n")
        if self.prev is not None:                       # the first frame after (re)connecting only primes the FPGA
            self.frames += 1
            self.bytes += len(tx)
            want = expected(self.prev, len(tx))
            if rx != want:
                self.errors += 1
                if self.errors <= 3:
                    print(f"    wrong reply\n      expected {want.hex(' ')}\n      received {rx.hex(' ')}")
        self.prev = bytes(tx)
        return rx


def run_case(echo, name, make, count):
    f0, b0, e0 = echo.frames, echo.bytes, echo.errors
    echo.times = []
    t0 = time.perf_counter()
    for k in range(count):
        echo.send(make(k))
    secs = time.perf_counter() - t0
    ms = sorted(1000 * t for t in echo.times)
    bad = echo.errors - e0
    print(f"  {name:28s} frames {echo.frames - f0:5d}  bytes {echo.bytes - b0:6d}  bad {bad}  {count / secs:6.0f} frames/s  "
          f"round trip median {statistics.median(ms):.2f} ms, 99% {ms[int(0.99 * (len(ms) - 1))]:.2f} ms, max {ms[-1]:.2f} ms  "
          f"{'PASS' if bad == 0 else 'FAIL'}")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--port", required=True)
    ap.add_argument("--frames", type=int, default=5000, help="frames per random case")
    ap.add_argument("--seed", type=int, default=1)
    ap.add_argument("--hold", type=float, help="only send 12-byte frames for this many seconds")
    ap.add_argument("--probe", action="store_true", help="afterwards send bad input to the bridge and recover it")
    ap.add_argument("--sent-log", help="write every sent frame (hex, one per line) to this file")
    a = ap.parse_args()
    rnd = random.Random(a.seed)
    log = open(a.sent_log, "w") if a.sent_log else None
    link = SerialLink(a.port)
    echo = Echo(link, log)
    rbytes = lambda n: bytes(rnd.getrandbits(8) for _ in range(n))
    try:
        echo.send(rbytes(12))
        if a.hold:
            end = time.time() + a.hold
            while time.time() < end:
                run_case(echo, "hold: 12 bytes", lambda k: rbytes(12), 1000)
        else:
            run_case(echo, "7 bytes, random", lambda k: rbytes(7), a.frames)
            run_case(echo, "12 bytes, random", lambda k: rbytes(12), a.frames)
            run_case(echo, "1..32 bytes, random", lambda k: rbytes(rnd.randint(1, 32)), a.frames)
            run_case(echo, "ChipHost v2 frames", lambda k: ChipHost.frame2_bytes(
                rnd.choice((0, 1, 2)), k & 0xFF, rnd.getrandbits(16), rnd.getrandbits(32)), 1000)
            patterns = [bytes([v]) * n for v in (0x00, 0xFF, 0x55, 0xAA, 0x0A, 0x0D, 0x03, 0x04) for n in (32, 1, 32, 12)]
            run_case(echo, "fixed patterns", lambda k: patterns[k], len(patterns))

            print("  3 s without traffic, then one frame ...")
            time.sleep(3)
            run_case(echo, "after a pause", lambda k: rbytes(12), 10)

            print("  closing and reopening the COM port ...")
            link.close()
            link = SerialLink(a.port)
            echo.link = link                            # the FPGA still holds the last frame, so the next reply is checked too
            run_case(echo, "after reopening", lambda k: rbytes(12), 100)

        print(f"TOTAL checked frames {echo.frames}, bytes each way {echo.bytes}, wrong replies {echo.errors}")
        failed = echo.errors > 0

        if a.probe:
            print("Probing the bridge (what happens with unexpected input):")

            def alive(label):
                try:
                    prime = rbytes(12)
                    link.transfer(prime)
                    tx = rbytes(12)
                    ok = link.transfer(tx) == prime
                    print(f"    {label:52s} {'bridge works' if ok else 'WRONG REPLY'}")
                    return ok
                except (IOError, ValueError, UnicodeDecodeError) as e:
                    print(f"    {label:52s} bridge FAILED: {str(e)[:90]}")
                    return False

            link.s.write(b"hello\n\nF\n")
            time.sleep(0.2)
            alive("after lines that do not start with 'F '")
            link.s.write(b"F zz\n")                      # not hex
            time.sleep(0.5)
            print(f"    bridge output after 'F zz': {link.s.read(link.s.in_waiting or 1)[-120:]!r}")
            failed |= not alive("after a line with bad hex")
            link.s.write(b"\x03")                        # leave whatever is running, then soft reboot: main.py starts again
            time.sleep(0.3)
            link.s.write(b"\x04")
            time.sleep(1.5)
            link.s.reset_input_buffer()
            failed |= not alive("after recovery (Ctrl-C, Ctrl-D soft reboot)")

        print("RESULT:", "FAIL" if failed else "PASS")
        return 1 if failed else 0
    except IOError as e:
        print(f"LINK ERROR after {echo.frames} checked frames: {e}")
        print("RESULT: FAIL")
        return 1
    finally:
        link.close()
        if log:
            log.close()


if __name__ == "__main__":
    sys.exit(main())
