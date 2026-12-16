| Model (digits, 10 seeds) | Float | INT8 |
|---|---|---|
| Dense, 80 epochs | 97.69% +- 0.44 | 97.64% +- 0.51 |
| Dense, 80+40 epochs (equal budget) | 97.64% +- 0.37 | 97.67% +- 0.38 |
| 2:4 one-shot (no fine-tune) | 89.67% +- 4.16 | 89.76% +- 4.03 |
| 2:4, 80+40 epochs (fine-tuned) | 97.53% +- 0.39 | 97.49% +- 0.28 |

Paired INT8 gap (dense equal budget - 2:4), mean +- std over seeds: 0.18 +- 0.27 points (t = 2.1)
