#!/usr/bin/env python3
"""UART RX 8N1 firmware for the engine, two receivers (start-bit glitch filter and stop-bit check in both).

  uart_rx_program(D)         standard, the default: one RX FIFO word per byte (byte in bits [31:24]); a framing error adds an event word.
                             15 instructions. The 4-word FIFO holds 4 bytes. Running this file writes it to src/fpga/uart_rx_prog.hex.
  uart_rx_packed_program(D)  packed: up to 3 bytes per word, 32 instructions, for long streams or a slow host. The FIFO holds 12 bytes and
                             the host reads about a third as many data words. Decode the words with unpack_rx().

The UART sender cannot be paused: with either receiver, bytes are lost or damaged once the RX FIFO stays full. With the standard one the
host must start emptying it within about 4 byte times.
"""
import argparse
import os

import asm as A
from fw_layout import org, place
from uart_workload import F_CLK, ROOT, word

IN_PIN = 1


EV = 1 << 26                                    # event words carry bit 26; a received byte is byte << 24, so only the low 24 bits tell the two apart (0 for a byte)
EV_FRAMING = EV | 1                             # pushed after a byte whose stop bit was low (framing error / break)


def uart_rx_program(D, mut=()):
    """UART receiver, 8N1, LSB first; 15 words. Bit period = D+2 cycles (IN1 D + DJNZ).

    Start-bit check: half a bit after the start edge the line must still be low, otherwise the edge was a glitch and is ignored
    (back to waiting for an idle line). The first IN1 still samples W+3..W+4 cycles after the start edge, centred on data bit 0
    (the half-bit wait only splits the old wait W in two). Stop-bit check: the DJNZ of the last data bit falls through exactly one
    bit period after the last sample, i.e. in the middle of the stop bit; if the line is low there, the byte is pushed as before and
    the event word EV_FRAMING follows it (a break is a byte 0x00 followed by EV_FRAMING).
    mut: planted bugs for the tests: no_stop_check, no_glitch_filter, stop_wrong_level, no_event."""
    cpb = D + 2
    W = round(1.5 * cpb) - 4
    g = max(round(0.5 * cpb) - 2, 0)             # half-bit wait; JPH sees the pad g+2 cycles after the start edge
    W2 = max(W - 2 - g, 0)                       # the rest of the old wait: g+1 (WAIT) + 1 (JPH) + 1 (SETL) + W2+1 = W+2
    ferr = 12
    nop = word("NOP")
    prog = [
        (word("CFG", IN_PIN << 3), f"CFG   {IN_PIN << 3:<6} out_pin=0, in_pin={IN_PIN}, LSB first"),
        (word("WAITH", IN_PIN),    f"WAITH {IN_PIN:<6} line idle first (pin_block syncs reset to 0 = fake start bit)"),
        (word("WAITL", IN_PIN),    f"WAITL {IN_PIN:<6} block until start bit (line low)"),
        (word("WAIT", g),          f"WAIT  {g:<6} half a bit"),
        (nop if "no_glitch_filter" in mut else word("JPH", IN_PIN << 8 | 1),
                                   "JPH   1,1    line high again: it was a glitch, back to idle"),
        (word("SETL", 8),          "SETL  8      8 data bits"),
        (word("WAIT", W2),         f"WAIT  {W2:<6} to middle of data bit 0"),
        (word("IN1", D),           f"IN1   {D:<6} sample data bit (LSB first)"),
        (word("DJNZ", 7),          "DJNZ  7"),
        (nop if "no_stop_check" in mut else word("JPH" if "stop_wrong_level" in mut else "JPL", IN_PIN << 8 | ferr),
                                   f"JPL   1,{ferr}   middle of the stop bit: low = framing error"),
        (word("PUSH"),             "PUSH         ISR -> rx_fifo (byte in [31:24]), clear ISR"),
        (word("JMP", 1),           "JMP   1      next byte"),
        (word("PUSH"),             "PUSH         framing error: the byte first ..."),
        (nop if "no_event" in mut else word("PUSHI", EV_FRAMING), "PUSHI EV|1    ... then the event word"),
        (word("JMP", 1),           "JMP   1      next byte (WAITH waits for the end of a break)"),
    ]
    return prog


