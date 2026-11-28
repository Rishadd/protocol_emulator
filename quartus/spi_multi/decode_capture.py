#!/usr/bin/env python3
"""Decodes every complete CS_N frame in SignalTap CSV exports from the pin waveforms alone. Checks that
  - the MOSI bytes equal the FPGA's rx_byte and the MISO bytes equal its tx_byte,
  - each frame's MISO equals the previous frame's MOSI (cut or padded with 00), when both are in the capture.
    python decode_capture.py capture_*.csv"""
import csv
import sys


def load(path):
    rows = list(csv.reader(open(path)))
    head = next(i for i, r in enumerate(rows) if r and r[0].strip().startswith("time unit"))
    names = [c.strip() for c in rows[head]]
    data = []
    for r in rows[head + 1:]:
        r = [c.strip() for c in r]
        if len(r) >= len(names) - 1 and r[0].isdigit() and "X" not in r:
            data.append(r)
    return {n: [r[i] for r in data] for i, n in enumerate(names) if n}, len(data)


def decode(path):
    sig, count = load(path)
    cs, sck = sig["spi_cs_n"], sig["spi_sck"]

    def val(base, width, t):
        return sum(int(sig[f"{base}[{i}]"][t]) << i for i in range(width))

    frames, start, edges = [], None, []
    for t in range(1, count):
        if cs[t - 1] == "1" and cs[t] == "0":
            start, edges = t, []
        elif start is not None and cs[t] == "1":
            frames.append((start, t, edges))
            start = None
        elif start is not None and sck[t - 1] == "0" and sck[t] == "1":   # mode 0: sample on the rising edge
            edges.append(t)
    out, errors = [], 0
    for start, end, edges in frames:
        mosi, miso = [], []
        for k in range(0, len(edges) - 7, 8):
            e = edges[k:k + 8]
            mosi.append(int("".join(sig["spi_mosi"][t] for t in e), 2))
            miso.append(int("".join(sig["spi_miso"][t] for t in e), 2))
            if val("rx_byte", 8, min(e[7] + 8, count - 1)) != mosi[-1]:
                errors += 1
            if val("tx_byte", 8, e[3]) != miso[-1]:
                errors += 1
        if len(edges) % 8:
            errors += 1
        whole = [edges[k + 7] - edges[k] for k in range(0, len(edges) - 7, 8)]     # first to eighth rising edge of each byte
        bit_ns = round(sum(whole) * 20 / (7 * len(whole)), 1) if whole else 0
        out.append((mosi, miso, (end - start) * 20 / 1000, bit_ns))
    print(f"{path}: {len(out)} complete frame(s)")
    echoes = 0
    for n, (mosi, miso, us, bit_ns) in enumerate(out):
        print(f"  frame {n + 1}: {len(mosi)} bytes, CS_N low {us:.2f} us, SCK period {bit_ns} ns")
        print("    MOSI", " ".join(f"{b:02X}" for b in mosi))
        print("    MISO", " ".join(f"{b:02X}" for b in miso))
        if n:
            echoes += 1
            if miso != [(out[n - 1][0] + [0] * 32)[k] for k in range(len(miso))]:
                errors += 1
                print("    ECHO WRONG")
    bad = sig["frame_bad"].count("1")
    print(f"  pins vs rx_byte/tx_byte and {echoes} echo check(s): {errors} error(s); frame_bad high in {bad} samples")
    return len(out), errors + (bad > 0)


total = errs = 0
for p in sys.argv[1:] or ["capture_1.csv"]:
    f, e = decode(p)
    total, errs = total + f, errs + e
print(f"ALL CAPTURES: {total} complete frames, {'MATCH' if total and not errs else 'MISMATCH or no frame'}")
sys.exit(0 if total and not errs else 1)
