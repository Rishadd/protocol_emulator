#!/usr/bin/env python3
"""What the chip is doing, as far as it can be known from the management link: a mirror kept up to date from the frames that cross it.
No input / output here; host/link_monitor.py feeds it. Every value remembers when it was last seen and whether it came from a test's
own traffic ("test") or from the monitor's read-only look at a quiet link ("probe").
"""
import collections
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import asm as A                       # noqa: E402
import chip_host as C                 # noqa: E402
import la_host as L                   # noqa: E402
import la_model as LM                 # noqa: E402
import shmem_host as S                # noqa: E402

WORDS = 512
PEM1 = 0x50454D31
IRQ_BITS = C.IRQ_NAMES + ["la_done"]
_NAMES = {v: k for k, v in A.OPCODE.items()}


def _inv(table):
    return {v: k for k, v in table.items()}


FUNC, COND, RGET, RPUT, CRCOP, LINEOP = (_inv(t) for t in (A.FUNC, A.COND, A.RGET_SRC, A.RPUT_DST, A.CRC_OP, A.LINE_OP))


def disasm(w):
    """One instruction word as text (encodings: instructions.md section 1, host/asm.py)."""
    op, v = w >> 27, w & 0x7FFFFFF
    n = _NAMES.get(op)
    if n is None:
        return f".word 0x{w:08X} (reserved: trap)"
    if n in ("NOP", "HALT", "PULL", "PUSH"):
        return n
    if n in ("WAIT", "OUT1", "IN1", "PUSHI"):
        return f"{n} {v}"
    if n in ("JMP", "DJNZ", "JPO"):
        return f"{n} {v & 255}"
    if n == "SETL":
        return f"SETL {v & 0xFFFF}"
    if n in ("SETH", "SETLO", "DIRO", "DIRI", "WAITH", "WAITL"):
        return f"{n} pin{v & 7}"
    if n in ("JPH", "JPL"):
        return f"{n} pin{v >> 8 & 7}, {v & 255}"
    if n == "CFG":
        return f"CFG out=pin{v & 7} in=pin{v >> 3 & 7} {'msb' if v >> 6 & 1 else 'lsb'}-out {'msb' if v >> 7 & 1 else 'lsb'}-in"
    if n == "LDI":
        return f"LDI r{v >> 24 & 7}, {v & 0xFFFFFF}"
    if n == "ALU":
        src = f"{v & 0xFFFF}" if v >> 16 & 1 else f"r{v >> 17 & 7}"
        return f"{FUNC.get(v >> 23 & 15, '?')} r{v >> 20 & 7}, {src}"
    if n == "JCC":
        return f"J{COND.get(v >> 8 & 7, '?')} {v & 255}"
    if n == "RGET":
        return f"RGET r{v & 7}, {RGET.get(v >> 4 & 7, '?')}"
    if n == "RPUT":
        return f"RPUT {RPUT.get(v >> 4 & 7, '?')}, r{v & 7}"
    if n == "WAITR":
        return f"WAITR r{v & 7}"
    if n == "CRC":
        return f"CRC {CRCOP.get(v >> 24 & 7, '?')}, r{v & 7}"
    if n == "LINE":
        return f"LINE {LINEOP.get(v >> 24 & 7, '?')}, r{v & 7}"
    if n == "REGION":
        return f"REGION base +{v & 511}, limit +{v >> 9 & 1023}"
    return f"{n} {v}"


WAITING = {"PULL": "waiting for a word from the PC (TX FIFO)", "PUSH": "waiting for room in its RX FIFO",
           "WAITH": "waiting for a pin to go high", "WAITL": "waiting for a pin to go low",
           "WAIT": "timing a delay", "WAITR": "timing a delay", "OUT1": "shifting a bit out", "IN1": "shifting a bit in"}


def doing_now(word):
    """What an engine whose program counter rests on this instruction is probably doing."""
    text = disasm(word)
    name = text.split()[0]
    if name == "PULL" or (name == "RGET" and text.endswith("TXF")):
        return WAITING["PULL"]
    if name in ("PUSH", "PUSHI") or text.startswith("RPUT RXF"):
        return "at an instruction that hands a word to the PC (it waits if the RX FIFO is full)"
    return WAITING.get(name, "executing")


