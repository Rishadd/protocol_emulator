#!/usr/bin/env python3
"""Shared helpers of the board tests: run any protocol program of host/*_prog.py on either engine of quartus/chip_pico.

The generators emit plain programs that start at word 0 of a private memory. image() links one into the shared memory: OP_REGION in front
(its window = exactly its words), jump targets moved. place() loads it into an engine, sets the pins and START. Engine 1 can be given
other physical pads than engine 0 (pad = logical pin XOR `swap`): that uses the pin manager's remap and the input selection of the chip.
"""
import os
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import asm as A                                    # noqa: E402
import chip_host as C                              # noqa: E402
import shmem_host as S                             # noqa: E402

FCLK = 40_000_000
HALT = A.word("HALT")


def image(words, origin, name="fw"):
    """A plain program (jumps absolute from 0) linked at `origin`: REGION first, so jump targets move by origin + 1."""
    words = list(words)
    while words and words[-1] == HALT:
        words.pop()
    out = [A.word("REGION", origin | (origin + len(words) + 2) << 9)]
    jumps = {A.OPCODE[j] for j in A.JUMP_OPS}
    for w in words:
        if w >> 27 in jumps:
            target = ((w & 0xFF) | (w >> 11 & 1) << 8) + origin + 1
            w = (w & ~(0xFF | 1 << 11)) | (target & 0xFF) | (target >> 8) << 11
        out.append(w)
    out.append(HALT)
    return S.Image(name, out, origin)


def drain(chip, eng):
    got = []
    while (w := chip.pop_rx(eng)) is not None:
        got.append(w)
    return got


def release_all(chip):
    """Both engines held, every pad released, input selection and MISC back to their reset values, error and violation flags cleared."""
    chip.stop(0)
    chip.stop(1)
    for p in range(8):
        chip.write(C.pad_addr(p), 0)
    for k in range(1, 8):
        chip.write(C.opad_addr(k), 0)
    for e in (0, 1):
        for i in range(8):
            chip.select_input(e, i, i)
    chip.set_misc()
    chip.write(C.VIOL, 0xFFFF)
    chip.write(C.IRQ, 0xFF)


def flush(chip, eng, at=490):
    """Empty both FIFOs of an engine: stopping an engine keeps them, and an interrupted test may have left words in them."""
    chip.stop(eng)
    a = A.Asm()
    a.REGION()
    a.label("l")
    a.PULL()
    a.JMP("l")
    chip.start(eng, S.Image.from_asm("flush", a, origin=at), verify=False)
    time.sleep(0.02)
    chip.stop(eng)
    drain(chip, eng)


def place(chip, eng, img, pads=(), swap=0, od=(), inputs=None):
    """Load img for engine `eng` (held), claim the pads of the logical pins `pads` (pad = logical XOR swap; od: the logical pins that
    are open-drain), select inputs: logical input i reads pad i XOR swap unless `inputs` gives another physical input."""
    chip.stop(eng)
    chip.load_image(img)
    chip.write(C.ENG_BASE[eng] + S.START, img.origin, check=True)
    for logical in pads:
        chip.claim_pad(logical ^ swap, eng, od=logical in od, logical=logical)
    for i in range(8):
        chip.select_input(eng, i, (inputs or {}).get(i, i ^ swap))


def go(chip, eng, img, words=()):
    """Queue up to 4 words (before RUN: they are there from the first instruction), then start."""
    for w in words:
        if not chip.push_tx(eng, w):
            raise C.HostError(f"engine {eng}: the TX FIFO did not take a word")
    chip.run(eng, True)
    chip._win[eng] = img.window


def halt(chip, eng):
    chip.stop(eng)


def run_stream(chip, eng, words=(), want=None, timeout=2.0, settle=0.02):
    """Feed a running engine and collect what it returns, until `want` words arrived (or nothing new for `settle` seconds)."""
    words, got = list(words), []
    deadline, quiet = time.time() + timeout, time.time()
    while time.time() < deadline:
        if words and chip.push_tx(eng, words[0]):
            words.pop(0)
            quiet = time.time()
        w = chip.pop_rx(eng)
        if w is not None:
            got.append(w)
            quiet = time.time()
        if want is not None and len(got) >= want and not words:
            break
        if want is None and not words and time.time() - quiet > settle:
            break
    return got
