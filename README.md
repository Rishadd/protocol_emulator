# Protocol Emulator

A programmable, PIO-style protocol engine for a Tiny Tapeout CMOS5L ASIC (IHP 130 nm, 8x4 tiles): a small instruction set drives shift registers, FIFOs, eight
GPIO pins, a register file with an ALU, a programmable CRC unit and a USB-style line coder, so UART, SPI, I2C, SMBus, Modbus, 1-Wire, JTAG, CAN, USB low speed,
WS2812, PS/2 and SWD are firmware, not RTL.

## Status (2026-11-29)

The 8x4 tile die is approved, and the chip to submit is the 8x4 version with the logic analyser at 40 MHz (decided 2026-11-12; `main` is the version to submit). The whole chip runs on an FPGA board.
`main` carries the same `info.yaml` and `src/config.json` as that branch (40 MHz, analyser in).

| | |
|---|---|
| Chip | two identical engines (31 opcodes 0-30, opcode 31 is the trap word; 8 x 32-bit registers, ALU, CRC unit, line coder) fetching from **one shared 512-word x 32 2-port SRAM macro** (`imem_shared.v`), pin manager (ownership, remap, open-drain, input select, HOLD, IRQ, debug views), SPI management link (frame v1 and v2 with CRC-16), on-chip logic analyser (`-DLA`) |
| Protocols (firmware) | UART, SPI master + slave, I2C master + slave, SMBus PEC, Modbus RTU, 1-Wire, JTAG, CAN 2.0A, USB low speed (device), WS2812, PS/2, SWD, 10BASE-T transmit |
| FPGA hardware (2026-11-28) | DE0-Nano + Raspberry Pi Pico 2 W, whole chip with `SHARED_IMEM` and `LA` at 40 MHz. Transmit tests: stage 1 (UART, Modbus, WS2812, SPI master) 19/19; stage 2 (JTAG, SWD, I2C, SMBus, both engines) 136/136; slow and long transmissions 16/16; SignalTap spot checks 10/10. Chip features, checked by the PC: 264/264. No external protocol device was attached. Records: [results/hardware/](results/hardware/), [docs/HARDWARE_TEST_PLAN.md](docs/HARDWARE_TEST_PLAN.md) |
| Simulation | Full run at 40 MHz on 2026-11-29: **71 of 72 suites passed**; the failure (a UART stress case at the host-speed limit) is explained, a packed UART receiver was added for it, and only the affected tests were rerun ([results/regression_summary.md](results/regression_summary.md)). Open: `mgmt_v2_test` run on the shared-memory chip passes 228 of 236 checks (the suite loads programs the old per-engine way, [docs/HARDWARE_TEST_PLAN.md](docs/HARDWARE_TEST_PLAN.md) 1.5) |
| Formal | Nine SymbiYosys proofs on the submitted build's settings and a check of the chip-top wiring. Together: a protocol pad is driven only for a running engine that owns it, as set up by complete SPI frames, and an open-drain pad is never driven high. Limits and what is not proved: [formal/README.md](formal/README.md) |
| Open | transmit tests stages 3 and 4 (1-Wire, PS/2, CAN timing, 10BASE-T), USB device on the board, the cause of occasional damaged frames in the first board runs, silicon. List: [docs/TODO.md](docs/TODO.md) |

**Start here:** [docs/CODE_GUIDE.md](docs/CODE_GUIDE.md) explains the project from the PC to a pin. [docs/README.md](docs/README.md) lists the documents. The history is in [memory.md](memory.md).
User guide (draft, with figures): [docs/USER_GUIDE.md](docs/USER_GUIDE.md) and [docs/USER_GUIDE.html](docs/USER_GUIDE.html) (built by `python3 docs/build_user_guide.py`).

The repository was cleaned up on 2026-11-29: results and documents of earlier design phases were removed. Committed files remain in the git history. Some older documents still mention them.

## Repository map

