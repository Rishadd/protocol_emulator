# SPI link check, MicroPython on the Raspberry Pi Pico (SPI master, mode 0, MSB first). Run from the PC, not saved to the Pico:
#     python -m mpremote connect COM7 run host/pico_spi_link.py
# The DE0-Nano must hold quartus/spi_link (NOT io_loop: that design drives all four wires while KEY1 is held).
# Wiring: GP16 MISO (input), GP17 CS_N, GP18 SCK, GP19 MOSI, GND.
#
# Each frame sends one counting byte. The FPGA answers with
#   KEY1 released: the byte sent in the previous frame (echo)  -> proves Pico -> FPGA
#   KEY1 held    : the fixed byte 0x3C                        -> proves FPGA -> Pico
# 0x3C is never sent, so the two kinds of reply cannot be confused. Anything else is an error.
import time
from machine import Pin, SPI

BAUD = 1_000_000
FPGA_BYTE = 0x3C
RUN_S = 30
GAP_MS = 200                      # time between frames

cs = Pin(17, Pin.OUT, value=1)
spi = SPI(0, baudrate=BAUD, polarity=0, phase=0, bits=8, firstbit=SPI.MSB, sck=Pin(18), mosi=Pin(19), miso=Pin(16))


def frame(value):
    tx, rx = bytearray([value]), bytearray(1)     # allocate before CS_N goes low, so the frame stays short
    cs(0)
    spi.write_readinto(tx, rx)
    cs(1)
    return rx[0]


def next_value(v):
    v = (v + 1) & 0xFF
    return (v + 1) & 0xFF if v == FPGA_BYTE else v


print(spi)
print("Running %d s. KEY1 released = echo (Pico -> FPGA). Hold KEY1 = FPGA sends 0x%02X (FPGA -> Pico)." % (RUN_S, FPGA_BYTE))
sent = 0x20
frame(sent)                       # priming frame: gives the FPGA a known "previous byte"
echo_ok = fpga_ok = errors = n = 0
start = time.ticks_ms()
while time.ticks_diff(time.ticks_ms(), start) < RUN_S * 1000:
    time.sleep_ms(GAP_MS)
    prev, sent = sent, next_value(sent)
    got = frame(sent)
    n += 1
    if got == prev:
        echo_ok += 1
        verdict = "KEY1 up    PICO->FPGA OK  (FPGA echoed 0x%02X)" % prev
    elif got == FPGA_BYTE:
        fpga_ok += 1
        verdict = "KEY1 held  FPGA->PICO OK  (FPGA byte)"
    else:
        errors += 1
        verdict = "ERROR  expected 0x%02X or 0x%02X" % (prev, FPGA_BYTE)
    print("#%03d  sent 0x%02X  received 0x%02X  %s" % (n, sent, got, verdict))

print("frames %d   Pico->FPGA OK %d   FPGA->Pico OK %d   errors %d" % (n, echo_ok, fpga_ok, errors))
if errors:
    print("RESULT: FAIL")
elif echo_ok and fpga_ok:
    print("RESULT: PASS (both directions seen)")
else:
    print("RESULT: INCOMPLETE (no errors, but only one direction seen: run again and press KEY1 for part of the run)")
