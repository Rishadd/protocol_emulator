# Protocol Emulator: submission write-up

## 1. Summary

A programmable protocol tool for Tiny Tapeout IHP CMOS5L (8x4 tiles, 40 MHz): two small processors ("engines") built for cycle-exact pin work, one
shared program memory, a pin manager that enforces which engine may drive which pin, and an on-chip logic analyser to record what happened on the
pins. UART, SPI, I2C and the other protocols are firmware, loaded over an SPI management port. The intended use is bringing up and reverse
engineering unfamiliar hardware.

Three results to check first:

1. **Layout:** the GitHub `gds` workflow on commit `9213df3` passed the layout build, Tiny Tapeout precheck and gate-level test
   ([run](https://github.com/Rishadd/protocol_emulator/actions/runs/46237682464)). Later commits change documents and formal-proof files, not the chip sources.
2. **Protocols:** the table in section 5, which separates simulation from FPGA evidence.
3. **Pin safety:** a formally checked statement, with its limits (section 6).

Nothing has been measured on silicon, and no external protocol device has been connected.

## 2. Design goal

When probing unknown hardware, a wrong program should not drive a pin it was not given. So pin ownership is hardware, not a firmware convention. The
page for this challenge suggests the RP2040 PIO and TI PRU as inspiration. The choices made here:

- **Registers, an ALU with conditional branches, a programmable CRC unit** (any width from 1 to 32 bits) and a line coder in each engine, so framing and
  checksums can run beside the bit timing. Cost: area and a longer critical path.
- **One shared 512-word program memory** with a window per engine, so one long program (10BASE-T transmit is longer than 256 words) can use more than half
  of it. Cost: a two-port SRAM and window-checking logic.
- **A pin manager** with ownership, remapping, open-drain mode, HOLD and violation reporting.
- **An on-chip logic analyser**, so the host can see pin activity without external equipment. Cost: a second SRAM macro.

## 3. Architecture

```mermaid
flowchart LR
    HOST([Host]) -- "SPI" --> MGMT["management link<br/>frames v1 and v2 (CRC-16)"]
    MGMT <--> IMEM["shared program memory<br/>512 x 32, 2-port"]
    IMEM --> E0[engine 0]
    IMEM --> E1[engine 1]
    MGMT <-- "RUN, FIFOs, status" --> E0
    MGMT <-- "RUN, FIFOs, status" --> E1
    E0 <--> PM[pin manager]
    E1 <--> PM
    MGMT <--> PM
    PM <--> PADS([chip pins])
    PADS -.-> LA["logic analyser<br/>16 channels, own SRAM"]
    MGMT <--> LA
```

- **Engines:** each has shift registers, TX and RX FIFOs (4 words each), eight 32-bit registers, flags, an ALU, a CRC unit, a line coder and a timestamp read.
- **Program memory:** an engine's first instruction, `REGION`, locks the window it may fetch from. A fetch outside it traps, and the host cannot write
  into a running engine's window. SRAM replaced flip-flop memory to save area.
- **Management link:** SPI mode 0. The 12-byte v2 frame adds CRC-16 and sequence numbers so that a retried command executes once.
- **Logic analyser:** records 16 channels into the second SRAM; an engine can trigger it. The host library exports VCD files for GTKWave.

Details: [architecture](PROTOCOL_EMULATOR_ARCHITECTURE.md), [shared memory](SHARED_IMEM_PLAN.md), [host interface](HOST_INTERFACE.md).

## 4. Instruction set and toolchain

There are 31 opcodes in 32-bit words (5-bit opcode, 27-bit operand). Timing is explicit: most instructions take one clock; `WAIT d`, `OUT1 d` and `IN1 d`
take exactly d+1 clocks; blocking instructions wait without side effects. Full reference: [instructions.md](../instructions.md).

A UART transmitter (8N1) at 115200 baud and 40 MHz (347 clocks per bit, D = 345):

```
0  CFG 0x00    ; output pin 0, LSB first
1  DIRO 0      ; drive TX
2  SETH 0      ; idle high
3  PULL        ; wait for a byte from the host
4  SETL 8      ; 8 data bits
5  SETLO 0     ; start bit
6  WAIT 345
7  OUT1 345    ; one data bit
8  DJNZ 7      ; repeat; 1 clock, so each bit is 347 clocks
9  SETH 0      ; stop bit
10 WAIT 345
11 JMP 3
```

In the shared memory, the loader links the image at its load address and adds `REGION` as its first instruction. The toolchain is a Python assembler
(`host/asm.py`), a cycle-exact instruction-set model (`host/isa_model.py`), one firmware generator per protocol (`host/*_prog.py`), a host library,
a shared-memory loader, logic-analyser capture and a live dashboard.

## 5. Protocols: all in firmware

"Simulation" means a self-checking suite passed. For FPGA results (DE0-Nano, whole chip at 40 MHz), **SignalTap** means judged from a capture of the
chip's pins; **PC-checked** means the PC checked replies, with the other side of the protocol inside the FPGA.

| Protocol | Simulation | FPGA |
|---|---|---|
| UART | yes | transmit: SignalTap, both engines; receive: PC-checked |
| SPI master, modes 0-3 | yes | MOSI: SignalTap, both engines; MISO data: PC-checked |
| SPI slave, 4 modes | yes | PC-checked |
| I2C master | yes | SignalTap, both engines (100 kHz, 400 kHz, 1 MHz as sampled) |
| I2C slave | yes | PC-checked |
| SMBus PEC | yes | SignalTap, both engines |
| Modbus RTU | yes | transmit: SignalTap; receive: PC-checked |
| JTAG | yes | SignalTap, both engines; TDO looped from TDI, PC-checked |
| SWD host | yes | SignalTap, both engines (small target program on the other engine) |
| WS2812 | yes | SignalTap, both engines |
| CAN 2.0A | yes | data PC-checked; transmit timing not judged on SignalTap |
| 1-Wire master | yes | not tested |
| PS/2 device | yes | not tested |
| 10BASE-T, **transmit only** | yes | not tested |
| USB low speed, **device only** | yes | protocol not tested (only the line coder, engine to engine); never tried with a USB host |

**Flexibility.** 10BASE-T transmit (2026-11-12) and a packed UART receiver (2026-11-29) were added after the last change to the chip's logic; later
RTL commits are a lint cleanup with an identical netlist, and comments. Programs for CAN, JTAG, Modbus, 1-Wire, WS2812, PS/2, SWD and USB arrived in
commits that changed no RTL. This is not a blind test: the design had some of these protocols in mind (the CRC unit; the line coder for USB), and
Ethernet feasibility had been studied before. No separate test with a protocol chosen after the design was finished has been done.

**What firmware cannot do here:** the clock limits the bit rate; sustained data rates are limited by the FIFOs and one management frame per word; SPI
slave and UART receive cannot pause their peer.

## 6. Verification

**Method.** Instruction-set models and bus peers are separate code, written from the specifications, not from the RTL. Tests are also run against planted
bugs ("mutants") to show that they can fail.

**Random differential testing.** Random programs run on the RTL and the Python model and are compared every clock, including two engines sharing the
memory (400 tests of 600 clocks on 2 engines, 0 mismatching tests).

**Simulation regression (2026-11-29, 40 MHz): 71 of 72 suites passed in one full run.** The failure was a full-duplex UART stress case. Part of it was a
test fault (a host delay scaled to the wrong clock). A real limit remained: with the standard receiver, the stressed host received wrong data, likely
because it emptied the 4-word RX FIFO too late. A packed receiver (3 bytes per word, no RTL change) passes the case. Only the affected tests were rerun,
so this is not a 72 of 72 run. [Record](../results/regression_summary.md).

**Formal (SymbiYosys): nine unbounded safety proofs and a structural check of the chip top.** Together they support this statement:

> In the RTL of the submitted build, a protocol pad `uio[7:0]` is driven only on behalf of a **running engine that owns it**, with the ownership,
> mapping and open-drain settings in the pin manager; those settings change only through a register write that follows a **complete, intact SPI
> frame**; a pad set to **open drain is never driven high**; HOLD releases every engine-driven pad. This holds for any SPI input, any program and any
> content of the instruction memory.

It is a chain of separate results; no one proof shows it all. It does **not** cover the gate-level netlist or silicon, external wiring or other bus
drivers, or whether the host assigned the right pad. The wiring check compares nets and is not a proof. The logic analyser, ALU, CRC unit, line coder,
shifters, instruction behaviour and reset synchroniser are **not** formally proved. Other proofs cover the shared-memory windows, FIFO and counters.

The proofs carry 70 planted bugs, plus 5 for the wiring check. On 2026-11-29 a self-check found that three proofs had been built without the shared
memory (one also without the analyser), and that no proof showed pin settings change only on a write. These were fixed without an RTL change; the four
affected or extended proofs passed and caught their 44 planted bugs, and the wiring check passed and caught its 5. The other five proofs, with 26
planted bugs, were not rerun that day; their last record is 2026-11-12. [Details](../formal/README.md).

**FPGA (DE0-Nano with a Raspberry Pi Pico 2 W as host, 2026-11-28).** Transmit tests judged on SignalTap or by the PC as labelled above: stage 1 19/19,
stage 2 136/136 (96 SignalTap, 40 PC-checked), slow and long transmissions 16/16 (1 MHz sampling, so data but not clock-exact timing), SignalTap spot
checks 10/10. All-feature tests, PC-checked: 264/264. In the spot checks the on-chip analyser and SignalTap saw the same changes at identical clock
distances. One older suite, `mgmt_v2_test`, passes 228 of 236 on the shared-memory chip, on the board and in simulation, because it loads programs
the old way. [Record](../results/hardware/2026-11-28_de0nano/README.md), [test plan](HARDWARE_TEST_PLAN.md).

**Gate level:** the cocotb test on the netlist passed (3 tests) in the `gds` workflow. It does not repeat the protocol suites.

**Mistakes the checks caught:** a duplicated TX byte after adding management frame v2 (duplex stress test); the UART host-speed limit (full regression
at 40 MHz); a missed start bit in the packed receiver (code review after its first tests had passed, then covered by a one-clock sweep and a planted
bug). Several failures during board bring-up were faults in the test scripts, not the chip. One problem is unexplained: damaged management frames in
the first board runs did not return in about 136,000 later frames.

## 7. Physical design

8x4 tiles with two `RM_IHPSG13_2P_512x32` SRAM macros. Work needed beyond the template included powering the macros from Metal4 (a matched power grid
and a custom bridge step), hold margins, and the critical path from the SRAM through the engine logic.

From the GitHub run on commit `9213df3`:

| Item | Result |
|---|---|
| Die area / utilisation | about 1.23 mm² / 65.3 % (standard cells: 53.8 %) |
| Standard cells (without fill) / flip-flops | 33,430 / 3,215 |
| Routing DRC errors, LVS errors, antenna violating nets | 0, 0, 0 |
| Tiny Tapeout precheck (including KLayout SG13CMOS5L DRC) | all 9 checks passed |
| Hold slack, worst of the three nominal corners | +0.25 ns (no violations) |
| Setup slack at the 17 ns constraint: fast / typical / slow | +4.98 / +2.29 / **-6.73 ns** |
| Max slew / max capacitance / max fanout violations (worst corner) | 74 / 40 / 229 |

**Reading the timing.** The flow is deliberately constrained to 17 ns, tighter than the 25 ns period of the 40 MHz target, because that gave faster
layouts. The negative slack is against 17 ns. Adding it gives about 23.7 ns for the slowest path at the slow corner (1.08 V, 125 °C), about 1.3 ns
inside 25 ns. This is derived from the reported slack: no separate timing analysis at 25 ns was run, and the input and output delay constraints scale
with the clock period.

**Not yet judged:** the max slew, capacitance and fanout violations above. The flow metrics also report 17,338 power-grid violations. The
configuration does not stop on these (`ERROR_ON_PDN_VIOLATIONS` is false) and their cause has not been analysed; zero LVS errors does not by itself
show that the power grid is adequate. IR drop was not analysed (`RUN_IRDROP_REPORT` is false). Magic DRC is disabled in this configuration.

## 8. How AI was used

AI assistance (Anthropic's Claude, in Claude Code) was used substantially. The git history records Claude co-author lines (Sonnet, Opus and Haiku
models) on more than 100 commits made up to 2026-11-29; later commits do not carry these lines, and their absence does not mean AI was not used. In the
2026-11-28 and 2026-11-29 sessions AI wrote board tests, firmware and documents, and this write-up was drafted with it.

AI output also failed in ways worth reporting: it reported a USB failure that its own test time limit had caused, and delivered a trial UART receiver
with a race that its first seven tests did not catch. What helped to catch errors: independent models, planted bugs, reading raw logs, and the author's
own decisions about what counts as evidence (for example, that protocol tests are judged from SignalTap captures, not from the chip's own status).

## 9. Limitations and next steps

- No silicon, no external protocol devices, no electrical measurements.
- 10BASE-T has no receive. USB is device only and has not met a real host. CAN has no error frames, resynchronisation or extended identifiers.
- The standard UART receiver needs a fast enough host; the packed receiver is tested in simulation only.
- The `MISC.trig_en` bit is connected to nothing. Only the I2C and SMBus masters have bus time limits.
- Results of the automatic RTL mutation campaign (`host/rtl_mutate.py`) are not available; the planted-bug results above are targeted campaigns.
- Open work: FPGA transmit tests for 1-Wire, PS/2, CAN and 10BASE-T; real devices; a rerun of all proofs on the final RTL; the layout items in section 7.

## 10. Running it

Needs Icarus Verilog 12.0 and Python 3.12 or later; the formal proofs also need SymbiYosys. These commands have not been tried on a clean machine.

```bash
bash run_tests.sh                    # RTL unit testbenches
PROTO_FCLK=40e6 python3 host/regress.py   # full simulation regression (over an hour)
python3 host/spi_test.py             # one protocol suite
bash formal/run_formal_linux.sh      # formal proofs
python3 formal/top_wiring.py         # chip-top wiring check
```

The layout files and reports are artifacts of the `gds` run linked in section 1.
