# Formal proofs (SymbiYosys)

Nine unbounded safety proofs (`abc pdr`) and one structural check of the chip top. Run on Linux or WSL with `sby`, `yosys`, `yices` and `boolector`
(`nix profile add nixpkgs#sby nixpkgs#yices nixpkgs#boolector`):

```
bash formal/run_formal_linux.sh            # every proof: one PASS / FAIL line each (seconds)
python3 formal/top_wiring.py               # the chip-top wiring the proofs rely on; "mutants" checks that it fails on planted wiring bugs
python3 formal/formal_mutants.py [proof]   # every proof must FAIL on each planted bug (a passing proof of a broken design proves nothing)
```

Every proof is built as the submitted chip is (`SYNTHESIS`, `SHARED_IMEM`, `LA` of `src/config.json`) wherever the block has build-dependent code.

## The pin-safety statement

> In the RTL of the submitted build, a protocol pad `uio[7:0]` is driven only on behalf of a **running engine that owns it**, with the ownership,
> mapping and open-drain settings in the pin manager; those settings change only through a register write that follows a **complete, intact SPI
> frame**; a pad set to **open drain is never driven high**; HOLD releases every engine-driven pad. This holds for any SPI input, any program and any
> content of the instruction memory.

It is the combination of these results; none of them proves it alone:

| Step | Shown by |
|---|---|
| An engine that is held or in reset drives no pin | `engine` E1 |
| Only a pad's owner reaches it, through its mapping; open drain never high; HOLD releases | `pin_mgr` (P1, P2, P8) |
| Pin settings change only on a register write, and not under their running owner | `pin_mgr` (P11, P5) |
| A write happens only with the pin manager's consent (the assumption `pin_mgr` makes) and only after a complete intact frame | `mgmt` M1, M3 |
| The chip connects these blocks as the proofs assume (same engine, same run bit, same write and reset nets; nothing else drives `uio`) | `top_wiring.py` |

**What it does not say:** nothing about the gate-level netlist or silicon (the gate-level test covers behaviour, not these properties); nothing about
external wiring, voltages or a bus with another driver; "owns" means what the host configured, which may be the wrong pad. `top_wiring.py` is a
structural comparison of nets, not a proof. Each proof starts from one reset in its first clock (`pc_reg` also allows later resets, `engine` too).
`uo_out` pins have their own ownership rules in `pin_mgr`, but with default functions when not owned.

**Not proved at all:** the logic analyser (`la_block`, `la_unit`), the line coder, ALU, CRC unit, shifters, the instruction set's behaviour (covered by
the differential tests against `host/isa_model.py`), the reset synchroniser. No cover traces.

## The proofs

| Proof | Design under proof, build | Properties | Planted bugs |
|---|---|---|---|
| `pin_mgr.sby` | `pin_mgr` (no build-dependent code) | only the owning engine reaches a pin, through its remap (uio and uo_out); an open-drain pad is never driven high; owner code 3 never appears; reset = nothing owned, identity input select, every default; settings change only on a register write; an owned pin, an input select and the MISC bits keep their value while the owner runs; the input select stays within the 13 pins; HOLD releases every engine-driven pin and acts only when enabled; violations are flagged exactly; IRQ = OR of masked status, sticky, cleared only by write-one-to-clear, including the analyser's capture-done bit. Assumes `we -> w_ok`, proved by `mgmt` | 20 |
| `mgmt.sby` | `spi_slave` + `mgmt` + `pin_mgr`, `SHARED_IMEM`, `LA`; SPI pins and every engine, memory and analyser signal free | M1 a pin write only with the pin manager's consent; M2 the instruction write strobe only after the shared memory accepted the address; M3 every state change (RUN, memory write and read-back strobe, START, FIFO push / pop, pin registers, analyser write and buffer read) follows a complete intact frame (v1: 7 bytes; v2: 12 bytes with the right CRC-16); M4 HOLD stops both engines; M5 START changes only while its engine is held; M6 the analyser is written only when it accepts, its buffer read only without a running capture and only by v2 frames, like the instruction read-back | 17 |
| `engine.sby` | `engine_top` with all units, `SHARED_IMEM`; instruction word, out-of-window flag, window lock, START and timestamp free | E1 a held or reset engine drives no pin, in the same clock run falls | 3 |
| `imem_shared.sby` | `imem_shared`, `SHARED_IMEM`; the macro replaced by `sram2p_free.v` (arbitrary read data) | P1 a running engine only decodes a word fetched from inside its window (else TRAP); P2 no host write reaches a running engine's port or window; with both running nothing is written; P3 a locked window is constant until RUN falls; the first `OP_REGION` sets exactly the window it names. (The `m_wa m_wb m_aa m_ab` outputs exist for these properties: Yosys does not resolve references into a submodule.) | 10 |
| `region_go.sby` | `engine_top`, `SHARED_IMEM` | the control unit passes an `OP_REGION` on only when unlocked and the window is valid (base < limit <= 512): P3's assumption | 3 |
| `pc_reg.sby` | `pc_reg`, `SHARED_IMEM`; `start` and reset free | `next_pc` is the value the PC takes at the next edge; priority reset > jump > advance > hold; held, the PC takes the START address one clock later | 4 |
| `fifo.sby` | `fifo` (depth 4, width 4: the FIFO only moves data) | equivalent to an ideal queue: no word lost, duplicated or reordered; full, empty and output always right | 6 |
| `delay_counter.sby` | `delay_counter` | a load of d >= 1 makes `busy` high for exactly d clocks; a load of 0 starts nothing; a new load replaces the count | 4 |
| `loop_counter.sby` | `loop_counter` | loads, counts down only on `dec`, holds otherwise, saturates at 0 | 3 |
| `top_wiring.py` | `tt_um_protocol_emulator`, defines read from `src/config.json` | 30 connections the pin-safety statement relies on | 5 |

## State of the results

- **2026-11-29:** `mgmt`, `engine` and `pc_reg` had been built **without** the shared memory (and `mgmt` without the analyser), so they did not cover the
  submitted chip, and no proof showed that pin settings change only on a write. All four were corrected or extended (`pin_mgr` also leaves the
  analyser's done signal free). `mgmt`, `engine`, `pc_reg` and `pin_mgr` pass, and their 44 planted bugs are all caught; `top_wiring.py` passes
  (30 of 30) and catches its 5. No RTL change was needed.
- `fifo`, `delay_counter`, `loop_counter`, `imem_shared` and `region_go` were not rerun: their proofs and the logic of their blocks are unchanged since
  they passed with their 26 planted bugs (record of 2026-11-12).
- `formal_mutants.py` matches source text exactly: an edit that changes such a line makes the entry invalid, and it must be updated.
- The GitHub workflows do not run the proofs.
