#!/usr/bin/env bash
# Sync the public node-release files from the live deployment tree
# ($SRC) into the public GitHub repo (alpha-chain-project/alpha-blockchain).
#
# Only whitelisted paths are copied — private ops (agent/, market/,
# trade desks, keys, datadirs, pool wallet) never leave this machine.
# Designed to run daily from cron on the VPS.
#
# Auth: expects ~/.github_token containing a PAT with contents:write on
# the repo (chmod 600). Never echoed or logged.
#
# Usage:  bash scripts/sync_public_repo.sh [--dry-run]
set -euo pipefail

SRC="${SRC:-$HOME/alpha-v2}"
DST="${DST:-$HOME/alpha-public}"
REPO="https://github.com/alpha-chain-project/alpha-blockchain.git"
TOKEN_FILE="$HOME/.github_token"
DRY_RUN=0
[ "${1:-}" = "--dry-run" ] && DRY_RUN=1

# ---- whitelist: everything a node runner / app builder needs ----
PATHS="alpha alphad.py alpha_cli.py alphaweb.py alpha_wallet_gen.py \
mine_alpha.py pool_miner.py stratum_miner.py multisig_setup.py \
website docs tests tools scripts mobile examples brand bundle-src \
alphaapp requirements.txt README.md LICENSE LICENSE-APACHE LICENSE-CC0 \
CHANGELOG.md VALIDATOR_SETUP.md .gitignore .github deploy_vps.sh"

# ---- never copy, even inside whitelisted dirs ----
EXCLUDES=(
  --exclude='__pycache__' --exclude='*.pyc' --exclude='node_modules'
  --exclude='.gradle' --exclude='build/' --exclude='dist/' --exclude='dist-zip/'
  --exclude='*.key' --exclude='*.secret' --exclude='*.pem' --exclude='.env*'
  --exclude='*.log' --exclude='.cookie' --exclude='wallet.json'
  --exclude='pool-data' --exclude='data-*/' --exclude='demo-data*/'
  --exclude='*.apk' --exclude='*.aab' --exclude='local.properties'
  --exclude='*.exe' --exclude='*.spec' --exclude='.DS_Store'
  --exclude='hs_err_pid*.log' --exclude='replay_pid*.log'
  --exclude='support.db' --exclude='faucet_state.json'
  --exclude='.tmp_wallets' --exclude='community_*.json'
  # private-ops files that live inside whitelisted dirs — never publish
  --exclude='tools/_*' --exclude='tools/x_autopost.py'
  --exclude='tools/discord_autopost.py' --exclude='tools/telegram_autopost.py'
  --exclude='tools/github_autopost.py' --exclude='tools/community_daily.py'
  --exclude='tools/install_daily_posts_cron.py' --exclude='tools/deploy_bep20.py'
  --exclude='tools/AlphaToken.sol' --exclude='tools/mnemonic_to_bsc_key.py'
  --exclude='tools/alpha-tg-bot.service'
  --exclude='mobile/android-backup-pre-qr'
  --exclude='website/admin.html'
  --exclude='tests/test_trade.py' --exclude='tests/test_tg_bot.py'
  --exclude='tests/test_community_autopost.py'
  # top-level private dirs (not whitelisted anyway — belt & suspenders)
  --exclude='agent/' --exclude='market/' --exclude='buy/' --exclude='alpha-relay/'
)

[ -d "$SRC" ] || { echo "source $SRC missing"; exit 1; }

# clone or update the public repo (token only for push; clone is public)
if [ ! -d "$DST/.git" ]; then
  git clone --depth 50 "$REPO" "$DST"
fi
cd "$DST"
git fetch --depth 50 origin master
git checkout -q master
git reset -q --hard origin/master

# overlay whitelisted files from the live tree
for p in $PATHS; do
  [ -e "$SRC/$p" ] || continue
  rsync -a --delete "${EXCLUDES[@]}" "$SRC/$p" "$DST/"
done

# remove tracked files that are no longer whitelisted/present upstream
git add -A
if git diff --cached --quiet; then
  echo "no changes — public repo already up to date"
  exit 0
fi

COUNT=$(git diff --cached --name-only | wc -l)
git -c user.name="alpha-release-bot" \
    -c user.email="release-bot@alphacoin.network" \
    commit -q -m "Sync node files from mainnet deployment ($(date -u +%Y-%m-%d))

$COUNT files updated."

if [ "$DRY_RUN" = "1" ]; then
  echo "dry-run — would push $COUNT file changes"
  exit 0
fi

[ -f "$TOKEN_FILE" ] || { echo "missing $TOKEN_FILE (PAT with contents:write)"; exit 1; }
TOKEN="$(cat "$TOKEN_FILE")"
git push "https://x-access-token:${TOKEN}@github.com/alpha-chain-project/alpha-blockchain.git" master
unset TOKEN
echo "pushed $COUNT file changes to public repo"
