`timescale 1ns / 1ps
module adder_8bit(
    input wire [7:0] a, b,
    input wire cin,
    output wire [7:0] sum,
    output wire cout
);
    assign {cout, sum} = {1'b0, a} + {1'b0, b} + {8'b0, cin};
endmodule