def uart_rx_packed_program(D, idle_bits=10, mut=()):
    """UART receiver, 8N1, LSB first, up to 3 bytes per RX word. Same bit timing, start-bit check and stop-bit check as uart_rx_program.

    RX word: bits [7:0] header, the data bytes in the top bytes, oldest first. Header [1:0] = number of bytes n (1..3): they are the top
    n bytes of the word. Header [2] = the last of these bytes had a low stop bit (framing error / break). A word is pushed when it holds
    3 bytes, after a framing error, or when no start bit follows for idle_bits bit times. A pushed word is never 0 (n >= 1).
    r0 = scratch, r1 = bytes held, r3 = 0. The bytes collect in the ISR (three shifts of 8 leave bits [7:0] clear for the header).
    After the timeout the line was high a few clocks ago, so the program waits only for the start bit (waiting for a high line first
    would miss a start bit that has just begun).
    mut: planted bugs for the tests: no_stop_check, no_glitch_filter, stop_wrong_level, no_error_flag, no_flush, waith_after_flush."""
    cpb = D + 2
    W = round(1.5 * cpb) - 4
    g = max(round(0.5 * cpb) - 2, 0)
    W2 = max(W - 2 - g, 0)
    T = idle_bits * cpb // 2                       # the polling loop takes 2 clocks per pass
    assert 0 < T < 65536, f"flush time of {idle_bits} bit times does not fit the loop counter at {cpb} clocks per bit"
    a = A.Asm()
    a.CFG(0, IN_PIN); a.LDI(1, 0); a.LDI(3, 0)
    a.label("first"); a.WAITH(IN_PIN)              # line idle first (start-up, and the end of a break)
    a.label("idle"); a.WAITL(IN_PIN)               # nothing held: wait as long as it takes
    a.label("start"); a.WAIT(g)
    a.NOP() if "no_glitch_filter" in mut else a.JPH(IN_PIN, "glitch")
    a.SETL(8); a.WAIT(W2)
    a.label("bit"); a.IN1(D); a.DJNZ("bit")
    if "no_stop_check" in mut:                     # middle of the stop bit: low = framing error
        a.NOP()
    else:
        (a.JPH if "stop_wrong_level" in mut else a.JPL)(IN_PIN, "ferr")
    a.ALU("ADD", 1, imm=1); a.ALU("CMP", 1, imm=3); a.JCC("Z", "emit")
    a.label("arm"); a.SETL(T)
    a.label("poll"); a.JPL(IN_PIN, "start"); a.DJNZ("poll")
    if "no_flush" in mut:
        a.JMP("idle")
    a.label("emit"); a.RGET(0, "ISR"); a.ALU("OR", 0, 1); a.RPUT("RXF", 0); a.RPUT("ISR", 3)
    a.ALU("CMP", 1, imm=4); a.LDI(1, 0); a.JCC("GTU", "first")        # header above 4: framing error, the line may still be low
    a.JMP("first" if "waith_after_flush" in mut else "idle")
    a.label("glitch"); a.ALU("CMP", 1, imm=0); a.JCC("Z", "first"); a.JMP("arm")
    a.label("ferr"); a.ALU("ADD", 1, imm=1); a.ALU("OR", 1, imm=0 if "no_error_flag" in mut else 4); a.JMP("emit")
    return [(w, "") for w in a.words_unplaced()]


def unpack_rx(words):
    """RX words of uart_rx_packed_program -> (bytes received, indexes into them of the bytes with a framing error)."""
    data, errors = bytearray(), []
    for w in words:
        n = w & 3
        if not n or w & 0xF8:
            raise ValueError(f"not a packed UART word: 0x{w:08X}")
        data += w.to_bytes(4, "little")[4 - n:]
        if w & 4:
            errors.append(len(data) - 1)
    return bytes(data), errors


def write_hex(path, D, baud, packed=False):
    prog = uart_rx_packed_program(D) if packed else uart_rx_program(D)
    halt = word("HALT")
    if org():                                 # FW_ORG: write the relocated 256-word image
        img = place([w for w, _ in prog])
        with open(path, "w", newline="\n") as f:
            f.write(f"// Generated by host/uart_rx_prog.py FW_ORG={org()} -- do not edit.\n@00\n")
            f.write("".join(f"{w:08X}\n" for w in img))
        return
    if packed:
        with open(path, "w", newline="\n") as f:
            f.write("// Generated by host/uart_rx_prog.py (packed receiver) -- do not edit.\n@00\n")
            f.write("".join(f"{w:08X}\n" for w, _ in prog) + f"{halt:08X}\n" * (64 - len(prog)))
        return
    with open(path, "w", newline="\n") as f:
        f.write(f"// Generated by host/uart_rx_prog.py -- do not edit.\n")
        f.write(f"// UART RX 8N1, LSB first, in_pin={IN_PIN}. Bit period = D+2 cycles; "
                f"D={D} -> {D + 2} cycles = {baud} baud @ {F_CLK // 1_000_000} MHz.\n")
        f.write("// Start-bit glitch filter, stop-bit check (event word 0x04000001 after a byte with a low stop bit). Word = {opcode[4:0], operand[26:0]}.\n")
        f.write("@00\n")
        for i, (w, c) in enumerate(prog):
            f.write(f"{w:08X} // {i:02d} {c}\n")
        f.write(f"@{len(prog):02X}\n")
        fill = [f"{halt:08X}"] * (64 - len(prog))
        for i in range(0, len(fill), 8):
            f.write(" ".join(fill[i:i + 8]) + "\n")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--baud", type=int, default=115200)
    ap.add_argument("--out", default=os.path.join(ROOT, "src", "fpga", "uart_rx_prog.hex"))
    args = ap.parse_args()
    D = round(F_CLK / args.baud) - 2
    write_hex(args.out, D, args.baud)
    print(f"wrote {args.out} (baud={args.baud}, D={D})")


if __name__ == "__main__":
    main()
