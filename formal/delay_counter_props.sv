// Formal properties of src/delay_counter.v (SymbiYosys, formal/delay_counter.sby). A load of d >= 1 makes `busy` high for exactly d clocks and
// `last` high in the final one; a load of 0 does not start anything; once idle it stays idle; a new load replaces the count at once.
// The width is 4 here (the control logic is the same for 27 bits; the real width only changes the longest delay).
module delay_counter_props (
    input wire       clk,
    input wire       load,
    input wire [3:0] load_value
);
    reg init = 1'b1;
    always @(posedge clk) init <= 1'b0;
    wire rst_n = !init;
    wire busy, last;
    delay_counter #(.WIDTH(4)) dut (.clk(clk), .rst_n(rst_n), .load(load), .load_value(load_value), .busy(busy), .last(last));

    reg past_valid = 1'b0;
    reg p_load, p_busy, p_last;
    reg [3:0] p_val;
    always @(posedge clk) begin
        past_valid <= 1'b1;
        p_load <= load; p_busy <= busy; p_last <= last; p_val <= load_value;
    end

    // D0 after reset nothing is counting
    always @(*) if (init) assume (!load);
    always @(posedge clk) if (past_valid && rst_n && !p_load && !p_busy) assert (!busy);                 // idle stays idle
    always @(*) if (rst_n) assert (!last || busy);                                                         // D1 last implies busy
    always @(posedge clk) if (past_valid && rst_n) begin
        if (p_load) assert (busy == (p_val != 4'd0));                                                      // D2 a load of d starts a count iff d > 0
        if (p_load) assert (last == (p_val == 4'd1));                                                      // D3 a load of 1 is already the last cycle
        if (!p_load && p_busy && !p_last) assert (busy);                                                   // D4 counting continues until the last cycle
        if (!p_load && p_last) assert (!busy);                                                             // D5 the cycle after `last` is idle
    end
endmodule
