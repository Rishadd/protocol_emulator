# Documentation map

Read in this order if you are new to the project.

| Read | File | What it is |
|---|---|---|
| 0 | [CODE_GUIDE.md](CODE_GUIDE.md) | **start here**: how the project works, file by file, from the PC to a pin |
| 1 | [../README.md](../README.md) | what the chip is, current status, repository map, how to run the tests |
| 2 | [PROTOCOL_EMULATOR_ARCHITECTURE.md](PROTOCOL_EMULATOR_ARCHITECTURE.md) | architecture: engines, FIFOs, pin manager, management link |
| 3 | [../instructions.md](../instructions.md) | the instruction set and the firmware of the protocols (`src/isa.vh` is authoritative for opcodes) |
| 4 | [HOST_INTERFACE.md](HOST_INTERFACE.md) | every host-chip exchange: SPI frame, STATUS, address map, flow control |
| 5 | [HARDWARE_TEST_PLAN.md](HARDWARE_TEST_PLAN.md) | test plan from FPGA to silicon, bench wiring and the state of hardware bring-up; records in `../results/hardware/` |
| 6 | [TODO.md](TODO.md) | open items |
| - | [WRITEUP.md](WRITEUP.md) | the challenge submission write-up (outline) |
| 7 | [USER_GUIDE.md](USER_GUIDE.md) | user guide draft (HTML: [USER_GUIDE.html](USER_GUIDE.html)) |

## Design and specifications

| File | Topic |
|---|---|
| [SHARED_IMEM_PLAN.md](SHARED_IMEM_PLAN.md) | the shared 512-word instruction memory |
| [LINE_CODER.md](LINE_CODER.md) | the `LINE` opcode: transmitter, receiver, status word, verification |
| [USB_LS_PLAN.md](USB_LS_PLAN.md) | USB low-speed device: firmware, host software, verification |
| [DEBUG_LA_PLAN.md](DEBUG_LA_PLAN.md) | logic analyser design |
| [CLOCK_SPEED_EFFECTS.md](CLOCK_SPEED_EFFECTS.md) | what changes with a clock below 50 MHz |
| [CHALLENGE_CHECK.md](CHALLENGE_CHECK.md) | the challenge rules against what existed when it was written |

## Other

| File | Topic |
|---|---|
| [info.md](info.md) | datasheet text for the Tiny Tapeout project page |
| [diagram_full_chip.mmd](diagram_full_chip.mmd), [diagram_core_internal.mmd](diagram_core_internal.mmd) | Mermaid block diagrams |

Plans and results of earlier phases were removed on 2026-11-29; they remain in the git history. Some documents above still link to them.
