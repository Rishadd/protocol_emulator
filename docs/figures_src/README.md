# Figure sources

Python scripts that generate the SVG figures of the user manual (`docs/images/fig_p_*.svg` and `fig_frame_v2_bytes.svg`). `svgkit.py` is a tiny drawing helper; `make_figs_a.py` (UART, SPI, I2C, SMBus, Modbus, 1-Wire) and `make_figs_b.py` (JTAG, SWD, CAN, USB, WS2812, PS/2, 10BASE-T) draw the protocol illustrations; `make_fig_v2.py` draws the management frame v2 byte layout. Regenerate with `python docs/figures_src/make_figs_a.py` (and the others); no packages are needed.
