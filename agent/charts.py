"""Chart widgets for ALPHA Node Agent — professional metrics visualization.

Uses matplotlib with Tkinter backend for hashrate, CPU, RAM, network charts.
"""

import tkinter as tk
from tkinter import ttk
from matplotlib.backends.backend_tkagg import FigureCanvasTkAgg
from matplotlib.figure import Figure
import matplotlib.pyplot as plt
import threading
import time
from collections import deque

# Apply dark theme to matplotlib
plt.style.use("dark_background")
COLORS = {
    "hashrate": "#5ee6ff",
    "cpu": "#34e0a1",
    "ram": "#f0883e",
    "network_up": "#f85149",
    "network_down": "#58a6ff",
    "bg": "#0d1117",
    "panel": "#161b22",
    "fg": "#e6edf3",
    "grid": "#30363d",
}


class ChartWidget(tk.Frame):
    """Reusable line chart widget with rolling buffer."""

    def __init__(self, parent, title, color, max_points=60, height=150):
        super().__init__(parent, bg=COLORS["panel"])
        self.max_points = max_points
        self.data = deque([0] * max_points, maxlen=max_points)
        self.timestamps = deque(list(range(-max_points, 0)), maxlen=max_points)
        self.color = color
        self._build_ui(title, height)

    def _build_ui(self, title, height):
        # Title
        lbl = tk.Label(self, text=title, bg=COLORS["panel"], fg=COLORS["fg"],
                      font=("Segoe UI", 9, "bold"))
        lbl.pack(anchor="w", padx=8, pady=(8, 4))

        # Matplotlib figure
        self.fig = Figure(figsize=(5, 2), dpi=100, facecolor=COLORS["panel"])
        self.ax = self.fig.add_subplot(111)
        self.ax.set_facecolor(COLORS["bg"])
        self.ax.tick_params(colors=COLORS["fg"], labelsize=8)
        self.ax.grid(True, color=COLORS["grid"], linewidth=0.5, alpha=0.5)
        self.line, = self.ax.plot([], [], color=self.color, linewidth=2)
        self.ax.set_ylim(0, 100)

        self.canvas = FigureCanvasTkAgg(self.fig, master=self)
        self.canvas.get_tk_widget().pack(fill="both", expand=True, padx=4, pady=4)
        self.pack(fill="both", expand=True)

    def add_point(self, value):
        """Add a new data point and update chart."""
        self.data.append(value)
        self.timestamps.append(self.timestamps[-1] + 1 if self.timestamps else 0)
        self._update_chart()

    def _update_chart(self):
        self.line.set_data(self.timestamps, self.data)
        self.ax.set_xlim(min(self.timestamps), max(self.timestamps))
        # Auto-scale Y with some padding
        if self.data:
            ymin, ymax = min(self.data), max(self.data)
            span = max(ymax - ymin, 1)
            self.ax.set_ylim(max(0, ymin - span * 0.1), ymax + span * 0.1)
        self.canvas.draw()


class MultiChartPanel(tk.Frame):
    """Panel with multiple charts stacked horizontally."""

    def __init__(self, parent, charts_config):
        """
        charts_config: list of (title, color_key, max_points) tuples
        """
        super().__init__(parent, bg=COLORS["panel"])
        self.charts = []
        for title, color_key, max_points in charts_config:
            chart = ChartWidget(self, title, COLORS[color_key], max_points)
            chart.pack(side="left", fill="both", expand=True, padx=4, pady=4)
            self.charts.append(chart)

    def update_chart(self, index, value):
        """Update chart at index with new value."""
        if 0 <= index < len(self.charts):
            self.charts[index].add_point(value)


class MetricsGrid(tk.Frame):
    """Grid of metric cards with value and label."""

    def __init__(self, parent, metrics_config):
        """
        metrics_config: list of (key, title, unit) tuples
        """
        super().__init__(parent, bg=COLORS["panel"])
        self.labels = {}
        cols = len(metrics_config)
        for i, (key, title, unit) in enumerate(metrics_config):
            card = tk.Frame(self, bg=COLORS["bg"], padx=12, pady=10)
            card.grid(row=0, column=i, padx=4, pady=4, sticky="nsew")
            self.columnconfigure(i, weight=1)

            tk.Label(card, text=title.upper(), bg=COLORS["bg"], fg=COLORS["fg"],
                    font=("Segoe UI", 8, "bold")).pack(anchor="w")
            val_lbl = tk.Label(card, text="—", bg=COLORS["bg"], fg=COLORS["fg"],
                              font=("Segoe UI", 14, "bold"))
            val_lbl.pack(anchor="w", pady=(4, 0))
            unit_lbl = tk.Label(card, text=unit, bg=COLORS["bg"], fg=COLORS["fg"],
                               font=("Segoe UI", 9))
            unit_lbl.pack(anchor="w")
            self.labels[key] = val_lbl

    def update_metric(self, key, value):
        """Update metric value."""
        if key in self.labels:
            self.labels[key].config(text=str(value))
