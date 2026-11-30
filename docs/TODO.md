# To-do (updated 2026-11-29)

Dates (own targets): RTL freeze **2026-12-13**, chip ready **2026-12-30**, challenge deadline **2027-01-18**.
Chip to submit (decided 2026-11-12): **8x4 with the logic analyser at 40 MHz** (`main` since 2026-11-29). The 8x4 die was approved on 2026-11-11; 6x4 is not pursued.

## Hardware (state: [HARDWARE_TEST_PLAN.md](HARDWARE_TEST_PLAN.md))
- [ ] Find the cause of the damaged frames seen in the first chip runs (section 1.3)
- [ ] Decide: `ChipHost.check_err()` should not call a recovered, damaged frame a rejected access
- [ ] Decide: Modbus silence above 19200 baud (firmware keeps 4 characters; the specification recommends 1.75 ms)
- [ ] SignalTap transmit tests, stages 3 and 4 (1-Wire, PS/2, CAN, 10BASE-T)
- [ ] USB device on the board (needs a USB host: parts or host firmware); TRIG_IN as analyser trigger
- [ ] Check the FPGA header pin positions of the protocol pads before wiring anything
- [ ] Later: transmit + receive loopback on the FPGA; real external peers (section 3)
- [x] 2026-11-28: bench and link tests; whole chip on the DE0-Nano; SignalTap stages 0, 1 and 2; slow / long transmissions; spot checks; every chip feature PC-checked

## Simulation and verification
- [x] 2026-11-29: formal coverage fixed: `mgmt`, `engine`, `pc_reg` built as the submitted chip, new properties (pin settings change only on a write; START, analyser and read-back rules), chip-top wiring check; no RTL change ([../formal/README.md](../formal/README.md))
- [ ] After the RTL freeze: run all proofs, `top_wiring.py` and all planted bugs once
- [x] 2026-11-30: write-up drafted from the evidence ([WRITEUP.md](WRITEUP.md))
- [ ] Write-up: author to check it, above all the AI-use section
- [ ] Layout: judge the 17,338 reported power-grid violations; run timing analysis at 25 ns
- [ ] Update `Challenge_general_instructions.md` to the rules page of 2026-11-09
- [x] 2026-11-29: full run at 40 MHz, 71 of 72 suites; UART host-speed limit documented, packed receiver added, affected tests rerun ([../results/regression_summary.md](../results/regression_summary.md))
- [ ] Packed UART receiver: not yet tried with 12-byte management frames or on the FPGA
- [ ] `mgmt_v2_test` on the shared-memory chip: 8 checks fail because the suite loads programs the old per-engine way (HARDWARE_TEST_PLAN.md 1.5)
- [ ] Results of the automatic RTL mutation campaign (`host/rtl_mutate.py`)
- [ ] MISC trig_en is connected to nothing in the RTL: decide what to do

## Submission and physical design
- [x] 2026-11-29: GitHub `gds` with the submission settings passed on `submit/bench-merge` e3d4353 (layout, precheck, gate-level test). On `submit/8x4-la-40mhz` 6db1272 those three passed too; only the web viewer step failed
- [x] 2026-11-30: `main` 9213df3 passed on GitHub; branch `submit/bench-merge` deleted
- [x] 2026-11-30: `main` pushed; layout files and precheck reports of 9213df3 downloaded
- [ ] Read the GitHub results of the latest push; save the layout files of the final run
- [ ] Judge the max-slew / max-cap violations seen in the layout runs
- [x] 2026-11-29: `info.yaml` and `src/config.json` on `main` are now the submission settings (40 MHz, logic analyser); the `.v` sources differ from the branch in comments only

## Repository (after the 2026-11-29 cleanup)
- [x] 2026-11-29: old WSL scripts, analysis tools and the old `librelane/config.json` removed
- [x] 2026-11-29: old UART FPGA demos, one-off link tests and early synthesis experiments removed (git history)

## Not built (optional)
- [ ] Logic analyser phases 4 to 6: engine debug, protocol sniffers, formal and chip-level mutants ([DEBUG_LA_PLAN.md](DEBUG_LA_PLAN.md))
- [ ] 10BASE-T receive; USB device demo on a PC

## User guide
- [ ] Bring it up to date with the hardware results (on hold until the project owner asks)

## Done earlier (details in [../memory.md](../memory.md))
Shared 512-word memory and its software and proofs; management frame v2; logic analyser phases 1 to 3 with `la_capture.py`; 10BASE-T transmit; nine formal proofs; RTL lint cleanup;
40 MHz harness; repository made public.
