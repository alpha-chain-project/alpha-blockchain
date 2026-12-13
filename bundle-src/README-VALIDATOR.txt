ALPHA VALIDATOR
===============
Download, extract, then two double-clicks. No Python install.

WINDOWS
  1. Unzip this folder
  2. Double-click START-NODE-MAINNET.bat
     Leave that window open. Do not click inside it.
  3. Double-click VALIDATOR-SETUP.bat
  4. Send at least 105 ALPHA to the address it shows
  5. Leave the wizard open. It bonds after 100 confirmations.

The private key is created on this PC, in data-mainnet\wallet.json.
Copy that file somewhere safe before you bond.
There is no separate seed phrase unless you created one.

UNSTAKE
  After the bond's unlock height (1000 blocks), on this same PC:
  alpha_cli.exe poswithdraw "YOUR_ADDRESS" --chain main --datadir data-mainnet

Wallet for receiving coins to send in:
  https://alphacoin.network/wallet.html
