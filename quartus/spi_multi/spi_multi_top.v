// Multi-byte SPI link check, DE0-Nano (SPI slave) <-> Raspberry Pi Pico (SPI master). Preliminary, no chip logic.
// SPI mode 0, MSB first, any number of bytes (1..32) while CS_N is low.
//
//   spi_miso  GP16 purple  PIN_L15 (JP2 pin 24)   FPGA -> Pico
//   spi_cs_n  GP17 orange  PIN_P16 (JP2 pin 26)   Pico -> FPGA
//   spi_sck   GP18 red     PIN_N16 (JP2 pin 28)   Pico -> FPGA
//   spi_mosi  GP19 white   PIN_K16 (JP2 pin 22)   Pico -> FPGA
//
// Reply rule: byte i of a frame is answered with byte i of the PREVIOUS frame, or 0x00 if the previous frame
// had no byte i. One 32-byte buffer is enough: position i is read before the new byte i is written over it.
//
// LEDs: led[5:0] = number of bytes in the last frame, led[6] = 0, led[7] = sticky "bad frame"
// (CS_N rose in the middle of a byte, or a frame had more than 32 bytes). KEY0 clears everything.
//
// SCK, CS_N and MOSI are sampled with the 50 MHz clock. MISO changes 3 to 4 clocks (60 to 80 ns) after an
// SCK falling edge, so an SCK half period must be well above 100 ns (the test goes up to 2.5 MHz).
module spi_multi_top (
    input  wire       clk_50M,   // PIN_R8
    input  wire       key0_n,    // PIN_J15, KEY0, reset, active low
    input  wire       spi_cs_n,
    input  wire       spi_sck,
    input  wire       spi_mosi,
    output wire       spi_miso,
    output wire [7:0] led
);
    localparam [5:0] MAXLEN = 6'd32;

    // ---- reset: async assert, sync release ----
    reg [1:0] rs;
    always @(posedge clk_50M or negedge key0_n)
        if (!key0_n) rs <= 2'b00;
        else         rs <= {rs[0], 1'b1};
    wire rst_n = rs[1];

    // ---- synchronisers; the third stage is only used for edge detection ----
    reg [2:0] cs_s, sck_s;
    reg [1:0] mosi_s;
    always @(posedge clk_50M or negedge rst_n)
        if (!rst_n) begin
            cs_s   <= 3'b111;
            sck_s  <= 3'b000;
            mosi_s <= 2'b00;
        end else begin
            cs_s   <= {cs_s[1:0], spi_cs_n};
            sck_s  <= {sck_s[1:0], spi_sck};
            mosi_s <= {mosi_s[0], spi_mosi};
        end

    wire cs_active = ~cs_s[1];
    wire cs_fall   =  cs_s[2]  & ~cs_s[1];
    wire cs_rise   = ~cs_s[2]  &  cs_s[1];
    wire sck_rise  = ~sck_s[2] &  sck_s[1];
    wire sck_fall  =  sck_s[2] & ~sck_s[1];

    // ---- frame buffer and shifters (the noprune registers are kept for SignalTap) ----
    reg [7:0] frame_mem [0:31];
    (* noprune *) reg [7:0] tx_byte;    // reply byte of the current byte position
    (* noprune *) reg [7:0] rx_byte;    // last complete byte received
    (* noprune *) reg [5:0] byte_idx;   // complete bytes in the current frame (stops at 32)
    (* noprune *) reg [5:0] last_len;   // length of the previous frame
    (* noprune *) reg       frame_bad;  // sticky
    reg [7:0] tx_shift, rx_shift;
    reg [2:0] nbits;                    // bits of the current byte received

    wire [7:0] rx_full     = {rx_shift[6:0], mosi_s[1]};
    wire       byte_done   = cs_active & ~cs_fall & sck_rise & (nbits == 3'd7);
    wire [7:0] first_reply = (last_len != 6'd0)    ? frame_mem[0]             : 8'h00;
    wire [7:0] next_reply  = (byte_idx < last_len) ? frame_mem[byte_idx[4:0]] : 8'h00;

    always @(posedge clk_50M)
        if (byte_done && byte_idx != MAXLEN)
            frame_mem[byte_idx[4:0]] <= rx_full;

    always @(posedge clk_50M or negedge rst_n)
        if (!rst_n) begin
            tx_byte   <= 8'h00;
            rx_byte   <= 8'h00;
            tx_shift  <= 8'h00;
            rx_shift  <= 8'h00;
            nbits     <= 3'd0;
            byte_idx  <= 6'd0;
            last_len  <= 6'd0;
            frame_bad <= 1'b0;
        end else if (cs_fall) begin
            tx_byte  <= first_reply;
            tx_shift <= first_reply;
            nbits    <= 3'd0;
            byte_idx <= 6'd0;
        end else if (cs_rise) begin
            last_len <= byte_idx;
            if (nbits != 3'd0)
                frame_bad <= 1'b1;
        end else if (cs_active) begin
            if (sck_rise) begin                 // sample MOSI
                rx_shift <= rx_full;
                nbits    <= nbits + 3'd1;       // wraps to 0 after the eighth bit
                if (nbits == 3'd7) begin
                    rx_byte <= rx_full;
                    if (byte_idx != MAXLEN) byte_idx  <= byte_idx + 6'd1;
                    else                    frame_bad <= 1'b1;
                end
            end
            if (sck_fall) begin                 // change MISO
                if (nbits == 3'd0) begin        // a byte has just ended: load the next reply byte
                    tx_byte  <= next_reply;
                    tx_shift <= next_reply;
                end else
                    tx_shift <= {tx_shift[6:0], 1'b0};
            end
        end

    // MISO is driven only inside a frame
    assign spi_miso = cs_active ? tx_shift[7] : 1'bz;

    assign led = {frame_bad, 1'b0, last_len};
endmodule