def with_target(word, at):
    """Jump addresses hold the low 8 bits of a word number: also show the full number (in the same 256-word half as the instruction)."""
    text = disasm(word)
    if _NAMES.get(word >> 27) in A.JUMP_OPS and at >= 256:
        return f"{text}   (word {256 + (word & 255)})"
    return text


class ChipMirror:
    def __init__(self):
        self.events = collections.deque(maxlen=250)
        self.event_no = 0
        self.reset()

    def reset(self, why=None):
        """Forget everything (the FPGA was reprogrammed, or the user asked)."""
        self.ident = self.version = self.capability = self.scratch = self.errcnt = None
        self.status = None
        self.engines = [dict(run=None, halted=None, fault=None, pc=None, start=None, region=None,
                             tx=collections.deque(maxlen=12), rx=collections.deque(maxlen=12), tx_count=0, rx_count=0) for _ in range(2)]
        self.pads = [dict(owner=None, od=0, remap=0, level=None, history=collections.deque(maxlen=120)) for _ in range(8)]
        self.irq = self.misc = self.viol = self.ui = self.hold = None
        self.la = None
        self.mem = [None] * WORDS
        self.seen = {}
        self.pending = {}
        self._load = None
        if why:
            self.log(None, why, "info")

    # ------------------------------------------------------------------ bookkeeping
    def log(self, t, text, kind="info"):
        self.event_no += 1
        self.events.append(dict(n=self.event_no, t=t, text=text, kind=kind))
        self._load = None

    def _touch(self, key, t, src):
        self.seen[key] = (t, src)

    # ------------------------------------------------------------------ frames
    def feed(self, mosi, miso, t, src="test"):
        """One SPI frame as sent and received."""
        if len(mosi) == 12 and mosi[0] in (C.OP2_NOP, C.OP2_WRITE, C.OP2_READ) and C.crc16(mosi[:10]) == int.from_bytes(mosi[10:], "big"):
            if mosi[0] != C.OP2_NOP:
                key = bytes(mosi)
                old = self.pending.get(mosi[1])
                if not old or old[0] != key:                     # the same frame again is a retry of one command
                    self.pending[mosi[1]] = [key, False]
            r = C.Result(miso)
            if not r.crc_ok:
                return
            self.status_byte(r.status.raw, t, src)
            p = self.pending.get(r.seq)
            if p and not p[1]:
                q = p[0]
                addr = q[2] | q[3] << 8
                if addr == r.addr:
                    p[1] = True
                    write = q[0] == C.OP2_WRITE
                    if r.code == 0:
                        self.apply("WRITE" if write else "READ", addr, int.from_bytes(q[4:8], "little") if write else r.data, t, src)
                    elif r.code != 1:                            # 1 = busy (empty / full FIFO): flow control, not an error
                        self.log(t, f"the chip refused a {'write' if write else 'read'} at 0x{addr:04X}: {r.code_name}", "bad")
        elif len(mosi) == 7 and mosi[0] in (C.OP_WRITE, C.OP_READ) and len(miso) == 7 and miso[0] & 0x80:
            self.status_byte(miso[0], t, src)
            addr = mosi[1] << 8 | mosi[2]
            write = mosi[0] == C.OP_WRITE
            if write or addr & 0x0FFF != C.RX_DATA or miso[0] & (1 << (addr >> 13 & 1)):
                self.apply("WRITE" if write else "READ", addr, int.from_bytes(mosi[3:] if write else miso[3:], "big"), t, src)

    def status_byte(self, b, t, src):
        prev, self.status = self.status, b
        self._touch("status", t, src)
        if b & 0x40 and not (prev or 0) & 0x40:
            self.log(t, "management ERROR flag came on", "bad")
        for e in (0, 1):
            run = b >> (4 + e) & 1
            if self.engines[e]["run"] is not None and run != self.engines[e]["run"]:
                self.engines[e]["run"] = run

    # ------------------------------------------------------------------ one accepted register access
    def apply(self, op, a, v, t, src):
        w = op == "WRITE"
        if a == C.ID_ADDR and not w:
            self.ident = v
            self._touch("id", t, src)
        elif a == C.VERSION_ADDR and not w:
            self.version = v
        elif a == C.CAP_ADDR and not w:
            self.capability = v
        elif a == C.SCRATCH_ADDR:
            self.scratch = v
            self._touch("scratch", t, src)
        elif a == C.ERRCNT_ADDR:
            self.errcnt = 0 if w else v
            self._touch("errcnt", t, src)
        elif S.IMEM_BASE <= a < S.IMEM_BASE + 4 * WORDS:
            i = (a - S.IMEM_BASE) // 4
            self.mem[i] = v
            self._touch("mem", t, src)
            if w:
                load = self._load
                if load and i == load["end"] + 1:
                    load["end"] = i
                    load["event"]["text"] = f"program memory written: words {load['start']} to {i}"
                    load["event"]["t"] = t
                else:
                    self.log(t, f"program memory written: word {i}")
                    self._load = dict(start=i, end=i, event=self.events[-1])
        elif a >> 12 in (1, 2):
            self._engine(a >> 12 & 3, a & 0xFFF, w, v, t, src)
        elif 0x0200 <= a < 0x0220:
            p = (a - 0x200) // 4
            pad = self.pads[p]
            new = (v & 3, v >> 2 & 1, v >> 3 & 7)
            if w and new != (pad["owner"], pad["od"], pad["remap"]):
                self.log(t, f"pin uio[{p}] " + ("released" if not new[0] else f"given to engine {new[0] - 1}" + (" (open-drain)" if new[1] else "")))
            pad["owner"], pad["od"], pad["remap"] = new
            self._touch("pads", t, src)
        elif a == C.VIOL:
            self.viol = 0 if w else v
        elif a == C.MISC:
            self.misc = v
            self._touch("misc", t, src)
        elif a == C.IRQ:
            if not w:
                self.irq = v
                self._touch("irq", t, src)
        elif a == C.INPUTS and not w:
            for p, pad in enumerate(self.pads):
                pad["level"] = v >> p & 1
                pad["history"].append(v >> p & 1)
            self.ui, self.hold = v >> 8 & 0x1F, v >> 13 & 1
            self._touch("inputs", t, src)
        elif L.LA_BASE <= a < L.LA_BASE + 36:
            if a == L.CTRL and not w:
                self.la = dict(state=LM.STATE_NAMES[v & 3], full=v >> 2 & 1, words=256 if v >> 2 & 1 else v >> 8 & 0xFF)
                self._touch("la", t, src)
            elif a == L.CTRL and w:
                self.log(t, "logic analyser: " + {1: "armed", 2: "software trigger"}.get(v, f"command {v}"))

    def _engine(self, number, off, w, v, t, src):
        e = number - 1
        g = self.engines[e]
        if off == C.CTRL:
            if w:
                run = v & 1
                if run != g["run"]:
                    self.log(t, f"engine {e} {'STARTED' if run else 'stopped (held)'}" + (f" at word {g['start']}" if run and g["start"] is not None else ""),
                             "good" if run else "info")
                g.update(run=run, halted=0, fault=0, pc=None)
            else:
                run, halted, fault, pc = v & 1, v >> 1 & 1, v >> 2 & 1, v >> 8 & 0xFF
                if run and fault and not g["fault"]:
                    self.log(t, f"engine {e} FAULT at address {pc}", "bad")
                elif run and halted and not g["halted"]:
                    self.log(t, f"engine {e} halted at address {pc}")
                g.update(run=run, halted=halted, fault=fault, pc=pc)
            self._touch(f"e{e}", t, src)
        elif off == S.REGION and not w:
            g["region"] = (v & 0x1FF, v >> 16 & 0x3FF)
        elif off == S.START:
            g["start"] = v & 0x1FF
        elif off == C.TX_DATA and w:
            g["tx"].append(v)
            g["tx_count"] += 1
            self.log(t, f"PC -> engine {e}: 0x{v:08X}")
        elif off == C.RX_DATA and not w:
            g["rx"].append(v)
            g["rx_count"] += 1
            self.log(t, f"engine {e} -> PC: 0x{v:08X}")

    # ------------------------------------------------------------------ for the page
    def full_pc(self, e):
        """Physical word address of the engine's program counter. CTRL reports its low 8 bits; the window picks the half."""
        g = self.engines[e]
        if g["pc"] is None:
            return None
        base, limit = g["region"] or (0, WORDS)
        options = [p for p in (g["pc"], g["pc"] + 256) if base <= p < limit]
        if len(options) == 2:
            return g["pc"] + (256 if (g["start"] or 0) >= 256 else 0)
        return options[0] if options else g["pc"]

    def listing(self, e, span=9):
        pc = self.full_pc(e)
        g = self.engines[e]
        base, limit = g["region"] or (0, WORDS)
        if g["run"] and limit - base <= 40:
            lo, hi = base, limit
        else:
            mid = pc if pc is not None else g["start"]
            if mid is None:
                return []
            lo, hi = max(0, mid - span), min(WORDS, mid + span + 1)
        return [dict(a=i, hex="--------" if self.mem[i] is None else f"{self.mem[i]:08X}",
                     text="not seen on the link" if self.mem[i] is None else with_target(self.mem[i], i), pc=i == pc) for i in range(lo, hi)]

    def engine_view(self, e):
        g = self.engines[e]
        pc = self.full_pc(e)
        word = None if pc is None or pc >= WORDS else self.mem[pc]
        if g["run"] is None:
            state, doing = "unknown", "nothing seen yet"
        elif not g["run"]:
            state, doing = "HELD", "stopped by the host (RUN = 0)"
        elif g["fault"]:
            state, doing = "FAULT", "stopped on an illegal instruction or address"
        elif g["halted"]:
            state, doing = "HALTED", "program finished (HALT)"
        else:
            state = "RUNNING"
            doing = "executing" if word is None else doing_now(word) + " (at the moment it was last read)"
        status = self.status or 0
        return dict(state=state, doing=doing, pc=pc, instr=None if word is None else disasm(word), start=g["start"],
                    region=g["region"] if g["run"] else None, tx_full=status >> (2 + e) & 1, rx_data=status >> e & 1,
                    tx=[f"{v:08X}" for v in g["tx"]], rx=[f"{v:08X}" for v in g["rx"]], tx_count=g["tx_count"], rx_count=g["rx_count"],
                    listing=self.listing(e), seen=self.seen.get(f"e{e}"))

    def window(self, e):
        """[first word, end, running] of engine e's program, or None. While it runs: the REGION register if it was read. Otherwise (and
        if it was not read): the OP_REGION instruction at the engine's START address, if that word crossed the link, so the area stays
        visible after the engine stops."""
        g = self.engines[e]
        running = 1 if g["run"] else 0
        if running and g["region"] and tuple(g["region"]) != (0, WORDS):
            return [g["region"][0], g["region"][1], 1]
        start = g["start"]
        if start is None or start >= WORDS or self.mem[start] is None or self.mem[start] >> 27 != A.OPCODE["REGION"]:
            return None
        base, limit = self.mem[start] & 511, self.mem[start] >> 9 & 1023
        return [base, limit, running] if base <= start < limit <= WORDS else None

    def snapshot(self):
        windows = [self.window(0), self.window(1)]
        return dict(
            ident=self.ident, is_chip=self.ident == PEM1, version=self.version, capability=self.capability, scratch=self.scratch,
            errcnt=None if self.errcnt is None else dict(crc=self.errcnt & 255, length=self.errcnt >> 8 & 255, seq=self.errcnt >> 16 & 255),
            status=self.status, engines=[self.engine_view(e) for e in (0, 1)],
            pads=[dict(owner=p["owner"], od=p["od"], logical=i ^ p["remap"], level=p["level"], history=list(p["history"])) for i, p in enumerate(self.pads)],
            irq=None if self.irq is None else [n for i, n in enumerate(IRQ_BITS) if self.irq >> i & 1],
            misc=self.misc, viol=None if self.viol is None else [self.viol & 255, self.viol >> 8 & 255], ui=self.ui, hold=self.hold, la=self.la,
            memory="".join("0" if w is None else "1" for w in self.mem), windows=windows,
            pcs=[self.full_pc(e) if self.engines[e]["run"] else None for e in (0, 1)],
            seen=self.seen, events=list(self.events)[-80:])
