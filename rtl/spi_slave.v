// SPI slave (mode 0, MSB first) bridging to the npu_top host bus.
//
// Frame (CS low for the whole frame), 56 SCK clocks:
//   bits 55..48  command: bit0 = 0 write, 1 read (other bits ignored)
//   bits 47..32  16-bit address (the host-bus byte address)
//   bits 31..0   write: data from the master      read: data from the slave
// Read data is shifted out on MISO so the master samples it on SCK rising edges 25..56
// (ignore MISO during clocks 1..24). CS going high before clock 56 aborts the frame.
// Write takes effect after the 56th rising edge; CS may rise any time after.
// SCK, CS and MOSI are 2-FF synchronized: keep SCK <= clk/12 (read data needs ~3 clk after the falling edge).
module spi_slave (
    input  wire        clk,
    input  wire        rst_n,
    input  wire        sck,
    input  wire        cs_n,
    input  wire        mosi,
    output reg         miso,

    output reg         h_we,
    output reg         h_re,
    output reg  [15:0] h_addr,
    output reg  [31:0] h_wdata,
    input  wire [31:0] h_rdata
);
    reg [2:0] sck_s;
    reg [1:0] cs_s, mosi_s;
    always @(posedge clk or negedge rst_n) begin
        if (!rst_n) begin
            sck_s  <= 3'b000;
            cs_s   <= 2'b11;
            mosi_s <= 2'b00;
        end else begin
            sck_s  <= {sck_s[1:0], sck};
            cs_s   <= {cs_s[0], cs_n};
            mosi_s <= {mosi_s[0], mosi};
        end
    end
    wire rise = sck_s[1] & ~sck_s[2];
    wire fall = ~sck_s[1] & sck_s[2];
    wire cs   = cs_s[1];          // 1 = deselected
    wire din  = mosi_s[1];

    reg [30:0] sh;
    reg [5:0]  cnt;
    reg        is_read;
    reg [15:0] addr_r;
    reg [31:0] out_sh;
    reg        re_d;

    always @(posedge clk or negedge rst_n) begin
        if (!rst_n) begin
            sh <= 31'd0; cnt <= 6'd0; is_read <= 1'b0; addr_r <= 16'd0; out_sh <= 32'd0;
            re_d <= 1'b0; miso <= 1'b0;
            h_we <= 1'b0; h_re <= 1'b0; h_addr <= 16'd0; h_wdata <= 32'd0;
        end else begin
            h_we <= 1'b0;
            h_re <= 1'b0;
            re_d <= h_re;
            if (re_d) out_sh <= h_rdata;

            if (cs) begin
                cnt  <= 6'd0;
                miso <= 1'b0;
            end else begin
                if (rise) begin
                    sh <= {sh[29:0], din};
                    if (cnt != 6'd63) cnt <= cnt + 6'd1;
                    if (cnt == 6'd23) begin
                        is_read <= sh[15];                // command bit0 (bit 16 of the 24 bits received)
                        addr_r  <= {sh[14:0], din};
                        if (sh[15]) begin
                            h_re   <= 1'b1;
                            h_addr <= {sh[14:0], din};
                        end
                    end
                    if (cnt == 6'd55 && !is_read) begin
                        h_we    <= 1'b1;
                        h_addr  <= addr_r;
                        h_wdata <= {sh[30:0], din};
                    end
                end
                if (fall && is_read && cnt >= 6'd24) begin
                    miso   <= out_sh[31];
                    out_sh <= {out_sh[30:0], 1'b0};
                end
            end
        end
    end
endmodule
