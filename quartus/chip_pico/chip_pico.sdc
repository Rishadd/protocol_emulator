# 50 MHz oscillator, 40 MHz chip clock from the PLL. SPI, pads and KEY0 are asynchronous to it (the chip synchronises them itself).
create_clock -name clk_50M -period 20.000 [get_ports clk_50M]
derive_pll_clocks
derive_clock_uncertainty
set_false_path -from [get_ports {key0_n mgmt_sclk mgmt_mosi mgmt_cs_n pad[*]}]
set_false_path -to   [get_ports {mgmt_miso irq pad[*] led[*]}]
