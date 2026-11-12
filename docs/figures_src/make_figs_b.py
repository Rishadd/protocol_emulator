import os
import sys
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from svgkit import Fig, INK, MUT, LINE

OUT = os.path.join(HERE, "..", "images") + os.sep
BLUE_W, GREEN_W, ORANGE_W, PURPLE_W = "#2a5db0", "#2f8a4a", "#c46a12", "#7a4fb0"


def hdr(f, title, sub=None):
    f.text(20, 28, title, 14, "bold", INK, "start")
    if sub:
        f.text(20, 46, sub, 11, "normal", MUT, "start")


# ---------------------------------------------------------------- JTAG
def jtag_chain():
    f = Fig(960, 340, "JTAG scan chain")
    hdr(f, "Use case: reading the identity of two chips on one circuit board", "A daisy chain: the chip pushes bits in at one end; they pass through every device and come back out at the other end.")
    f.box(30, 90, 210, 170, "blue", ["Protocol emulator", "", "uio[3]  TCK", "uio[4]  TMS", "uio[5]  TDI (out)", "uio[6]  TDO (in)"], 11)
    for x, nm in ((400, "Device 1"), (680, "Device 2")):
        f.box(x, 160, 170, 90, "green", [nm, "TDI in  →  TDO out"], 11)
    # TCK / TMS buses
    f.line(240, 112, 800, 112, "#2b3a4a", 2)
    f.line(240, 134, 800, 134, "#2b3a4a", 2)
    f.text(250, 105, "TCK: the clock for everybody", 10, "bold", INK, "start")
    f.text(250, 150, "TMS: steers each device", 10, "bold", INK, "start")
    for x in (440, 480, 720, 760):
        f.line(x, 112 if x in (440, 720) else 134, x, 160)
        f.circle(x, 112 if x in (440, 720) else 134, 3.5, "white")
    # TDI chain
    f.arrow(240, 190, 400, 190)
    f.text(320, 182, "TDI: bits go in", 10, "bold", ORANGE_W)
    f.arrow(570, 205, 680, 205)
    f.text(625, 197, "to the next", 10, "normal", ORANGE_W)
    f.line(850, 215, 900, 215, "#2f8a4a", 2)
    f.line(900, 215, 900, 300, "#2f8a4a", 2)
    f.line(900, 300, 200, 300, "#2f8a4a", 2)
    f.arrow(200, 300, 200, 262, "#2f8a4a", 2)
    f.text(540, 292, "TDO: the bits come back out (and carry the answers)", 10, "bold", GREEN_W)
    f.save(OUT + "fig_p_jtag_chain.svg")


def jtag_tap():
    f = Fig(960, 330, "JTAG state machine path")
    hdr(f, "How the chip walks the JTAG state machine to read an identity code", "Every device contains this state machine. The chip steers it with TMS; one step per TCK clock.")
    xs = [30, 220, 410, 600, 790]
    W = 140
    names = ["Test-Logic-Reset", "Run-Test/Idle", "Select-DR-Scan", "Capture-DR", "Shift-DR"]
    cols = ["grey", "white", "white", "yellow", "green"]
    for x, n, c in zip(xs, names, cols):
        f.box(x, 100, W, 56, c, [n], 11)
    tms = ["0", "1", "0", "0"]
    for i in range(4):
        f.arrow(xs[i] + W, 128, xs[i + 1], 128)
        f.text(xs[i] + W + 25, 120, f"TMS={tms[i]}", 9, "bold", INK)
    f.poly([(830, 100), (830, 82), (890, 82), (890, 100)], "#2f8a4a", 1.6)
    f.arrow(890, 92, 890, 100, "#2f8a4a")
    f.text(935, 74, "TMS = 0: stay and shift (one bit per clock)", 10, "bold", GREEN_W, "end")
    f.box(790, 215, W, 56, "white", ["Exit1-DR"], 11)
    f.box(600, 215, W, 56, "white", ["Update-DR"], 11)
    f.arrow(860, 156, 860, 215)
    f.text(872, 190, "TMS = 1", 10, "bold", INK, "start")
    f.arrow(790, 243, 740, 243)
    f.text(765, 235, "TMS=1", 9, "bold", INK)
    f.poly([(600, 243), (290, 243), (290, 160)], LINE, 1.6)
    f.arrow(290, 176, 290, 158)
    f.text(445, 235, "TMS = 0: back to idle (the result is kept)", 10, "bold", INK)
    f.text(480, 300, "To start from a known place, send five clocks with TMS = 1: from any state that always reaches Test-Logic-Reset.", 11, "normal", MUT)
    f.text(480, 318, "Reading the 32-bit identity code = go to Shift-DR, clock 32 bits out of TDO, then leave through Exit1 and Update.", 11, "normal", MUT)
    f.save(OUT + "fig_p_jtag_tap.svg")


