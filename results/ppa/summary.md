# PPA summary (sky130 hd, 4x4 array, 25 ns clock, typical corner)

| Variant | Logic area (um2) | Flops | ICGs | Setup WS (ns) | Hold WS (ns) | DRC | LVS | Antenna |
|---|---|---|---|---|---|---|---|---|
| sparse_base - 2:4 sparse, no zero-skip, no clock gating | 233,100 | 1487 | 0 | +7.23 | +0.107 | 0 | 0 | 4 |
| sparse_cg - 2:4 sparse, clock gating only | 223,930 | 1487 | 110 | +6.60 | +0.161 | 0 | 0 | 3 |
| sparse_zscg - 2:4 sparse, zero-skip clock gating (full) | 208,694 | 1547 | 128 | +5.19 | +0.081 | 0 | 0 | 7 |
| dense_base - dense, no zero-skip, no clock gating | 390,677 | 1711 | 0 | +6.22 | +0.108 | 0 | 0 | 11 |
| dense_zscg - dense, zero-skip clock gating (full) | 323,829 | 1771 | 128 | +5.12 | +0.114 | 0 | 0 | 4 |
| sparse_v1iso - 2:4 sparse, v1 zero-skip (operand forced to 0, no gating) | 231,974 | 1487 | 0 | +6.81 | +0.109 | 0 | 0 | 5 |

## Power, random 2:4 workload (mW)

| Variant | Total | Clock | Sequential | Combinational | vs own baseline |
|---|---|---|---|---|---|
| sparse_base | 12.00 | 2.87 | 3.40 | 5.70 | - |
| sparse_cg | 11.80 | 3.65 | 2.54 | 5.61 | -1.7% |
| sparse_zscg | 9.41 | 3.08 | 2.20 | 4.13 | -21.6% |
| dense_base | 15.80 | 3.83 | 3.72 | 8.24 | - |
| dense_zscg | 10.80 | 3.37 | 2.27 | 5.17 | -31.6% |
| sparse_v1iso | 11.90 | 2.87 | 3.38 | 5.63 | -0.8% |

## Power, real MLP layer 1 workload (mW)

| Variant | Total | Clock | Sequential | Combinational | vs own baseline |
|---|---|---|---|---|---|
| sparse_base | 10.60 | 2.87 | 3.18 | 4.51 | - |
| sparse_cg | 10.50 | 3.65 | 2.35 | 4.47 | -0.9% |
| sparse_zscg | 8.53 | 3.03 | 2.00 | 3.50 | -19.5% |
| dense_base | 13.50 | 3.83 | 3.50 | 6.15 | - |
| dense_zscg | 9.55 | 3.32 | 2.05 | 4.18 | -29.3% |
| sparse_v1iso | 10.50 | 2.87 | 3.16 | 4.50 | -0.9% |

## 2:4 sparse vs dense (same feature level)

| Feature level | Logic area | Power, random | Power, real |
|---|---|---|---|
| no zero-skip / no gating | -40.3% | -24.1% | -21.5% |
| zero-skip clock gating | -35.6% | -12.9% | -10.7% |
