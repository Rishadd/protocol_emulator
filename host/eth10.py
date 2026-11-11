#!/usr/bin/env python3
"""10BASE-T reference helpers (written from IEEE 802.3 clauses 3, 4 and 7, independent of the firmware): frame builder, FCS, Manchester
encoder / decoder, link-pulse and inter-frame-gap checks.

Conventions (IEEE 802.3, not G. E. Thomas): bit 1 = low-to-high in the middle of the bit cell, bit 0 = high-to-low; every byte is sent
least significant bit first; a frame on the wire is  7 x 0x55 (preamble), 0xD5 (SFD), destination, source, type, payload (46..1500), FCS
(CRC-32 of destination..payload, low byte first). The line idles low after the last bit (TP_IDL on a single-ended pin). One bit cell is 100 ns,
a half bit (symbol) 50 ns: exactly 2 clocks at 40 MHz.

  python host/eth10.py          self test (known CRC-32 vector, Manchester round trip, a frame decoded back)
"""
import struct
import zlib

PREAMBLE = bytes([0x55] * 7)
SFD = 0xD5
MIN_PAYLOAD = 46
IFG_NS = 9600                  # inter-frame gap: at least 9.6 us
LINK_PULSE_NS = 100            # normal link pulse (NLP): 100 ns wide, every 16 ms (8 to 24 ms)
LINK_PERIOD_NS = (8_000_000, 24_000_000)


def fcs(data):
    return struct.pack("<I", zlib.crc32(data) & 0xFFFFFFFF)


def build_frame(dst, src, ethertype, payload):
    """Returns the bytes after the SFD: destination, source, type, payload padded to 46 bytes, FCS."""
    payload = bytes(payload) + bytes(max(0, MIN_PAYLOAD - len(payload)))
    body = bytes(dst) + bytes(src) + struct.pack(">H", ethertype) + payload
    return body + fcs(body)


def wire_bytes(frame):
    return PREAMBLE + bytes([SFD]) + frame


def bits_lsb_first(data):
    return [(b >> i) & 1 for b in data for i in range(8)]


def manchester(bits):
    """One symbol (line level, 50 ns) per half bit: bit 1 -> low, high; bit 0 -> high, low."""
    out = []
    for b in bits:
        out += [0, 1] if b else [1, 0]
    return out


def symbols_of(frame):
    return manchester(bits_lsb_first(wire_bytes(frame)))


def decode_symbols(sym):
    """Symbols (levels, 50 ns each, starting on a bit-cell boundary of the preamble) -> (frame bytes, errors). Stops at the first illegal pair."""
    bits = []
    errs = []
    for i in range(0, len(sym) - 1, 2):
        pair = (sym[i], sym[i + 1])
        if pair == (0, 1):
            bits.append(1)
        elif pair == (1, 0):
            bits.append(0)
        else:
            errs.append(f"illegal pair {pair} at bit {i // 2}")
            break
    data = bytes(sum(bits[8 * k + j] << j for j in range(8)) for k in range(len(bits) // 8))
    if len(data) < 8 or data[:7] != PREAMBLE or data[7] != SFD:
        errs.append("preamble / SFD wrong")
        return b"", errs
    return data[8:], errs


def check_frame(frame):
    """FCS and minimum length; returns a list of problems."""
    errs = []
    if len(frame) < 64:
        errs.append(f"frame {len(frame)} bytes, minimum is 64")
    elif frame[-4:] != fcs(frame[:-4]):
        errs.append("bad FCS")
    return errs


def levels_from_edges(edges, half_ns, t0=None, tol_ns=0.0):
    """edges = [(t_ns, level)] (a level after each change). Returns (symbols, max deviation of an edge from the symbol grid in ns).
    The grid starts at the first edge; a level that lasts k half bits yields k symbols."""
    if not edges:
        return [], 0.0
    t0 = edges[0][0] if t0 is None else t0
    sym, dev = [], 0.0
    for (t, lv), (t2, _) in zip(edges, edges[1:]):
        n = round((t2 - t) / half_ns)
        dev = max(dev, abs((t2 - t) - n * half_ns), abs(((t - t0) / half_ns - round((t - t0) / half_ns)) * half_ns))
        sym += [lv] * n
    return sym, dev


def selftest():
    assert zlib.crc32(b"123456789") & 0xFFFFFFFF == 0xCBF43926               # CRC-32 check value
    fr = build_frame(b"\xff" * 6, b"\x02\x00\x00\x00\x00\x01", 0x88B5, b"hi")
    assert len(fr) == 64 and not check_frame(fr)
    body, errs = decode_symbols(symbols_of(fr))
    assert body == fr and not errs and not check_frame(body)
    bad = bytearray(fr)
    bad[20] ^= 1
    assert check_frame(bytes(bad)) == ["bad FCS"]
    sym = symbols_of(fr)
    assert len(sym) == 2 * 8 * (8 + 64) and sym[:4] == [0, 1, 1, 0]            # preamble starts with bit 1 (low-high), then bit 0 (high-low)
    print(f"RESULT eth10 selftest: PASS (frame {len(fr)} bytes, {len(sym)} symbols = {len(sym) * 50 / 1000:.2f} us on the wire)")


if __name__ == "__main__":
    selftest()
