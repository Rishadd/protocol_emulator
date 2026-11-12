import os
import sys
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from svgkit import Fig, INK, MUT, LINE

OUT = os.path.join(HERE, "..", "images") + os.sep
BLUE_W, GREEN_W, ORANGE_W = "#2a5db0", "#2f8a4a", "#c46a12"


def hdr(f, title, sub=None):
    f.text(20, 28, title, 14, "bold", INK, "start")
    if sub:
        f.text(20, 46, sub, 11, "normal", MUT, "start")


# ---------------------------------------------------------------- UART
def uart_use():
    f = Fig(960, 270, "UART use case: the chip sends text to a PC terminal")
    hdr(f, "Use case: the chip sends text to a PC", "A serial port: one wire carries the characters, the other side shows them")
    f.box(30, 80, 230, 110, "blue", ["Protocol emulator", "engine runs the UART program", "pad uio[0] = TX"], 12)
    f.box(380, 80, 200, 110, "green", ["USB-serial adapter", "pin RX receives", "(3.3 V type)"], 12)
    f.box(700, 70, 230, 130, "grey", ["PC", "terminal program", "115200 baud, 8N1", 'shows:  Hello'], 12)
    f.arrow(260, 120, 380, 120)
    f.text(320, 112, "TX wire", 11, "bold")
    f.arrow(580, 135, 700, 135)
    f.text(640, 127, "USB cable", 11, "bold")
    f.line(260, 175, 380, 175, "#5c6670", 1.4, "5 3")
    f.text(320, 193, "common GND", 10, "normal", MUT)
    f.text(480, 240, "The chip's TX pin goes to the adapter's RX pin. Nothing else is needed: there is no clock wire.", 11, "normal", MUT)
    f.save(OUT + "fig_p_uart_use.svg")


def uart_byte():
    f = Fig(960, 290, "UART: the letter H on the wire")
    hdr(f, "One byte on a UART line: the letter H (0x48)", "Idle is high. A low start bit announces the byte; eight data bits follow, least significant first; a high stop bit ends it.")
    x0, ts = 110, 70
    bits = [0, 0, 0, 1, 0, 0, 1, 0]
    edges = [(0, 1), (1, 0)]
    t = 2
    cur = 0
    for b in bits:
        if b != cur:
            edges.append((t - 1, b))
            cur = b
        t += 1
    # build properly: cells: idle(-1..0)=1, start 0..1 = 0, data 1..9, stop 9..10 = 1
    levels = [(-1, 1), (0, 0)] + [(1 + i, b) for i, b in enumerate(bits)] + [(9, 1)]
    pts = []
    prev = None
    ytop, h = 110, 70
    X = lambda tt: x0 + (tt + 1) * ts
    seq = []
    last = None
    for tt, lv in levels:
        if last is None or lv != last:
            seq.append((tt, lv))
            last = lv
    ws = [(tt + 1, lv) for tt, lv in seq]   # shift so t=0 is the first cell
    f.wave(x0, ytop, h, ws, 12, ts, BLUE_W, 2.4, "TX", x0 - 12)
    for k in range(12):
        f.vline(x0 + k * ts, ytop - 12, ytop + h + 38)
    labels = [("idle", "grey")] + [("start", "orange")] + [(f"D{i}", "blue") for i in range(8)] + [("stop", "green"), ("idle", "grey")]
    for k, (lab, col) in enumerate(labels):
        f.text(x0 + k * ts + ts / 2, ytop - 20, lab, 11, "bold", INK)
    vals = ["", "0"] + [str(b) for b in bits] + ["1", ""]
    for k, v in enumerate(vals):
        if v:
            f.text(x0 + k * ts + ts / 2, ytop + h + 28, v, 13, "bold", BLUE_W)
    f.bracket(x0 + 2 * ts + 3, x0 + 10 * ts - 3, ytop + h + 40, "data bits: 0 0 0 1 0 0 1 0 read right to left = 0x48 = 'H'", MUT, 10)
    f.text(x0 + 1.5 * ts, 268, "one bit = 347 clocks = 8.7 µs at 115200 baud (40 MHz)", 11, "normal", MUT, "start")
    f.save(OUT + "fig_p_uart_byte.svg")


