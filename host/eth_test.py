#!/usr/bin/env python3
"""10BASE-T transmit tests: the firmware (host/eth_prog.py) on the full chip at 40 MHz, shared memory, checked against host/eth10.py (written from IEEE 802.3).

  python host/eth_test.py [--quick]      frame decode, FCS, half-bit grid, inter-frame gap, link pulse, then the planted-bug mutants

Checks on the pad waveform of pin 0 (the single-ended TD+ line):
  frame       the symbols decode (preamble, SFD, bytes) to exactly the frame that was sent and the FCS is right
  grid        every edge lies on a 50 ns grid (2 clocks at 40 MHz) within 1 ps: no half bit is 40 or 60 ns
  gap         at least 9.6 us of idle between the end of a frame and the next transmission
  link pulse  a single 100 ns pulse (+-10 ns) every 16 ms (8 to 24 ms)
"""
import os
import sys

os.environ["PROTO_FCLK"] = "40e6"
os.environ["PROTO_CHIP"] = "1"
os.environ["PROTO_SHARED"] = "1"
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import eth10 as E            # noqa: E402
import eth_prog as EP        # noqa: E402
import proto_lib as pl       # noqa: E402

HALF = 50.0                  # ns, one symbol
FRAME = E.build_frame(b"\xff" * 6, b"\x02\x00\x00\x00\x00\x01", 0x88B5, b"PROTOCOL EMULATOR 10BASE-T")
RESULTS = []


def segments(tl):
    """tl = [(t, level)] changes. Returns the bursts: lists of (t, level) edges where consecutive edges are at most 2 symbols apart."""
    segs, cur = [], []
    for (t, lv), (t2, _) in zip(tl, tl[1:] + [(None, None)]):
        cur.append((t, lv))
        if t2 is None or t2 - t > 2 * HALF + 1:
            segs.append(cur)
            cur = []
    return segs


def analyse(P, t_end):
    """-> dict(frames=[(t_start, bytes, errs)], pulses=[(t, width)], errs=[...])"""
    tl = pl.timeline(P, 0)
    if tl and tl[0][1] == 1 and len(tl) > 1:      # the test pad idles high until the engine drives it
        tl = tl[1:]
    out = dict(frames=[], pulses=[], errs=[])
    for seg in segments(tl):
        if len(seg) <= 2:
            if len(seg) == 2 and seg[0][1] == 1:
                out["pulses"].append((seg[0][0], seg[1][0] - seg[0][0]))
            continue
        t0 = seg[0][0] - HALF                       # the first bit is low-high: its first half is the idle level before the first edge
        sym, dev = E.levels_from_edges([(t0, 0)] + seg, HALF, t0=t0)
        want = len(E.symbols_of(FRAME))
        if len(sym) < want - 2 and seg[-1][0] > t_end - 2000:
            continue                                # the simulation ended inside this frame
        sym = (sym + [0] * want)[:want] if len(sym) < want else sym     # a last symbol that is low merges into the idle level after the frame
        body, errs = E.decode_symbols(sym)
        errs = errs + E.check_frame(body)
        if dev > 0.001:
            errs.append(f"edges off the 50 ns grid by {dev:.3f} ns")
        out["frames"].append((t0, body, errs, t0 + len(sym) * HALF))
    return out


def report(name, errs, stats, expect="pass"):
    ok = bool(errs) == (expect == "fail")
    tag = {"pass": "PASS" if ok else "FAIL", "fail": "DETECTED" if ok else "MISSED"}[expect]
    RESULTS.append((name, ok))
    print(f"  {tag:8s} {name:54s} {stats}")
    if not ok:
        for e in (errs[:5] or ["no error was reported"]):
            print(f"           {e}")
    return ok


def check(mut=(), nlp_ns=200_000, dur_ns=700_000, **kw):
    """One simulation; returns the list of problems found (frame, grid, gap, link pulse)."""
    a = EP.eth_tx(FRAME, mut=mut, nlp_ns=nlp_ns, **kw)
    L = pl.run("eth_" + "_".join(mut or ("good",)) + f"_{nlp_ns}", progs={0: a.words_at(0)}, dur_ns=dur_ns)
    r = analyse(L["P"], dur_ns)
    errs = []
    if len(r["frames"]) < 2:
        errs.append(f"{len(r['frames'])} frame(s) seen, expected at least 2")
    for i, (t0, body, e, t_end) in enumerate(r["frames"]):
        errs += [f"frame {i}: {x}" for x in e]
        if not e and body != FRAME:
            errs.append(f"frame {i}: decoded bytes differ from the frame sent")
    starts = sorted([f[0] for f in r["frames"]] + [t for t, _ in r["pulses"]])     # every transmission: frames and link pulses
    for (t0, _, _, t_end) in r["frames"]:
        nxt = [s for s in starts if s > t_end - 1]
        if nxt and nxt[0] - t_end < E.IFG_NS:
            errs.append(f"idle after the frame {nxt[0] - t_end:.0f} ns < {E.IFG_NS} ns")
    if not r["pulses"]:
        errs.append("no link pulse")
    for t, w in r["pulses"]:
        if abs(w - E.LINK_PULSE_NS) > 10:
            errs.append(f"link pulse {w:.0f} ns wide, expected {E.LINK_PULSE_NS} +-10")
    ts = [t for t, _ in r["pulses"]]
    if len(ts) >= 2:
        d = min(b - a_ for a_, b in zip(ts, ts[1:]))
        if abs(d - nlp_ns) > 200:
            errs.append(f"link pulse period {d:.0f} ns, expected about {nlp_ns}")
    stats = f"{len(r['frames'])} frames, {len(r['pulses'])} pulses, {len(a.words_at(0))} words"
    return errs, stats


def main():
    quick = "--quick" in sys.argv
    print("Phase 1: the firmware against the 10BASE-T reference")
    errs, stats = check()
    report("frame, grid, gap, link pulse (pulse every 200 us)", errs, stats)
    if not quick:
        print("Phase 2: planted bugs must be caught")
        for m in ("bad_fcs", "short_preamble", "msb_first_bytes", "wrong_polarity", "odd_symbol", "short_gap", "wide_pulse"):
            errs, stats = check(mut=(m,))
            report("mutant: " + m, errs, stats, expect="fail")
        errs, stats = check(mut=("fast_pulse",), nlp_ns=200_000)
        report("mutant: fast_pulse (pulse period 2 ms instead of 200 us... checked at the same limit)", errs, stats, expect="fail")
    bad = [n for n, ok in RESULTS if not ok]
    print(f"RESULT eth_test: {'PASS' if not bad else 'FAIL'} ({len(RESULTS) - len(bad)}/{len(RESULTS)} cases as expected)")
    sys.exit(1 if bad else 0)


if __name__ == "__main__":
    main()
