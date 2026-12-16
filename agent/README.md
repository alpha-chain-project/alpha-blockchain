# ALPHA Universal Node Agent

Professional desktop control panel + device API for the ALPHA Blockchain
ecosystem. Manages four modules independently — **Full Node, Mining Engine,
Validator, Website/API** — with live status, logs, and start/stop/restart.

## What it does (all real, nothing simulated)

- **Dashboard** — live mainnet stats (height, supply, difficulty, hashrate,
  peers, mempool) from `alphacoin.network/api`
- **Module control** — Start / Stop / Restart each module, Start All / Stop All
- **Remote mode (default)** — controls the VPS systemd services over SSH
  (`systemctl --user`), reads logs from `journalctl`, host stats via SSH
- **Local mode** — spawns `alphad.py`, `stratum_miner.py`, validator node and
  `alphaweb.py` as local processes with captured logs and auto-restart
- **System Monitor** — local CPU/RAM/disk/network (psutil) + remote host stats
- **Device API** — HTTP server on `:8787` with bearer-token auth so the
  ALPHA Android app can monitor and control the same modules remotely

## Run

```bash
pip install -r requirements.txt
python alpha_agent.py
```

First run creates `config.json`. Defaults are pre-filled for the production
VPS (`68.178.163.58`, user `alphabetin`, key `~/.ssh/id_ed25519`).

## Pair the Android app

1. Agent → **Settings** tab shows `Agent API: http://<pc-ip>:8787` and a token.
2. Phone and PC must reach each other (same Wi-Fi/LAN, or Tailscale/VPN,
   or port-forward 8787 — token auth protects it).
3. ALPHA app → **Devices** tab → *Pair a device* → enter name, URL, token.

The app then shows live status for Node / Miner / Validator / Web and can
start or stop each module. The token is stored only on the phone
(AsyncStorage) and never sent anywhere except the agent itself.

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
