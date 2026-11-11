#!/usr/bin/env python3
"""10BASE-T transmit firmware for the engine (firmware only, no RTL change). Needs a 40 MHz clock: a Manchester half bit (50 ns) is exactly
2 clocks. Pin 0 carries the single-ended Manchester stream (TD+); an external inverter or line driver makes TD- (docs/ETHERNET_FEASIBILITY.md).

How a symbol gets out in exactly 2 clocks: `OUT1 0` shifts one OSR bit to the pin and takes 1 clock, the next instruction (1 clock) is the
second half of the symbol while the pin keeps its level. So every symbol is `OUT1 0` plus one other single-clock instruction, and that
instruction does the housekeeping (loop counter, loading the next block). The OSR is shifted LSB first and refilled every 24 symbols:
    OUT1 0 ; SETL n          symbol 0 of a block, loop counter set in its second clock
    OUT1 0 ; DJNZ loop       symbols 1 .. n   (the loop is two instructions = one symbol per round)
    OUT1 0 ; LDI r1, next    symbol n+1       next block's 24 symbols into a register
    OUT1 0 ; RPUT OSR, r1    symbol n+2       the OSR now holds the next block; the next OUT1 follows at once
A frame of 72 bytes (preamble, SFD, 64-byte frame) is 1152 symbols = 48 blocks of 24 symbols, about 8 words per block.
After the last symbol the pin is driven low (idle).
"""
import os

import asm as A
import eth10 as E

FCLK = float(os.environ.get("PROTO_FCLK", "50e6"))
PIN = 0
BLOCK = 24
LOOP = BLOCK - 3                 # symbols inside the DJNZ loop


def blocks_of(symbols):
    assert len(symbols) % BLOCK == 0
    return [sum(s << j for j, s in enumerate(symbols[i:i + BLOCK])) for i in range(0, len(symbols), BLOCK)]


def clocks(ns):
    return int(ns * FCLK / 1e9 + 1e-6)


def eth_tx(frame, mut=(), gap_ns=12_000, nlp_ns=16_000_000):
    """The frame, then idle for gap_ns (the standard asks for at least 9.6 us between frames), one 100 ns link pulse, idle until nlp_ns have passed since the
    previous pulse, and again (a real station sends a link pulse every 16 ms while it has nothing to send; this demo sends the frame in between).
    mut: planted bugs for the tests: bad_fcs, short_preamble, msb_first_bytes, wrong_polarity, odd_symbol, short_gap, wide_pulse, fast_pulse."""
    fr = bytearray(frame)
    if "bad_fcs" in mut:
        fr[-1] ^= 0x01
    sym = E.symbols_of(bytes(fr))
    if "short_preamble" in mut:
        sym = sym[16:]                      # one preamble byte less
    if "wrong_polarity" in mut:
        sym = [1 - s for s in sym]
    if "msb_first_bytes" in mut:
        sym = E.manchester([(b >> i) & 1 for b in E.wire_bytes(bytes(fr)) for i in range(7, -1, -1)])
    while len(sym) % BLOCK:
        sym.append(0)
    blks = blocks_of(sym)
    a = A.Asm()
    a.CFG(out_pin=PIN, osr_msb=0)
    a.SETLO(PIN)
    a.DIRO(PIN)
    a.label("top")
    a.LDI(1, blks[0])
    a.RPUT("OSR", 1)
    for i, b in enumerate(blks):
        nxt = blks[i + 1] if i + 1 < len(blks) else 0
        a.OUT1(0); a.SETL(LOOP + (1 if "odd_symbol" in mut and i == 5 else 0))
        a.label(f"l{i}")
        a.OUT1(0); a.DJNZ(f"l{i}")
        a.OUT1(0); a.LDI(1, nxt)
        a.OUT1(0); a.RPUT("OSR", 1)
    a.SETLO(PIN)
    gap = clocks(4_000 if "short_gap" in mut else gap_ns)
    a.WAIT(gap - 2)                          # SETLO + this WAIT (gap - 1 clocks) + the SETH below: the idle time is gap clocks
    a.SETH(PIN)
    a.WAIT(4 if "wide_pulse" in mut else 2)  # SETH + WAIT d + SETLO: the pulse is d + 2 clocks, 4 clocks = 100 ns at 40 MHz
    a.SETLO(PIN)
    period = clocks(2_000_000 if "fast_pulse" in mut else nlp_ns)
    a.WAIT(period - gap - 2 * len(sym) + 3 - 12)   # pulse to pulse = period: the frame (2 clocks per symbol) lies inside it
    a.JMP("top")
    return a