# ---------------------------------------------------------------- SPI
def spi_use():
    f = Fig(960, 320, "SPI use case: the chip reads a sensor")
    hdr(f, "Use case: the chip reads a value from a sensor chip", "Four wires. The master (the chip) sets the beat and chooses who listens; both sides swap one bit per beat.")
    f.box(40, 80, 250, 190, "blue", ["Master: protocol emulator", "", "uio[2] SCLK", "uio[3] MOSI", "uio[4] MISO", "uio[5] CS"], 12)
    f.box(670, 80, 250, 190, "green", ["Slave: sensor / flash / ADC", "", "SCLK  (the beat)", "MOSI / SDI  (question in)", "MISO / SDO  (answer out)", "CS  (chip select)"], 12)
    ys = [138, 168, 198, 228]
    names = [("SCLK: the clock, the beat", True), ("MOSI: master out, slave in (the question)", True),
             ("MISO: master in, slave out (the answer)", False), ("CS: low = 'you, listen to me'", True)]
    for y, (nm, fwd) in zip(ys, names):
        if fwd:
            f.arrow(290, y, 670, y)
        else:
            f.arrow(670, y, 290, y)
        f.text(480, y - 6, nm, 10, "normal", INK)
    f.text(480, 300, "A plain-words picture: the master reads a question out loud to the beat of a metronome while the slave whispers the answer back.", 10, "normal", MUT)
    f.save(OUT + "fig_p_spi_use.svg")


def spi_wave():
    f = Fig(960, 346, "SPI mode 0 transfer")
    hdr(f, "One SPI byte in mode 0: the master sends 0xA5, the slave answers 0x3C", "Bits are read on every rising edge of SCLK, most significant bit first. Both directions move at the same time.")
    x0, ts = 120, 40
    # CS
    f.wave(x0, 70, 30, [(0, 1), (1, 0), (19, 1)], 20.5, ts, "#7a4fb0", 2, "CS", x0 - 10)
    # SCLK: rising at 2k+2 (offset +1 for CS)
    ed = [(0, 0)]
    for k in range(8):
        ed += [(2 * k + 2, 1), (2 * k + 3, 0)]
    f.wave(x0, 120, 30, ed, 20.5, ts, "#2b3a4a", 2, "SCLK", x0 - 10)
    # MOSI A5 = 1010 0101, change at start of cell (falling edge of previous)
    def bus(bits, y, color, name, hold):
        e = [(0, 0)]
        for k, b in enumerate(bits):
            e.append((2 * k + 1, b))
        e.append((17, 0))
        f.wave(x0, y, 30, e, 20.5, ts, color, 2, name, x0 - 10)
        for k, b in enumerate(bits):
            f.text(x0 + (2 * k + 2) * ts, y + 19, str(b), 12, "bold", color)
    bus([1, 0, 1, 0, 0, 1, 0, 1], 170, "#c46a12", "MOSI", 0)
    bus([0, 0, 1, 1, 1, 1, 0, 0], 220, "#2f8a4a", "MISO", 0)
    for k in range(8):
        x = x0 + (2 * k + 2) * ts
        f.vline(x, 110, 262, "#2a5db0", "2 3")
        f.circle(x, 120, 4, "blue")
    f.text(x0 + 2 * ts, 300, "● = the moment each bit is read (rising edge of SCLK)", 10, "normal", "#2a5db0", "start")
    f.text(x0 + 2 * ts, 282, "bit 7 (first)", 10, "normal", MUT, "start")
    f.text(x0 + 16 * ts, 282, "bit 0 (last)", 10, "normal", MUT, "end")
    f.text(480, 326, "MOSI 1 0 1 0 0 1 0 1 = 0xA5      MISO 0 0 1 1 1 1 0 0 = 0x3C      CS low = the whole exchange", 11, "normal", MUT)
    f.save(OUT + "fig_p_spi_wave.svg")


