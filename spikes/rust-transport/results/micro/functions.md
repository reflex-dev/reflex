| Function | Python | Rust | Python / Rust |
| --- | ---: | ---: | ---: |
| encode the delta of increment (90 bytes) | 1.37 us | 0.44 us | 3.14x |
| decode the delta of increment | 0.84 us | 0.33 us | 2.57x |
| encode the delta of 200 rows (7,779 bytes) | 54.09 us | 17.55 us | 3.08x |
| decode the delta of 200 rows | 50.43 us | 37.94 us | 1.33x |
| encode the delta of 2000 rows (82,779 bytes) | 529.66 us | 165.10 us | 3.21x |
| decode the delta of 2000 rows | 519.28 us | 414.77 us | 1.25x |
| decode an event frame (140 bytes) | 1.07 us | 0.49 us | 2.19x |
| build_delta and clean_state, one dirty var | 0.72 us | 0.87 us | 0.82x |
| build_delta and clean_state, two dirty vars | 0.82 us | 0.93 us | 0.88x |
| transaction id | 0.55 us | 0.04 us | 12.33x |
