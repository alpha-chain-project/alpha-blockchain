"""ALPHA Universal Node Agent — desktop control panel.

Professional monitoring + management UI for Node / Miner / Validator / Web.
Run:  python alpha_agent.py
"""

import json
import queue
import threading
import time
import tkinter as tk
from tkinter import ttk, messagebox, scrolledtext

from agent_core import (AgentBackend, MODULES, MODULE_TITLES,
                        load_config, save_config)
from agent_api import AgentAPI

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


class AgentApp(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title("ALPHA Node Agent")
        self.geometry("1180x720")
        self.minsize(960, 620)
        self.configure(bg=BG)

        self.cfg = load_config()
        self.backend = AgentBackend(self.cfg)
        self.agent_api = AgentAPI(self.backend, self.cfg)
        self.agent_api.start()
        save_config(self.cfg)   # persist generated api_token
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
        for key, label in [("dashboard", "Dashboard"), ("node", "Node"),
                           ("miner", "Miner"), ("validator", "Validator"),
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
        for key in ["dashboard", "node", "miner", "validator", "monitor",
                    "settings"]:
            fr = ttk.Frame(self.main, style="Panel.TFrame")
            fr.place(relx=0, rely=0, relwidth=1, relheight=1)
            self.pages[key] = fr

        self._build_dashboard()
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

        # metrics grid
        self.m_metrics = {}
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
            "miner": [("Round Shares", "round_shares"),
                      ("Miners", "miners"), ("Pending", "pending_alpha"),
                      ("Vested", "vested_alpha")],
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

        ttk.Button(form, text="Save Settings", style="Start.TButton",
                   command=self._save_settings).grid(
            row=7, column=1, sticky="w", padx=10, pady=10)
        ttk.Label(form, text="Remote service names",
                  style="Sub.TLabel").grid(row=8, column=0, sticky="w",
                                           padx=10)
        svc_txt = "\n".join(f"{m}: {self.cfg['remote']['services'][m]}"
                            for m in MODULES)
        self.svc_lbl = ttk.Label(form, text=svc_txt, style="Sub.TLabel",
                                 font=MONO)
        self.svc_lbl.grid(row=8, column=1, sticky="w", padx=10)

        ttk.Label(form, text="Mobile pairing (ALPHA app → Devices tab)",
                  style="Card.TLabel").grid(row=9, column=0, columnspan=2,
                                            sticky="w", padx=10, pady=(14, 4))
        try:
            host = __import__("socket").gethostbyname(
                __import__("socket").gethostname())
        except Exception:
            host = "<this-pc-ip>"
        pair_txt = (f"Agent API: http://{host}:{self.cfg.get('api_port', 8787)}\n"
                    f"Token: {self.agent_api.token}")
        ttk.Label(form, text=pair_txt, style="Sub.TLabel",
                  font=MONO, justify="left").grid(
            row=10, column=0, columnspan=2, sticky="w", padx=10, pady=4)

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

    def _save_settings(self):
        try:
            self.cfg["mode"] = self.set_vars["mode"].get().strip() or "remote"
            self.cfg["api_base"] = self.set_vars["api_base"].get().strip()
            self.cfg["remote"]["ssh_host"] = self.set_vars["remote.ssh_host"].get().strip()
            self.cfg["remote"]["ssh_user"] = self.set_vars["remote.ssh_user"].get().strip()
            self.cfg["remote"]["ssh_key"] = self.set_vars["remote.ssh_key"].get().strip()
            self.cfg["refresh_ms"] = int(self.set_vars["refresh_ms"].get() or 3000)
            self.cfg["auto_restart"] = self.auto_var.get()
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
        threading.Thread(target=self._ui_pump, daemon=True).start()

    def _poll_loop(self):
        while True:
            try:
                self._poll_cycle()
            except Exception:
                pass
            time.sleep(max(1.0, self.cfg.get("refresh_ms", 3000) / 1000.0))

    def _poll_cycle(self):
        # statuses
        for m in MODULES:
            try:
                st = self.backend.module_status(m)
                self.ui_queue.put(("status", m, st))
            except Exception as e:
                self.ui_queue.put(("status", m,
                                   {"module": m, "reachable": False,
                                    "active": False, "detail": str(e)}))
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
        elif kind == "stats":
            self._update_dash_stats(item[1])
        elif kind == "pool":
            pass
        elif kind == "metrics":
            _, m, met = item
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
            self.agent_api.stop()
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
    app.mainloop()


if __name__ == "__main__":
    main()
