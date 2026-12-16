`timescale 1ns/1ps
// Chip-level program executor through the SPI pins (gate-level netlist of chip_top).
// Same command file as tb_npu_prog.v (model/infer_chip.py --emit-slice); every bus access is a
// 56-clock SPI frame. With +window=K the switching activity of the K-th NPU run only (from the
// end of the start frame until the run is done, CYCLES clocks) is dumped to window.vcd, for
// the power of the chip while it computes. Results read back go to out.txt as in tb_npu_prog.
module tb_chip_prog;
    localparam real HALF = 12.5;      // 25 ns clock
    localparam real SP = 12 * HALF;   // SPI half bit, SCK = clk/12
    reg clk = 0, rst_n = 0;
    always #(HALF) clk = ~clk;

    reg  sck = 0, cs_n = 1, mosi = 0;
    wire miso;
    chip_top dut (.clk(clk), .rst_n(rst_n),
        .spi_sck(sck), .spi_cs_n(cs_n), .spi_mosi(mosi), .spi_miso(miso));

    reg [63:0] t0 = 0;
    reg mark = 0;                     // start dumping at the last SCK edge of this frame
    task spi(input rdn, input [15:0] a, input [31:0] d, output [31:0] q);
        reg [55:0] frame;
        integer b;
        begin
            frame = {7'd0, rdn, a, d};
            q = 0;
            cs_n = 0; #(SP);
            for (b = 55; b >= 0; b = b - 1) begin
                mosi = frame[b];
                #(SP);
                if (b < 32 && rdn) q = {q[30:0], miso};
                if (b == 0 && mark) begin
                    $dumpfile("window.vcd");
                    $dumpvars(0, dut);
                    t0 = $time;
                end
                if (b == 0 && allmark) begin            // +allwin: every run, one VCD
                    if (!dumping_started) begin
                        $dumpfile("windows.vcd"); $dumpvars(0, dut); dumping_started = 1;
                    end else $dumpon;
                    t0 = $time;
                end
                sck = 1; #(SP); sck = 0;
            end
            #(SP) cs_n = 1; #(40 * HALF);
        end
    endtask

    reg [31:0] dummy, v, a, d;
    integer fi, fo, n, op, run = 0, window = -1, allwin = 0;
    reg allmark = 0, dumping_started = 0;

    initial begin
        if (!$value$plusargs("window=%d", window)) window = -1;
        // +allwin=N: dump an N-clock window after every start command into windows.vcd
        if (!$value$plusargs("allwin=%d", allwin)) allwin = 0;
        fi = $fopen("prog.txt", "r");
        fo = $fopen("out.txt", "w");
        repeat (4) @(negedge clk);
        rst_n = 1;
        repeat (4) @(negedge clk);
        while (!$feof(fi)) begin
            n = $fscanf(fi, "%h %h %h\n", op, a, d);
            if (n == 3) begin
                if (op == 0) spi(1'b0, a[15:0], d, dummy);
                else if (op == 2) begin spi(1'b1, a[15:0], 32'd0, v); $fdisplay(fo, "%h", v); end
                else begin
                    // the dump window opens at the last SCK edge of the start frame (the write
                    // reaches the NPU a few clocks later through the SPI synchronizers) and
                    // lasts 64 clocks; the longest run is < 64 cycles
                    mark = (run == window);
                    allmark = (allwin > 0);
                    fork
                        spi(1'b0, 16'h0000, 32'd1, dummy);
                        if (mark) begin
                            wait (t0 != 0);
                            repeat (64) @(posedge clk);
                            $dumpflush;
                            $display("window run %0d: dumped %0d ns", run, $time - t0);
                            $display("RESULT: DONE");
                            $finish;
                        end
                    join
                    if (allmark) begin
                        wait (t0 != 0);
                        while (($time - t0) < allwin * 2 * HALF) @(posedge clk);
                        $dumpoff;
                        allmark = 0; t0 = 0;
                    end
                    v = 0;
                    while (!v[1]) spi(1'b1, 16'h0004, 32'd0, v);
                    spi(1'b1, 16'h0014, 32'd0, v);
                    $fdisplay(fo, "C %0d", v);
                    run = run + 1;
                end
            end
        end
        $fclose(fo);
        $display("RESULT: DONE");
        $finish;
    end
endmodule