def spi_modes():
    f = Fig(960, 348, "The four SPI modes")
    hdr(f, "The four SPI modes: two choices about the clock", "CPOL: does the clock idle low (0) or high (1)?   CPHA: is data read on the first (0) or the second (1) clock edge?")
    modes = [("Mode 0", "CPOL 0, CPHA 0", "idles low, read on the rising edge", 0, "rise"),
             ("Mode 1", "CPOL 0, CPHA 1", "idles low, read on the falling edge", 0, "fall"),
             ("Mode 2", "CPOL 1, CPHA 0", "idles high, read on the falling edge", 1, "fall"),
             ("Mode 3", "CPOL 1, CPHA 1", "idles high, read on the rising edge", 1, "rise")]
    for i, (nm, cp, desc, idle, edge) in enumerate(modes):
        px = 30 + (i % 2) * 460
        py = 65 + (i // 2) * 130
        f.box(px, py, 440, 118, "white", [], 11)
        f.text(px + 12, py + 20, f"{nm}: {cp}", 12, "bold", INK, "start")
        f.text(px + 12, py + 36, desc, 10, "normal", MUT, "start")
        # clock: 2 pulses
        lo, hi = py + 92, py + 55
        base = lo if idle == 0 else hi
        act = hi if idle == 0 else lo
        xs = px + 40
        pts = [(xs, base), (xs + 60, base), (xs + 60, act), (xs + 120, act), (xs + 120, base), (xs + 180, base), (xs + 180, act), (xs + 240, act), (xs + 240, base), (xs + 380, base)]
        f.poly(pts, "#2b3a4a", 2)
        f.text(px + 30, py + 78, "SCLK", 10, "bold", INK, "end")
        for xe, kind in ((60, "first"), (120, "second"), (180, "first"), (240, "second")):
            pass
        marks = []
        # edges at 60 (leading), 120 (trailing), 180, 240
        lead_dir = "rise" if idle == 0 else "fall"
        for xe, is_lead in ((60, True), (120, False), (180, True), (240, False)):
            d = lead_dir if is_lead else ("fall" if lead_dir == "rise" else "rise")
            if d == edge:
                f.circle(px + 40 + xe, (lo + hi) / 2, 5, "blue")
    f.text(480, 336, "Blue dots: the moments data is read. Both sides must agree on the mode; the sensor's data sheet says which one it needs.", 10, "normal", MUT)
    f.save(OUT + "fig_p_spi_modes.svg")


# ---------------------------------------------------------------- I2C
def i2c_use():
    f = Fig(960, 340, "I2C use case: two wires, many devices")
    hdr(f, "Use case: one chip talks to a memory and a temperature sensor over just two wires", "Like houses on one street: everyone hears everything, but only the device with the called address answers.")
    f.text(40, 98, "3.3 V", 11, "bold", MUT, "start")
    f.line(36, 106, 900, 106, "#b03a3a", 1.4, "4 3")
    f.line(120, 106, 120, 128, "#b03a3a", 1.6)
    f.box(104, 128, 32, 22, "white", ["4.7k"], 9, False, 3)
    f.line(120, 150, 120, 168)
    f.line(190, 106, 190, 128, "#b03a3a", 1.6)
    f.box(174, 128, 32, 22, "white", ["4.7k"], 9, False, 3)
    f.line(190, 150, 190, 200)
    f.line(120, 168, 900, 168, "#2b3a4a", 2.2)
    f.line(190, 200, 900, 200, "#2b3a4a", 2.2)
    f.text(910, 172, "SDA", 11, "bold", INK, "start")
    f.text(910, 204, "SCL", 11, "bold", INK, "start")
    f.text(60, 172, "SDA  data", 10, "normal", MUT, "start")
    f.text(60, 204, "SCL  clock", 10, "normal", MUT, "start")
    devs = [(240, "blue", ["Master: the chip", "uio[6] SDA, uio[7] SCL"]), (500, "green", ["EEPROM memory", "address 0x50"]), (730, "green", ["Temperature sensor", "address 0x48"])]
    for x, col, lines in devs:
        f.box(x, 232, 190, 60, col, lines, 11)
        f.line(x + 60, 168, x + 60, 232)
        f.line(x + 130, 200, x + 130, 232)
        f.circle(x + 60, 168, 3.5, "white")
        f.circle(x + 130, 200, 3.5, "white")
    f.text(480, 326, "Pull-up resistors hold both wires high. Any device can pull a wire low; nobody drives it high (open-drain, see 5.4).", 10, "normal", MUT)
    f.save(OUT + "fig_p_i2c_use.svg")


def i2c_wave():
    f = Fig(960, 330, "I2C write transaction")
    hdr(f, "One I2C write: 'device 0x50, store the byte 0xA5'", "START, the address and a write bit, an acknowledge, the data byte, another acknowledge, STOP.")
    x0, ts = 90, 20.4
    # SDA bits: addr 1010000, rw 0, ack 0, data 10100101, ack 0
    seq = [1, 0, 1, 0, 0, 0, 0, 0, 0, 1, 0, 1, 0, 0, 1, 0, 1, 0]
    scl = [(0, 1), (1, 0)]
    for k in range(18):
        scl += [(2 + 2 * k, 1), (3 + 2 * k, 0)]
    scl += [(38, 1)]
    f.wave(x0, 100, 34, scl, 41, ts, "#2b3a4a", 2, "SCL", x0 - 8)
    sda = [(0, 1), (1, 0)]
    # START: SDA falls at t=0.5 while SCL high
    sda = [(0, 1), (0.5, 0)]
    for k, b in enumerate(seq):
        sda.append((1 + 2 * k, b))
    sda.append((37, 0))
    sda.append((39, 1))
    f.wave(x0, 160, 34, sda, 41, ts, "#c46a12", 2, "SDA", x0 - 8)
    # ack bands
    for k in (8, 17):
        x = x0 + (1 + 2 * k) * ts
        f.rect(x, 92, 2 * ts, 112, "#dff3e3", opacity=0.9)
    # re-draw waves on top of bands
    f.wave(x0, 100, 34, scl, 41, ts, "#2b3a4a", 2)
    f.wave(x0, 160, 34, sda, 41, ts, "#c46a12", 2)
    for k in range(19):
        f.vline(x0 + (1 + 2 * k) * ts, 92, 204, "#c9d1d9")
    f.text(x0 + 0.5 * ts, 82, "START", 10, "bold", "#b03a3a")
    f.text(x0 + 2 + 8 * ts, 82, "address 0x50 = 1010000", 11, "bold", INK)
    f.text(x0 + 16 * ts, 82, "W", 11, "bold", INK)
    f.text(x0 + 18 * ts, 218, "ACK", 11, "bold", "#2f8a4a")
    f.text(x0 + 36 * ts, 218, "ACK", 11, "bold", "#2f8a4a")
    f.text(x0 + 27 * ts, 82, "data 0xA5 = 10100101", 11, "bold", INK)
    f.text(x0 + 39 * ts, 82, "STOP", 10, "bold", "#b03a3a")
    for k, b in enumerate(seq):
        f.text(x0 + (2 + 2 * k) * ts, 151, str(b), 11, "bold", "#c46a12")
    f.text(480, 252, "SDA only changes while SCL is low, and is read while SCL is high. START and STOP are the two exceptions:", 11, "normal", MUT)
    f.text(480, 270, "START = SDA falls while SCL is high.   STOP = SDA rises while SCL is high.", 11, "normal", MUT)
    f.text(480, 300, "ACK: the receiver pulls SDA low during the 9th clock to say 'got it'.", 11, "normal", "#2f8a4a")
    f.save(OUT + "fig_p_i2c_wave.svg")


# ---------------------------------------------------------------- SMBus
def smbus_pec():
    f = Fig(960, 300, "SMBus transaction with PEC")
    hdr(f, "Use case: a laptop asks its battery 'how full are you?', and checks the answer", "SMBus is I2C with fixed rules. The extra last byte, the PEC, is a checksum of everything before it.")
    labels = [("S", "start", "orange", 50), ("Address + W", "battery = 0x0B", "blue", 150), ("Command", "'charge level'", "yellow", 140), ("Data", "the value", "green", 140), ("PEC", "checksum", "purple", 140), ("P", "stop", "orange", 50)]
    x = 60
    pos = []
    for nm, sub, col, w in labels:
        f.box(x, 100, w, 64, col, [nm, sub], 11)
        pos.append((x, w))
        x += w + 14
    # bracket over addr..data
    xa = pos[1][0]
    xb = pos[3][0] + pos[3][1]
    f.bracket(xa, xb, 172, "the CRC-8 is calculated over every byte so far", "#7a4fb0", 10)
    pc = pos[4][0] + pos[4][1] / 2
    f.poly([(xb, 179), (pc, 179), (pc, 170)], "#7a4fb0", 1.6)
    f.arrow(pc, 176, pc, 167, "#7a4fb0")
    f.text(480, 252, "The receiver calculates the same checksum. If it does not match the PEC, the data was damaged on the way and is thrown away.", 11, "normal", MUT)
    f.text(480, 272, "A wrong number is worse than no number: a battery gauge that shows a damaged value could shut the laptop down for no reason.", 11, "normal", MUT)
    f.save(OUT + "fig_p_smbus_pec.svg")


# ---------------------------------------------------------------- Modbus
def modbus_use():
    f = Fig(960, 320, "Modbus RTU use case")
    hdr(f, "Use case: a controller reads the electricity meters of a building over one cable", "One master asks, one device answers. The two-wire cable (RS-485) is shared by all.")
    f.box(30, 120, 200, 80, "blue", ["Protocol emulator", "(the master)", "uio[0] TX, uio[1] RX"], 11)
    f.box(260, 135, 110, 50, "orange", ["RS-485", "transceiver"], 11)
    f.arrow(230, 160, 260, 160, both=True)
    f.line(370, 150, 900, 150, "#2b3a4a", 2.4)
    f.line(370, 170, 900, 170, "#2b3a4a", 2.4)
    f.text(912, 154, "A", 11, "bold", MUT, "start")
    f.text(912, 174, "B", 11, "bold", MUT, "start")
    f.text(912, 192, "twisted pair", 9, "normal", MUT, "start")
    for i, x in enumerate((430, 600, 770)):
        f.box(x, 215, 130, 64, "green", [f"Meter {i + 1}", f"address {i + 1}"], 11)
        f.line(x + 50, 170, x + 50, 215)
        f.line(x + 80, 150, x + 80, 215)
        f.circle(x + 50, 170, 3.5, "white")
        f.circle(x + 80, 150, 3.5, "white")
    f.text(480, 304, "The master calls 'meter 2, what is your energy count?'. Every meter hears it; only meter 2 answers.", 10, "normal", MUT)
    f.save(OUT + "fig_p_modbus_use.svg")


def modbus_frame():
    f = Fig(960, 270, "A Modbus RTU frame")
    hdr(f, "A Modbus request frame: 01 03 00 00 00 0A C5 CD", "'Meter 1: read 10 registers starting at register 0.' Frames are separated by a silence of 3.5 characters.")
    items = [("silence", "≥ 3.5 char", "white", 90, True), ("01", "device address", "blue", 100, False), ("03", "function:\nread registers", "yellow", 110, False),
             ("00 00", "first register", "green", 100, False), ("00 0A", "how many: 10", "green", 100, False), ("C5 CD", "CRC-16\n(low byte first)", "purple", 120, False), ("silence", "≥ 3.5 char", "white", 90, True)]
    x = 40
    for nm, sub, col, w, dash in items:
        lines = [nm] + sub.split("\n")
        f.box(x, 100, w, 84, col, lines, 11, dash=dash)
        x += w + 8
    f.text(480, 226, "The device checks the CRC. If it is wrong the frame is ignored, so a damaged request is never obeyed.", 11, "normal", MUT)
    f.text(480, 246, "The same bytes travel as ordinary UART characters (8 data bits, no parity) at 9600, 19200 or 115200 baud.", 11, "normal", MUT)
    f.save(OUT + "fig_p_modbus_frame.svg")


# ---------------------------------------------------------------- 1-Wire
def onewire_use():
    f = Fig(960, 320, "1-Wire use case")
    hdr(f, "Use case: three temperature sensors on one wire, read one by one", "Power can even come down the data wire. Every sensor has its own factory-set 64-bit serial number.")
    f.line(36, 96, 900, 96, "#b03a3a", 1.4, "4 3")
    f.text(40, 88, "3.3 V", 11, "bold", MUT, "start")
    f.line(180, 96, 180, 120, "#b03a3a", 1.6)
    f.box(164, 120, 32, 24, "white", ["4.7k"], 9, False, 3)
    f.line(180, 144, 180, 170)
    f.line(120, 170, 900, 170, "#2b3a4a", 2.4)
    f.text(910, 174, "DQ", 11, "bold", INK, "start")
    f.box(40, 210, 190, 64, "blue", ["Master: the chip", "uio[2] DQ (open-drain)"], 11)
    f.line(135, 170, 135, 210)
    f.circle(135, 170, 3.5, "white")
    for i, x in enumerate((330, 530, 730)):
        f.box(x, 210, 170, 64, "green", [f"Sensor {i + 1}", "own 64-bit ID"], 11)
        f.line(x + 85, 170, x + 85, 210)
        f.circle(x + 85, 170, 3.5, "white")
    f.text(480, 304, "The master 'calls out' a serial number; only the sensor with that number answers. One data wire plus ground is all that is needed.", 10, "normal", MUT)
    f.save(OUT + "fig_p_onewire_use.svg")


def onewire_slots():
    f = Fig(960, 500, "1-Wire timing")
    hdr(f, "How bits travel on the 1-Wire line: the length of the low pulse is the message", "Line idles high (pull-up). The master always starts; a short low means 1, a long low means 0.")
    # panel A reset scale 0.45 px/us
    ya = 70
    f.text(30, ya, "Reset and presence", 12, "bold", INK, "start")
    x0, ts = 160, 0.55
    ed = [(0, 1), (30, 0), (530, 1), (610, 0), (700, 1)]
    f.wave(x0, ya + 14, 36, ed, 780, ts, "#2b3a4a", 2, "DQ", x0 - 8)
    f.text(x0 + 280 * ts, ya + 70, "master pulls low 500 µs", 10, "normal", "#c46a12")
    f.text(x0 + 655 * ts, ya + 70, "device answers low:", 10, "normal", "#2f8a4a")
    f.text(x0 + 655 * ts, ya + 83, "'I am here' (presence)", 10, "normal", "#2f8a4a")
    # panels B-D scale 3 px/us
    ts2 = 3.2
    def slot(y, title, edges, notes, tend=70):
        f.text(30, y, title, 12, "bold", INK, "start")
        f.wave(x0, y + 12, 36, edges, tend, ts2, "#2b3a4a", 2, "DQ", x0 - 8)
        for k, n in enumerate(notes):
            f.text(x0 + 10, y + 66 + 14 * k, n, 10, "normal", MUT, "start")
        f.vline(x0 + 70 * ts2, y + 6, y + 56)
    slot(190, "Write a 1", [(0, 1), (3, 0), (9, 1)], ["master pulls low for 6 µs, then lets go: this is a 1", "the slot lasts 70 µs in total (dotted line)"])
    slot(300, "Write a 0", [(0, 1), (3, 0), (63, 1)], ["master keeps the line low for 60 µs: this is a 0"])
    slot(385, "Read a bit", [(0, 1), (3, 0), (9, 1)], ["master pulls low 6 µs, lets go, and looks at the line 13 µs after the start", "the device keeps it low to answer 0, or leaves it high to answer 1"])
    f.text(480, 488, "Times are for the standard speed; the chip counts them in clocks (1 µs = 40 clocks at 40 MHz).", 10, "normal", MUT)
    f.save(OUT + "fig_p_onewire_slots.svg")


for fn in (uart_use, uart_byte, spi_use, spi_wave, spi_modes, i2c_use, i2c_wave, smbus_pec, modbus_use, modbus_frame, onewire_use, onewire_slots):
    fn()
print("batch A ok")
