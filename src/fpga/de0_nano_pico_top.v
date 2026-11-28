// DE0-Nano top for the whole chip as wired to the Raspberry Pi Pico bench (docs/HARDWARE_TEST_PLAN.md section 1.1).
// FPGA-only file: the chip (tt_um_protocol_emulator) is used unchanged. Build with SHARED_IMEM and LA, as the submitted chip.
//
//   clock      50 MHz oscillator -> PLL (pll40.v) -> 40 MHz chip clock, the submitted chip's clock
//   management SPI, GPIO-1 header JP2:  mgmt_sclk -> ui_in[0], mgmt_mosi -> ui_in[1], mgmt_cs_n -> ui_in[2], mgmt_miso <- uo_out[0]
//   pad[7:0]   protocol pads uio[7:0] on the 2x13 header (pin numbers in quartus/chip_pico/chip_pico.qsf)
//   irq        uo_out[1]
//   KEY0 = reset. The chip is also held in reset until the PLL has locked.
//   LED[0] = IRQ, LED[1] = 40 MHz heartbeat (about 1.2 Hz), LED[7:2] = debug view uo_out[7:2]
//   Memory: sram2p_fpga.v stands in for the SRAM macro (instruction memory and logic-analyser buffer).
//
// Test controls (host/hw_ctl.py, over JTAG: In-System Sources and Probes, instance "CTL"). All of them are 0 after programming, and then
// the chip sees exactly: ui_in[7:3] = 0 (HOLD is enabled after reset and must not float), its own pads, KEY0 as the only reset.
//   source [4:0]    value of ui_in[7:3] ([0] HOLD, [1] TRIG_IN, [4:2] debug select)
//          [9:5]    follow: bit k makes ui_in[3+k] copy pad[3+k], so that a program running on the chip can raise that input itself
//          [17:10]  stimulus enable, per pad: the FPGA drives the pad when the chip does not
//          [25:18]  stimulus value, per pad
//          [26]     chip reset
//          [27]     isolate: the chip's pad inputs are the stimulus value, not the pads (what the simulation testbench tb_host_bridge does)
//          [31:28]  join: bit k makes a virtual wire INSIDE the FPGA between pad k and pad k+4, as seen by the chip's inputs: both read
//                   low when either pin is driven low, else high (a wire with a pull-up; one push-pull driver on it also works).
//                   The physical pins are not changed. For tests where one engine talks to the other.
//          [35:32]  join_down: wire k has a pull-DOWN instead (high only when a pin drives it high): D+ of a USB-like pair at rest
//   probe  [31:0]   {uo_out, uio_out, uio_oe, pad}
module de0_nano_pico_top (
    input  wire       clk_50M,
    input  wire       key0_n,
    input  wire       mgmt_sclk,
    input  wire       mgmt_mosi,
    input  wire       mgmt_cs_n,
    output wire       mgmt_miso,
    inout  wire [7:0] pad,
    output wire       irq,
    output wire [7:0] led
);
    (* keep *) wire clk40;                       // kept by name: the SignalTap sample clock
    wire locked;
    pll40 u_pll (.clk_in(clk_50M), .clk_out(clk40), .locked(locked));

    wire [7:0] uio_out, uio_in;
    (* keep *) wire [7:0] uio_oe;                // the (* keep *) nets are probed by SignalTap (quartus/chip_pico/make_stp.py)
    (* keep *) wire [7:0] uo_out;
    (* keep *) wire [4:0] ui_hi;                 // the chip's ui_in[7:3]

    // ---- test controls ----
    wire [35:0] ctl;
`ifdef SIM_PLL
    assign ctl = 36'd0;
`else
    altsource_probe #(
        .sld_auto_instance_index ("YES"),
        .sld_instance_index      (0),
        .instance_id             ("CTL"),
        .probe_width             (32),
        .source_width            (36),
        .source_initial_value    ("0"),
        .enable_metastability    ("YES")
    ) u_ctl (
        .source     (ctl),
        .source_clk (clk40),
        .source_ena (1'b1),
        .probe      ({uo_out, uio_out, uio_oe, pad})
    );
`endif
    wire [4:0] ui_value  = ctl[4:0];
    wire [4:0] ui_follow = ctl[9:5];
    wire [7:0] stim_en   = ctl[17:10];
    wire [7:0] stim_val  = ctl[25:18];
    wire       ctl_reset = ctl[26];
    wire       isolate   = ctl[27];
    wire [3:0] join_en   = ctl[31:28];
    wire [3:0] join_down = ctl[35:32];

    assign ui_hi = (ui_follow & pad[7:3]) | (~ui_follow & ui_value);

    wire rst_n = key0_n & locked & ~ctl_reset;   // the chip synchronises the release itself

    wire [7:0] ui_in = {ui_hi, mgmt_cs_n, mgmt_mosi, mgmt_sclk};

    tt_um_protocol_emulator u_chip (
        .ui_in(ui_in), .uo_out(uo_out), .uio_in(uio_in), .uio_out(uio_out), .uio_oe(uio_oe),
        .ena(1'b1), .clk(clk40), .rst_n(rst_n));

    assign mgmt_miso = uo_out[0];
    assign irq       = uo_out[1];

    // virtual wires between pad k and pad k+4
    wire [7:0] pulls_low  = uio_oe & ~uio_out;
    wire [7:0] pulls_high = uio_oe & uio_out;
    wire [3:0] line       = (~join_down & ~(pulls_low[3:0] | pulls_low[7:4])) | (join_down & (pulls_high[3:0] | pulls_high[7:4]));
    wire [7:0] joined    = {join_en, join_en};

    assign uio_in = isolate ? stim_val : (joined & {line, line}) | (~joined & pad);

    genvar i;
    generate for (i = 0; i < 8; i = i + 1) begin : g_pad
        assign pad[i] = uio_oe[i] ? uio_out[i] : stim_en[i] ? stim_val[i] : 1'bz;
    end endgenerate

    // 1 MHz sample clock for the slow SignalTap build (quartus/chip_pico_slow): 16384 samples = 16 ms
    (* noprune *) reg clk_1m_reg;               // noprune: nothing in the design uses it, only SignalTap
    (* keep *) wire clk_1m = clk_1m_reg;
    (* noprune *) reg [4:0] div_1m;
    always @(posedge clk40)
        if (div_1m == 5'd19) begin
            div_1m <= 5'd0;
            clk_1m_reg <= ~clk_1m_reg;
        end else
            div_1m <= div_1m + 5'd1;

    reg [24:0] beat;
    always @(posedge clk40) beat <= beat + 1'b1;
    assign led = {uo_out[7:2], beat[24], uo_out[1]};
endmodule
