// Formal properties of src/loop_counter.v (SymbiYosys, formal/loop_counter.sby): the DJNZ counter loads, decrements only on `dec`,
// never goes below 0 (saturates) and holds otherwise. Width 4 (same control logic as the 16-bit instance).
module loop_counter_props (
    input wire       clk,
    input wire       load,
    input wire [3:0] load_value,
    input wire       dec
);
    reg init = 1'b1;
    always @(posedge clk) init <= 1'b0;
    wire rst_n = !init;
    wire [3:0] count;
    loop_counter #(.WIDTH(4)) dut (.clk(clk), .rst_n(rst_n), .load(load), .load_value(load_value), .dec(dec), .count(count));

    reg past_valid = 1'b0;
    reg p_load, p_dec;
    reg [3:0] p_val, p_cnt;
    always @(posedge clk) begin
        past_valid <= 1'b1;
        p_load <= load; p_dec <= dec; p_val <= load_value; p_cnt <= count;
    end
    always @(*) if (init) assume (!load && !dec);
    always @(posedge clk) if (past_valid && rst_n) begin
        if (p_load)                          assert (count == p_val);                         // L1 a load wins and sets the value
        if (!p_load && !p_dec)               assert (count == p_cnt);                         // L2 it holds without a command
        if (!p_load && p_dec && p_cnt != 0)  assert (count == p_cnt - 4'd1);                  // L3 dec counts down by one
        if (!p_load && p_dec && p_cnt == 0)  assert (count == 4'd0);                          // L4 and saturates at 0 (never wraps to 15)
    end
endmodule
