"""V3R desktop app: choose a video or stream, press Start, watch rescue targets appear on a live map.

    python -m app            (or double-click 4_OPEN_APP.bat)

Left: video, settings, start, status. Right: live counters, top-down map and the target list.
"Open in Blender" shows the same run in 3D. The worker process does all the processing.
"""

from __future__ import annotations

import base64
import os
import subprocess
import sys
import threading
import time
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox, ttk

import cv2

from app import blender_link, theme
from app.map_render import MapTransform, nearest_pin, render
from app.runner import RunController, probe
from app.state import AppSettings, LiveRun
from app.theme import BG, CARD, MUTED, PANEL, FlatButton, Segmented, StatTile, StatusPill, card, label

REPO = Path(__file__).resolve().parents[1]
SETTINGS_FILE = REPO / "app_settings.json"
_POLL_MS, _REDRAW_MS = 200, 600
_START_GUARD_S = 3.0  # clicks this soon after START are ignored, so a double-click cannot stop the run
_COLUMNS = (
    ("type", "TYPE", 90),
    ("id", "ID", 45),
    ("x", "X", 70),
    ("y", "Y", 70),
    ("seen", "SEEN", 55),
    ("conf", "CONF", 60),
    ("last", "LAST SEEN", 85),
)
_START, _STOP = "▶   START MAPPING", "■   STOP"
_GREEN, _GREEN_HOVER, _RED, _RED_HOVER, _BLUE, _BLUE_HOVER = (
    "#1f9d55",
    "#25b863",
    "#d63031",
    "#ee3b3c",
    "#2563eb",
    "#3b78f5",
)


