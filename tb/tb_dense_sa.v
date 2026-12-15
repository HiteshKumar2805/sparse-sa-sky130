`timescale 1ns/1ps
// Self-checking testbench. Run from the build/ directory (the Makefile does this)
// so the *.hex files written by model/gen_vectors.py are found.
module tb_dense_sa;
    parameter R         = 4;
    parameter N         = 4;
    parameter M         = 64;
    parameter ZS        = 1;
    parameter CG        = 1;
    parameter GAP_EVERY = 16;   // must match gen_vectors.py --gap-every
    parameter GAP_LEN   = 2;    // must match gen_vectors.py --gap-len
    parameter DUMP      = 1;

    localparam ACC_W = 32;
    localparam RW    = (R > 1) ? $clog2(R) : 1;
    localparam CW    = (N > 1) ? $clog2(N) : 1;

    reg clk   = 1'b0;
    reg rst_n = 1'b0;
    always #5 clk = ~clk;

    reg                 w_we    = 1'b0;
    reg  [RW-1:0]       w_row   = {RW{1'b0}};
    reg  [CW-1:0]       w_col   = {CW{1'b0}};
    reg  [31:0]         w_word  = 32'd0;
    reg                 x_valid = 1'b0;
    reg  [R*32-1:0]     x_data  = {R*32{1'b0}};
    wire                y_valid;
    wire [N*ACC_W-1:0]  y_data;

    dense_sa_top #(
        .R(R), .N(N), .ACC_W(ACC_W), .ZERO_SKIP(ZS), .CLOCK_GATE(CG)
    ) dut (
        .clk(clk), .rst_n(rst_n),
        .w_we(w_we), .w_row(w_row), .w_col(w_col), .w_word(w_word),
        .x_valid(x_valid), .x_data(x_data),
        .y_valid(y_valid), .y_data(y_data)
    );

    reg [31:0]          wmem [0:R*N-1];
    reg [R*32-1:0]      xmem [0:M-1];
    reg [N*ACC_W-1:0]   ymem [0:M-1];
    reg [31:0]          smem [0:0];

    // configuration report and check (spec: 4x4 array, INT8, 32-bit accumulators)
    initial begin
        $display("CONFIG: %0dx%0d array (K=%0d), INT%0d operands, %0d-bit accumulators, ZERO_SKIP=%0d CLOCK_GATE=%0d",
                 dut.R, dut.N, 4*dut.R, dut.DATA_W, dut.ACC_W, ZS, CG);
        if (dut.DATA_W != 8 || dut.ACC_W != 32 || $bits(y_data) != N*32 || $bits(x_data) != R*4*8) begin
            $display("RESULT: FAIL (configuration is not INT8 / 32-bit accumulator)");
            $finish;
        end
    end

    function integer popcnt;
        input [R*N*4-1:0] v;
        integer q;
        begin
            popcnt = 0;
            for (q = 0; q < R*N*4; q = q + 1)
                popcnt = popcnt + v[q];
        end
    endfunction

    // ------------------------------------------------------------------
    // checker (samples just before each clock edge, i.e. the previous cycle)
    // ------------------------------------------------------------------
    integer cyc      = 0;
    integer in_cyc   = 0;
    integer out_cyc  = 0;
    integer out_cnt  = 0;
    integer errors   = 0;
    integer act_total = 0;
    integer slot_total = 0;
    reg     seen_in  = 1'b0;
    reg     seen_out = 1'b0;

    always @(posedge clk) begin
        cyc = cyc + 1;
        if (x_valid && !seen_in) begin
            seen_in = 1'b1;
            in_cyc  = cyc;
        end
        if (x_valid)
            slot_total = slot_total + R*N*4;
        if (rst_n) act_total = act_total + popcnt(dut.u_array.active_flat);
        if (y_valid) begin
            if (!seen_out) begin
                seen_out = 1'b1;
                out_cyc  = cyc;
            end
            if (out_cnt >= M) begin
                errors = errors + 1;
                $display("ERROR: extra output beyond M=%0d vectors", M);
            end else if (y_data !== ymem[out_cnt]) begin
                errors = errors + 1;
                if (errors <= 8)
                    $display("MISMATCH vec %0d: got %h expected %h", out_cnt, y_data, ymem[out_cnt]);
            end
            out_cnt = out_cnt + 1;
        end
    end

    // ------------------------------------------------------------------
    // stimulus
    // ------------------------------------------------------------------
    integer i, m;
    initial begin
        if (DUMP != 0) begin
            $dumpfile("wave.vcd");
            $dumpvars(0, tb_dense_sa);
        end
        $readmemh("weights_dense.hex", wmem);
        $readmemh("x.hex",       xmem);
        $readmemh("y.hex",       ymem);
        $readmemh("stats.hex",   smem);

        repeat (4) @(negedge clk);
        rst_n = 1'b1;
        repeat (2) @(negedge clk);

        for (i = 0; i < R*N; i = i + 1) begin
            w_we   = 1'b1;
            w_row  = i / N;
            w_col  = i % N;
            w_word = wmem[i];
            @(negedge clk);
        end
        w_we = 1'b0;
        repeat (2) @(negedge clk);

        for (m = 0; m < M; m = m + 1) begin
            if (m > 0 && GAP_EVERY > 0 && (m % GAP_EVERY) == 0) begin
                x_valid = 1'b0;
                repeat (GAP_LEN) @(negedge clk);
            end
            x_valid = 1'b1;
            x_data  = xmem[m];
            @(negedge clk);
        end
        x_valid = 1'b0;

        wait (out_cnt >= M);
        repeat (4) @(negedge clk);

        $display("---------------------------------------------------------");
        $display("R=%0d N=%0d M=%0d ZERO_SKIP=%0d CLOCK_GATE=%0d", R, N, M, ZS, CG);
        $display("vectors checked : %0d, mismatches: %0d", out_cnt, errors);
        $display("latency         : %0d cycles (expected %0d)", out_cyc - in_cyc, R + N - 1);
        $display("non-zero MACs   : %0d of %0d slots (expected %0d), %0d%% skippable",
                 act_total, slot_total, smem[0],
                 (slot_total == 0) ? 0 : (100 * (slot_total - act_total)) / slot_total);
        if (errors == 0 && out_cnt == M && (out_cyc - in_cyc) == (R + N - 1) &&
            act_total == smem[0])
            $display("RESULT: PASS");
        else
            $display("RESULT: FAIL");
        $finish;
    end

    // watchdog
    initial begin
        #(10 * (4*M + 2*R*N + 500));
        $display("RESULT: FAIL (timeout, %0d of %0d outputs seen)", out_cnt, M);
        $finish;
    end

endmodule
