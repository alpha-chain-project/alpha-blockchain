# ALPHA Mobile App — UI/UX Redesign Plan

Based on the provided reference images (mining pools, wallets, node monitoring dashboards), we will enhance the existing ALPHA app with professional features while keeping the core functionality (wallet + mining + devices).

## Current Features
- Wallet (create/recover, send/receive, mining pool shares)
- Mining (pool mining, threads, status)
- Devices tab (agent pairing)

## Proposed New Features (inspired by reference images)

### 1. Home Screen (Portfolio Dashboard)
**Reference:** Images 1, 2 (wallet portfolio view)
- Total portfolio balance in USD
- Asset list with individual balances and percentage changes
- Quick actions: Send, Receive, Mining, Devices
- Activity summary (recent transactions)

### 2. Mining Dashboard
**Reference:** Images 3, 5 (DOTLINE, Hive OS)
- Hashrate chart (24h, 7d)
- Pool statistics (total hashrate, workers online)
- Worker/device list with individual stats
- Earnings overview (daily, weekly, monthly)
- Mining address display

### 3. Node Monitoring
**Reference:** Image 4 (Node dashboard)
- Remote node status (CPU, RAM, Network graphs)
- Sync status (height, peers)
- Validator status
- Alert notifications for node down/recovery

### 4. Transactions & Transfers
**Reference:** Image 3 (Transfer screen)
- Transaction history with status (pending/confirmed)
- Detailed transaction view
- Filter by type (send/receive/mining)

### 5. Security Enhancements
**Reference:** Biometric enable screen
- Biometric authentication (fingerprint/face)
- Auto-lock timeout
- PIN protection

### 6. Notifications (Firebase)
- Push notifications for:
  - Mining status changes
  - Node alerts
  - Transaction confirmations
  - Device pairing events

## Implementation Priority

### Phase 1 (Foundation)
- [ ] Firebase notifications setup
- [ ] New home screen layout
- [ ] Asset list with balance display

### Phase 2 (Mining)
- [ ] Mining dashboard with charts
- [ ] Pool statistics integration
- [ ] Worker list from Devices tab

### Phase 3 (Node Monitoring)
- [ ] Node stats visualization
- [ ] Alert integration
- [ ] Historical data graphs

### Phase 4 (Transactions)
- [ ] Transaction history screen
- [ ] Detailed transaction view
- [ ] Filters and search

### Phase 5 (Security)
- [ ] Biometric authentication
- [ ] PIN protection
- [ ] Auto-lock

## Design System

- **Colors:** Dark theme (dark blue/black backgrounds, green accents for positive, red for negative)
- **Typography:** Clean sans-serif for numbers, monospace for addresses
- **Components:** Cards for stats, graphs for trends, lists for items
- **Navigation:** Bottom tab bar (Home, Mining, Devices, Wallet, Settings)

## Firebase Integration

- **FCM for push notifications**
- Device token registration on app start
- Topic-based subscriptions (mining, node, wallet)

## Next Steps

Aapko batao kaunse features sabse important hain, main unhe implement karunga:
1. Portfolio dashboard (total balance + asset list)
2. Mining dashboard (hashrate charts + worker stats)
3. Node monitoring (CPU/RAM + alerts)
4. Transaction history
5. Biometric authentication

Ya main sab start kar do aur ek professional UI ban ke deta hoon?