class V3RApp:
    """The main window."""

    def __init__(self, root: tk.Tk, extra_config: dict[str, object] | None = None) -> None:
        """Build the window; extra_config is merged into every run config (used by tests)."""
        self.root, self.extra_config = root, extra_config or {}
        self.settings = AppSettings.load(SETTINGS_FILE)
        self.runner = RunController(REPO, sys.executable)
        self.live, self.dirty, self.active = LiveRun(), False, False
        self.started_at = 0.0
        self.selected: int | None = None
        self.transform: MapTransform | None = None
        self.last_run: Path | None = None
        theme.apply(root)
        root.title("V3R  -  Drone Rescue Mapper  |  Developed by Priyangbada Pikee Ranjinee")
        root.geometry(_fit_geometry(root))
        root.minsize(980, 600)
        if os.name == "nt":
            root.state("zoomed")  # maximised: fits any screen size and Windows display scaling
        root.protocol("WM_DELETE_WINDOW", self.close)
        self._build_header()
        body = tk.Frame(root, bg=BG)
        body.pack(fill="both", expand=True, padx=16, pady=(0, 16))
        self._build_sidebar(tk.Frame(body, bg=BG, width=340))
        self._build_main(tk.Frame(body, bg=BG))
        root.after(_POLL_MS, self._poll)
        root.after(_REDRAW_MS, self._redraw)

    # ---------- layout ----------
    def _build_header(self) -> None:
        header = tk.Frame(self.root, bg=BG)
        header.pack(fill="x", padx=16, pady=14)
        label(header, "V3R", 24, theme.ACCENT, True, bg=BG).pack(side="left")
        titles = tk.Frame(header, bg=BG)
        titles.pack(side="left", padx=12)
        label(titles, "RESCUE MAPPER", 13, theme.TEXT, True, bg=BG).pack(anchor="w")
        label(titles, "Drone video  →  3D map  →  people & animals located", 9, MUTED, bg=BG).pack(anchor="w")
        label(titles, "Developed by Priyangbada Pikee Ranjinee", 9, theme.ACCENT, True, bg=BG).pack(anchor="w")
        self.pill = StatusPill(header)
        self.pill.pack(side="right")
        status = tk.Frame(header, bg=BG)
        status.pack(side="right", padx=(0, 14))
        self.state_label = label(status, "Ready", 10, theme.TEXT, True, bg=BG, anchor="e")
        self.state_label.pack(fill="x")
        self.text_label = label(
            status, "Choose a video, then press START.", 9, MUTED, bg=BG, anchor="e", wraplength=560, justify="right"
        )
        self.text_label.pack(fill="x")

    def _build_sidebar(self, side: tk.Frame) -> None:
        side.pack(side="left", fill="y", padx=(0, 16))
        side.pack_propagate(False)
        self._build_source(card(side, "1", "Video source"))
        self._build_settings(card(side, "2", "Settings"))
        self.start_button = FlatButton(side, _START, self.toggle, _GREEN, _GREEN_HOVER, size=13, bold=True, pady=12)
        self.start_button.pack(fill="x", pady=(0, 8))
        FlatButton(side, "Open in Blender  (3D view)", self.open_blender, _BLUE, _BLUE_HOVER, bold=True, pady=8).pack(
            fill="x", pady=(0, 6)
        )
        row = tk.Frame(side, bg=BG)
        row.pack(fill="x", pady=(0, 10))
        FlatButton(row, "Results folder", self.open_folder, pady=6).pack(side="left", fill="x", expand=True)
        FlatButton(row, "Blender location", self.choose_blender, pady=6).pack(
            side="left", fill="x", expand=True, padx=(6, 0)
        )

    def _build_source(self, body: tk.Frame) -> None:
        FlatButton(body, "Choose video file ...", self.choose_video, theme.LINE, "#36475a", bold=True, pady=8).pack(
            fill="x"
        )
        self.video_label = label(body, self._short(self.settings.video) or "No file chosen", 9, MUTED, bg=CARD)
        self.video_label.pack(fill="x", pady=(6, 10))
        label(body, "or live stream URL", 9, MUTED, bg=CARD).pack(fill="x")
        row = tk.Frame(body, bg=CARD)
        row.pack(fill="x", pady=(3, 0))
        self.stream_var = tk.StringVar(value=self.settings.stream)
        ttk.Entry(row, textvariable=self.stream_var).pack(side="left", fill="x", expand=True)
        FlatButton(row, "Check", self.check_stream, theme.LINE, "#36475a", padx=10, pady=4).pack(
            side="left", padx=(6, 0)
        )
        self.stream_label = label(body, "", 9, MUTED, bg=CARD)
        self.stream_label.pack(fill="x", pady=(4, 0))

    def _build_settings(self, body: tk.Frame) -> None:
        self.preset_var = tk.StringVar(value=self.settings.preset)
        self.device_var = tk.StringVar(value=self.settings.device)
        self.altitude_var = tk.StringVar(value=f"{self.settings.altitude_m:g}")
        label(body, "This computer", 9, MUTED, bg=CARD).pack(fill="x")
        Segmented(body, self.preset_var, [("laptop", "Laptop"), ("desktop", "Desktop GPU")]).pack(
            fill="x", pady=(3, 10)
        )
        label(body, "Run 3D reconstruction on", 9, MUTED, bg=CARD).pack(fill="x")
        Segmented(body, self.device_var, [("directml", "GPU (DirectML)"), ("cpu", "CPU")]).pack(fill="x", pady=(3, 10))
        label(body, "Drone height above ground", 9, MUTED, bg=CARD).pack(fill="x")
        row = tk.Frame(body, bg=CARD)
        row.pack(fill="x", pady=(3, 0))
        ttk.Spinbox(row, from_=0, to=2000, increment=5, textvariable=self.altitude_var, width=8).pack(side="left")
        label(row, "  metres   (0 = unknown)", 9, MUTED, bg=CARD).pack(side="left")

    def _build_main(self, main: tk.Frame) -> None:
        main.pack(side="left", fill="both", expand=True)
        tiles = tk.Frame(main, bg=BG)
        tiles.pack(fill="x", pady=(0, 10))
        self.tiles = {
            "frames": StatTile(tiles, "Frames read"),
            "keyframes": StatTile(tiles, "Keyframes"),
            "windows": StatTile(tiles, "3D windows"),
            "human": StatTile(tiles, "Humans", theme.CATEGORY_HEX["human"]),
            "animal": StatTile(tiles, "Animals", theme.CATEGORY_HEX["animal"]),
            "other": StatTile(tiles, "Other targets"),
        }
        for index, tile in enumerate(self.tiles.values()):
            tile.pack(side="left", fill="x", expand=True, padx=(0 if index == 0 else 8, 0))
        self._build_map(tk.Frame(main, bg=CARD, highlightthickness=1, highlightbackground=theme.LINE))
        self._build_table(tk.Frame(main, bg=CARD, highlightthickness=1, highlightbackground=theme.LINE))

    def _build_map(self, frame: tk.Frame) -> None:
        frame.pack(fill="both", expand=True)
        head = tk.Frame(frame, bg=CARD)
        head.pack(fill="x", padx=12, pady=(10, 6))
        label(head, "LIVE MAP", 11, theme.TEXT, True, bg=CARD).pack(side="left")
        label(head, "  top view", 9, MUTED, bg=CARD).pack(side="left")
        legend = [*theme.CATEGORY_HEX.items(), ("drone path", "#ffe65a")]
        for name, colour in reversed(legend):
            label(head, f"  {name.capitalize()}", 9, MUTED, bg=CARD).pack(side="right")
            tk.Frame(head, bg=colour, width=10, height=10).pack(side="right", pady=4, padx=(14, 0))
        self.map_label = tk.Label(frame, bg="#0f1419", cursor="crosshair")
        self.map_label.pack(fill="both", expand=True, padx=1, pady=(0, 1))
        self.map_label.bind("<Button-1>", self._click_map)
        self.map_label.bind("<Configure>", lambda _e: setattr(self, "dirty", True))

    def _build_table(self, frame: tk.Frame) -> None:
        frame.pack(fill="x", pady=(10, 0))
        head = tk.Frame(frame, bg=CARD)
        head.pack(fill="x", padx=12, pady=(10, 6))
        label(head, "RESCUE TARGETS", 11, theme.TEXT, True, bg=CARD).pack(side="left")
        label(head, "click = show on map     double-click = open photo", 9, MUTED, bg=CARD).pack(side="right")
        self.table = ttk.Treeview(frame, columns=[c[0] for c in _COLUMNS], show="headings", height=6)
        for key, title, width in _COLUMNS:
            self.table.heading(key, text=title)
            self.table.column(key, width=width, anchor="center")
        for category, colour in theme.CATEGORY_HEX.items():
            self.table.tag_configure(category, foreground=colour)
        self.table.pack(fill="x", padx=1, pady=(0, 1))
        self.table.bind("<<TreeviewSelect>>", self._select_row)
        self.table.bind("<Double-1>", self._open_snapshot)

    # ---------- actions ----------
    def choose_video(self) -> None:
        path = filedialog.askopenfilename(
            title="Choose drone video", filetypes=[("Video", "*.mp4 *.avi *.mkv *.mov *.webm *.m4v *.mpg *.mpeg")]
        )
        if path:
            self.settings.video = path
            self.video_label.config(text=self._short(path), fg=theme.TEXT)

    def check_stream(self) -> None:
        url = self.stream_var.get().strip()
        if url:
            self.stream_label.config(text="checking ...", fg=MUTED)
            threading.Thread(target=lambda: self._show_probe(*probe(sys.executable, REPO, url)), daemon=True).start()

    def _show_probe(self, ok: bool, message: str) -> None:
        colour = theme.GOOD if ok else theme.BAD
        self.root.after(0, lambda: self.stream_label.config(text=("● " if ok else "✕ ") + message, fg=colour))

    def toggle(self) -> None:
        if not (self.active and self.runner.is_running()):
            self.start()
            return
        if time.monotonic() - self.started_at < _START_GUARD_S:
            return
        if messagebox.askyesno("V3R", "Stop mapping now?\n\nEverything found so far is kept in the results folder."):
            self.runner.stop()
            self._status("stopping", "Finishing the report ...")

    def start(self) -> None:
        self._collect()
        stream = self.settings.stream.strip()
        if not stream and not os.path.isfile(self.settings.video):
            messagebox.showwarning("V3R", "Choose a video file or type a stream URL first.")
            return
        detector = self.settings.detector or str(REPO / "models" / "yolo_rescue.onnx")
        if not os.path.isfile(detector):
            messagebox.showerror("V3R", f"Detector model not found:\n{detector}\n\nRun 1_SETUP.bat first.")
            return
        settings = {**self.settings.worker_settings(), **dict(self.extra_config.get("settings", {}))}  # type: ignore[call-overload]
        config = {
            **self.extra_config,
            "source_kind": "stream" if stream else "file",
            "source": stream or self.settings.video,
            "detector_model": detector,
            "settings": settings,
        }
        self.live, self.selected, self.dirty = LiveRun(), None, True
        self.table.delete(*self.table.get_children())
        for tile in self.tiles.values():
            tile.set(0)
        self.last_run = self.runner.start(config, REPO / "runs")
        self.active, self.started_at = True, time.monotonic()
        self.start_button.config(text=_STOP)
        self.start_button.recolour(_RED, _RED_HOVER)
        self._status("starting", "Starting ... the first run downloads the 3D model (a few minutes).")

    def open_blender(self) -> None:
        folder = self.last_run or self._newest_run()
        if folder is None:
            messagebox.showinfo("V3R", "No run yet. Press START first.")
            return
        if not list((folder / "cloud").glob("window_*.npz")):
            messagebox.showinfo(
                "V3R",
                "No 3D map in this run yet.\n\nWait until the status says MAPPING and the live map "
                "shows points, then press 'Open in Blender' again.",
            )
            return
        blender = self.settings.blender or blender_link.find_blender()
        if not blender:
            self.choose_blender()
            blender = self.settings.blender
        try:
            blender_link.open_in_blender(blender, folder, REPO)
            self._status(self.pill.state, "Opening Blender with this run ...")
        except (FileNotFoundError, OSError) as exc:
            messagebox.showerror("V3R", str(exc))

    def choose_blender(self) -> None:
        path = filedialog.askopenfilename(
            title="Find blender.exe", filetypes=[("Blender", "blender.exe"), ("All", "*")]
        )
        if path:
            self.settings.blender = path
            self.settings.save(SETTINGS_FILE)

    def open_folder(self) -> None:
        _open_path(self.last_run or self._newest_run() or REPO / "runs")

    def close(self) -> None:
        self._collect()
        self.settings.save(SETTINGS_FILE)
        self.runner.kill()
        self.root.destroy()

    # ---------- live updates ----------
    def _poll(self) -> None:
        for message in self.runner.poll():
            self._apply(message)
        if self.active and not self.runner.is_running():
            self.active = False
            self.start_button.config(text=_START)
            self.start_button.recolour(_GREEN, _GREEN_HOVER)
            if self.runner.exit_code() not in (0, None):
                self._status("failed", f"See {self.last_run}\\report.md and the .stderr.log next to it.")
        self.root.after(_POLL_MS, self._poll)

    def _apply(self, message: dict[str, object]) -> None:
        kind = message.get("type")
        if kind == "pipeline_status":
            self._status(str(message["state"]), str(message["text"]))
            self.live.units = str(message["units"])
            self.tiles["frames"].set(message["frames_read"])
            self.tiles["keyframes"].set(message["keyframes"])
            rejected = message["windows_rejected"]
            self.tiles["windows"].set(f"{message['windows_done']}" + (f"  (+{rejected}✕)" if rejected else ""))
        elif kind == "cloud":
            self.live.add_cloud(str(message["file"]))
            self.dirty = True
        elif kind == "target_upsert":
            self._upsert_row(message)
            self.dirty = True
        elif kind == "error":
            self._status("failed", f"{message.get('code')}: {message.get('message')}")

    def _upsert_row(self, t: dict[str, object]) -> None:
        tid = int(t["target_id"])  # type: ignore[call-overload]
        self.live.targets[tid] = t
        category = str(t["category"])
        values = (
            category.upper(),
            tid,
            f"{t['x']:.1f}",
            f"{t['y']:.1f}",
            t["sightings"],
            f"{t['confidence']:.0%}",
            f"{t['last_t_s']:.1f} s",
        )
        if self.table.exists(str(tid)):
            self.table.item(str(tid), values=values, tags=(category,))
        else:
            self.table.insert("", "end", iid=str(tid), values=values, tags=(category,))
        counts = [str(x["category"]) for x in self.live.targets.values()]
        self.tiles["human"].set(counts.count("human"))
        self.tiles["animal"].set(counts.count("animal"))
        self.tiles["other"].set(len(counts) - counts.count("human") - counts.count("animal"))

    def _redraw(self) -> None:
        if self.dirty:
            self._draw_map()
        self.root.after(_REDRAW_MS, self._redraw)

    def _draw_map(self) -> None:
        width, height = max(self.map_label.winfo_width() - 2, 200), max(self.map_label.winfo_height() - 2, 150)
        points, colors, path = self.live.arrays()
        image, self.transform = render(
            points, colors, path, self.live.pins(), (width, height), self.selected, self.live.units or "m"
        )
        ok, png = cv2.imencode(".png", image)
        if ok:
            self.map_photo = tk.PhotoImage(data=base64.b64encode(png.tobytes()).decode("ascii"), format="png")
            self.map_label.config(image=self.map_photo)
        self.dirty = False

    def _click_map(self, event: tk.Event) -> None:
        if self.transform is None:
            return
        tid = nearest_pin(self.live.pins(), self.transform, event.x, event.y)
        if tid is not None and self.table.exists(str(tid)):
            self.table.selection_set(str(tid))
            self.table.see(str(tid))

    def _select_row(self, _event: object) -> None:
        chosen = self.table.selection()
        self.selected = int(chosen[0]) if chosen else None
        self.dirty = True

    def _open_snapshot(self, _event: object) -> None:
        chosen = self.table.selection()
        if chosen:
            _open_path(Path(str(self.live.targets[int(chosen[0])]["snapshot"])))

    # ---------- helpers ----------
    def _status(self, state: str, text: str) -> None:
        self.pill.set(state)
        self.state_label.config(
            text=state.replace("_", " ").capitalize(), fg=theme.STATE_COLOURS.get(state, theme.TEXT)
        )
        self.text_label.config(text=text)

    def _collect(self) -> None:
        self.settings.stream = self.stream_var.get().strip()
        self.settings.preset, self.settings.device = self.preset_var.get(), self.device_var.get()
        try:
            self.settings.altitude_m = max(0.0, float(self.altitude_var.get() or 0))
        except ValueError:
            self.settings.altitude_m = 0.0

    def _newest_run(self) -> Path | None:
        runs = sorted((p for p in (REPO / "runs").glob("run_*") if p.is_dir()), reverse=True)
        return runs[0] if runs else None

    @staticmethod
    def _short(path: str) -> str:
        name = os.path.basename(path)
        return name if len(name) <= 42 else name[:39] + "..."


def _fit_geometry(root: tk.Tk) -> str:
    """Return a window size that fits the screen (leaving room for the taskbar)."""
    width = min(1280, root.winfo_screenwidth() - 40)
    height = min(800, root.winfo_screenheight() - 80)
    return f"{width}x{height}+10+10"


def _open_path(path: Path) -> None:
    """Open a file or folder with the system's default program."""
    if os.name == "nt":
        os.startfile(str(path))  # type: ignore[attr-defined]
    else:
        subprocess.Popen(["xdg-open", str(path)])


def main() -> None:
    """Start the app."""
    root = tk.Tk()
    V3RApp(root)
    root.mainloop()


__all__ = ["PANEL", "V3RApp", "main"]
