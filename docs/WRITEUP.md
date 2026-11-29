# Protocol Emulator: submission write-up

> **Status: outline (2026-11-29).** Each section lists what it will say and where the evidence is. **[ready]** = the evidence exists; **[work]** =
> something must be done first; **[confirm]** = a fact only the author can confirm. Target length of the finished text: 5 to 6 pages. Remove these
> markers and notes before submission.

The challenge asks for a public repository with RTL, tests and a passing GDS / precheck, documentation of the architecture and instruction set, a
toolchain with example programs, and a write-up of the verification approach, including any AI use. There is no fixed weighting: the main criterion is
flexibility, then the protocols shown, what the architecture makes possible, and how it was designed and verified. The write-up counts heavily.
Source: <https://blog.janestreet.com/protocol-emulator-asic-competition/> (updated 2026-11-09).

## 1. Summary (half a page)
- One sentence: a two-engine programmable protocol tool on 8x4 tiles at 40 MHz, for probing and debugging hardware.
- **Headline:** pin ownership enforced in hardware and formally checked, plus an on-chip logic analyser to see what really happened on the pins.
  **[ready]** for the pin rules: quote the statement and its limits from [../formal/README.md](../formal/README.md) as they stand. The analyser is
  not formally proved: its evidence is simulation against a model and the match with SignalTap.
- Three results a judge can check: the GDS run, the protocol table, the board tests.

## 2. Why this design, and what we do differently (half a page)
- The goal: bring up and reverse engineer unknown hardware without a wrong program driving a pin it does not own.
- Compared with RP2040 PIO and TI PRU (the page suggests both): two engines with registers, an ALU with branches, a programmable CRC unit and a line
  coder; one shared program memory instead of small private ones; pins assigned by a pin manager. **[work]** state each difference with one example of
  what it enables, and its cost (area, speed). Do not claim anything about PIO or PRU without checking it in their documentation.

## 3. Architecture (1 page, one block diagram)
- Engines, shared 512 x 32 two-port SRAM with a window per engine (`REGION`), TX / RX FIFOs, pin manager (owner, remap, open drain, input select,
  HOLD, IRQ), logic analyser with its own SRAM, SPI management link with CRC-16 frames and retries that execute once.
- Design decisions with the data behind them: SRAM instead of flip-flops (area), shared instead of private memory, the timing work at the memory path.
- Evidence **[ready]**: [PROTOCOL_EMULATOR_ARCHITECTURE.md](PROTOCOL_EMULATOR_ARCHITECTURE.md), [SHARED_IMEM_PLAN.md](SHARED_IMEM_PLAN.md), the diagrams `diagram_*.mmd`.

## 4. Programming it: instruction set and toolchain (half a page)
- 31 opcodes; how cycle-exact timing works (every instruction's cost is fixed; delays are in the instruction); one short annotated program.
- Toolchain: Python assembler (`host/asm.py`), instruction-set model (`host/isa_model.py`), firmware generators `host/*_prog.py`, host library,
  shared-memory loader, logic-analyser capture to VCD, live board dashboard.
- Evidence **[ready]**: [../instructions.md](../instructions.md), [HOST_INTERFACE.md](HOST_INTERFACE.md). **[work]** a 10-minute "first protocol" walk-through that a judge can run in simulation.

## 5. Flexibility: protocols added by firmware only (1 page, the main criterion)
- **[ready]** 10BASE-T transmit (2026-11-12) and the packed UART receiver (2026-11-29) were added after the last change to the chip's logic (later RTL
  commits are a lint cleanup with an identical netlist, and comments). The programs for CAN, JTAG, Modbus, 1-Wire, WS2812, PS/2, SWD and USB arrived
  in commits that changed no RTL. Be exact: the chip was designed with some of these in mind (the CRC unit; the line coder for USB), and the
  Ethernet feasibility was studied before. Do not call them "unplanned".
- **[work]** One challenge test done in the open: choose a protocol the design never considered, after the RTL freeze; write it as firmware; record
  the hours, program size, what was hard and what the chip could not do.
