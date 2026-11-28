# Hardware record 2026-11-28: DE0-Nano + Raspberry Pi Pico 2 W

Board: Terasic DE0-Nano (EP4CE22F17C6), Quartus 20.1 Lite. Peer: Pico 2 W, MicroPython 1.29. Wiring: `docs/HARDWARE_TEST_PLAN.md` section 1.1.
Repository: `main` at 955ae4d plus the bring-up files of this day, not committed (`quartus/io_loop`, `quartus/spi_link`, `quartus/spi_multi`, `host/pico_*.py`, `host/hw_test_bridge.py`).

## Part 1: link tests (none of these designs contains the chip)

| Test | Cases | Result | Evidence |
|---|---|---|---|
| io_loop: 500 Hz, 1, 2, 4 kHz on the four wires, Pico drives | SignalTap, 1 us per sample | waveforms at the expected rates | seen in the user's screenshots and screen recording (not copied here) |
| io_loop: FPGA drives while KEY1 is held | Pico measures the period | 500.1 / 999.8 / 2000.0 / 4000.0 Hz, PASS | Pico output pasted by the user |
| spi_link: 1 byte per frame, 1 MHz | 150 transfers: 104 echo (KEY1 up), 46 fixed byte 0x3C (KEY1 held) | 0 errors | Pico output pasted by the user; SignalTap checked only with KEY1 released |
| spi_multi, Pico alone | 7, 12 and 1..32 byte frames; 100 kHz, 1 MHz, 2.4 MHz (2.5 MHz requested) | about 297,000 frames, 3.5 MB each way, 0 bad frames; shortest CS_N high time about 25 us | numbers recorded here |
| spi_multi, SignalTap | captures at 1 MHz and 2.4 MHz | bytes on the pins equal the FPGA's rx/tx registers in every complete frame | numbers recorded here |
| PC to Pico bridge to FPGA, 1 MHz | 49,142 checked frames (random 7, 12, 1..32 bytes, ChipHost v2 frame bytes, patterns, pause, port reopen) | 0 wrong replies; 12-byte round trip median 1.35 to 1.48 ms | numbers recorded here |
| bridge, bad input | line `F zz` | **bridge script stops (traceback)**; Ctrl-C, Ctrl-D recovers it | numbers recorded here |
| bridge, SignalTap | 2 x 8 captures | all 16 frames equal the PC's record, but **Quartus reported JTAG data integrity errors (12852) in both sets**: not a clean pass | numbers recorded here |

Not covered: 100 kHz frames on SignalTap (longer than the capture window), exactly 2.5 MHz.
The raw logs of these link tests, and the one-off designs, were removed on 2026-11-29 (git history, commit `8b01f7b`).

## Part 2: the whole chip (`quartus/chip_pico`), same day

Chip sources of `main` (identical `.v` files on `submit/8x4-la-40mhz`), `SHARED_IMEM` + `LA`, 40 MHz from the PLL. Details: `docs/HARDWARE_TEST_PLAN.md` 1.3.

| Test | Result | Evidence |
|---|---|---|
| Quartus fit and timing | 10,803 LE (48 %), 24,576 memory bits, timing met | `chip_pico.fit.summary`, `chip_pico.sta.summary` |
| `fpga_bringup.py --port COM7` | PASS (ID 0x50454D31, VERSION 0x201) | `chip_fpga_bringup.log` |
| `hw_test_chip.py --port COM7` seeds 1, 2, 3 | PASS, 52,558 frames, no damaged frame | `chip_hw_test_run*.log` |
| Random-data link soak, engines idle / running | 28,000 + 28,000 frames, no error | `chip_link_soak.log` |
| bridge after the bad-input fix | PASS, `F zz` answered with `E non-hex digit` | numbers recorded here |

**Failures seen before these runs (kept for the record, no log file saved of the first two):**
1. `hw_test_chip.py`, first board run: steps 1 to 3 passed, step 4 stopped with "the chip rejected an access (load_image c0)".
2. A logged rerun of step 4: every command result OK, error flag set during the writes of an image, one reply with a bad CRC; ERRCNT showed 2 CRC errors
   from before that run and no new one.
3. Three further reruns gave wrong engine results: old words left in the RX FIFO by the interrupted runs (a leftover 40 was then found and drained). This was a fault of the test, not of the chip.

The damaged frames of 1 and 2 did not return in about 136,000 later frames (20,000 NOP, 8,000 step-4, 56,000 soak, 52,558 test). **Cause unknown.**

## Part 3: SignalTap Stage 0 and the live dashboard

| Test | Result | Evidence |
|---|---|---|
| `hw_stage0.py`, SignalTap GUI closed | PASS: pin mapping and timing exact on 8 pins, wrong waveform rejected, 10 repeats, chip reply decoded from the wires, no JTAG integrity error | `stage0_run1.log` |
| `hw_stage0.py` with the dashboard running | PASS (the dashboard held still during the captures) | `stage0_run2_with_dashboard.log` |
| `hw_test_chip.py` on the build with SignalTap | PASS | `chip_hw_test_with_signaltap.log` |
| `hw_test_chip.py` while the dashboard reads in the gaps | PASS, no damaged frame; the dashboard's reads set no error flag; 20 of 20 test sessions could open the port | `chip_hw_test_with_dashboard.log` |

The JTAG integrity errors of the earlier bridge captures did not appear with the GUI closed. That fits the guess that the open GUI caused them, but it was not
tested by opening the GUI again. Captures (`.stp` with the waveform, openable in Quartus) stay in `quartus/chip_pico/logs/stap/` (local only).

## Part 4: Stage 1, transmit tests judged by SignalTap

`host/hw_stage1.py`: UART, Modbus RTU, WS2812, SPI master. 19 of 19 cases as expected (15 correct transmissions pass, 4 deliberately wrong ones rejected),
once group by group (`stage1_uart.log`, `stage1_modbus_ws.log`, `stage1_spi.log`) and again all together (`stage1_all.log`; 19 captures, no JTAG
integrity error, no damaged management frame). Scope, numbers and the Modbus silence finding: `docs/HARDWARE_TEST_PLAN.md` 1.4. Captures stay local.

## Part 5: all chip features, Stage 2, slow/long transmissions, SignalTap spot checks

| Run | Result line | Log |
|---|---|---|
| `hw_features.py` all sections (PC-checked) | 264 checks passed, 0 failed | `features_full.log` |
| `hw_stage2.py` full (Stage 2 + Stage 1 on both engines + both at once) | RESULT hw_stage2: PASS   (136 of 136 checks as expected; 96 judged on SignalTap, 40 PC-checked) | `stage2_full.log` |
| `hw_slow.py` (1 MHz capture image) | RESULT hw_slow: PASS   (16 of 16 as expected) | `slow_and_long.log` |
| `hw_spot.py` | RESULT hw_spot: PASS   (10 of 10 as expected) | `spot_checks.log` |
| existing suites on the board | see HARDWARE_TEST_PLAN.md 1.5 | `features_existing_*.log` |

Details, partners inside the FPGA, test faults found and fixed during bring-up, and what is not covered: `docs/HARDWARE_TEST_PLAN.md` 1.4 and 1.5.
Not committed. Full simulation regression (`regress.py`) not run after the FPGA-only changes.