# ---------------------------------------------------------------- SWD
def swd_use():
    f = Fig(960, 290, "SWD use case")
    hdr(f, "Use case: the chip acts as a debug probe for a microcontroller", "Two wires are enough to stop the processor, look into its memory, and load a new program.")
    f.box(40, 80, 240, 120, "blue", ["Protocol emulator", "(the debug probe)", "uio[0] SWCLK", "uio[1] SWDIO"], 12)
    f.box(660, 80, 260, 120, "green", ["Target microcontroller", "(for example an ARM Cortex-M)", "SWCLK pin, SWDIO pin"], 12)
    f.arrow(280, 115, 660, 115)
    f.text(470, 107, "SWCLK: the clock (always from the probe)", 10, "bold", INK)
    f.arrow(280, 150, 660, 150, both=True)
    f.text(470, 142, "SWDIO: data, in both directions (taking turns)", 10, "bold", INK)
    f.line(280, 185, 660, 185, "#5c6670", 1.4, "5 3")
    f.text(470, 202, "common GND", 10, "normal", MUT)
    f.text(480, 250, "Like a doctor with a stethoscope: the probe asks, the target answers, and the same wire is used for both directions.", 11, "normal", MUT)
    f.save(OUT + "fig_p_swd_use.svg")


def swd_packet():
    f = Fig(960, 330, "SWD read transaction")
    hdr(f, "One SWD read: the probe asks for a register, the target acknowledges and sends 32 bits", "The same wire carries every field; a 'turnaround' bit is a pause while the other side takes over.")
    x = 40
    y = 110
    def seg(w, col, lines, size=10):
        nonlocal x
        f.box(x, y, w, 64, col, lines, size)
        x += w + 4
    req = [("Start", "1"), ("APnDP", ""), ("RnW", "1=read"), ("A2:3", "2 bits"), ("Parity", ""), ("Stop", "0"), ("Park", "1")]
    xa = x
    for a, b in req:
        seg(58 if a != "A2:3" else 62, "orange", [a, b] if b else [a], 10)
    xb = x - 4
    seg(52, "grey", ["Turn", "around"], 9)
    xc = x
    seg(76, "green", ["ACK", "3 bits"], 10)
    seg(190, "green", ["Data", "32 bits"], 11)
    seg(52, "green", ["Parity"], 10)
    xd = x - 4
    seg(52, "grey", ["Turn", "around"], 9)
    f.bracket(xa, xb, 182, "Request: 8 bits from the probe", ORANGE_W, 11)
    f.bracket(xc, xd, 182, "Reply: from the target", GREEN_W, 11)
    f.text(480, 260, "ACK: 001 = OK, 010 = WAIT (try again), 100 = FAULT. The probe checks the parity bit to see whether the data arrived intact.", 11, "normal", MUT)
    f.text(480, 280, "A first step is always the same: read the 'DPIDR' register, which tells you what kind of chip you are talking to.", 11, "normal", MUT)
    f.save(OUT + "fig_p_swd_packet.svg")


