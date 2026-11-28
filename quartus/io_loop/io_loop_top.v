// IO loop check for the DE0-Nano <-> Raspberry Pi Pico wiring (preliminary, no chip logic).
//
// Four wires between the Pico and the FPGA header (GPIO-1, JP2):
//   io[0] = GP16 purple  -> PIN_L15 (header pin 24, GPIO_119)
//   io[1] = GP17 orange  -> PIN_P16 (header pin 26, GPIO_121)
//   io[2] = GP18 red     -> PIN_N16 (header pin 28, GPIO_123)
//   io[3] = GP19 white   -> PIN_K16 (header pin 22, GPIO_117)
//
// Phase A (KEY1 released): the Pico drives the four wires; the FPGA only reads them.
//   The FPGA input samples are in in_s2 (after a two-flop synchroniser).
// Phase B (KEY1 held low): the FPGA drives the four wires with square waves; the Pico counts edges.
//   The FPGA outputs are in sig[3:0].
//
// Square waves (both sides use the same frequencies): io[0] 500 Hz, io[1] 1 kHz, io[2] 2 kHz, io[3] 4 kHz.
// SignalTap samples on clk_1M (50 MHz / 50), so 8192 samples cover about 8 ms.
module io_loop_top (
    input  wire       clk_50M,   // PIN_R8
    input  wire       key0_n,    // PIN_J15, KEY0, reset, active low
    input  wire       key1_n,    // PIN_E1,  KEY1, hold low = FPGA drives the four wires
    inout  wire [3:0] io,        // see the pin map above
    output wire [7:0] led
);
    // ---- reset: async assert, sync release ----
    reg [1:0] rs;
    always @(posedge clk_50M or negedge key0_n)
        if (!key0_n) rs <= 2'b00;
        else         rs <= {rs[0], 1'b1};
    wire rst_n = rs[1];

    // ---- four square waves from the 50 MHz clock ----
    // HALF = half period in clocks: f = 50e6 / (2 * HALF)
    wire [3:0] sig;
    genvar g;
    generate
        for (g = 0; g < 4; g = g + 1) begin : gen_sq
            localparam [15:0] HALF = (g == 0) ? 16'd50000 :     // 500 Hz
                                     (g == 1) ? 16'd25000 :     // 1 kHz
                                     (g == 2) ? 16'd12500 :     // 2 kHz
                                                16'd6250;       // 4 kHz
            reg [15:0] cnt;
            reg        q;
            always @(posedge clk_50M or negedge rst_n)
                if (!rst_n) begin
                    cnt <= 16'd0;
                    q   <= 1'b0;
                end else if (cnt == HALF - 16'd1) begin
                    cnt <= 16'd0;
                    q   <= ~q;
                end else
                    cnt <= cnt + 16'd1;
            assign sig[g] = q;
        end
    endgenerate

    // ---- drive or read the four wires ----
    wire drive = ~key1_n;
    genvar h;
    generate
        for (h = 0; h < 4; h = h + 1) begin : gen_io
            assign io[h] = drive ? sig[h] : 1'bz;
        end
    endgenerate

    // ---- input synchroniser (what the FPGA sees on the wires) ----
    reg [3:0] in_s1, in_s2;
    always @(posedge clk_50M) begin
        in_s1 <= io;
        in_s2 <= in_s1;
    end

    // ---- 1 MHz sample clock for SignalTap ----
    reg [5:0] div;
    reg       clk_1M;
    always @(posedge clk_50M or negedge rst_n)
        if (!rst_n) begin
            div    <= 6'd0;
            clk_1M <= 1'b0;
        end else if (div == 6'd24) begin
            div    <= 6'd0;
            clk_1M <= ~clk_1M;
        end else
            div <= div + 6'd1;

    // ---- LEDs: drive flag, reset, and the input bits seen by the FPGA ----
    assign led[0]   = drive;
    assign led[1]   = rst_n;
    assign led[2]   = in_s2[0];
    assign led[3]   = in_s2[1];
    assign led[4]   = in_s2[2];
    assign led[5]   = in_s2[3];
    assign led[6]   = clk_1M;   // keeps clk_1M in the netlist so SignalTap can use it as the sample clock
    assign led[7]   = 1'b0;
endmodule