| Path | Contents |
|---|---|
| `src/` | RTL. `tt_um_protocol_emulator.v` is the chip top; `engine_top.v` the engine (`control_unit`, `alu_unit`, `crc_unit`, `pc_reg`, `fifo`, `shift_reg`, `delay_counter`, `loop_counter`, `line_coder`, `pin_block`); `isa.vh` the opcode table; `imem_shared.v` the shared instruction memory (`instr_mem.v` is the older private-memory variant, used without `SHARED_IMEM`); `mgmt.v`, `spi_slave.v`, `pin_mgr.v`, `dbg_view.v` the management side; `la_block.v`, `la_unit.v` the optional logic analyser. Flow configuration: `config.json`, `pnr.sdc`, `pdn_cfg.tcl`. `src/fpga/` holds the DE0-Nano tops (`de0_nano_pico_top.v` = whole chip on the Pico bench), the block-RAM stand-in `sram2p_fpga.v` and the UART program images used by testbenches. |
| `tb/` | self-checking Icarus testbenches (one per block, engine, management link, `tb_proto.v` and `tb_chip_proto.v` protocol benches, shared-memory and logic-analyser benches), peer models `peer_*.v`, include files `tb_common.vh`, `spi_master.vh`, `shared_imem.vh`. |
| `host/` | Python. Assembler `asm.py`; models `isa_model.py`, `crc_model.py`, `line_model.py`, `la_model.py`, `can_model.py`, `bus_model.py`; firmware generators `*_prog.py` (one per protocol) and suites `*_test.py`; `regress.py` runs everything. Driving the chip: `chip_host.py` (`ChipHost`, `SimLink`), `shmem_host.py` (placing images in the shared memory), `serial_link.py` + `pico_bridge.py` (real hardware), `fpga_bringup.py`, `la_host.py` + `la_capture.py` (logic analyser, VCD for GTKWave). Mutation tools: `mutation.py`, `*_mutants.py`. |
| `test/` | cocotb tests for the Tiny Tapeout flow (RTL and gate level; built for the shared-memory chip, program at 0x0400). |
| `formal/` | SymbiYosys proofs: FIFO, engine, management, pin manager, shared-memory windows, region-go. |
| `librelane/`, `librelane_plugin_project/` | the layout flow scripts (tool install, run, precheck, pictures) and the custom flow steps (power-stripe bridge, module regions). |
| `macro/`, `sim/ihp_sram/` | the SRAM macro views and the manufacturer simulation models. |
| `quartus/` | DE0-Nano Quartus projects: `chip_pico` (the whole chip at 40 MHz on the Pico bench) and `chip_pico_slow` (the same with 1 MHz SignalTap sampling). |
| `docs/` | architecture, specifications, test plan, user guide (map in `docs/README.md`). |
| `results/` | the 2026-10-30 regression and the hardware records (index in `results/README.md`). |
| `instructions.md` | instruction set and firmware of every protocol. |
| `memory.md` | the project story in date order, decisions, tests, numbers, catalogue of files (written before the cleanup). |
| `info.yaml`, `LICENSE`, `.github/workflows/` | Tiny Tapeout project description, licence, CI (`test`, `gds`, `docs`, `fpga`). |

## Run

Needs Icarus Verilog (`iverilog` / `vvp`, 12.0) and Python 3.12 or later. Development moved from Windows/WSL to native Ubuntu on 2026-10-20.

```bash
bash run_tests.sh                              # 22 RTL unit testbenches (run_tests.ps1 is the Windows twin)
python3 host/regress.py                        # everything, phases A-F (over an hour)
python3 host/isa_diff_test.py                  # random programs: RTL against the Python model, coverage, engine mutants
python3 host/alu_test.py ; python3 host/crc_test.py
python3 host/spi_test.py                       # likewise i2c_test, i2c_slave_test, smbus_test, modbus_test, onewire_test, jtag_test, can_test, usb_test, ...
PROTO_CHIP=1 python3 host/can_test.py run      # the same suite on the full chip, host only through the management link
FW_ORG=192 python3 host/spi_test.py            # firmware relocated to another address (CAN, JTAG, 1-Wire do not fit at 192: use 64)
python3 host/fpga_bringup.py --sim             # first checks on the chip, in simulation (--port COM7 or /dev/ttyACM0 for the board)
python3 host/hw_test_chip.py --sim             # deeper chip checks, same script on the board
python3 host/link_monitor.py                   # live dashboard of the chip on the board (engines, pins, memory, frames)
python3 host/hw_stage0.py --port COM7          # checks that SignalTap captures of the chip pins can be trusted
python3 host/hw_features.py --port COM7        # every chip feature on the board (PC-checked)
python3 host/hw_stage2.py --port COM7          # transmit tests judged by SignalTap (JTAG, SWD, I2C, SMBus, stage 1 on both engines)
python3 host/la_capture.py --sim --demo --out capture.vcd   # logic analyser demo, open with GTKWave
cd test && make                                # cocotb test, as the GitHub `test` workflow runs it
bash formal/run_formal_linux.sh                # formal proofs
```

Physical flow: `bash librelane/flow_variant_linux.sh <tag> <variant>`, then `bash librelane/precheck_linux.sh <tag>`. The gate-level test runs in the GitHub `gds` workflow.

## Branches

`main` is the working state and the version to submit: chip RTL with the 40 MHz layout settings, host software, tests and the FPGA bring-up.
`submit/bench-merge` has the same build settings and has passed the GitHub layout, precheck and gate-level test; it stays until `main` has passed them too.
The older experiment and candidate branches were deleted on 2026-11-29. Documents that name them describe the history.
