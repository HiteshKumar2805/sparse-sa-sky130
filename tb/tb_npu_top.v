`timescale 1ns/1ps
// Host-level test: load weights + X over the bus, run twice (raw mode, bias 0), read the Y
// buffer and compare with y.hex from model/gen_vectors.py. Run from build/ (Makefile does).
module tb_npu_top;
    parameter M = 64;
    reg clk = 0, rst_n = 0;
    always #5 clk = ~clk;

    reg         h_we = 0, h_re = 0;
    reg  [15:0] h_addr = 0;
    reg  [31:0] h_wdata = 0;
    wire [31:0] h_rdata;

    npu_top #(.DEPTH(64), .ZERO_SKIP(1)) dut (.clk(clk), .rst_n(rst_n),
        .h_we(h_we), .h_re(h_re), .h_addr(h_addr), .h_wdata(h_wdata), .h_rdata(h_rdata));

    reg [19:0]  wmem [0:15];
    reg [127:0] xmem [0:M-1];
    reg [127:0] ymem [0:M-1];
    integer errors = 0, i, j, run;
    reg [31:0] v;
    reg [31:0] cyc_run [0:1];

    task wr(input [15:0] a, input [31:0] d);
        begin @(negedge clk); h_we = 1; h_addr = a; h_wdata = d; @(negedge clk); h_we = 0; end
    endtask
    task rd(input [15:0] a, output [31:0] d);
        begin
            @(negedge clk); h_re = 1; h_addr = a;
            @(negedge clk); h_re = 0;
            @(posedge clk); #1 d = h_rdata;
        end
    endtask

    initial begin
        $readmemh("weights.hex", wmem);
        $readmemh("x.hex", xmem);
        $readmemh("y.hex", ymem);
        repeat (4) @(negedge clk);
        rst_n = 1;
        for (i = 0; i < 16; i = i + 1) wr(16'h0100 + 4*i, {12'd0, wmem[i]});
        for (i = 0; i < M; i = i + 1)
            for (j = 0; j < 4; j = j + 1) wr(16'h1000 + 16*i + 4*j, xmem[i][32*j +: 32]);
        wr(16'h0008, M);
        wr(16'h000C, 32'd1);
        wr(16'h0010, 32'h40);          // raw = 1
        for (run = 0; run < 2; run = run + 1) begin
            wr(16'h0000, 32'd1);       // start
            v = 0;
            while (!v[1]) rd(16'h0004, v);
            rd(16'h0014, cyc_run[run]);
            for (i = 0; i < M; i = i + 1)
                for (j = 0; j < 4; j = j + 1) begin
                    rd(16'h2000 + 16*i + 4*j, v);
                    if (v !== ymem[i][32*j +: 32]) begin
                        errors = errors + 1;
                        if (errors <= 8) $display("MISMATCH run %0d beat %0d lane %0d: got %h exp %h",
                                                  run, i, j, v, ymem[i][32*j +: 32]);
                    end
                end
        end
        $display("run cycles: %0d, %0d   errors: %0d", cyc_run[0], cyc_run[1], errors);
        if (errors == 0 && cyc_run[0] == cyc_run[1] && cyc_run[0] != 0) $display("RESULT: PASS");
        else $display("RESULT: FAIL");
        $finish;
    end
    initial begin #20000000; $display("RESULT: FAIL (timeout)"); $finish; end
endmodule
