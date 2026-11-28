// SPI link check, DE0-Nano (SPI slave) <-> Raspberry Pi Pico (SPI master). Preliminary, no chip logic.
// SPI mode 0, MSB first, one byte per CS_N frame.
//
//   spi_miso  GP16 purple  PIN_L15 (JP2 pin 24)   FPGA -> Pico
//   spi_cs_n  GP17 orange  PIN_P16 (JP2 pin 26)   Pico -> FPGA
//   spi_sck   GP18 red     PIN_N16 (JP2 pin 28)   Pico -> FPGA
//   spi_mosi  GP19 white   PIN_K16 (JP2 pin 22)   Pico -> FPGA
//
// KEY1 is read once at the start of each frame and selects the byte the FPGA sends back:
//   KEY1 released : echo of the byte received in the previous frame. This checks Pico -> FPGA.
//   KEY1 held     : the fixed byte FPGA_BYTE.                      This checks FPGA -> Pico.
// Every received byte is stored and shown on the eight LEDs.
//
// SCK, CS_N and MOSI are sampled with the 50 MHz clock. MISO changes 3 to 4 clocks (60 to 80 ns) after an
// SCK falling edge, so this design is meant for SCK up to a few MHz (the test uses 1 MHz).
module spi_link_top #(
    parameter [7:0] FPGA_BYTE = 8'h3C
)(
    input  wire       clk_50M,   // PIN_R8
    input  wire       key0_n,    // PIN_J15, KEY0, reset, active low
    input  wire       key1_n,    // PIN_E1,  KEY1, active low
    input  wire       spi_cs_n,
    input  wire       spi_sck,
    input  wire       spi_mosi,
    output wire       spi_miso,
    output wire [7:0] led
);
    // ---- reset: async assert, sync release ----
    reg [1:0] rs;
    always @(posedge clk_50M or negedge key0_n)
        if (!key0_n) rs <= 2'b00;
        else         rs <= {rs[0], 1'b1};
    wire rst_n = rs[1];

    // ---- synchronisers; the third stage is only used for edge detection ----
    reg [2:0] cs_s, sck_s;
    reg [1:0] mosi_s, key_s;
    always @(posedge clk_50M or negedge rst_n)
        if (!rst_n) begin
            cs_s   <= 3'b111;
            sck_s  <= 3'b000;
            mosi_s <= 2'b00;
            key_s  <= 2'b11;
        end else begin
            cs_s   <= {cs_s[1:0], spi_cs_n};
            sck_s  <= {sck_s[1:0], spi_sck};
            mosi_s <= {mosi_s[0], spi_mosi};
            key_s  <= {key_s[0], key1_n};
        end

    wire cs_active = ~cs_s[1];
    wire cs_fall   =  cs_s[2]  & ~cs_s[1];
    wire sck_rise  = ~sck_s[2] &  sck_s[1];
    wire sck_fall  =  sck_s[2] & ~sck_s[1];

    // ---- slave: sample MOSI on SCK rising, change MISO on SCK falling ----
    (* noprune *) reg [7:0] tx_byte;    // the reply chosen for this frame (kept for SignalTap)
    (* noprune *) reg [7:0] rx_byte;    // last complete byte received
    reg [7:0] tx_shift, rx_shift;
    reg [3:0] nbits;                    // 0..8, stops at 8: extra clocks in a frame are ignored

    wire [7:0] reply = key_s[1] ? rx_byte : FPGA_BYTE;

    always @(posedge clk_50M or negedge rst_n)
        if (!rst_n) begin
            tx_byte  <= 8'h00;
            rx_byte  <= 8'h00;
            tx_shift <= 8'h00;
            rx_shift <= 8'h00;
            nbits    <= 4'd0;
        end else if (cs_fall) begin
            tx_byte  <= reply;
            tx_shift <= reply;
            nbits    <= 4'd0;
        end else if (cs_active) begin
            if (sck_rise && nbits != 4'd8) begin
                rx_shift <= {rx_shift[6:0], mosi_s[1]};
                nbits    <= nbits + 4'd1;
                if (nbits == 4'd7)
                    rx_byte <= {rx_shift[6:0], mosi_s[1]};
            end
            if (sck_fall)
                tx_shift <= {tx_shift[6:0], 1'b0};
        end

    // MISO is driven only inside a frame
    assign spi_miso = cs_active ? tx_shift[7] : 1'bz;

    assign led = rx_byte;
endmodule
