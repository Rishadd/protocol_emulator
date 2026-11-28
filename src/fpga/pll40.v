// 50 MHz -> 40 MHz for the DE0-Nano (Cyclone IV E PLL). With SIM_PLL defined (simulation) the input clock is passed through,
// so a testbench feeds 40 MHz directly.
`ifdef SIM_PLL
module pll40 (
    input  wire clk_in,
    output wire clk_out,
    output reg  locked
);
    assign clk_out = clk_in;
    initial begin
        locked = 1'b0;
        #200 locked = 1'b1;
    end
endmodule
`else
module pll40 (
    input  wire clk_in,
    output wire clk_out,
    output wire locked
);
    wire [4:0] clk;
    altpll #(
        .intended_device_family ("Cyclone IV E"),
        .lpm_type               ("altpll"),
        .pll_type               ("AUTO"),
        .operation_mode         ("NORMAL"),
        .compensate_clock       ("CLK0"),
        .inclk0_input_frequency (20000),        // ps: 50 MHz
        .clk0_multiply_by       (4),
        .clk0_divide_by         (5),            // 50 * 4 / 5 = 40 MHz
        .clk0_duty_cycle        (50),
        .clk0_phase_shift       ("0"),
        .width_clock            (5)
    ) u_altpll (
        .inclk  ({1'b0, clk_in}),
        .clk    (clk),
        .locked (locked),
        .areset (1'b0)
    );
    assign clk_out = clk[0];
endmodule
`endif
