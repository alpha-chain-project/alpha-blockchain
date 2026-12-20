"""ALPHA Universal Node Agent — desktop control panel.

Professional monitoring + management UI for Node / Miner / Validator / Web.
Run:  python alpha_agent.py
"""

import json
import queue
import threading
import time
import tkinter as tk
import urllib.error
import urllib.request
from tkinter import ttk, messagebox, scrolledtext

from agent_core import (AgentBackend, MODULES, MODULE_TITLES,
                        load_config, save_config, paired_agents,
                        add_paired_agent, remove_paired_agent,
                        PairedAgentClient)
from agent_api import AgentAPI
from agent_detect import (detect_local_runtime, lan_ip, ensure_firewall,
                          PairingService, DiscoveryService)
import agent_relay as relay
from charts import MetricsGrid, MultiChartPanel

# ---- theme -------------------------------------------------------------
BG = "#0d1117"
PANEL = "#161b22"
PANEL2 = "#1c2330"
FG = "#e6edf3"
DIM = "#8b949e"
ACCENT = "#58a6ff"
GREEN = "#3fb950"
RED = "#f85149"
AMBER = "#d29922"
BORDER = "#30363d"

MONO = ("Consolas", 9)
SANS = ("Segoe UI", 10)


def _post_json(url, payload, timeout=15):
    req = urllib.request.Request(
        url, data=json.dumps(payload).encode(), method="POST",
        headers={"Content-Type": "application/json",
                 "User-Agent": "alpha-agent-hub/1.0"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return json.loads(r.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        try:
            body = json.loads(e.read().decode("utf-8"))
            raise RuntimeError(body.get("error") or str(e))
        except RuntimeError:
            raise
        except Exception:
            raise RuntimeError(str(e))


class AgentApp(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title("ALPHA Node Agent")
        self.geometry("1180x720")
        self.minsize(960, 620)
        self.configure(bg=BG)

        self.cfg = load_config()
        self.runtime = detect_local_runtime()
        # A node already running on this PC always wins. Do not stay in
        # remote/VPS mode, and do not restart that node.
        if self.runtime.get("node") or self.runtime.get("miner"):
            self.cfg["mode"] = "local"
            node = self.runtime.get("node") or self.runtime.get("miner") or {}
            workdir = node.get("cwd") or node.get("exe_dir")
            if workdir:
                self.cfg.setdefault("local", {})["repo_dir"] = workdir
        elif not self.cfg.get("mode_locked"):
            self.cfg["mode"] = "local"
        if not self.cfg.get("agent_name"):
            try:
                self.cfg["agent_name"] = __import__("socket").gethostname()
            except Exception:
                self.cfg["agent_name"] = "ALPHA PC"
        self.backend = AgentBackend(self.cfg)
        self.pairing = PairingService()
        self.agent_api = AgentAPI(self.backend, self.cfg, pairing=self.pairing)
        self.agent_api.start()
        ensure_firewall(self.agent_api.port)
        save_config(self.cfg)   # persist generated agent_id etc.
        self.discovery = DiscoveryService(self._beacon_payload)
        self.discovery.start()
        self.pairing.on_request = self._on_pair_request
        # register this machine on the relay (NAT traversal for remote pairing)
        try:
            self.relay_agent = relay.start_relay_agent(
                self.cfg, self.backend, pairing=self.pairing)
        except Exception:
            self.relay_agent = None
        self.alert_watcher = relay.AlertWatcher(
            cooldown=self.cfg.get("alerts", {}).get("cooldown_sec", 300))
        self.alert_events = []
        self.ui_queue = queue.Queue()
        self.current_page = "dashboard"
        self.log_lines = {m: [] for m in MODULES}
        self._build_style()
        self._build_layout()
        self._nav("dashboard")
        self.protocol("WM_DELETE_WINDOW", self._on_close)
        self._start_workers()

    # ---------- styling ----------
    def _build_style(self):
        s = ttk.Style(self)
        try:
            s.theme_use("clam")
        except Exception:
            pass
        s.configure(".", background=BG, foreground=FG, fieldbackground=PANEL,
                    bordercolor=BORDER, lightcolor=BG, darkcolor=BG)
        s.configure("TFrame", background=BG)
        s.configure("Panel.TFrame", background=PANEL)
        s.configure("Panel2.TFrame", background=PANEL2)
        s.configure("TLabel", background=BG, foreground=FG, font=SANS)
        s.configure("Dim.TLabel", foreground=DIM)
        s.configure("Title.TLabel", font=("Segoe UI", 16, "bold"))
        s.configure("Sub.TLabel", foreground=DIM)
        s.configure("Card.TLabel", font=("Segoe UI", 11, "bold"))
        s.configure("Metric.TLabel", font=("Consolas", 15, "bold"))
        s.configure("TButton", font=SANS, padding=(14, 7))
        s.map("TButton",
              background=[("active", "#2a3340")],
              foreground=[("active", FG)])
        s.configure("Start.TButton", background="#1f6f43", foreground="white")
        s.map("Start.TButton", background=[("active", "#27874f")])
        s.configure("Stop.TButton", background="#8f2d2d", foreground="white")
        s.map("Stop.TButton", background=[("active", "#a83a3a")])
        s.configure("Nav.TButton", anchor="w", padding=(16, 10),
                    font=("Segoe UI", 10))
        s.map("Nav.TButton",
              background=[("active", PANEL2)],
              foreground=[("active", ACCENT)])
        s.configure("Treeview", background=PANEL, fieldbackground=PANEL,
                    foreground=FG, rowheight=24, font=MONO)
        s.configure("Treeview.Heading", background=PANEL2, foreground=DIM,
                    font=("Segoe UI", 9, "bold"))
        s.map("Treeview", background=[("selected", "#26405f")])

    # ---------- layout ----------
    def _build_layout(self):
        self.sidebar = ttk.Frame(self, width=190, style="Panel.TFrame")
        self.sidebar.pack(side="left", fill="y")
        self.sidebar.pack_propagate(False)

        hdr = ttk.Frame(self.sidebar, style="Panel.TFrame")
        hdr.pack(fill="x", pady=(18, 6), padx=16)
        ttk.Label(hdr, text="ALPHA", style="Title.TLabel").pack(anchor="w")
        ttk.Label(hdr, text="Node Agent", style="Sub.TLabel").pack(anchor="w")

        self.nav_btns = {}
        for key, label in [("dashboard", "Dashboard"), ("devices", "Devices"),
                           ("node", "Node"), ("miner", "Miner"),
                           ("validator", "Validator"),
                           ("monitor", "System Monitor"),
                           ("settings", "Settings")]:
            b = ttk.Button(self.sidebar, text=label, style="Nav.TButton",
                           command=lambda k=key: self._nav(k))
            b.pack(fill="x", padx=10, pady=2)
            self.nav_btns[key] = b

        self.mode_lbl = ttk.Label(self.sidebar, text="", style="Sub.TLabel")
        self.mode_lbl.pack(side="bottom", pady=12, padx=16, anchor="w")

        self.main = ttk.Frame(self)
        self.main.pack(side="left", fill="both", expand=True)
        self.pages = {}
        for key in ["dashboard", "devices", "node", "miner", "validator",
                    "monitor", "settings"]:
            fr = ttk.Frame(self.main, style="Panel.TFrame")
            fr.place(relx=0, rely=0, relwidth=1, relheight=1)
            self.pages[key] = fr

        self._build_dashboard()
        self._build_devices()
        for m in ("node", "miner", "validator"):
            self._build_module_page(m)
        self._build_monitor()
        self._build_settings()

    # ---------- dashboard ----------
    def _build_dashboard(self):
        p = self.pages["dashboard"]
        top = ttk.Frame(p, style="Panel.TFrame")
        top.pack(fill="x", padx=18, pady=(16, 8))
        ttk.Label(top, text="Network Overview", style="Title.TLabel").pack(
            side="left")
        self.dash_mode = ttk.Label(top, text="", style="Sub.TLabel")
        self.dash_mode.pack(side="right")

        self.connect_card = ttk.Frame(p, style="Panel2.TFrame", padding=14)
        self.connect_card.pack(fill="x", padx=18, pady=(0, 10))
        self.connect_title = ttk.Label(
            self.connect_card, text="This PC", style="Card.TLabel")
        self.connect_title.pack(anchor="w")
        self.connect_status = ttk.Label(
            self.connect_card, text="", style="Sub.TLabel", justify="left")
        self.connect_status.pack(anchor="w", pady=(4, 8))
        pair_row = ttk.Frame(self.connect_card, style="Panel2.TFrame")
        pair_row.pack(fill="x")
        self.connect_pair = ttk.Label(
            pair_row, text="", style="Sub.TLabel", font=MONO, justify="left")
        self.connect_pair.pack(side="left")
        ttk.Button(pair_row, text="Copy Agent ID",
                   command=self._copy_agent_id).pack(side="right", padx=(8, 0))
        ttk.Button(pair_row, text="Copy pairing code",
                   command=self._copy_pair_code).pack(side="right")
        self.connect_hint = ttk.Label(
            self.connect_card, text="", style="Sub.TLabel", justify="left")
        self.connect_hint.pack(anchor="w", pady=(8, 0))
        qr_row = ttk.Frame(self.connect_card, style="Panel2.TFrame")
        qr_row.pack(fill="x", pady=(10, 0))
        self.qr_label = tk.Label(qr_row, bg=PANEL2, bd=0)
        self.qr_label.pack(side="left")
        ttk.Label(qr_row,
                  text="Phone pairing\nOpen the Alpha app → Devices → Scan QR.\n"
                       "The code refreshes automatically.",
                  style="Sub.TLabel", justify="left").pack(side="left", padx=12)
        self._qr_photo = None
        self._refresh_connect_banner()

        cards = ttk.Frame(p, style="Panel.TFrame")
        cards.pack(fill="x", padx=18)
        self.dash_cards = {}
        for i, (key, title) in enumerate(
                [("height", "Height"), ("supply", "Supply"),
                 ("difficulty", "Difficulty"), ("hashrate", "Hashrate"),
                 ("peers", "Peers"), ("mempool", "Mempool")]):
            c = ttk.Frame(cards, style="Panel2.TFrame", padding=12)
            c.grid(row=0, column=i, padx=6, pady=6, sticky="nsew")
            cards.columnconfigure(i, weight=1)
            ttk.Label(c, text=title.upper(), style="Dim.TLabel",
                      font=("Segoe UI", 8, "bold")).pack(anchor="w")
            v = ttk.Label(c, text="—", style="Metric.TLabel")
            v.pack(anchor="w", pady=(4, 0))
            self.dash_cards[key] = v

        # system metrics charts
        ttk.Label(p, text="System Metrics", style="Card.TLabel").pack(
            anchor="w", padx=22, pady=(14, 4))
        self.sys_metrics = MetricsGrid(p, [
            ("cpu", "CPU", "%"),
            ("ram", "RAM", "%"),
            ("disk", "Disk", "%"),
            ("network", "Network", "KB/s"),
        ])
        self.sys_metrics.pack(fill="x", padx=18, pady=(0, 12))

        ttk.Label(p, text="Charts (Live)", style="Card.TLabel").pack(
            anchor="w", padx=22, pady=(8, 4))
        self.charts_panel = MultiChartPanel(p, [
            ("Hashrate (kH/s)", "hashrate", 60),
            ("CPU %", "cpu", 60),
            ("RAM %", "ram", 60),
        ])
        self.charts_panel.pack(fill="x", padx=18, pady=(0, 12))

        # module status table
        ttk.Label(p, text="Modules", style="Card.TLabel").pack(
            anchor="w", padx=22, pady=(14, 4))
        cols = ("module", "status", "pid", "detail")
        self.dash_tree = ttk.Treeview(p, columns=cols, show="headings",
                                      height=5)
        for c, w, t in [("module", 140, "Module"), ("status", 110, "Status"),
                        ("pid", 90, "PID"), ("detail", 420, "Detail")]:
            self.dash_tree.heading(c, text=t)
            self.dash_tree.column(c, width=w, anchor="w")
        self.dash_tree.pack(fill="x", padx=18, pady=(0, 10))

        btns = ttk.Frame(p, style="Panel.TFrame")
        btns.pack(fill="x", padx=18, pady=(0, 16))
        ttk.Button(btns, text="Start All", style="Start.TButton",
                   command=lambda: self._action_all("start")).pack(side="left")
        ttk.Button(btns, text="Stop All", style="Stop.TButton",
                   command=self._confirm_stop_all).pack(side="left", padx=8)
        ttk.Button(btns, text="Refresh Now",
                   command=self._refresh_once).pack(side="left")

        self.alert_box = ttk.Label(p, text="", style="Sub.TLabel",
                                   font=MONO, justify="left")
        self.alert_box.pack(anchor="w", padx=22, pady=(10, 16))

    # ---------- devices (multi-machine hub) ----------
    def _build_devices(self):
        p = self.pages["devices"]
        self.paired_status = {}
        self.devices_widgets = {}
        self.local_rows = {}

        outer = ttk.Frame(p, style="Panel.TFrame")
        outer.pack(fill="both", expand=True)

        # scrollable canvas
        canvas = tk.Canvas(outer, bg=BG, highlightthickness=0, bd=0)
        vsb = ttk.Scrollbar(outer, orient="vertical", command=canvas.yview)
        canvas.configure(yscrollcommand=vsb.set)
        vsb.pack(side="right", fill="y")
        canvas.pack(side="left", fill="both", expand=True)
        inner = ttk.Frame(canvas, style="Panel.TFrame")
        win = canvas.create_window((0, 0), window=inner, anchor="nw")
        inner.bind("<Configure>",
                   lambda e: canvas.configure(scrollregion=canvas.bbox("all")))
        canvas.bind("<Configure>",
                    lambda e: canvas.itemconfigure(win, width=e.width))
        canvas.bind_all("<MouseWheel>",
                        lambda e: canvas.yview_scroll(int(-e.delta / 120), "units"))
        self._devices_inner = inner

        ttk.Label(inner, text="Devices", style="Title.TLabel").pack(
            anchor="w", padx=18, pady=(16, 4))
        ttk.Label(inner,
                  text="Nearby mining PCs appear automatically. Connect, then "
                       "Allow on that PC. From another network, use Agent ID "
                       "and the pairing code shown on its dashboard.",
                  style="Sub.TLabel").pack(anchor="w", padx=18, pady=(0, 10))

        # ---- my device ----
        self._card(inner, "MY DEVICE")
        self._local_card = ttk.Frame(inner, style="Panel2.TFrame", padding=10)
        self._local_card.pack(fill="x", padx=18, pady=(0, 12))
        head = ttk.Frame(self._local_card, style="Panel2.TFrame")
        head.pack(fill="x", pady=(0, 8))
        self.my_device_name = ttk.Label(
            head, text=self.cfg.get("agent_name") or "This PC",
            style="Card.TLabel")
        self.my_device_name.pack(side="left")
        self.my_device_state = ttk.Label(head, text="", style="Sub.TLabel")
        self.my_device_state.pack(side="left", padx=10)
        self.my_device_btn = ttk.Button(
            head, text="Connect", style="Start.TButton",
            command=self._connect_my_device)
        self.my_device_btn.pack(side="right")
        for m in MODULES:
            self._module_row(self._local_card, "local:" + m, MODULE_TITLES[m],
                             lambda act, mod=m: self._local_action(mod, act))

        # ---- paired devices ----
        self._card(inner, "PAIRED DEVICES")
        self._paired_box = ttk.Frame(inner, style="Panel.TFrame")
        self._paired_box.pack(fill="x", padx=18)
        self._render_paired()

        # ---- nearby devices ----
        self._card(inner, "NEARBY ON THIS NETWORK")
        self._nearby_box = ttk.Frame(inner, style="Panel.TFrame")
        self._nearby_box.pack(fill="x", padx=18, pady=(0, 12))
        self._render_nearby([])

        # ---- pair from anywhere ----
        self._card(inner, "CONNECT FROM ANOTHER NETWORK")
        addf = ttk.Frame(inner, style="Panel2.TFrame", padding=12)
        addf.pack(fill="x", padx=18, pady=(0, 8))
        self.dev_name = tk.StringVar()
        self.dev_url = tk.StringVar()
        self.dev_token = tk.StringVar()
        self.dev_agentid = tk.StringVar()
        self.dev_code = tk.StringVar()
        ttk.Label(addf, text="Name (optional)", style="Dim.TLabel").pack(anchor="w")
        ttk.Entry(addf, textvariable=self.dev_name).pack(
            anchor="w", pady=(2, 8), fill="x")
        ttk.Label(addf, text="Agent ID from the mining PC dashboard",
                  style="Dim.TLabel").pack(anchor="w")
        ttk.Entry(addf, textvariable=self.dev_agentid).pack(
            anchor="w", pady=(2, 8), fill="x")
        ttk.Label(addf, text="6-digit pairing code from that dashboard",
                  style="Dim.TLabel").pack(anchor="w")
        ttk.Entry(addf, textvariable=self.dev_code).pack(
            anchor="w", pady=(2, 8), fill="x")
        ttk.Button(addf, text="Connect", style="Start.TButton",
                   command=self._pair_device).pack(anchor="w")
        self.pair_msg = ttk.Label(addf, text="", style="Sub.TLabel")
        self.pair_msg.pack(anchor="w", pady=(6, 0))

        self._adv_open = False
        ttk.Button(inner, text="Advanced pairing",
                   command=self._toggle_advanced_pair).pack(
            anchor="w", padx=18, pady=(4, 4))
        self._adv_frame = ttk.Frame(inner, style="Panel2.TFrame", padding=12)
        ttk.Label(self._adv_frame, text="Same-network URL",
                  style="Dim.TLabel").pack(anchor="w")
        ttk.Entry(self._adv_frame, textvariable=self.dev_url).pack(
            anchor="w", pady=(2, 8), fill="x")
        ttk.Label(self._adv_frame, text="Token (legacy)",
                  style="Dim.TLabel").pack(anchor="w")
        ttk.Entry(self._adv_frame, textvariable=self.dev_token, show="*").pack(
            anchor="w", pady=(2, 8), fill="x")
        ttk.Button(self._adv_frame, text="Pair with URL",
                   command=self._pair_device).pack(anchor="w")
        ttk.Label(inner, text="", style="Sub.TLabel").pack(
            anchor="w", padx=18, pady=(0, 16))
        self._refresh_my_device()

    def _card(self, parent, title):
        ttk.Label(parent, text=title, style="Card.TLabel").pack(
            anchor="w", padx=18, pady=(12, 4))

    def _module_row(self, parent, row_id, title, ctl_cb):
        """ctl_cb(action) performs start/stop; returns via _row_ctl map."""
        row = ttk.Frame(parent, style="Panel2.TFrame")
        row.pack(fill="x", pady=3)
        dot = tk.Label(row, text="●", fg=DIM, bg=PANEL2, font=("Segoe UI", 12))
        dot.pack(side="left", padx=(10, 6))
        ttk.Label(row, text=title, width=14).pack(side="left")
        meta = ttk.Label(row, text="—", style="Sub.TLabel", font=MONO)
        meta.pack(side="left", padx=8)
        btn = ttk.Button(row, text="Start", width=8,
                         command=lambda rid=row_id: self._row_action(rid, "start"))
        btn.pack(side="right", padx=8, pady=4)
        stop = ttk.Button(row, text="Stop", width=8,
                          command=lambda rid=row_id: self._row_action(rid, "stop"))
        stop.pack(side="right", pady=4)
        self._row_refs = getattr(self, "_row_refs", {})
        self._row_refs[row_id] = {"dot": dot, "meta": meta, "btn": btn,
                                  "stop": stop, "title": title,
                                  "ctl": ctl_cb}
        return row

    # row actions ------------------------------------------------------
    def _row_action(self, row_id, action):
        refs = self._row_refs.get(row_id)
        if not refs:
            return
        cb = refs.get("ctl")
        if cb:
            cb(action)

    def _local_action(self, module, action):
        if action == "stop" and not messagebox.askyesno(
                "Confirm", f"Stop {MODULE_TITLES[module]} on this PC?"):
            return
        def work():
            self.backend.use_local()
            ok, msg = self.backend.local.start(module) if action == "start" \
                else self.backend.local.stop(module) if action == "stop" \
                else (False, "unknown action")
            if action == "restart":
                self.backend.local.stop(module)
                time.sleep(1)
                ok, msg = self.backend.local.start(module)
            self.ui_queue.put(("local_ctl", module, action, ok, msg))
        threading.Thread(target=work, daemon=True).start()

    def _connect_my_device(self):
        runtime = self.backend.attach_local_if_running() or {}
        self.runtime = runtime
        if runtime.get("node") or runtime.get("miner"):
            save_config(self.cfg)
            self._refresh_my_device()
            self._toast("Connected to this PC")
        else:
            self.backend.use_local()
            self._refresh_my_device()
            self._toast("No local node found. Start the node, then Connect.")

    def _refresh_my_device(self):
        if not hasattr(self, "my_device_name"):
            return
        name = self.cfg.get("agent_name") or "This PC"
        self.my_device_name.config(text=name)
        node_on = bool((self.runtime or {}).get("node"))
        miner_on = bool((self.runtime or {}).get("miner"))
        if node_on or miner_on:
            bits = []
            if node_on:
                bits.append("node connected")
            if miner_on:
                bits.append("miner running")
            self.my_device_state.config(text=" · ".join(bits))
            self.my_device_btn.config(text="Connected", state="disabled")
        else:
            self.my_device_state.config(text="not connected")
            self.my_device_btn.config(text="Connect", state="normal")

    def _set_row(self, row_id, active, meta=""):
        refs = getattr(self, "_row_refs", {}).get(row_id)
        if not refs:
            return
        refs["dot"].config(fg=GREEN if active else DIM)
        refs["meta"].config(text=meta)
        if active:
            refs["btn"].config(state="disabled")
            refs["stop"].config(state="normal")
        else:
            refs["btn"].config(state="normal")
            refs["stop"].config(state="disabled")

    def _update_local_rows(self, module, st):
        try:
            st = self.backend.local.status(module)
        except Exception:
            pass
        active = bool(st.get("active"))
        meta = st.get("substate") or st.get("detail") or ""
        if st.get("pid"):
            meta += f" · pid {st['pid']}"
        met = getattr(self, "_last_metrics", {}).get(module) or {}
        if module == "node" and met.get("height") is not None:
            meta += f" · height {met['height']}"
            if met.get("connections") is not None:
                meta += f" · {met['connections']} peers"
        if module == "miner":
            if met.get("cpu") is not None:
                meta += f" · cpu {met['cpu']:.0f}%"
            if met.get("pending_alpha") is not None:
                meta += f" · {met['pending_alpha']:.2f} pending"
        self._set_row("local:" + module, active, meta)

    def _update_paired_rows(self, agent_id, st):
        w = self.devices_widgets.get(agent_id)
        if not w:
            return
        if "error" in st:
            for m in MODULES:
                self._set_row(f"agent:{agent_id}:{m}", False, "offline")
            return
        mods = st.get("modules", {})
        mets = st.get("metrics", {})
        for m in MODULES:
            mod = mods.get(m, {})
            active = bool(mod.get("active"))
            mt = ""
            if m == "node" and mets.get(m, {}).get("height") is not None:
                mt = f"h{mets[m]['height']}"
            elif m == "miner" and mets.get(m, {}).get("cpu") is not None:
                mt = f"{mets[m]['cpu']:.0f}% cpu"
            elif m == "miner" and mets.get(m, {}).get("pending_alpha") is not None:
                mt = f"{mets[m]['pending_alpha']:.1f} pend"
            elif m == "validator" and mets.get(m, {}).get("validators") is not None:
                mt = f"{mets[m]['validators']} val"
            elif m == "web" and mets.get(m, {}).get("http_status"):
                mt = f"http {mets[m]['http_status']}"
            self._set_row(f"agent:{agent_id}:{m}", active, mt)

    def _render_paired(self):
        for w in self._paired_box.winfo_children():
            w.destroy()
        agents = paired_agents(self.cfg)
        if not agents:
            ttk.Label(self._paired_box,
                      text="No devices paired yet. Use Nearby Connect, or Agent ID below.",
                      style="Sub.TLabel").pack(anchor="w", padx=12, pady=8)
            return
        for a in agents:
            card = ttk.Frame(self._paired_box, style="Panel2.TFrame",
                             padding=10)
            card.pack(fill="x", pady=4, padx=4)
            head = ttk.Frame(card, style="Panel2.TFrame")
            head.pack(fill="x")
            ttk.Label(head, text=a.get("name", a.get("baseUrl", "?")),
                      style="Card.TLabel").pack(side="left")
            ttk.Label(head, text=(a.get("baseUrl") or
                                  ("relay:" + a.get("agent_id", "?"))),
                      style="Sub.TLabel", font=MONO).pack(side="left", padx=10)
            ttk.Button(head, text="Remove", width=8,
                       command=lambda aid=a["id"]: self._unpair(aid)
                       ).pack(side="right")
            rows = {}
            for m in MODULES:
                rid = f"agent:{a['id']}:{m}"
                before = len(self._row_refs)
                self._module_row(card, rid, MODULE_TITLES[m],
                                 self._make_agent_ctl(a, m))
                rows[m] = self._row_refs[rid]
            self.devices_widgets[a["id"]] = {"rows": rows, "card": card}

    def _make_agent_ctl(self, agent, module):
        def ctl(action):
            def work():
                try:
                    r = relay.entry_control(self.cfg, agent, module, action)
                    self.ui_queue.put(("agent_ctl", agent["id"], module,
                                       action, bool(r.get("ok")),
                                       str(r.get("message", ""))))
                except Exception as e:
                    self.ui_queue.put(("agent_ctl", agent["id"], module,
                                       action, False, str(e)))
            threading.Thread(target=work, daemon=True).start()
        return ctl

    def _toggle_advanced_pair(self):
        self._adv_open = not self._adv_open
        if self._adv_open:
            self._adv_frame.pack(fill="x", padx=18, pady=(0, 16))
        else:
            self._adv_frame.pack_forget()

    def _copy_text(self, value, label):
        self.clipboard_clear()
        self.clipboard_append(value)
        self._toast(label + " copied")

    def _copy_agent_id(self):
        self._copy_text(relay.agent_id(self.cfg), "Agent ID")

    def _copy_pair_code(self):
        code, _left = self.pairing.refresh_code()
        self._copy_text(code, "Pairing code")

    def _pair_device(self):
        name = self.dev_name.get().strip()
        url = self.dev_url.get().strip()
        tok = self.dev_token.get().strip()
        aid = self.dev_agentid.get().strip()
        code = self.dev_code.get().strip()
        if aid and code:
            self.pair_msg.config(text="Connecting with Agent ID…")
        elif url and (code or tok):
            self.pair_msg.config(text="Connecting on this network…")
        elif aid and tok:
            self.pair_msg.config(text="Connecting with Agent ID…")
        else:
            self.pair_msg.config(
                text="Enter the mining PC Agent ID and pairing code")
            return
        def work():
            try:
                if aid and code:
                    data, err = relay.relay_pair_code(self.cfg, aid, code)
                    if err:
                        raise RuntimeError(err)
                    tok2 = (data or {}).get("token")
                    if not tok2:
                        raise RuntimeError("pair failed")
                    info = data or {}
                    self.ui_queue.put(("paired_ok", name or info.get("name"),
                                       "", tok2, info, aid))
                    return
                if aid and tok:
                    entry = {"relay": True, "agent_id": aid, "token": tok}
                    info, err = relay.entry_info(self.cfg, entry)
                    if err:
                        raise RuntimeError(err)
                    self.ui_queue.put(("paired_ok", name, "", tok, info, aid))
                    return
                if url and code and not tok:
                    paired = _post_json(
                        url.rstrip("/") + "/api/agent/pair-code",
                        {"code": code}, timeout=12)
                    tok2 = paired.get("token")
                    if not tok2:
                        raise RuntimeError(paired.get("error") or "pair failed")
                    info = PairedAgentClient(url, tok2).info()
                    self.ui_queue.put(("paired_ok", name, url, tok2, info, ""))
                    return
                if url and tok:
                    info = PairedAgentClient(url, tok).info()
                    self.ui_queue.put(("paired_ok", name, url, tok, info, ""))
                    return
                raise RuntimeError("Enter Agent ID and pairing code")
            except Exception as e:
                self.ui_queue.put(("paired_fail", str(e)))
        threading.Thread(target=work, daemon=True).start()

    def _beacon_payload(self):
        try:
            runtime = detect_local_runtime()
        except Exception:
            runtime = {}
        return {
            "agent_id": self.cfg.get("agent_id", ""),
            "name": self.cfg.get("agent_name") or "ALPHA PC",
            "port": self.agent_api.port,
            "mode": self.cfg.get("mode"),
            "node": bool(runtime.get("node")),
            "miner": bool(runtime.get("miner")),
            "lan_ip": lan_ip(),
        }

    def _refresh_connect_banner(self):
        if not hasattr(self, "connect_status"):
            return
        code, left = self.pairing.refresh_code()
        try:
            self.runtime = detect_local_runtime()
        except Exception:
            pass
        node = (self.runtime or {}).get("node") or {}
        miner = (self.runtime or {}).get("miner") or {}
        node_on = bool(node)
        miner_on = bool(miner)
        if node_on or miner_on:
            self.connect_title.config(text="Connected to this PC")
            lines = []
            if node_on:
                pid = node.get("pid") or "—"
                lines.append(f"Local node attached  ·  already running  ·  pid {pid}")
            else:
                lines.append("Local node not found")
            if miner_on:
                pid = miner.get("pid") or "—"
                lines.append(f"Miner attached  ·  already running  ·  pid {pid}")
            else:
                lines.append("Miner not found")
            lines.append("Closing this agent leaves node and miner running.")
            self.connect_status.config(text="\n".join(lines))
            self.connect_hint.config(
                text="On another PC, open Devices and enter this Agent ID "
                     "with the pairing code. Same Wi-Fi PCs can also click Connect.")
        else:
            self.connect_title.config(text="No local node on this PC")
            self.connect_status.config(
                text="Start the node and miner first, then reopen the agent.\n"
                     "This window is ready to connect to a mining PC.")
            self.connect_hint.config(
                text="Mining PC: keep the agent open. This PC: Devices → "
                     "Connect, or enter Agent ID and pairing code.")
        self.connect_pair.config(
            text=f"Agent ID  {relay.agent_id(self.cfg)}\n"
                 f"Pairing code  {code}   ·   {left}s\n"
                 f"LAN  {lan_ip()}:{self.agent_api.port}")
        self._refresh_qr(code)
        self._refresh_my_device()

    def _pair_qr_payload(self, code):
        return json.dumps({
            "alpha": "agent-pair",
            "name": self.cfg.get("agent_name") or "ALPHA PC",
            "url": f"http://{lan_ip()}:{self.agent_api.port}",
            "code": str(code),
            "id": relay.agent_id(self.cfg),
        }, separators=(",", ":"))

    def _refresh_qr(self, code):
        if not hasattr(self, "qr_label"):
            return
        try:
            import qrcode
            from PIL import ImageTk
            img = qrcode.make(self._pair_qr_payload(code)).resize((148, 148))
            self._qr_photo = ImageTk.PhotoImage(img)
            self.qr_label.config(image=self._qr_photo)
        except Exception:
            self.qr_label.config(text="QR unavailable", fg=DIM)

    def _on_pair_request(self, nonce, from_name, from_ip):
        self.ui_queue.put(("pair_request", nonce, from_name, from_ip))

    def _ask_pair(self, nonce, from_name, from_ip):
        allowed = messagebox.askyesno(
            "Pair device",
            f"{from_name} ({from_ip}) wants to monitor and control this PC.\n\n"
            "Allow this connection?")
        self.pairing.decide(nonce, allowed)

    def _render_nearby(self, devices):
        if not hasattr(self, "_nearby_box"):
            return
        for w in self._nearby_box.winfo_children():
            w.destroy()
        if not devices:
            ttk.Label(self._nearby_box,
                      text="No nearby agents yet. Open the updated agent on the mining PC.",
                      style="Sub.TLabel").pack(anchor="w")
            return
        paired_ids = {a.get("agent_id") for a in paired_agents(self.cfg)}
        paired_urls = {a.get("baseUrl") for a in paired_agents(self.cfg)}
        for d in devices:
            card = ttk.Frame(self._nearby_box, style="Panel2.TFrame", padding=10)
            card.pack(fill="x", pady=4)
            url = f"http://{d.get('ip')}:{d.get('port') or 8787}"
            state = []
            state.append("node on" if d.get("node") else "node off")
            state.append("miner on" if d.get("miner") else "miner off")
            ttk.Label(card, text=d.get("name") or d.get("agent_id"),
                      style="Card.TLabel").pack(anchor="w")
            ttk.Label(card, text=f"{url}  ·  " + " · ".join(state),
                      style="Sub.TLabel").pack(anchor="w")
            already = d.get("agent_id") in paired_ids or url in paired_urls
            btn = ttk.Button(
                card, text="Paired" if already else "Connect",
                style="Start.TButton",
                command=lambda dev=d: self._connect_nearby(dev))
            btn.pack(anchor="w", pady=(6, 0))
            if already:
                btn.config(state="disabled")

    def _connect_nearby(self, device):
        url = f"http://{device.get('ip')}:{device.get('port') or 8787}"
        name = device.get("name") or "Nearby PC"
        self.pair_msg.config(text=f"Waiting for {name} to Allow…")
        def work():
            try:
                paired = _post_json(
                    url.rstrip("/") + "/api/agent/pair-request",
                    {"name": self.cfg.get("agent_name") or "Hub PC"},
                    timeout=70)
                tok = paired.get("token")
                if not tok:
                    raise RuntimeError(paired.get("error") or "pair failed")
                info = PairedAgentClient(url, tok).info()
                self.ui_queue.put(("paired_ok", name, url, tok, info, ""))
            except Exception as e:
                self.ui_queue.put(("paired_fail", str(e)))
        threading.Thread(target=work, daemon=True).start()

    def _nearby_loop(self):
        while True:
            try:
                self.ui_queue.put(("nearby", self.discovery.snapshot()))
                self.runtime = self.backend.attach_local_if_running()
                self.ui_queue.put(("banner", None))
            except Exception:
                pass
            time.sleep(3)

    def _unpair(self, agent_id):
        remove_paired_agent(self.cfg, agent_id)
        save_config(self.cfg)
        self.devices_widgets.pop(agent_id, None)
        self.paired_status.pop(agent_id, None)
        self._render_paired()

    # ---------- devices polling ----------
    def _paired_poll_loop(self):
        while True:
            for a in paired_agents(self.cfg):
                try:
                    st = relay.entry_status(self.cfg, a)
                    self.ui_queue.put(("paired_status", a["id"], st))
                except Exception as e:
                    self.ui_queue.put(("paired_status", a["id"],
                                       {"error": str(e)}))
            time.sleep(6)

    # ---------- module page ----------
    def _build_module_page(self, module):
        p = self.pages[module]
        title = ttk.Frame(p, style="Panel.TFrame")
        title.pack(fill="x", padx=18, pady=(16, 6))
        self.m_title = ttk.Label(title, text=MODULE_TITLES[module],
                                 style="Title.TLabel")
        self.m_title.pack(side="left")
        self.m_status_lbl = ttk.Label(title, text="unknown", style="Sub.TLabel")
        self.m_status_lbl.pack(side="left", padx=14)

        ctrl = ttk.Frame(p, style="Panel.TFrame")
        ctrl.pack(fill="x", padx=18, pady=4)
        ttk.Button(ctrl, text="Start", style="Start.TButton",
                   command=lambda m=module: self._action(m, "start")
                   ).pack(side="left")
        ttk.Button(ctrl, text="Stop", style="Stop.TButton",
                   command=lambda m=module: self._action(m, "stop")
                   ).pack(side="left", padx=8)
        ttk.Button(ctrl, text="Restart",
                   command=lambda m=module: self._action(m, "restart")
                   ).pack(side="left")
        ttk.Button(ctrl, text="View Logs",
                   command=lambda m=module: self._nav(f"log_{m}")
                   ).pack(side="right")

        # metrics grid — keep every module page, do not wipe earlier pages
        self.m_metrics = getattr(self, "m_metrics", {})
        mg = ttk.Frame(p, style="Panel.TFrame")
        mg.pack(fill="x", padx=18, pady=8)
        for i in range(4):
            mg.columnconfigure(i, weight=1)
        keys = ["m0", "m1", "m2", "m3"]
        for i, k in enumerate(keys):
            c = ttk.Frame(mg, style="Panel2.TFrame", padding=10)
            c.grid(row=0, column=i, padx=5, sticky="nsew")
            lbl = ttk.Label(c, text="", style="Dim.TLabel",
                            font=("Segoe UI", 8, "bold"))
            lbl.pack(anchor="w")
            val = ttk.Label(c, text="—", style="Metric.TLabel")
            val.pack(anchor="w", pady=(3, 0))
            self.m_metrics.setdefault(module, {})[k] = (lbl, val)

        self._metric_labels = getattr(self, "_metric_labels", {})
        self._metric_labels[module] = self._metric_specs(module)

        # log view embedded
        self.m_log = scrolledtext.ScrolledText(
            p, height=14, bg="#0a0e13", fg="#9ece6a", insertbackground=FG,
            font=MONO, relief="flat", borderwidth=0, wrap="none")
        self.m_log.pack(fill="both", expand=True, padx=18, pady=(6, 16))
        self.m_log.configure(state="disabled")

    def _metric_specs(self, module):
        return {
            "node": [("Height", "height"), ("Supply", "supply"),
                     ("Difficulty", "difficulty"), ("Peers", "connections")],
            "miner": [("Hashrate", "hashrate"), ("CPU", "cpu"),
                      ("Pending", "pending_alpha"), ("Shares", "round_shares")],
            "validator": [("Validators", "validators"),
                          ("Finalized", "finalized"),
                          ("Slashed", "slashed"), ("Enabled", "enabled")],
        }[module]

    # ---------- monitor ----------
    def _build_monitor(self):
        p = self.pages["monitor"]
        ttk.Label(p, text="System Monitor", style="Title.TLabel").pack(
            anchor="w", padx=18, pady=(16, 8))
        self.mon_labels = {}
        grid = ttk.Frame(p, style="Panel.TFrame")
        grid.pack(fill="x", padx=18)
        specs = [("CPU", "local_cpu", "%"), ("RAM", "local_ram_pct", "%"),
                 ("Disk", "local_disk_pct", "%"),
                 ("Net Sent", "local_net_sent_mb", "MB"),
                 ("Net Recv", "local_net_recv_mb", "MB"),
                 ("Remote CPU", "cpu_pct", "%"),
                 ("Remote RAM", "ram_used_mb", "MB used"),
                 ("Remote Disk", "disk_used_mb", "MB used")]
        for i, (name, key, unit) in enumerate(specs):
            r, c = divmod(i, 4)
            cell = ttk.Frame(grid, style="Panel2.TFrame", padding=12)
            cell.grid(row=r, column=c, padx=5, pady=5, sticky="nsew")
            grid.columnconfigure(c, weight=1)
            ttk.Label(cell, text=name.upper(), style="Dim.TLabel",
                      font=("Segoe UI", 8, "bold")).pack(anchor="w")
            v = ttk.Label(cell, text="—", style="Metric.TLabel")
            v.pack(anchor="w", pady=(4, 0))
            self.mon_labels[key] = (v, unit)

        ttk.Label(p, text="Host", style="Card.TLabel").pack(
            anchor="w", padx=22, pady=(16, 4))
        self.host_lbl = ttk.Label(p, text="", style="Sub.TLabel",
                                  font=MONO)
        self.host_lbl.pack(anchor="w", padx=22)

        ttk.Label(p, text="Peers", style="Card.TLabel").pack(
            anchor="w", padx=22, pady=(14, 4))
        cols = ("addr", "dir", "ver", "subver", "height", "uptime_s")
        self.peer_tree = ttk.Treeview(p, columns=cols, show="headings",
                                      height=8)
        for c, w, t in [("addr", 200, "Address"), ("dir", 80, "Dir"),
                        ("ver", 70, "Ver"), ("subver", 160, "Subver"),
                        ("height", 90, "Height"), ("uptime_s", 90, "Up(s)")]:
            self.peer_tree.heading(c, text=t)
            self.peer_tree.column(c, width=w, anchor="w")
        self.peer_tree.pack(fill="both", expand=True, padx=18, pady=(0, 16))

    # ---------- settings ----------
    def _build_settings(self):
        p = self.pages["settings"]
        ttk.Label(p, text="Settings", style="Title.TLabel").pack(
            anchor="w", padx=18, pady=(16, 8))

        form = ttk.Frame(p, style="Panel.TFrame")
        form.pack(fill="x", padx=18, pady=6)
        self.set_vars = {}

        def row(r, label, key, width=40):
            ttk.Label(form, text=label, style="Dim.TLabel").grid(
                row=r, column=0, sticky="w", padx=10, pady=5)
            v = tk.StringVar()
            e = ttk.Entry(form, textvariable=v, width=width)
            e.grid(row=r, column=1, sticky="w", padx=10, pady=5)
            self.set_vars[key] = v

        row(0, "Mode (remote/local)", "mode")
        row(1, "API base URL", "api_base")
        row(2, "SSH host", "remote.ssh_host")
        row(3, "SSH user", "remote.ssh_user")
        row(4, "SSH key path (optional)", "remote.ssh_key")
        row(5, "Refresh interval (ms)", "refresh_ms")
        self.auto_var = tk.BooleanVar(value=bool(self.cfg.get("auto_restart")))
        ttk.Checkbutton(form, text="Auto-restart crashed modules (local mode)",
                        variable=self.auto_var).grid(
            row=6, column=1, sticky="w", padx=10, pady=8)

        ttk.Label(form, text="Remote service names",
                  style="Sub.TLabel").grid(row=8, column=0, sticky="w",
                                           padx=10)
        svc_txt = "\n".join(f"{m}: {self.cfg['remote']['services'][m]}"
                            for m in MODULES)
        self.svc_lbl = ttk.Label(form, text=svc_txt, style="Sub.TLabel",
                                 font=MONO)
        self.svc_lbl.grid(row=8, column=1, sticky="w", padx=10)

        # ---- relay / remote pairing ----
        ttk.Label(form, text="Remote pairing (any location, via relay)",
                  style="Card.TLabel").grid(row=9, column=0, columnspan=2,
                                            sticky="w", padx=10, pady=(14, 4))
        row(10, "Relay host", "relay.host", 24)
        row(11, "Relay port", "relay.port", 10)
        # relay secret is sensitive — entry writes to secrets.json on save
        ttk.Label(form, text="Relay secret",
                  style="Dim.TLabel").grid(row=12, column=0, sticky="w",
                                            padx=10, pady=5)
        self.relay_secret_var = tk.StringVar()
        ttk.Entry(form, textvariable=self.relay_secret_var, width=40,
                  show="*").grid(row=12, column=1, sticky="w", padx=10, pady=5)
        self.agentid_lbl = ttk.Label(
            form, text="", style="Sub.TLabel", font=MONO)
        self.agentid_lbl.grid(row=13, column=0, columnspan=2,
                              sticky="w", padx=10, pady=4)

        # ---- alerts + autostart ----
        ttk.Label(form, text="Alerts & startup",
                  style="Card.TLabel").grid(row=14, column=0, columnspan=2,
                                            sticky="w", padx=10, pady=(14, 4))
        ttk.Label(form, text="Alert webhook URL (optional)",
                  style="Dim.TLabel").grid(row=15, column=0, sticky="w",
                                            padx=10, pady=5)
        self.webhook_var = tk.StringVar()
        ttk.Entry(form, textvariable=self.webhook_var, width=40).grid(
            row=15, column=1, sticky="w", padx=10, pady=5)
        self.autostart_var = tk.BooleanVar(value=relay.autostart_enabled())
        ttk.Checkbutton(form, text="Start agent automatically on Windows boot",
                        variable=self.autostart_var,
                        command=self._toggle_autostart).grid(
            row=16, column=1, sticky="w", padx=10, pady=4)
        self.autostart_mod_var = tk.BooleanVar(
            value=bool(self.cfg.get("autostart_modules")))
        ttk.Checkbutton(
            form, text="Start all modules when the agent launches",
            variable=self.autostart_mod_var,
            command=lambda: self.cfg.__setitem__(
                "autostart_modules", self.autostart_mod_var.get())
            ).grid(row=17, column=1, sticky="w", padx=10, pady=4)
        ttk.Button(form, text="Save Settings", style="Start.TButton",
                   command=self._save_settings).grid(
            row=18, column=1, sticky="w", padx=10, pady=10)

        ttk.Label(form, text="Connect another device",
                  style="Card.TLabel").grid(row=19, column=0, columnspan=2,
                                            sticky="w", padx=10, pady=(14, 4))
        host = lan_ip()
        code, left = self.pairing.refresh_code()
        pair_txt = (f"Agent ID: {relay.agent_id(self.cfg)}\n"
                    f"Pairing code: {code}  ({left}s left)\n"
                    f"Same Wi-Fi URL: http://{host}:{self.cfg.get('api_port', 8787)}")
        ttk.Label(form, text=pair_txt, style="Sub.TLabel",
                  font=MONO, justify="left").grid(
            row=20, column=0, columnspan=2, sticky="w", padx=10, pady=4)

        note = ("Validator keys never leave the server. The agent only "
                "controls services over SSH and reads public/local RPC.")
        ttk.Label(p, text=note, style="Sub.TLabel").pack(anchor="w",
                                                       padx=22, pady=10)

    def _load_settings_into_form(self):
        self.set_vars["mode"].set(self.cfg.get("mode", "remote"))
        self.set_vars["api_base"].set(self.cfg.get("api_base", ""))
        self.set_vars["remote.ssh_host"].set(self.cfg["remote"]["ssh_host"])
        self.set_vars["remote.ssh_user"].set(self.cfg["remote"]["ssh_user"])
        self.set_vars["remote.ssh_key"].set(self.cfg["remote"].get("ssh_key", ""))
        self.set_vars["refresh_ms"].set(str(self.cfg.get("refresh_ms", 3000)))
        self.auto_var.set(bool(self.cfg.get("auto_restart", True)))
        self.set_vars["relay.host"].set(self.cfg.get("relay", {}).get("host", ""))
        self.set_vars["relay.port"].set(str(self.cfg.get("relay", {}).get("port", 8788)))
        try:
            self.relay_secret_var.set(relay.relay_secret())
            self.webhook_var.set(relay.get_secret("alert_webhook", ""))
        except Exception:
            pass
        self.agentid_lbl.config(
            text="This machine's Agent ID: " + relay.agent_id(self.cfg))

    def _toggle_autostart(self):
        ok, msg = relay.set_autostart(self.autostart_var.get())
        if not ok:
            self.autostart_var.set(not self.autostart_var.get())
            messagebox.showerror("Auto-start", msg)

    def _save_settings(self):
        try:
            self.cfg["mode"] = self.set_vars["mode"].get().strip() or "remote"
            self.cfg["mode_locked"] = True
            self.cfg["api_base"] = self.set_vars["api_base"].get().strip()
            self.cfg["remote"]["ssh_host"] = self.set_vars["remote.ssh_host"].get().strip()
            self.cfg["remote"]["ssh_user"] = self.set_vars["remote.ssh_user"].get().strip()
            self.cfg["remote"]["ssh_key"] = self.set_vars["remote.ssh_key"].get().strip()
            self.cfg["refresh_ms"] = int(self.set_vars["refresh_ms"].get() or 3000)
            self.cfg["auto_restart"] = self.auto_var.get()
            self.cfg.setdefault("relay", {})["host"] = \
                self.set_vars["relay.host"].get().strip()
            try:
                self.cfg["relay"]["port"] = int(
                    self.set_vars["relay.port"].get() or 8788)
            except ValueError:
                pass
            relay.set_relay_secret(self.relay_secret_var.get().strip())
            relay.set_secret("alert_webhook", self.webhook_var.get().strip())
            self.cfg["autostart_modules"] = self.autostart_mod_var.get()
            save_config(self.cfg)
            messagebox.showinfo("Settings", "Saved. Restart the agent to apply mode/connection changes.")
        except Exception as e:
            messagebox.showerror("Settings", str(e))

    # ---------- navigation ----------
    def _nav(self, page):
        if page.startswith("log_"):
            module = page[4:]
            self.current_page = module
            self._show_module_log(module)
            return
        self.current_page = page
        for k, fr in self.pages.items():
            fr.place_forget()
        if page in self.pages:
            self.pages[page].place(relx=0, rely=0, relwidth=1, relheight=1)
        self._highlight_nav(page)
        self._load_settings_into_form() if page == "settings" else None

    def _show_module_log(self, module):
        for k, fr in self.pages.items():
            fr.place_forget()
        # reuse module page but scroll log into view: simplest — show the
        # module page and tag the log widget
        self.pages[module].place(relx=0, rely=0, relwidth=1, relheight=1)
        self._highlight_nav(module)

    def _highlight_nav(self, page):
        base = page if page in self.nav_btns else (
            "dashboard" if page not in ("node", "miner", "validator") else page)
        # map log_* pages already resolved to module names
        for k, b in self.nav_btns.items():
            # ttk doesn't expose state easily; use style map via name
            pass

    # ---------- actions ----------
    def _action(self, module, action):
        if action == "stop":
            if not messagebox.askyesno("Confirm", f"Stop {MODULE_TITLES[module]}?"):
                return
        def work():
            ok, msg = self.backend.action(module, action)
            self.ui_queue.put(("action_result", module, action, ok, msg))
        threading.Thread(target=work, daemon=True).start()

    def _action_all(self, action):
        def work():
            res = self.backend.action_all(action)
            self.ui_queue.put(("all_result", action, res))
        threading.Thread(target=work, daemon=True).start()

    def _confirm_stop_all(self):
        if messagebox.askyesno("Confirm", "Stop ALL modules?"):
            self._action_all("stop")

    def _refresh_once(self):
        threading.Thread(target=self._poll_cycle, daemon=True).start()

    # ---------- background workers ----------
    def _start_workers(self):
        threading.Thread(target=self._poll_loop, daemon=True).start()
        threading.Thread(target=self._paired_poll_loop, daemon=True).start()
        threading.Thread(target=self._nearby_loop, daemon=True).start()
        threading.Thread(target=self._ui_pump, daemon=True).start()

    def _poll_loop(self):
        while True:
            try:
                self._poll_cycle()
            except Exception:
                pass
            time.sleep(max(1.0, self.cfg.get("refresh_ms", 3000) / 1000.0))

    def _poll_cycle(self):
        try:
            self.runtime = self.backend.attach_local_if_running()
        except Exception:
            pass
        # statuses
        sts = {}
        for m in MODULES:
            try:
                st = self.backend.module_status(m)
                sts[m] = st
                self.ui_queue.put(("status", m, st))
            except Exception as e:
                sts[m] = {"module": m, "reachable": False, "active": False,
                          "detail": str(e)}
                self.ui_queue.put(("status", m, sts[m]))
        # alerts on transitions (this machine / remote backend)
        try:
            if self.cfg.get("alerts", {}).get("enabled", True):
                for msg in self.alert_watcher.observe(sts):
                    self.ui_queue.put(("alert", msg))
                    wh = relay.get_secret("alert_webhook", "")
                    if wh:
                        threading.Thread(
                            target=relay.send_webhook,
                            args=(wh, f"[ALPHA Agent] {msg}"),
                            daemon=True).start()
        except Exception:
            pass
        # metrics
        try:
            self.ui_queue.put(("stats", self.backend.network_stats()))
            self.ui_queue.put(("pool", self.backend.pool_stats()))
            self.ui_queue.put(("pos", self.backend.pos_stats()))
            for m in ("node", "miner", "validator", "web"):
                self.ui_queue.put(("metrics", m, self.backend.module_metrics(m)))
            self.ui_queue.put(("host", self.backend.host_metrics()))
            try:
                self.ui_queue.put(("peers", self.backend.peers()))
            except Exception:
                pass
        except Exception:
            pass

    def _ui_pump(self):
        while True:
            try:
                item = self.ui_queue.get(timeout=0.5)
            except queue.Empty:
                continue
            try:
                self._handle(item)
            except Exception:
                pass

    # ---------- UI update ----------
    def _handle(self, item):
        kind = item[0]
        if kind == "status":
            _, m, st = item
            self.log_lines.setdefault(m, [])
            self._update_module_header(m, st)
            self._update_dash_row(m, st)
            self._update_local_rows(m, st)
        elif kind == "paired_status":
            _, aid, st = item
            self.paired_status[aid] = st
            self._update_paired_rows(aid, st)
        elif kind == "paired_ok":
            _, name, url, tok, info, aid = item
            add_paired_agent(self.cfg, name, url or None, tok,
                             agent_id=aid or None)
            save_config(self.cfg)
            self.dev_name.set(""); self.dev_url.set(""); self.dev_token.set("")
            self.dev_agentid.set(""); self.dev_code.set("")
            self.pair_msg.config(text=f"Paired: {info.get('name','agent')}")
            self._render_paired()
            self._render_nearby(self.discovery.snapshot())
        elif kind == "nearby":
            self._render_nearby(item[1])
        elif kind == "banner":
            self._refresh_connect_banner()
        elif kind == "pair_request":
            _, nonce, from_name, from_ip = item
            self.after(0, lambda: self._ask_pair(nonce, from_name, from_ip))
        elif kind == "paired_fail":
            self.pair_msg.config(text="Pairing failed: " + item[1])
        elif kind == "alert":
            self.alert_events.append((time.strftime("%H:%M:%S"), item[1]))
            self.alert_events = self.alert_events[-30:]
            self._toast("⚠ " + item[1])
            self._render_alerts()
        elif kind == "agent_ctl":
            _, aid, mod, act, ok, msg = item
            self._toast(f"{MODULE_TITLES.get(mod,mod)} {act} on device: "
                        + ("OK" if ok else f"FAIL {msg}"))
            self._paired_poll_loop_wakeup = True
        elif kind == "stats":
            self._update_dash_stats(item[1])
        elif kind == "pool":
            pass
        elif kind == "metrics":
            _, m, met = item
            self._last_metrics = getattr(self, "_last_metrics", {})
            self._last_metrics[m] = met or {}
            self._update_metrics(m, met)
        elif kind == "host":
            self._update_host(item[1])
        elif kind == "peers":
            self._update_peers(item[1])
        elif kind == "action_result":
            _, m, action, ok, msg = item
            self._toast(f"{MODULE_TITLES[m]} {action}: {'OK' if ok else 'FAIL'} — {msg}")
            self._refresh_once()
        elif kind == "all_result":
            _, action, res = item
            bad = [m for m, (ok, _) in res.items() if not ok]
            self._toast(f"{action.title()} all: " +
                        ("OK" if not bad else f"failed: {', '.join(bad)}"))
            self._refresh_once()

    def _render_alerts(self):
        if not hasattr(self, "alert_box"):
            return
        txt = "\n".join(f"{t}  {m}" for t, m in self.alert_events[-8:])
        self.alert_box.config(text=("ALERTS\n" + txt) if txt else "")

    def _toast(self, msg):
        # transient status in dashboard mode label
        try:
            self.dash_mode.config(text=msg[:90])
        except Exception:
            pass

    def _fmt(self, v):
        if v is None:
            return "—"
        if isinstance(v, float):
            if v >= 1e6:
                return f"{v/1e6:,.2f}M"
            return f"{v:,.2f}"
        if isinstance(v, int):
            return f"{v:,}"
        return str(v)

    def _update_module_header(self, m, st):
        active = bool(st.get("active"))
        reachable = st.get("reachable", True)
        lblw = getattr(self, "_status_labels", {}).get(m)
        if lblw is None:
            return
        txt = ("● RUNNING" if active else "○ STOPPED") if reachable else "✕ UNREACHABLE"
        color = {"RUNNING": GREEN, "STOPPED": DIM, "UNREACHABLE": RED}
        for word, c in color.items():
            if word in txt:
                lblw.config(fg=c)
        lblw.config(text=txt + (f"  pid {st.get('pid')}" if st.get('pid') else ""))

    def _update_dash_row(self, m, st):
        active = bool(st.get("active"))
        reachable = st.get("reachable", True)
        status = ("RUNNING" if active else "STOPPED") if reachable else "UNREACHABLE"
        detail = st.get("substate") or st.get("detail") or st.get("service", "")
        try:
            self.dash_tree.delete(m)
        except Exception:
            pass
        try:
            self.dash_tree.insert("", "end", iid=m, values=(
                MODULE_TITLES[m], status, st.get("pid") or "-", detail))
            tag = "ok" if active else ("bad" if not reachable else "off")
            self.dash_tree.item(m, tags=(tag,))
        except Exception:
            pass

    def _update_dash_stats(self, s):
        if "error" in s:
            return
        vals = {
            "height": s.get("height"),
            "supply": self._fmt(s.get("supply")),
            "difficulty": self._fmt(s.get("difficulty")),
            "hashrate": (f"{s.get('hashrate',0)/1000:,.0f} kH/s"
                         if s.get("hashrate") else "—"),
            "peers": s.get("connections"),
            "mempool": s.get("mempool"),
        }
        for k, v in vals.items():
            try:
                self.dash_cards[k].config(text=str(v))
            except Exception:
                pass
        mode = f"mode: {self.cfg.get('mode','?')}  |  refresh {self.cfg.get('refresh_ms')}ms"
        self.dash_mode.config(text=mode)
        self.mode_lbl.config(text=f"{self.cfg.get('mode','?').upper()} MODE")

        # Update charts with hashrate
        try:
            hashrate_kh = (s.get("hashrate", 0) / 1000) if s.get("hashrate") else 0
            self.charts_panel.update_chart(0, hashrate_kh)
        except Exception:
            pass

    def _update_metrics(self, m, met):
        specs = self._metric_labels.get(m, [])
        cells = self.m_metrics.get(m, {})
        keys = list(cells.keys())
        for i, (name, key) in enumerate(specs):
            if i >= len(keys):
                break
            lbl, val = cells[keys[i]]
            lbl.config(text=name.upper())
            raw = met.get(key)
            if key == "supply" and raw is not None:
                txt = f"{raw:,.0f} ALPHA"
            elif key == "difficulty" and raw is not None:
                txt = f"{raw:,.2f}"
            elif key == "enabled":
                txt = "YES" if raw else "NO"
            elif key == "cpu" and raw is not None:
                txt = f"{raw:.0f}%"
            elif key == "hashrate" and raw is not None:
                txt = f"{raw/1000:,.1f} kH/s"
            elif key == "payout":
                txt = str(raw)[:18] + "…" if raw else "—"
            else:
                txt = self._fmt(raw)
            val.config(text=txt)

    def _update_host(self, h):
        parts = []
        if h.get("local_cpu") is not None:
            parts.append(f"local cpu {h['local_cpu']:.0f}%")
        if h.get("local_ram_pct") is not None:
            parts.append(f"ram {h['local_ram_pct']:.0f}%")
        if h.get("cpu_pct") is not None:
            parts.append(f"remote cpu {h['cpu_pct']}%")
        if h.get("ram_used_mb") is not None:
            parts.append(f"remote ram {h['ram_used_mb']}/{h.get('ram_total_mb')}MB")
        if h.get("disk_used_mb") is not None:
            parts.append(f"remote disk {h['disk_used_mb']}/{h.get('disk_total_mb')}MB")
        if h.get("uptime"):
            parts.append(f"up {h['uptime']}")
        self.host_lbl.config(text="   ".join(parts) if parts else "no data")
        for key, (lblw, unit) in self.mon_labels.items():
            v = h.get(key)
            if v is None:
                continue
            if key.endswith("_pct") or key == "local_cpu" or key == "cpu_pct":
                txt = f"{v:.0f}{unit}"
            else:
                txt = f"{v:,.1f} {unit}"

        # Update system metrics grid and charts
        try:
            cpu = h.get("local_cpu") or h.get("cpu_pct") or 0
            ram = h.get("local_ram_pct") or 0
            disk = h.get("local_disk_pct") or 0
            net = (h.get("net_sent_bytes", 0) + h.get("net_recv_bytes", 0)) / 1024
            self.sys_metrics.update_metric("cpu", f"{cpu:.0f}")
            self.sys_metrics.update_metric("ram", f"{ram:.0f}")
            self.sys_metrics.update_metric("disk", f"{disk:.0f}")
            self.sys_metrics.update_metric("network", f"{net:.0f}")
            self.charts_panel.update_chart(1, cpu)
            self.charts_panel.update_chart(2, ram)
        except Exception:
            pass
            lblw.config(text=txt)

    def _update_peers(self, pdata):
        peers = pdata.get("peers", []) if isinstance(pdata, dict) else []
        self.peer_tree.delete(*self.peer_tree.get_children())
        for p in peers[:50]:
            self.peer_tree.insert("", "end", values=(
                p.get("addr", "?"), "in" if p.get("inbound") else "out",
                p.get("version", "?"), p.get("subver", "?"),
                p.get("startingheight", "?"), p.get("connection_time", "?")))

    # ---------- logs ----------
    def _refresh_logs(self):
        """Called periodically to append new log lines to module pages."""
        for m in MODULES:
            if m not in self.pages:
                continue      # 'web' has no dedicated page
            try:
                txt = self.backend.logs(m, 60)
            except Exception:
                continue
            # each module page has its own ScrolledText; find via pages
            page = self.pages[m]
            # the log widget is last child of page
            try:
                logw = page.winfo_children()[-1]
                if not isinstance(logw, scrolledtext.ScrolledText):
                    continue
                logw.config(state="normal")
                logw.delete("1.0", "end")
                logw.insert("end", txt or "(no logs)")
                logw.see("end")
                logw.config(state="disabled")
            except Exception:
                pass

    def _log_pump(self):
        # light-weight periodic log refresh separate from metric poll
        while True:
            time.sleep(5)
            try:
                self.after(0, self._refresh_logs)
            except Exception:
                pass

    def _on_close(self):
        try:
            self.discovery.stop()
        except Exception:
            pass
        try:
            self.agent_api.stop()
        except Exception:
            pass
        try:
            if getattr(self, "relay_agent", None):
                self.relay_agent.close()
        except Exception:
            pass
        try:
            if getattr(relay, "_RELAY_HUB", None):
                relay._RELAY_HUB.close()
        except Exception:
            pass
        try:
            self.backend.shutdown()
        except Exception:
            pass
        self.destroy()


def main():
    app = AgentApp()
    # status labels per module — created lazily after pages exist
    app._status_labels = {}
    for m in MODULES:
        if m not in app.pages:
            continue          # 'web' has no dedicated page (dashboard covers it)
        page = app.pages[m]
        title_frame = page.winfo_children()[0]
        # children: title label, status label
        kids = title_frame.winfo_children()
        if len(kids) >= 2:
            app._status_labels[m] = kids[1]
    # start log pump
    threading.Thread(target=app._log_pump, daemon=True).start()
    if app.cfg.get("autostart_modules"):
        threading.Thread(target=lambda: app.backend.action_all("start"),
                         daemon=True).start()
    app.mainloop()


if __name__ == "__main__":
    main()
