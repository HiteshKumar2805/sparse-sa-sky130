// Chip top level: SPI pins -> host bus -> NPU core.
module chip_top #(
    parameter DEPTH = 16   // beats per buffer; the testbench overrides it to 64
) (
    input  wire clk,
    input  wire rst_n,
    input  wire spi_sck,
    input  wire spi_cs_n,
    input  wire spi_mosi,
    output wire spi_miso
);
    // reset synchronizer: asserts asynchronously, releases 2.5 clk cycles after rst_n rises (last stage on negedge),
    // so every async-reset flop sees a release that meets recovery/removal timing
    reg [1:0] rst_sync;
    always @(posedge clk or negedge rst_n) begin
        if (!rst_n) rst_sync <= 2'b00;
        else        rst_sync <= {rst_sync[0], 1'b1};
    end
    // retime the release onto the falling edge: the reset tree then has half a clock period
    // of removal margin against the clock tree insertion delay, instead of ~0 ns
    reg rst_n_s;
    always @(negedge clk or negedge rst_n) begin
        if (!rst_n) rst_n_s <= 1'b0;
        else        rst_n_s <= rst_sync[1];
    end

    wire        h_we, h_re;
    wire [15:0] h_addr;
    wire [31:0] h_wdata, h_rdata;

    spi_slave u_spi (.clk(clk), .rst_n(rst_n_s), .sck(spi_sck), .cs_n(spi_cs_n), .mosi(spi_mosi),
        .miso(spi_miso), .h_we(h_we), .h_re(h_re), .h_addr(h_addr), .h_wdata(h_wdata),
        .h_rdata(h_rdata));

    npu_top #(.DEPTH(DEPTH), .ZERO_SKIP(1)) u_npu (.clk(clk), .rst_n(rst_n_s),
        .h_we(h_we), .h_re(h_re), .h_addr(h_addr), .h_wdata(h_wdata), .h_rdata(h_rdata));
endmodule
