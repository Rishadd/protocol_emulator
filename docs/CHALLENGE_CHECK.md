# Challenge check against the rules (state of 2026-11-29)

Checked against [../Challenge_general_instructions.md](../Challenge_general_instructions.md) (a copy of the rules page; it still names 6x4 tiles, and the 8x4 template was approved on 2026-11-11).
Status words: **met**, **partly**, **not yet**. Nothing has been measured on silicon.

## 1. Rules

| Rule | Status | Where we stand |
|---|---|---|
| IHP 130 nm CMOS5L through Tiny Tapeout, RTL to GDS from the CMOS5L Verilog template | **met** | template layout (`info.yaml`, `src/config.json`, `test/`, `.github/`). On GitHub, the `gds` workflow of `main` commit e42f538 passed its gds, precheck, gl_test and viewer jobs. With the submission settings (40 MHz, logic analyser), `submit/bench-merge` commit e3d4353 passed gds, precheck, gl_test and viewer on 2026-11-29. `main` now has the same settings and build inputs (its chip sources differ from that commit in comments only) but has not run on GitHub yet |
| Tile size | **met** | 8x4 (approved 2026-11-11), set in `info.yaml` |
| SRAM may be used for instruction memory | **met** | one shared IHP 2-port 512x32 macro, and a second one as the logic-analyser buffer |
| Run synthesis early, then place and route and check timing | **met** | done repeatedly. The submission recipe (`src/config.json`) targets 40 MHz |
| Open source | **met** | Apache-2.0 `LICENSE`; the GitHub repository is public |
| Deadline 2027-01-18 | on track | the project's own targets: RTL freeze 2026-12-13, chip ready 2026-12-30 |

## 2. Technical asks

| Ask | Status | Evidence |
|---|---|---|
| Programmable emulator, not fixed protocol blocks; new protocols after fabrication | **met** | 31-opcode engines with registers, ALU, CRC unit and line coder; all protocols are firmware loaded over the management link |
| Start with UART, SPI, I2C | **met** (simulation and FPGA) | UART, SPI and I2C master transmit judged on SignalTap on the DE0-Nano; UART receive, SPI slave and I2C slave PC-checked with the partner inside the FPGA. No external device yet |
| Stretch: low-speed USB, 10 Mbit Ethernet | **partly** | USB low-speed device enumerates in simulation (not on hardware). 10BASE-T transmit built and simulated (`host/eth_test.py`, not on hardware); no receive |
| Others: JTAG, SWD, PS/2, CAN | **met** in simulation, **partly** on FPGA | JTAG and SWD judged on SignalTap, CAN PC-checked, PS/2 not yet on hardware. Also SMBus PEC, Modbus RTU, WS2812 (on the FPGA) and 1-Wire (simulation only). CAN has no error frames |
| FPGA testing | **partly** | the whole chip runs on a DE0-Nano at 40 MHz (2026-11-28); every chip feature PC-checked (264 checks). Open: transmit stages 3 and 4, real external peers ([HARDWARE_TEST_PLAN.md](HARDWARE_TEST_PLAN.md)) |
| Verification techniques (formal, constrained random, mutation) | **met** | independent models and peers written from the specifications; random differential tests of the RTL against the Python model; planted-bug (mutant) campaigns; nine SymbiYosys proofs on the submitted build's settings plus a check of the chip-top wiring, together giving a pin-safety statement with stated limits ([../formal/README.md](../formal/README.md)). Full run at 40 MHz on 2026-11-29: 71 of 72 suites, the failure explained and the affected tests rerun ([../results/regression_summary.md](../results/regression_summary.md)) |
| "Show us anything else your architecture makes possible" | **partly** | two protocols at once through one host link; pin ownership with violation reporting; shared program memory with per-engine windows; on-chip logic analyser; any CRC |

## 3. Known limits (found by testing)

- UART RX: no parity; glitches shorter than half a bit are rejected, a low stop bit or a break is reported with an event word; RX baud tolerance about -4.5 % to +5 %.
- UART RX, standard receiver: the host must start emptying the 4-word RX FIFO within about 4 byte times, or bytes are lost or come out wrong (reached at
  40 MHz and 115200 baud by a stressed full-duplex host). The packed receiver (3 bytes per word, simulation only so far) passes that case ([../instructions.md](../instructions.md) 2b).
- CAN: no error frames, no resynchronisation (the receiver tolerates about +-0.3 % clock error), no extended identifiers.
- SPI slave and UART RX cannot pause their peer; sustained rates are bounded by the management link (one frame per word).
- Only the I2C and SMBus masters have bus time limits; other firmware waits until the host toggles RUN.
- Firmware tables count clocks: regenerate the programs for the clock in use ([CLOCK_SPEED_EFFECTS.md](CLOCK_SPEED_EFFECTS.md)).
- Modbus: the firmware keeps 4 characters of silence at every baud rate (the specification recommends fixed times above 19200 baud).
- The MISC trigger-enable bit is connected to nothing in the RTL.

## 4. Open items

[TODO.md](TODO.md).
