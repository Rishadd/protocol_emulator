# MicroPython, runs ON the Raspberry Pi Pico (copy to the Pico as main.py). It is a dumb SPI master controlled over USB serial:
# the PC sends one line "F <hex bytes>" per frame, the Pico clocks it out on the chip's management SPI (mode 0, MSB first, CS_N low for the
# whole frame) and answers with one line of the bytes it read back (or "E <reason>" if the line could not be used; no frame is
# sent for a line that is not valid hex). All protocol logic stays in host/chip_host.py on the PC.
# Wiring (3.3 V only): GP18 SCK -> chip SCLK, GP19 MOSI -> chip MOSI, GP16 MISO <- chip MISO, GP17 CS_N -> chip CS_N, common GND.
# The chip needs at least 8 system clocks per SCLK phase: at 40 MHz keep the SPI clock at or below 2.5 MHz (1 MHz here).
# "X <bits> <hex>" sends a frame of ANY number of bits (1..128, the value right-aligned, MSB first), clocked by hand, so that a test can
# cut a frame in the middle of a byte; the answer "X <hex>" holds the bits seen on MISO.
import sys
import time
from machine import Pin, SPI


def spi_on():
    return SPI(0, baudrate=1_000_000, polarity=0, phase=0, bits=8, firstbit=SPI.MSB, sck=Pin(18), mosi=Pin(19), miso=Pin(16))


spi = spi_on()
cs = Pin(17, Pin.OUT, value=1)


def by_hand(nbits, value):
    """Mode 0 at about 100 kHz on the same pins, as plain port pins; the SPI peripheral is set up again afterwards."""
    global spi
    spi.deinit()
    sck, mosi, miso = Pin(18, Pin.OUT, value=0), Pin(19, Pin.OUT, value=0), Pin(16, Pin.IN)
    got = 0
    cs(0)
    try:
        time.sleep_us(4)
        for k in range(nbits - 1, -1, -1):
            mosi((value >> k) & 1)
            time.sleep_us(4)
            sck(1)
            got = got << 1 | miso()
            time.sleep_us(4)
            sck(0)
        time.sleep_us(4)
    finally:
        cs(1)
        spi = spi_on()
    return got


while True:
    line = sys.stdin.readline().strip()
    if line.startswith("X "):
        try:
            _, n, h = line.split()
            n = int(n)
            if not 1 <= n <= 128:
                raise ValueError("bit count must be 1..128")
            print("X %032x" % by_hand(n, int(h, 16)))
        except Exception as e:
            print("E " + str(e))
        continue
    if not line.startswith("F "):
        continue
    try:
        out = bytes.fromhex(line[2:])
        back = bytearray(len(out))
        cs(0)
        try:
            spi.write_readinto(out, back)
        finally:
            cs(1)
    except Exception as e:                  # a damaged line must not stop the bridge: answer "E ..." and keep listening
        print("E " + str(e))
        continue
    print("F " + back.hex())