# ---------------------------------------------------------------- CAN
def can_use():
    f = Fig(960, 350, "CAN use case: a car")
    hdr(f, "Use case: the control units of a car share one two-wire bus", "Everyone listens; whoever has something to say sends a message. No unit is 'the boss'.")
    f.line(120, 130, 840, 130, "#b03a3a", 2.6)
    f.line(120, 152, 840, 152, "#2a5db0", 2.6)
    f.text(126, 124, "CAN_H", 10, "bold", "#b03a3a", "start")
    f.text(126, 168, "CAN_L", 10, "bold", "#2a5db0", "start")
    f.box(60, 112, 54, 58, "white", ["120 Ω"], 10)
    f.box(846 - 0, 112, 0, 0, "white", [], 1)  # placeholder (keeps layout simple)
    f.box(870, 112, 60, 58, "white", ["120 Ω"], 10)
    f.line(114, 130, 120, 130)
    f.line(114, 152, 120, 152)
    nodes = [(170, "Engine control", "green"), (370, "Brake control", "green"), (570, "Dashboard", "green"), (740, "Protocol emulator\n+ CAN transceiver", "blue")]
    for x, nm, col in nodes:
        f.box(x, 232, 160, 70, col, nm.split("\n"), 11)
        f.line(x + 50, 152, x + 50, 232)
        f.line(x + 110, 130, x + 110, 232)
        f.circle(x + 50, 152, 3.5, "white")
        f.circle(x + 110, 130, 3.5, "white")
    f.text(480, 330, "The two 120 Ω resistors at the ends stop signal echoes. Each message has an identifier; the units pick the messages they care about.", 10, "normal", MUT)
    f.save(OUT + "fig_p_can_use.svg")


def can_stuff():
    f = Fig(960, 310, "CAN bit stuffing")
    hdr(f, "Bit stuffing: why the sender sneaks extra bits into a CAN message", "Receivers keep in step by watching for edges. A long run of equal bits has no edges, so after five equal bits the sender inserts an opposite bit.")
    def row(y, label, bits, stuff_idx=()):
        f.text(30, y + 26, label, 12, "bold", INK, "start")
        x = 280
        for i, b in enumerate(bits):
            col = "yellow" if i in stuff_idx else ("blue" if b else "orange")
            f.box(x, y, 52, 40, col, [str(b)], 14)
            x += 58
    row(80, "Data to send:", [0, 0, 0, 0, 0, 0, 1])
    f.arrow(470, 130, 470, 160)
    row(170, "On the wire:", [0, 0, 0, 0, 0, 1, 0, 1], stuff_idx=(5,))
    f.text(280 + 5 * 58 + 26, 226, "stuff bit", 11, "bold", "#b08a00")
    f.text(480, 262, "The receiver knows the rule, so it simply removes the sixth bit after five equal ones: the data comes out unchanged.", 11, "normal", MUT)
    f.text(480, 282, "Bus levels: 0 = dominant (it wins when two units send at once), 1 = recessive.", 11, "normal", MUT)
    f.save(OUT + "fig_p_can_stuff.svg")


# ---------------------------------------------------------------- USB
def usb_conv():
    f = Fig(960, 610, "USB enumeration conversation")
    hdr(f, "Use case: the chip pretends to be a keyboard; this is the conversation with the PC", "Enumeration: when a USB device is plugged in, the host asks it who it is, gives it an address, and switches it on.")
    xh, xd = 170, 790
    f.box(xh - 80, 62, 160, 34, "grey", ["Host (the PC)"], 12)
    f.box(xd - 100, 62, 200, 34, "blue", ["Device (the chip, a keyboard)"], 11)
    f.line(xh, 96, xh, 580, "#9aa5b1", 1.4, "4 3")
    f.line(xd, 96, xd, 580, "#9aa5b1", 1.4, "4 3")
    msgs = [("1", "Bus reset: 'wake up, start from scratch'", "→", None),
            ("2", "GET_DESCRIPTOR: 'who are you?'", "→", "'I am a keyboard (USB 1.1)'"),
            ("3", "SET_ADDRESS 7: 'you are device number 7'", "→", "OK"),
            ("4", "GET_DESCRIPTOR (configuration): 'what can you do?'", "→", "'one keyboard interface'"),
            ("5", "SET_CONFIGURATION 1: 'get ready to work'", "→", "OK"),
            ("6", "Every few ms: IN endpoint 1: 'any key pressed?'", "→", "'no' (NAK)  or  'key a' (report)")]
    y = 128
    for n, req, _, resp in msgs:
        f.circle(40, y - 4, 11, "yellow")
        f.text(40, y, n, 11, "bold")
        f.arrow(xh + 6, y - 6, xd - 6, y - 6)
        f.text((xh + xd) / 2, y - 12, req, 11, "bold", INK)
        if resp:
            f.arrow(xd - 6, y + 12, xh + 6, y + 12, "#2f8a4a")
            f.text((xh + xd) / 2, y + 30, resp, 11, "normal", GREEN_W)
        y += 76
    f.text(480, 598, "After step 5 the keyboard is working. Real keyboards are polled over and over; the chip answers each poll with the current key report.", 10, "normal", MUT)
    f.save(OUT + "fig_p_usb_conv.svg")