- Also state what firmware cannot do here (speed limit per bit, FIFO and host-rate limits, no Ethernet receive).

## 6. Protocols and the evidence for each (1 table)
- Columns: protocol, role, speed, program size, simulation (independent peer model, planted bugs), FPGA (SignalTap / PC-checked), real device.
- Rules: "FPGA" only for what was judged on the board; partners inside the FPGA are not external devices; USB is a **device**, simulation only, never
  tried with a real host; 10BASE-T is **transmit only**, simulation only.
- Evidence **[ready]**: [../results/regression_summary.md](../results/regression_summary.md), [HARDWARE_TEST_PLAN.md](HARDWARE_TEST_PLAN.md). **[work]** real devices (an I2C memory or sensor, a 1-Wire sensor first); FPGA stages 3 and 4.

## 7. Verification (1.5 pages)
- Method: models and bus peers written from the specifications, not from the RTL; a failing test must be shown to fail (planted bugs).
- Random differential tests: RTL against the Python instruction-set model every clock, also with two engines on the shared memory.
- Formal **[ready]**: the pin-safety statement as a chain (engine release, pin manager, management link, chip-top wiring), proved on the submitted build's
  settings; shared-memory windows, FIFO and counters; 70 planted bugs in the proofs plus 5 in the wiring check. Show the table of what it does **not** say.
  Tell the story: a self-check on 2026-11-29 found three proofs built without the shared memory and one missing property; all were fixed, no RTL change.
  **[work]** run all proofs once on the frozen RTL after 2026-12-13. Details: [../formal/README.md](../formal/README.md).
- Simulation: full 40 MHz run 71 of 72 suites, the failure explained and only the affected tests rerun. **[ready]**
- Board: transmit tests judged on SignalTap, feature tests checked by the PC (say which is which); the chip's analyser matched SignalTap clock for clock. **[ready]**
- Gate level: the cocotb test on the netlist in the GitHub `gds` workflow. **[work]** take the numbers from the final run.
- **Bugs found, and how** (judges can learn from these): the duplicated TX byte after merging management frame v2 (duplex stress test); the UART
  receiver's host-speed limit (full regression at 40 MHz); the packed receiver's missed start bit (found by reviewing the code after its first tests
  passed, then covered by a one-clock sweep and a planted bug). **[work]** add the RTL mutation campaign (`host/rtl_mutate.py`, no results yet): killed,
  survived, and what survivors showed.
- Be open about test faults: most early board failures were in the test scripts.

## 8. Physical design (half a page, one layout picture)
- 8x4 tiles, two SRAM macros, 40 MHz signed off at the slow corner; the problems solved (macro power from Metal4, hold margins, critical path from the
  SRAM through the ALU).
- **[work]** numbers from the final `gds` run (slack per corner, cells, utilisation, DRC, LVS, antenna, precheck); judge and report the max-slew /
  max-capacitance warnings.

## 9. How AI was used (half a page)
- **[confirm]** The author's own account: which tools, for what (RTL, firmware, tests, scripts, documents, debugging), who made the design decisions,
  how the output was checked. The git history shows AI co-authored commits; this section must match it.
- Concrete lessons, both ways. From the 2026-11-28/29 sessions: AI wrote board tests, firmware and documents; it also reported a USB failure that its
  own time limit had caused, and shipped a trial receiver with a race that its first seven tests did not catch. What caught such errors: independent
  models, planted bugs, reading raw logs, and the author's decisions.

## 10. Limitations and what is next (quarter page)
- No silicon. No Ethernet receive. CAN without error frames. USB device only, not tried with a real host. UART receive needs a fast enough host (packed
  receiver: simulation only). The `MISC.trig_en` bit is connected to nothing. Only the I2C and SMBus masters have bus time limits.

## 11. Running it
- Three commands: unit tests, one protocol suite, the full run. Where the GDS and the reports are. **[work]** try these on a clean machine.
