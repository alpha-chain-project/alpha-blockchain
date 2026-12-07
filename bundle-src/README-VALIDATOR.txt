ALPHA VALIDATOR BUNDLE
======================
Node + guided validator wizard - no commands needed.

REQUIREMENTS
  - 105+ ALPHA coins (100 ALPHA bond + fees)
    Get ALPHA by mining or transfer to your web wallet:
    https://68.178.163.58.sslip.io/wallet.html
  - Always-on machine (~2 GB RAM, stable internet), ~30 min

HOW TO VALIDATE
  1. Extract this archive anywhere
  2. Run START-NODE - wait for sync
  3. Run the validator wizard (Windows: VALIDATOR-SETUP.bat /
     Mac+Linux: validator-setup.sh or .command)
     It creates your address, you send 105 ALPHA, it bonds
     automatically and binds your post-quantum key (required
     on mainnet)
  4. Keep the node online - earn by attesting checkpoints
     (~every 720 blocks)

Withdraw bond after unlock:
  alpha_cli poswithdraw "alpha1..." --chain main --datadir data-mainnet
