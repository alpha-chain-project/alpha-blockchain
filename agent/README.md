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

- Each machine runs the agent in **local mode** — it controls that
  machine's node / miner / validator / web processes and serves its
  token-authenticated API on `:8787`.
- Any agent's **Devices** tab (or the APK) pairs with the others by
  URL + token and shows every machine's live status with per-module
  Start / Stop.
- **Anywhere pairing (relay)** — devices on different networks worldwide
  pair by **Agent ID** instead of URL. Every agent makes an outbound
  connection to the relay on the VPS (`agent/relay.py`, port 8788) — no
  port forwarding, no VPN, no same-LAN requirement. Traffic is end-to-end
  token-authenticated; the relay only routes opaque frames.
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

1. On each machine run the agent — **Settings** shows
   `Agent API: http://<machine-ip>:8787` and its token.
2. On the hub agent → **Devices** tab → *Pair a device* → name, URL, token.
3. Same URL + token works in the Android app → **Devices** tab.

Machines must reach each other (same LAN/Wi-Fi, Tailscale/VPN, or
port-forward 8787 — token auth protects the API). To control a machine's
own modules, run the agent there in `local` mode (Settings → mode).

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
