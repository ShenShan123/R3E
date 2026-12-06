# Rebuilt localisation results

| case_id | algorithm | truth line(s) | first hit | Top-1 | Top-5 | status | seconds |
|---|---|---|---:|---|---|---|---:|
| alu_1 | tarsel | 12,13 | 7 | no | no | success | 29 |
| alu_1 | wit_hw | 12,13 | 2 | no | yes | success | 3 |
| alu_2 | tarsel | 22 | 1 | yes | yes | success | 29 |
| alu_2 | wit_hw | 22 | 1 | yes | yes | success | 3 |
| alu_3 | tarsel | 26 | 1 | yes | yes | success | 29 |
| alu_3 | wit_hw | 26 | 4 | no | yes | success | 2 |
| alu_4 | tarsel | 32 | 5 | no | yes | success | 28 |
| alu_4 | wit_hw | 32 | 6 | no | no | success | 3 |
| counter-1 | tarsel | 44 | 2 | no | yes | success | 29 |
| counter-1 | wit_hw | 44 | 1 | yes | yes | success | 3 |
| counter-2 | tarsel | 50 | 9 | no | no | success | 28 |
| counter-2 | wit_hw | 50 | 1 | yes | yes | success | 3 |
| counter-3 | tarsel | 39 | none | no | no | success | 29 |
| counter-3 | wit_hw | 39 | none | no | no | success | 3 |
| fsm_16-1 | tarsel | 79 | 43 | no | no | success | 29 |
| fsm_16-1 | wit_hw | 79 | 7 | no | no | success | 3 |
| fsm_16-2 | tarsel | 101 | 52 | no | no | success | 29 |
| fsm_16-2 | wit_hw | 101 | 2 | no | yes | success | 3 |
| fsm_16-3 | tarsel | 88 | 48 | no | no | success | 29 |
| fsm_16-3 | wit_hw | 88 | 9 | no | no | success | 3 |

| algorithm | Top-1 | Top-5 | success | timeout | error | mean seconds |
|---|---:|---:|---:|---:|---:|---:|
| tarsel | 2/10 | 4/10 | 10 | 0 | 0 | 28.8 |
| wit_hw | 3/10 | 6/10 | 10 | 0 | 0 | 2.9 |