# ---------------------------------------------------------------- WS2812
def ws_chain():
    f = Fig(960, 330, "WS2812 LED strip")
    hdr(f, "Use case: a strip of colour LEDs on one data wire", "Each LED keeps the first colour it is sent, and passes everything after it on to the next LED.")
    f.box(30, 130, 150, 70, "blue", ["Protocol emulator", "uio[0]"], 11)
    xs = [270, 490, 710]
    cols = [("red", "LED 1", "#fbdcdc"), ("green", "LED 2", "#dff3e3"), ("blue", "LED 3", "#dbe8fb")]
    f.arrow(180, 165, 270, 165)
    for x, (c, nm, _) in zip(xs, cols):
        f.box(x, 130, 150, 70, c, [nm, "DIN  →  DOUT"], 11)
    f.arrow(420, 165, 490, 165)
    f.arrow(640, 165, 710, 165)
    # bit stream above
    y = 76
    f.text(30, y + 18, "Data sent:", 11, "bold", INK, "start")
    f.box(190, y, 220, 32, "red", ["LED 1's colour (24 bits)"], 10, False)
    f.box(414, y, 220, 32, "green", ["LED 2's colour (24 bits)"], 10, False)
    f.box(638, y, 220, 32, "blue", ["LED 3's colour (24 bits)"], 10, False)
    f.text(345, 232, "LED 1 keeps its 24 bits", 10, "normal", MUT)
    f.text(565, 232, "LED 2 keeps the next 24", 10, "normal", MUT)
    f.text(785, 232, "LED 3 keeps the next 24", 10, "normal", MUT)
    f.text(480, 280, "Afterwards the line stays low for more than 50 µs: that is the signal 'now show your colour'.", 11, "normal", MUT)
    f.text(480, 300, "Each colour is 3 bytes: green, red, blue (brightness 0 to 255 each). 255, 255, 255 is white.", 11, "normal", MUT)
    f.save(OUT + "fig_p_ws2812_chain.svg")


def ws_bits():
    f = Fig(960, 380, "WS2812 bit encoding")
    hdr(f, "How one bit is sent: the width of the high pulse decides whether it is a 0 or a 1", "At 40 MHz: every bit takes 50 clocks (1.25 µs). The chip counts these clocks exactly.")
    x0, ts = 150, 13
    def bitwave(y, name, hi, lo, note, col):
        f.wave(x0, y, 40, [(0, 1), (hi, 0)], hi + lo, ts, col, 2.4, name, x0 - 10)
        f.vline(x0, y - 10, y + 52)
        f.vline(x0 + hi * ts, y - 10, y + 52)
        f.vline(x0 + (hi + lo) * ts, y - 10, y + 52)
        f.text(x0 + hi * ts / 2, y - 14, f"high {hi} clocks ({hi * 25} ns)", 10, "bold", col)
        f.text(x0 + hi * ts + lo * ts / 2, y + 62, f"low {lo} clocks ({lo * 25} ns)", 10, "bold", MUT)
        f.text(x0 + (hi + lo) * ts + 16, y + 24, note, 11, "bold", INK, "start")
    bitwave(90, "bit 0", 16, 34, "short pulse = 0", "#2a5db0")
    bitwave(200, "bit 1", 32, 18, "long pulse = 1", "#c46a12")
    f.text(30, 306, "One LED takes 24 bits, sent as three bytes, most significant bit first:", 11, "bold", INK, "start")
    x = 30
    for nm, col in (("Green  G7 … G0", "green"), ("Red  R7 … R0", "red"), ("Blue  B7 … B0", "blue")):
        f.box(x, 316, 200, 34, col, [nm], 10, False)
        x += 206
    f.save(OUT + "fig_p_ws2812_bits.svg")


