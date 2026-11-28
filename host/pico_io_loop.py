# Preliminary IO loop check, MicroPython on the Raspberry Pi Pico. Run it from the PC without saving it to the Pico:
#     python -m mpremote connect COM7 run host/pico_io_loop.py
# Wiring: GP16 -> DE0-Nano io[0] (PIN_L15), GP17 -> io[1] (PIN_P16), GP18 -> io[2] (PIN_N16), GP19 -> io[3] (PIN_K16), GND shared.
#
# Phase A (Pico drives): four square waves, 500 Hz / 1 kHz / 2 kHz / 4 kHz on GP16..GP19 for PHASE_S seconds.
#   The FPGA (KEY1 released) only reads the wires. Check the waveforms on SignalTap (in_s2).
# Phase B (FPGA drives): the Pico stops driving and counts rising edges for MEASURE_S seconds.
#   Hold KEY1 on the DE0-Nano during this window: the FPGA drives the same four frequencies.
#   Check the waveforms on SignalTap (sig) and the counts printed here.
import time
import rp2
from machine import Pin

PINS = [16, 17, 18, 19]
FREQ = [500, 1000, 2000, 4000]   # Hz, must match io_loop_top.v
PHASE_S = 6
PAUSE_S = 3
MEASURE_S = 6
TOL = 0.01                       # 1 % tolerance on the counted frequency


# Toggle the pin every 32 clocks; each half period is 32 cycles, so the period is 64 cycles.
@rp2.asm_pio(set_init=rp2.PIO.OUT_LOW)
def square():
    wrap_target()
    set(pins, 1) [31]
    set(pins, 0) [31]
    wrap()


def phase_a():
    print("PHASE A: Pico drives GP16..GP19 at", FREQ, "Hz for", PHASE_S, "s")
    sms = [rp2.StateMachine(i, square, freq=FREQ[i] * 64, set_base=Pin(PINS[i])) for i in range(4)]
    for s in sms:
        s.active(1)
    time.sleep(PHASE_S)
    for s in sms:
        s.active(0)
    for p in PINS:
        Pin(p, Pin.IN)               # release the wires


def phase_b():
    # Measure the period between rising edges. Gaps longer than 3 periods (KEY1 released) are ignored,
    # so the result does not depend on how long KEY1 is held during the window.
    last = [None, None, None, None]
    dt_sum = [0, 0, 0, 0]
    dt_n = [0, 0, 0, 0]
    limit = [3 * (1000000 // f) for f in FREQ]

    def make_handler(i):
        def handler(pin):
            now = time.ticks_us()
            prev = last[i]
            if prev is not None:
                d = time.ticks_diff(now, prev)
                if d < limit[i]:
                    dt_sum[i] += d
                    dt_n[i] += 1
            last[i] = now
        return handler

    pins = [Pin(p, Pin.IN) for p in PINS]
    for i, p in enumerate(pins):
        p.irq(trigger=Pin.IRQ_RISING, handler=make_handler(i))
    print("PHASE B: the Pico is listening. Hold KEY1 on the DE0-Nano now for", MEASURE_S, "s")
    time.sleep(MEASURE_S)
    for p in pins:
        p.irq(handler=None)
    ok_all = True
    for i in range(4):
        measured = 1000000 * dt_n[i] / dt_sum[i] if dt_sum[i] else 0.0
        ok = dt_n[i] >= 10 and abs(measured - FREQ[i]) <= FREQ[i] * TOL
        ok_all = ok_all and ok
        print("GP%d  expected %d Hz  measured %.1f Hz  active edges %d  %s" % (PINS[i], FREQ[i], measured, dt_n[i], "PASS" if ok else "FAIL"))
    print("PHASE B RESULT:", "PASS" if ok_all else "FAIL (is KEY1 held? is the FPGA programmed?)")


phase_a()
time.sleep(PAUSE_S)
phase_b()
