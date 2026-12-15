`timescale 1ns/1ps
// Gate-level activity testbench for power estimation. Instantiates the synthesized
// sparse_sa_top netlist (4x4) - or dense_sa_top with -DDENSE - loads weights, streams X continuously, checks the outputs and
// dumps a VCD of the dut only while X is streaming. Run from a directory holding
// weights.hex, x.hex, y.hex.   +vcd=<file>   (default power.vcd)
module tb_power;
    parameter M = 64;
    reg clk = 0, rst_n = 0;
    always #12.5 clk = ~clk;                    // 25 ns, matches CLOCK_PERIOD

    reg          w_we = 0;
    reg  [1:0]   w_row = 0, w_col = 0;
`ifdef DENSE
    localparam WW = 32;
`else
    localparam WW = 20;
`endif
    reg  [WW-1:0] w_word = 0;
    reg          x_valid = 0;
    reg  [127:0] x_data = 0;
    wire         y_valid;
    wire [127:0] y_data;

`ifdef DENSE
    dense_sa_top dut (
`else
    sparse_sa_top dut (
`endif
        .clk(clk), .rst_n(rst_n), .w_we(w_we), .w_row(w_row), .w_col(w_col),
        .w_word(w_word), .x_valid(x_valid), .x_data(x_data), .y_valid(y_valid), .y_data(y_data));

    // timing simulation: compile without -DFUNCTIONAL and with -DSDF_FILE='"<file.sdf>"'
`ifdef SDF_FILE
    initial $sdf_annotate(`SDF_FILE, dut);
    // proof that delays are applied: clock-to-output delay of y_valid (0 without SDF)
    realtime t_edge; reg shown = 0;
    always @(posedge clk) t_edge = $realtime;
    always @(posedge y_valid) if (!shown) begin
        shown = 1; $display("SDF check: y_valid rises %0.3f ns after the clock edge", $realtime - t_edge);
    end
`endif

    reg [WW-1:0] wmem [0:15];
    reg [127:0] xmem [0:M-1];
    reg [127:0] ymem [0:M-1];
    integer i, m, out_cnt = 0, errors = 0;
    reg [1023:0] vcdname;

    always @(posedge clk) if (y_valid) begin
        if (out_cnt < M && y_data !== ymem[out_cnt]) errors = errors + 1;
        out_cnt = out_cnt + 1;
    end

    initial begin
        if (!$value$plusargs("vcd=%s", vcdname)) vcdname = "power.vcd";
        $readmemh("weights.hex", wmem);
        $readmemh("x.hex", xmem);
        $readmemh("y.hex", ymem);
        repeat (4) @(negedge clk);
        rst_n = 1;
        repeat (2) @(negedge clk);
        for (i = 0; i < 16; i = i + 1) begin
            w_we = 1; w_row = i / 4; w_col = i % 4; w_word = wmem[i];
            @(negedge clk);
        end
        w_we = 0;
        repeat (2) @(negedge clk);

        if (!$test$plusargs("novcd")) begin   // +novcd: functional/timing check only
            $dumpfile(vcdname);
            $dumpvars(0, dut);
        end
        for (m = 0; m < M; m = m + 1) begin
            x_valid = 1; x_data = xmem[m];
            @(negedge clk);
        end
        x_valid = 0;
        wait (out_cnt >= M);
        repeat (2) @(negedge clk);
        $dumpoff;
        $display("outputs %0d, errors %0d", out_cnt, errors);
        if (errors == 0 && out_cnt == M) $display("RESULT: PASS");
        else $display("RESULT: FAIL");
        $finish;
    end
    initial begin #2000000; $display("RESULT: FAIL (timeout)"); $finish; end
endmodule