# ---------------------------------------------------------------- PS/2
def ps2_use():
    f = Fig(960, 260, "PS/2 use case")
    hdr(f, "Use case: the chip behaves like a keyboard connected to an old PC", "Two wires, both open-drain with pull-ups. The keyboard makes the clock; the PC can say 'wait' by holding it low.")
    f.box(40, 80, 250, 100, "blue", ["Protocol emulator", "(acts as the keyboard)", "uio[0] CLK, uio[1] DATA"], 11)
    f.box(670, 80, 250, 100, "grey", ["PC (the host)", "reads the key codes"], 11)
    f.arrow(290, 115, 670, 115, both=True)
    f.text(480, 107, "CLK", 11, "bold", INK)
    f.arrow(290, 145, 670, 145, both=True)
    f.text(480, 137, "DATA", 11, "bold", INK)
    f.text(480, 230, "Press the key 'A': the keyboard sends the code 1C. Let go: it sends F0 1C ('released').", 11, "normal", MUT)
    f.save(OUT + "fig_p_ps2_use.svg")


def ps2_frame():
    f = Fig(960, 330, "PS/2 frame")
    hdr(f, "One PS/2 byte: the key code 0x1C ('A') in an 11-bit frame", "The keyboard sets DATA while CLK is high; the PC reads DATA at each falling edge of CLK.")
    x0, ts = 90, 76
    data_bits = [0, 0, 1, 1, 1, 0, 0, 0]
    cells = [0] + data_bits + [0, 1]      # start, data, odd parity, stop
    names = ["start"] + [f"D{i}" for i in range(8)] + ["parity", "stop"]
    clk = [(0, 1)]
    for k in range(11):
        clk += [(k + 0.25, 0), (k + 0.75, 1)]
    f.wave(x0, 100, 40, clk, 11.25, ts, "#2b3a4a", 2.2, "CLK", x0 - 10)
    dat = [(0, 1), (0, cells[0])]
    for k, b in enumerate(cells):
        dat.append((k, b))
    dat.append((11, 1))
    f.wave(x0, 170, 40, dat[1:], 11.25, ts, "#c46a12", 2.2, "DATA", x0 - 10)
    for k in range(12):
        f.vline(x0 + k * ts, 84, 222, "#c9d1d9")
    for k in range(11):
        cx = x0 + k * ts + ts / 2
        f.text(cx, 80, names[k], 10, "bold", INK)
        f.text(cx, 238, str(cells[k]), 12, "bold", ORANGE_W)
        f.circle(x0 + (k + 0.25) * ts, 140, 4, "blue")
    f.text(480, 272, "● = the PC reads DATA here (falling edge of CLK).   Data bits: 0 0 1 1 1 0 0 0, least significant first = 0x1C.", 11, "normal", MUT)
    f.text(480, 292, "Parity is 'odd': the nine bits D0 to parity must contain an odd number of ones (here three), so the parity bit is 0.", 11, "normal", MUT)
    f.text(480, 312, "Timing: CLK low 40 µs, high 40 µs, so the keyboard clock is about 12.5 kHz.", 11, "normal", MUT)
    f.save(OUT + "fig_p_ps2_frame.svg")


