# End-to-end inference on the NPU (2:4 sparse INT8 64-32-10 MLP, digits test set)

- images: 450 in 29 batches of 16; NPU runs: 1102 (layer 1: 928, layer 2: 174)
- accuracy on the NPU: 97.33%  (integer reference: 97.33%)
- NPU outputs bit-exact with the reference (hidden layer and logits): True
- compute: 46854 cycles = 104.1 cycles/image -> 384,172 images/s at 40 MHz, 1.82 GOPS effective, array utilization 35.5%
- batch latency (16 images, both layers): 40.4 us
- host traffic: 114966 words; over SPI (672 clk/word): 233.0 images/s (I/O bound)
