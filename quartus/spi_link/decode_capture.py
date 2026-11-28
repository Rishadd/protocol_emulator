#!/usr/bin/env python3
"""Decodes the SPI frame in a SignalTap CSV export (capture.csv) from the pin waveforms alone, and compares it with
the FPGA's tx_byte / rx_byte registers.   python decode_capture.py [capture.csv]"""
import csv
import sys

rows = list(csv.reader(open(sys.argv[1] if len(sys.argv) > 1 else "capture.csv")))
head = next(i for i, r in enumerate(rows) if r and r[0].strip().startswith("time unit"))
names = [c.strip() for c in rows[head]]
data = [[c.strip() for c in r] for r in rows[head + 1:] if len(r) >= len(names) - 1 and r[0].strip().lstrip("-").isdigit() and "X" not in [c.strip() for c in r]]


def col(name):
    return names.index(name)


def bit(r, name):
    return int(r[col(name)])


def byte(r, base):
    return sum(bit(r, f"{base}[{i}]") << i for i in range(8))


mosi = miso = 0
edges = []
start = end = None
for p, r in zip(data, data[1:]):
    t = int(r[0])
    if start is None:
        if bit(p, "spi_cs_n") and not bit(r, "spi_cs_n"):
            start = t
        continue
    if bit(r, "spi_cs_n"):
        end, last = t, r
        break
    if not bit(p, "spi_sck") and bit(r, "spi_sck"):         # mode 0: both sides sample on the rising edge
        mosi = mosi << 1 | bit(r, "spi_mosi")
        miso = miso << 1 | bit(r, "spi_miso")
        edges.append(t)

if end is None:
    sys.exit("no complete CS_N frame in the capture")
key = "released" if bit(last, "key1_n") else "HELD"
tx, rx = byte(last, "tx_byte"), byte(last, "rx_byte")
period = (edges[-1] - edges[0]) / (len(edges) - 1) * 20       # 20 ns per sample
print(f"{len(data)} samples at 20 ns; frame: CS_N low {(end - start) * 20 / 1000:.2f} us, {len(edges)} SCK pulses, "
      f"period {period:.0f} ns ({1000 / period:.3f} MHz)")
print(f"from the pins : MOSI 0x{mosi:02X}   MISO 0x{miso:02X}")
print(f"FPGA registers: rx_byte 0x{rx:02X}   tx_byte 0x{tx:02X}   KEY1 {key}")
ok = len(edges) == 8 and mosi == rx and miso == tx
print("MATCH" if ok else "MISMATCH")
sys.exit(0 if ok else 1)
