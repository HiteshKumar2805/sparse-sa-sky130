`timescale 1ns/1ps
// Host-level test: load weights + X over the bus, run twice (raw mode, bias 0), read the Y
// buffer and compare with y.hex from model/gen_vectors.py. Run from build/ (Makefile does).
module tb_chip_top;
    parameter M = 64;
    reg clk = 0, rst_n = 0;
    parameter real HALF = 5.0;       // clk half period (ns); 12.5 = the 25 ns ASIC clock
    localparam real SP = 12 * HALF;  // SPI half bit: SCK = clk/12
    always #(HALF) clk = ~clk;

    reg  sck = 0, cs_n = 1, mosi = 0;
    wire miso;
    // -DGL: gate-level netlist (no parameters; buffers fixed at 16 beats, run with M <= 16)
`ifdef GL
    chip_top dut (.clk(clk), .rst_n(rst_n),
`else
    chip_top #(.DEPTH(64)) dut (.clk(clk), .rst_n(rst_n),
`endif
        .spi_sck(sck), .spi_cs_n(cs_n), .spi_mosi(mosi), .spi_miso(miso));

    // timing simulation: compile without -DFUNCTIONAL and with -DSDF_FILE='"<file.sdf>"'
`ifdef SDF_FILE
    initial $sdf_annotate(`SDF_FILE, dut);
    // proof that delays are applied: clock-to-output delay of miso (0 without SDF)
    realtime t_edge; reg shown = 0;
    always @(posedge clk) t_edge = $realtime;
    always @(miso) if (!shown && $realtime > 0) begin
        shown = 1; $display("SDF check: miso changes %0.3f ns after the clock edge", $realtime - t_edge);
    end
`endif

    // one 56-clock SPI frame, SCK = clk/12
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
                if (b < 32 && rdn) q = {q[30:0], miso};   // sampled just before the rising edge
                sck = 1; #(SP); sck = 0;
            end
            #(SP) cs_n = 1; #(40 * HALF);
        end
    endtask

    reg [19:0]  wmem [0:15];
    reg [127:0] xmem [0:M-1];
    reg [127:0] ymem [0:M-1];
    integer errors = 0, i, j, run;
    reg [31:0] v;
    reg [31:0] cyc_run [0:1];

    reg [31:0] dummy;
    task wr(input [15:0] a, input [31:0] d); begin spi(1'b0, a, d, dummy); end endtask
    task rd(input [15:0] a, output [31:0] d); begin spi(1'b1, a, 32'd0, d); end endtask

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
    initial begin #(80000000 * HALF); $display("RESULT: FAIL (timeout)"); $finish; end
endmodule
