# PPA summary (sky130 hd, 4x4 array, 25 ns clock, typical corner)

Setup/hold: worst over all 9 STA corners (ss/tt/ff x min/nom/max RC). Slew/cap/fanout: max
transition/capacitance/fanout (limit 10) violations, all corners.

| Variant | Logic area (um2) | Flops | ICGs | Setup WS (ns) | Hold WS (ns) | DRC | LVS | Antenna | Slew | Cap | Fanout |
|---|---|---|---|---|---|---|---|---|---|---|---|
| sparse_base - 2:4 sparse, no zero-skip, no clock gating | 228,101 | 1487 | 0 | +6.49 | +0.101 | 0 | 0 | 0 | 3 | 2 | 57 |
| sparse_cg - 2:4 sparse, clock gating only | 220,414 | 1487 | 110 | +6.12 | +0.123 | 0 | 0 | 0 | 3 | 0 | 26 |
| sparse_zscg - 2:4 sparse, zero-skip clock gating (full) | 192,860 | 1547 | 128 | +3.76 | +0.204 | 0 | 0 | 0 | 26 | 0 | 39 |
| dense_base - dense, no zero-skip, no clock gating | 372,411 | 1711 | 0 | +4.21 | +0.081 | 0 | 0 | 0 | 7 | 0 | 79 |
| dense_zscg - dense, zero-skip clock gating (full) | 313,970 | 1771 | 128 | +3.21 | +0.103 | 0 | 0 | 0 | 21 | 0 | 38 |
| chip - whole chip: SPI + buffers + array (zero-skip clock gating) + postproc | 646,409 | 7181 | 128 | +1.12 | +0.155 | 0 | 0 | 0 | 170 | 0 | 372 |

## Power, random 2:4 workload (mW)

| Variant | Total | Clock | Sequential | Combinational | vs own baseline | Worst IR drop (mV) | Max grid current (uA) |
|---|---|---|---|---|---|---|---|
| sparse_base | 12.60 | 2.89 | 3.32 | 6.38 | - | 0.30 | 31.6 |
| sparse_cg | 12.20 | 3.52 | 2.50 | 6.22 | -3.2% | 0.35 | 46.6 |
| sparse_zscg | 9.38 | 2.99 | 2.14 | 4.24 | -25.6% | 0.76 | 35.8 |
| dense_base | 16.40 | 3.78 | 3.66 | 9.00 | - | 0.45 | 34.2 |
| dense_zscg | 11.00 | 3.28 | 2.23 | 5.51 | -32.9% | 0.40 | 40.3 |

## Power, real MLP layer 1 workload (mW)

| Variant | Total | Clock | Sequential | Combinational | vs own baseline | Worst IR drop (mV) | Max grid current (uA) |
|---|---|---|---|---|---|---|---|
| sparse_base | 11.10 | 2.89 | 3.12 | 5.08 | - | 0.30 | 32.4 |
| sparse_cg | 10.80 | 3.52 | 2.32 | 4.99 | -2.7% | 0.33 | 46.1 |
| sparse_zscg | 8.51 | 2.95 | 1.97 | 3.60 | -23.3% | 0.76 | 35.0 |
| dense_base | 13.90 | 3.78 | 3.45 | 6.71 | - | 0.42 | 34.4 |
| dense_zscg | 9.77 | 3.24 | 2.03 | 4.50 | -29.7% | 0.38 | 38.7 |

## 2:4 sparse vs dense (same feature level)

| Feature level | Logic area | Power, random | Power, real |
|---|---|---|---|
| no zero-skip / no gating | -38.8% | -23.2% | -20.1% |
| zero-skip clock gating | -38.6% | -14.7% | -12.9% |
