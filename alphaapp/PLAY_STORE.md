# Play Store compliance pack — Alpha app (network.alphacoin.app)

## App details

- **App name:** Alpha Blockchain
- **Package:** `network.alphacoin.app` (debug builds add `.debug`)
- **Category:** Finance → Cryptocurrency wallet (self-custody)
- **Content rating:** Everyone (no user-generated content, no social features)
- **Target audience:** Adults only — set "Not designed for children" in Play Console

## Declarations

### Financial features
- The app is a **non-custodial wallet**: keys are generated on-device and
  never leave it. We never hold user funds.
- **No trading inside the app** — no buy/sell, no swap, no fiat on/off ramp.
  Market tab shows prices/charts only.
- **Delegated Stake** — users bond their own ALPHA to a validator and earn a
  protocol-level reward share (~80%). This is on-chain consensus staking,
  not a custodial service and not a promised yield. Disclose as
  "financial features: staking/delegation" in Play Console.
- **Light-node rewards** — optional heartbeat program pays an equal share of
  a daily ALPHA pool to devices that stay online and pass block-hash
  challenges. Disclose under "rewards"/promotions; do NOT advertise a fixed
  or guaranteed APY anywhere (store listing, screenshots, description).

### Permissions
- `INTERNET`, `ACCESS_NETWORK_STATE` only. No location, contacts, camera,
  storage, or background-location permissions.

### Data safety form (Play Console)

| Data type | Collected? | Shared? | Notes |
|---|---|---|---|
| Wallet address / public keys | Yes | No | Public chain data; needed for balances |
| Device ID (random UUID) | Yes (optional) | No | Only if light-node rewards enabled |
| Heartbeat timestamps / challenge results | Yes (optional) | No | Reward eligibility only |
| IP address | Transient | No | Standard server logs, not stored per-user |
| Private keys / seed phrase | **No** | No | Never transmitted |
| Location / contacts / photos | No | No | — |
| Crash logs / analytics | No | No | Not implemented |

Answer "Yes" to: collects data, data encrypted in transit (HTTPS to
alphacoin.network; cleartext only for the direct-IP fallback endpoint —
consider removing `http://68.178.163.58` from release endpoints or
terminating TLS on it). Answer "No" to: data shared with third parties
for their own purposes, data used for advertising.

### Privacy policy URL
`https://alphacoin.network/privacy.html` (created — deploy with website).

### Store listing draft

- **Short description:** Self-custody ALPHA wallet — send, receive, stake,
  and explore the Alpha Blockchain. Your keys never leave your phone.
- **Full description:** cover wallet, market charts, explorer, miner
  monitoring, validator/delegated stake, optional light-node rewards.
  Must include: "Rewards are not guaranteed and depend on network
  participation; past performance is not indicative of future rewards."

## Before submission checklist

- [ ] Signed release AAB (`./gradlew :app:bundleRelease`) with upload key
- [ ] Privacy policy live at alphacoin.network/privacy.html
- [ ] Data safety form completed per table above
- [ ] Content rating questionnaire (IARC) — Everyone
- [ ] Target API level ≥ 35 (already targetSdk 35)
- [ ] Remove `.debug` applicationIdSuffix concern — release uses clean id
- [ ] Legal sign-off on delegated-stake and reward wording (FIU-IND review)
- [ ] Fund pool address `alpha1qd5j3ahu282czery4c4dxtzumn794v6dm8q29qu`
      and schedule `python alpha/poolpayout.py` daily via cron
- [ ] Play Integrity API hookup for reward eligibility (anti-sybil) —
      TODO before enabling rewards in production
