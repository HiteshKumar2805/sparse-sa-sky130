`timescale 1ns/1ps
// Self-checking testbench for postproc. Reads in/bias/cfg/exp/gap hex files from the
// working directory (build/pp). B = number of beats (set by the Makefile).
module tb_postproc;
    parameter N   = 4;
    parameter B   = 980;
    parameter LAT = 4;

    reg clk = 0, rst_n = 0;
    always #5 clk = ~clk;

    reg                 in_valid = 0;
    reg  [N*32-1:0]     in_data  = 0, bias = 0;
    reg  [15:0]         mult = 0;
    reg  [5:0]          shift = 0;
    reg                 relu_en = 0, raw = 0;
    wire                out_valid;
    wire [N*32-1:0]     out_data;

    postproc #(.N(N)) dut (.clk(clk), .rst_n(rst_n), .in_valid(in_valid), .in_data(in_data),
        .bias(bias), .mult(mult), .shift(shift), .relu_en(relu_en), .raw(raw),
        .out_valid(out_valid), .out_data(out_data));

    reg [N*32-1:0] mem_in   [0:B-1];
    reg [N*32-1:0] mem_bias [0:B-1];
    reg [23:0]     mem_cfg  [0:B-1];
    reg [N*32-1:0] mem_exp  [0:B-1];
    reg [3:0]      mem_gap  [0:B-1];

    integer i, g, cyc, nout, errors, lat_err;
    integer in_cycle [0:B-1];
    reg [31:0] junk;

    // checker
    always @(posedge clk) if (rst_n) begin
        cyc <= cyc + 1;
        if (out_valid) begin
            if (nout < B) begin
                if (out_data !== mem_exp[nout]) begin
                    errors = errors + 1;
                    if (errors <= 5) $display("MISMATCH beat %0d: got %h exp %h", nout, out_data, mem_exp[nout]);
                end
                if (cyc - in_cycle[nout] != LAT) lat_err = lat_err + 1;
            end
            nout = nout + 1;
        end
    end

    initial begin
        $readmemh("pp/in.hex",   mem_in);
        $readmemh("pp/bias.hex", mem_bias);
        $readmemh("pp/cfg.hex",  mem_cfg);
        $readmemh("pp/exp.hex",  mem_exp);
        $readmemh("pp/gap.hex",  mem_gap);
        cyc = 0; nout = 0; errors = 0; lat_err = 0;
        repeat (3) @(posedge clk);
        #1 rst_n = 1;
        @(negedge clk);
        for (i = 0; i < B; i = i + 1) begin
            for (g = 0; g < mem_gap[i]; g = g + 1) begin   // idle cycles, garbage on the buses
                junk = $random;
                in_valid = 0;
                in_data = {N{junk}}; bias = {N{~junk}};
                mult = junk[15:0]; shift = junk[21:16]; relu_en = junk[3]; raw = junk[7];
                @(negedge clk);
            end
            in_valid = 1;
            in_data = mem_in[i]; bias = mem_bias[i];
            {relu_en, raw, shift, mult} = mem_cfg[i];
            in_cycle[i] = cyc;
            @(negedge clk);
        end
        in_valid = 0;
        // watchdog: drain
        for (g = 0; g < 20; g = g + 1) @(negedge clk);
        $display("beats expected %0d, outputs seen %0d, data errors %0d, latency errors %0d",
                 B, nout, errors, lat_err);
        if (nout == B && errors == 0 && lat_err == 0) $display("RESULT: PASS");
        else $display("RESULT: FAIL");
        $finish;
    end
endmodule
