# Multi-byte SPI link check, MicroPython on the Raspberry Pi Pico (SPI master, mode 0, MSB first). Run from the PC:
#     python -m mpremote connect COM7 run host/pico_spi_multi.py
# The DE0-Nano must hold quartus/spi_multi. KEY1 is not used.
# Wiring: GP16 MISO (input), GP17 CS_N, GP18 SCK, GP19 MOSI, GND.
#
# Reply rule of the FPGA: byte i of a frame is byte i of the previous frame, or 0x00 if that frame was shorter.
# So every reply byte checks both directions. The frames are random data, built before the timed loop so that
# they follow each other as closely as MicroPython allows.
import random
import time
from machine import Pin, SPI

BAUDS = [100_000, 1_000_000, 2_500_000]
CASES = [("7 bytes", 7), ("12 bytes", 12), ("1..32 bytes", 0)]     # 0 = random length
FRAMES = 3000                     # checked frames per speed and case
POOL = 64                         # different frames, used in turn
# To watch one speed on SignalTap for longer, set these before the script (same mpremote command), for example:
#     python -m mpremote connect COM7 exec "HOLD_BAUD=1000000" run host/pico_spi_multi.py
if globals().get("HOLD_BAUD"):
    BAUDS = [globals()["HOLD_BAUD"]]
    FRAMES = 30000

cs = Pin(17, Pin.OUT, value=1)
spi = SPI(0, baudrate=BAUDS[0], polarity=0, phase=0, bits=8, firstbit=SPI.MSB, sck=Pin(18), mosi=Pin(19), miso=Pin(16))
random.seed(1234)


def make_pool(length):
    pool = [bytearray(random.getrandbits(8) for _ in range(length or random.randint(1, 32))) for _ in range(POOL)]
    expect = []
    for i in range(POOL):
        n, prev = len(pool[i]), pool[i - 1]            # i - 1 wraps to the last frame of the pool
        expect.append(bytearray(prev[k] if k < len(prev) else 0 for k in range(n)))
    return pool, expect, [bytearray(len(f)) for f in pool]


def xfer(tx, rx):
    cs(0)
    spi.write_readinto(tx, rx)
    cs(1)


def hexs(b):
    return " ".join("%02X" % x for x in b)


def run_case(name, length):
    pool, expect, rxs = make_pool(length)
    xfer(pool[0], rxs[0])         # priming frame (not checked): the FPGA now holds a known previous frame
    bad_frames = bad_bytes = total = shown = 0
    min_gap = 1_000_000
    start = time.ticks_us()
    end = start
    for k in range(1, FRAMES + 1):
        i = k % POOL
        tx, rx = pool[i], rxs[i]
        gap = time.ticks_diff(time.ticks_us(), end)
        xfer(tx, rx)
        end = time.ticks_us()
        if k > 1 and gap < min_gap:
            min_gap = gap
        total += len(tx)
        if rx != expect[i]:
            bad_frames += 1
            bad_bytes += sum(a != b for a, b in zip(rx, expect[i]))
            if shown < 3:
                shown += 1
                print("   frame %d wrong\n     expected %s\n     received %s" % (k, hexs(expect[i]), hexs(rx)))
    secs = time.ticks_diff(end, start) / 1e6
    print("  %-12s frames %d  bytes %6d  bad frames %d  bad bytes %d  %5.0f frames/s  shortest gap %d us  %s"
          % (name, FRAMES, total, bad_frames, bad_bytes, FRAMES / secs, min_gap, "PASS" if bad_frames == 0 else "FAIL"))
    return total, bad_frames


all_bytes = all_bad = 0
for baud in BAUDS:
    spi.init(baudrate=baud, polarity=0, phase=0, bits=8, firstbit=SPI.MSB)
    print("SCK %d Hz requested:" % baud, spi)
    for name, length in CASES:
        b, bad = run_case(name, length)
        all_bytes += b
        all_bad += bad

# example frames, so the data itself can be seen
print("Example at %d Hz:" % BAUDS[-1])
first, second = bytearray(range(0xA0, 0xAC)), bytearray(range(0x50, 0x57))
r = bytearray(len(first))
xfer(first, r)
r = bytearray(len(second))
xfer(second, r)
print("  sent     ", hexs(first))
print("  then sent", hexs(second))
print("  received ", hexs(r), " (first 7 bytes of the 12-byte frame)")
if r != first[:7]:
    all_bad += 1

print("TOTAL bytes each way %d   bad frames %d" % (all_bytes, all_bad))
print("RESULT:", "PASS" if all_bad == 0 else "FAIL (is quartus/spi_multi loaded on the FPGA?)")
