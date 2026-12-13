# Supply audit — mainnet emission

Checked against `alpha/constants.py` and `tests/test_consensus.py`.

- Initial subsidy: 10 ALPHA (`ALPHA_INITIAL_SUBSIDY`).
- Halving interval: 1,051,200 blocks.
- Last issuance height: 10,334,400. Subsidy is 0 at and after that height.
- Cap: `MAX_MONEY` = 21,000,000 ALPHA exactly.

The naive series (10 ALPHA × 2 × 1,051,200) is 21,024,000 ALPHA. Era 9 is truncated so the integer sum of every block subsidy equals 21,000,000 ALPHA and not one satoshi more.

`test_mainnet_total_issuance_exactly_21m` sums each era. Subsidy is constant inside an era, so the running total at each era end is the highest total of every height in that era. The test asserts that total never exceeds the cap and finishes equal to it.

Coinbase validation rejects a block whose cumulative issuance would pass the cap, and it checks that before the UTXO set changes.

The 95/5 subsidy split and the 80/20 fee split move coins that were already issued. They do not mint extra ALPHA. Those ratios are asserted in `tests/test_pos.py`.
