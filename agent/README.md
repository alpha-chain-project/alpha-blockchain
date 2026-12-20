# ALPHA Universal Node Agent

Professional desktop control panel + device API for the ALPHA Blockchain
ecosystem — a **multi-machine hub**. Install it on every PC/Mac that mines
or runs a node; each instance manages its own four modules and can be
paired into any other agent (or the Android app) for centralized
monitoring and control.

## Hub model (how it's meant to be used)

```
        ┌──────────── ALPHA Node Agent (hub PC) ────────────┐
        │  Devices tab: PC-1, PC-2, Laptop, VPS …           │
        └───────┬──────────┬──────────┬────────────────────┘
                │ :8787     │ :8787     │ SSH/API
        ┌───────▼───┐ ┌────▼─────┐ ┌──▼──────────┐
        │ Agent on  │ │ Agent on │ │ Android APK │
        │ Mining PC │ │ MacBook  │ │ Devices tab │
        │ node+mine │ │ node+mine│ │             │
        └───────────┘ └──────────┘ └─────────────┘
```

- If a node or miner is already running, the agent detects it, switches
  to **local mode**, and attaches. Closing the agent leaves those
  processes running.
- Same Wi-Fi: the mining PC appears under **Nearby**. Click **Connect**,
  then **Allow** on the mining PC.
- Another network: copy **Agent ID** and the **pairing code** from the
  mining PC dashboard, then Connect on the other PC. No token copy-paste.
- The Android app pairs with the same-Wi-Fi URL and pairing code.
- **remote mode** remains for driving the production VPS systemd
  services over SSH when no agent is installed there.

## Alerts & auto-start

- **Alerts** — the agent watches module up/down transitions and shows them
  on the Dashboard. Optionally set an alert webhook URL (Settings) — any
  URL that accepts `POST {"text": "..."}` (Telegram/Slack/Discord bots,
  healthchecks, etc.) gets notified on failures and recoveries.
- **Auto-start on boot** — Settings → "Start agent automatically on
  Windows boot" writes a registry Run key. "Start all modules when the
  agent launches" optionally brings node/miner/validator/web up too.

## What it does (all real, nothing simulated)

- **Dashboard** — live mainnet stats (height, supply, difficulty, hashrate,
  peers, mempool) from `alphacoin.network/api`
- **This machine** — Start / Stop / Restart each module, Start All /
  Stop All, live metrics, real logs
- **Devices** — pair unlimited agents; per-machine module status and
  remote start/stop
- **Remote mode (default)** — controls the VPS systemd services over SSH
  (`systemctl --user`), reads logs from `journalctl`, host stats via SSH
- **Local mode** — spawns `alphad.py`, `stratum_miner.py`, validator node and
  `alphaweb.py` as local processes with captured logs and auto-restart
- **System Monitor** — local CPU/RAM/disk/network (psutil) + remote host stats

## Run

```bash
pip install -r requirements.txt
python alpha_agent.py
```

First run creates `config.json`. Defaults are pre-filled for the production
VPS (`68.178.163.58`, user `alphabetin`, key `~/.ssh/id_ed25519`).

## Pair devices (PC, Mac, Android)

1. On the mining PC, start the node and miner, then open the agent.
   It attaches automatically and shows Agent ID plus a pairing code.
2. Same Wi-Fi: on the other PC open **Devices** and click **Connect**
   next to the mining PC. Allow the request on the mining PC.
3. Another network: on the other PC enter that Agent ID and pairing code.
4. Android, same Wi-Fi: Devices → URL + pairing code.

The old downloaded agent does not include this flow. Use the rebuilt
`agent/dist/ALPHA-Node-Agent.exe`.

## Security notes

- SSH key auth only; no passwords stored
- Agent API requires `Authorization: Bearer <token>` on status/control
- Validator signing keys stay on the server — the agent never reads,
  copies, or transmits them
- RPC stays localhost-bound; the agent uses `alpha_cli.py` over SSH
  and the public read-only REST API

## Files

| File | Purpose |
|---|---|
| `alpha_agent.py` | Desktop GUI (tkinter, dark theme) |
| `agent_core.py` | Backend: SSH/local control, metrics, monitor |
| `agent_api.py` | Device-facing HTTP API (`:8787`, token auth) |
| `config.json` | User settings (auto-created) |
