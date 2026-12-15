`timescale 1ns/1ps
// Host-program executor for npu_top: runs a command file written by model/infer_chip.py
// and records every value it reads back, so a whole network layer can be run on the NPU
// with the host side (tiling, re-packing between layers, argmax) done in Python.
//
// prog.txt, one command per line (hex):  <op> <addr> <data>
//   0  write   bus write of <data> to <addr>
//   1  run     write CTRL = 1, poll STATUS until done, read CYCLES -> "C <cycles>" in out.txt
//   2  read    bus read of <addr>                                   -> "<data>"   in out.txt
// Bus cycles spent are counted too ("B <cycles>" at the end), for the host-traffic estimate.
module tb_npu_prog;
    parameter DEPTH = 16;               // same buffer depth as the chip (chip_top DEPTH)
    reg clk = 0, rst_n = 0;
    always #12.5 clk = ~clk;            // 40 MHz, the implementation clock

    reg         h_we = 0, h_re = 0;
    reg  [15:0] h_addr = 0;
    reg  [31:0] h_wdata = 0;
    wire [31:0] h_rdata;

    npu_top #(.DEPTH(DEPTH)) dut (.clk(clk), .rst_n(rst_n),
        .h_we(h_we), .h_re(h_re), .h_addr(h_addr), .h_wdata(h_wdata), .h_rdata(h_rdata));

    integer fi, fo, n, op, runs = 0, writes = 0, reads = 0;
    reg [31:0] a, d, v;
    reg [63:0] bus_cycles = 0, run_cycles = 0;

    task wr(input [15:0] ad, input [31:0] dd);
        begin @(negedge clk); h_we = 1; h_addr = ad; h_wdata = dd; @(negedge clk); h_we = 0; end
    endtask
    task rd(input [15:0] ad, output [31:0] dd);
        begin
            @(negedge clk); h_re = 1; h_addr = ad;
            @(negedge clk); h_re = 0;
            @(posedge clk); #1 dd = h_rdata;
        end
    endtask

    initial begin
        fi = $fopen("prog.txt", "r");
        fo = $fopen("out.txt", "w");
        if (fi == 0) begin $display("RESULT: FAIL (no prog.txt)"); $finish; end
        repeat (4) @(negedge clk);
        rst_n = 1;
        while (!$feof(fi)) begin
            n = $fscanf(fi, "%h %h %h\n", op, a, d);
            if (n == 3) begin
                if (op == 0) begin
                    wr(a[15:0], d); writes = writes + 1;
                end else if (op == 1) begin
                    wr(16'h0000, 32'd1);
                    v = 0;
                    while (!v[1]) rd(16'h0004, v);
                    rd(16'h0014, v);
                    $fdisplay(fo, "C %0d", v);
                    run_cycles = run_cycles + v; runs = runs + 1;
                end else begin
                    rd(a[15:0], v);
                    $fdisplay(fo, "%h", v); reads = reads + 1;
                end
            end
        end
        $fdisplay(fo, "B %0d %0d %0d", writes, reads, runs);
        $fclose(fo);
        $display("runs %0d, compute cycles %0d, host writes %0d, host reads %0d", runs, run_cycles, writes, reads);
        $display("RESULT: DONE");
        $finish;
    end
endmodule