# ---------------------------------------------------------------- Ethernet
def eth_use():
    f = Fig(960, 300, "10BASE-T use case")
    hdr(f, "Use case: the chip sends an Ethernet frame to a laptop (transmit only)", "Like a one-way radio: the chip talks, the laptop listens. The laptop shows 'link' and can display the frame.")
    f.box(30, 80, 190, 100, "blue", ["Protocol emulator", "uio[0] = TD+"], 11)
    f.box(300, 160, 130, 64, "yellow", ["Inverter (74HC04)", "makes TD−"], 10)
    f.box(500, 80, 170, 150, "orange", ["Magnetics + RJ45", "isolation transformer", "", "pins TD+ and TD−"], 10)
    f.box(750, 80, 180, 100, "grey", ["Laptop network port", "link light on", "frame seen in Wireshark"], 10)
    f.arrow(220, 110, 500, 110)
    f.text(360, 102, "TD+", 11, "bold")
    f.line(260, 110, 260, 192)
    f.circle(260, 110, 3.5, "white")
    f.arrow(260, 192, 300, 192)
    f.arrow(430, 192, 500, 192)
    f.text(465, 184, "TD−", 11, "bold")
    f.arrow(670, 130, 750, 130)
    f.text(710, 122, "cable", 10, "bold")
    f.text(480, 270, "The network port needs a pair of wires (TD+ and its inverse TD−) and electrical isolation: the inverter and the transformer module provide them.", 10, "normal", MUT)
    f.save(OUT + "fig_p_eth_use.svg")


def eth_manchester():
    f = Fig(960, 440, "Manchester coding and the Ethernet frame")
    hdr(f, "How 10BASE-T sends bits: every bit has a change in the middle", "A 1 is a change from low to high, a 0 from high to low. The chip makes each half bit exactly 2 clocks (50 ns at 40 MHz).")
    x0, ts = 150, 40   # 1 clock = 40 px, bit = 4 clocks = 160 px
    bits = [1, 0, 1, 1, 0]
    edges = []
    for k, b in enumerate(bits):
        t = 4 * k
        first, second = (0, 1) if b else (1, 0)
        edges += [(t, first), (t + 2, second)]
    # remove redundant duplicates
    clean = []
    for t, lv in edges:
        if not clean or clean[-1][1] != lv:
            clean.append((t, lv))
    f.wave(x0, 100, 50, clean, 20, ts, "#2a5db0", 2.4, "TD+", x0 - 10)
    for k in range(6):
        f.vline(x0 + 4 * k * ts, 84, 176, "#c9d1d9")
    for k in range(10):
        f.vline(x0 + 2 * k * ts, 160, 176, "#c9d1d9")
    for k, b in enumerate(bits):
        f.text(x0 + (4 * k + 2) * ts, 80, f"bit {b}", 11, "bold", INK)
    f.text(x0 + 1 * ts, 196, "2 clocks", 10, "normal", MUT)
    f.text(x0 + 3 * ts, 196, "2 clocks", 10, "normal", MUT)
    f.text(x0 + 10 * ts, 216, "one bit = 4 clocks = 100 ns    →    10 million bits per second", 11, "bold", INK)
    f.text(30, 262, "The frame that is sent (each byte least significant bit first):", 12, "bold", INK, "start")
    items = [("Preamble", "7 × 0x55", "grey", 150), ("SFD", "0xD5", "orange", 80), ("Destination", "6 bytes", "blue", 130), ("Source", "6 bytes", "blue", 120),
             ("Type", "2", "yellow", 70), ("Payload", "46 to 1500 bytes", "green", 190), ("FCS", "4 bytes", "purple", 100)]
    x = 30
    for nm, sub, col, w in items:
        f.box(x, 280, w, 56, col, [nm, sub], 10)
        x += w + 5
    f.text(480, 366, "Preamble and SFD let the receiver lock on. FCS = a 32-bit CRC checksum of the rest: the laptop drops a frame whose checksum is wrong.", 10, "normal", MUT)
    f.text(480, 384, "After the frame the line stays idle (low), and about every 16 ms the chip sends a 100 ns 'link pulse' that says 'I am here'.", 10, "normal", MUT)
    f.save(OUT + "fig_p_eth_manchester.svg")


for fn in (jtag_chain, jtag_tap, swd_use, swd_packet, can_use, can_stuff, usb_conv, ws_chain, ws_bits, ps2_use, ps2_frame, eth_use, eth_manchester):
    fn()
print("batch B ok")
