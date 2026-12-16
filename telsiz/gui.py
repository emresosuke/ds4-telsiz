"""Türkçe Tkinter arayüzü: aygıt seçimi, ses seviyeleri, kanal göstergesi."""

import queue
import tkinter as tk
from tkinter import messagebox, ttk

from . import __version__, devices
from .gamebridge import DEFAULT_PORT, GameBridge
from .meter import FLOOR_DB
from .pipeline import Config, Pipeline

MODES = [
    ("voice", "Ses (konuşmayı ayıkla)"),
    ("center", "Merkez kanal (5.1 kaynak)"),
    ("game", "Oyun modu (GTA V, deneysel)"),
    ("all", "Tüm ses"),
]
NONE = "(yok)"
AUTO = "(otomatik)"
DEFAULT_SRC = "(varsayılan hoparlör)"
METER_W, METER_H = 26, 120


class App:
    def __init__(self, root):
        self.root = root
        self.pipe = None
        self.bridge = None
        self.logs = queue.Queue()
        root.title(f"DS4 Telsiz {__version__}")
        root.minsize(560, 520)
        root.protocol("WM_DELETE_WINDOW", self.on_close)

        frm = ttk.Frame(root, padding=12)
        frm.pack(fill="both", expand=True)
        frm.columnconfigure(1, weight=1)

        r = 0
        ttk.Label(frm, text="Mod:").grid(row=r, column=0, sticky="w", pady=3)
        self.mode = ttk.Combobox(frm, state="readonly", values=[m[1] for m in MODES])
        self.mode.current(0)
        self.mode.grid(row=r, column=1, columnspan=2, sticky="ew")
        self.mode.bind("<<ComboboxSelected>>", lambda e: self._mode_changed())

        r += 1
        ttk.Label(frm, text="Giriş (kaynak):").grid(row=r, column=0, sticky="w", pady=3)
        self.src = ttk.Combobox(frm, state="readonly")
        self.src.grid(row=r, column=1, sticky="ew")
        ttk.Button(frm, text="Yenile", command=self.refresh).grid(row=r, column=2, padx=(6, 0))

        r += 1
        ttk.Label(frm, text="Kol (DS4):").grid(row=r, column=0, sticky="w", pady=3)
        self.ctrl = ttk.Combobox(frm, state="readonly")
        self.ctrl.grid(row=r, column=1, columnspan=2, sticky="ew")

        r += 1
        ttk.Label(frm, text="Laptop çıkışı:").grid(row=r, column=0, sticky="w", pady=3)
        self.main = ttk.Combobox(frm, state="readonly")
        self.main.grid(row=r, column=1, columnspan=2, sticky="ew")

        r += 1
        self.ctrl_vol = tk.DoubleVar(value=100)
        self.main_vol = tk.DoubleVar(value=100)
        self._slider(frm, r, "Kol sesi:", self.ctrl_vol)
        r += 1
        self._slider(frm, r, "Laptop sesi:", self.main_vol)
        r += 1
        self.threshold = tk.DoubleVar(value=-45)
        self._slider(frm, r, "Kapı eşiği (dB):", self.threshold, -70, -10, fmt="{:.0f}")

        r += 1
        opts = ttk.Frame(frm)
        opts.grid(row=r, column=0, columnspan=3, sticky="w", pady=(4, 0))
        self.beeps = tk.BooleanVar(value=True)
        self.vad = tk.BooleanVar(value=False)
        ttk.Checkbutton(opts, text="Bip / cızırtı sesleri", variable=self.beeps).pack(side="left")
        ttk.Checkbutton(opts, text="Konuşma algılama (VAD)", variable=self.vad).pack(side="left", padx=12)

        r += 1
        btns = ttk.Frame(frm)
        btns.grid(row=r, column=0, columnspan=3, sticky="w", pady=8)
        self.start_btn = ttk.Button(btns, text="Başlat", command=self.start)
        self.start_btn.pack(side="left")
        self.stop_btn = ttk.Button(btns, text="Durdur", command=self.stop, state="disabled")
        self.stop_btn.pack(side="left", padx=6)
        self.meter_btn = ttk.Button(btns, text="Sadece göster (meter)", command=lambda: self.start(meter=True))
        self.meter_btn.pack(side="left")

        r += 1
        ttk.Label(frm, text="Giriş kanalları:").grid(row=r, column=0, sticky="nw")
        self.canvas = tk.Canvas(frm, height=METER_H + 22, highlightthickness=0)
        self.canvas.grid(row=r, column=1, columnspan=2, sticky="ew")

        r += 1
        self.status = tk.StringVar(value="Hazır.")
        ttk.Label(frm, textvariable=self.status, wraplength=520, justify="left").grid(
            row=r, column=0, columnspan=3, sticky="w", pady=(6, 0))
        r += 1
        self.warn = tk.StringVar(value="")
        ttk.Label(frm, textvariable=self.warn, foreground="#b00", wraplength=520,
                  justify="left").grid(row=r, column=0, columnspan=3, sticky="w")
        r += 1
        self.log = tk.Text(frm, height=5, state="disabled", wrap="word")
        self.log.grid(row=r, column=0, columnspan=3, sticky="nsew", pady=(6, 0))
        frm.rowconfigure(r, weight=1)

        self.ctrl_vol.trace_add("write", lambda *a: self._apply_volumes())
        self.main_vol.trace_add("write", lambda *a: self._apply_volumes())
        self.refresh()
        self._mode_changed()
        self._tick()

    def _slider(self, frm, r, label, var, lo=0, hi=200, fmt="{:.0f}%"):
        ttk.Label(frm, text=label).grid(row=r, column=0, sticky="w", pady=3)
        ttk.Scale(frm, from_=lo, to=hi, variable=var).grid(row=r, column=1, sticky="ew")
        txt = tk.StringVar()
        upd = lambda *a: txt.set(fmt.format(var.get()))  # noqa: E731
        var.trace_add("write", upd)
        upd()
        ttk.Label(frm, textvariable=txt, width=6).grid(row=r, column=2, sticky="e")

    def _mode_key(self):
        return MODES[self.mode.current()][0]

    def _mode_changed(self):
        needs_main = self._mode_key() in ("center", "game")
        if needs_main and self.main.get() == NONE and len(self.main["values"]) > 1:
            self.main.current(1)

    def refresh(self):
        try:
            info = devices.list_detailed()
        except devices.DeviceError as exc:
            messagebox.showerror("Hata", str(exc))
            return
        srcs = [DEFAULT_SRC] + [f"{n}  [{ch} kanal]" for n, ch in info["loopbacks"]]
        srcs += [f"{n}  [{ch} kanal, kayıt]" for n, ch in info["recorders"]]
        self._src_names = [None] + [n for n, _ in info["loopbacks"]] + [n for n, _ in info["recorders"]]
        self.src["values"] = srcs
        prev = self.src.current()
        self.src.current(prev if 0 <= prev < len(srcs) else 0)
        for i, n in enumerate(self._src_names):
            if n and any(k in n.lower() for k in ("cable", "voicemeeter")) and prev <= 0:
                self.src.current(i)
                break
        outs = [n for n, _ in info["outputs"]]
        self.ctrl["values"] = [AUTO] + outs
        self.ctrl.current(outs.index(info["controller"]) + 1 if info["controller"] in outs else 0)
        self.main["values"] = [NONE] + outs
        if self.main.current() < 0:
            self.main.current(0)
        self.status.set("Kol bulundu: " + info["controller"] if info["controller"]
                        else "Kol bulunamadı. Bluetooth/USB ile bağlayıp 'Yenile'ye bas.")

    def _apply_volumes(self):
        if self.pipe is not None:
            self.pipe.controller_volume = self.ctrl_vol.get() / 100.0
            self.pipe.main_volume = self.main_vol.get() / 100.0

    def _log(self, msg):
        self.logs.put(msg)

    def start(self, meter=False):
        if self.pipe is not None:
            return
        mode = "meter" if meter else self._mode_key()
        ctrl = self.ctrl.get()
        main = self.main.get()
        cfg = Config(
            mode=mode,
            source=self._src_names[self.src.current()] if self.src.current() >= 0 else None,
            device=None if ctrl in ("", AUTO) else ctrl,
            main=None if main in ("", NONE) else main,
            threshold=self.threshold.get(),
            controller_volume=self.ctrl_vol.get() / 100.0,
            main_volume=self.main_vol.get() / 100.0,
            beeps=self.beeps.get(),
            vad="spectral" if self.vad.get() else "off",
        )
        game_state = None
        try:
            if mode == "game":
                self.bridge = GameBridge(DEFAULT_PORT).start()
                game_state = self.bridge.state
            self.pipe = Pipeline(cfg, game_state=game_state, log=self._log).start()
        except Exception as exc:  # noqa: BLE001
            self.pipe = None
            if self.bridge:
                self.bridge.stop()
                self.bridge = None
            messagebox.showerror("Başlatılamadı", str(exc))
            return
        self.start_btn["state"] = self.meter_btn["state"] = "disabled"
        self.stop_btn["state"] = "normal"
        self._log(f"Başladı: {mode} | kaynak: {self.pipe.names.get('source')} "
                  f"({self.pipe.in_channels} kanal)")

    def stop(self):
        if self.pipe is not None:
            self.pipe.stop()
            self.pipe = None
        if self.bridge is not None:
            self.bridge.stop()
            self.bridge = None
        self.start_btn["state"] = self.meter_btn["state"] = "normal"
        self.stop_btn["state"] = "disabled"
        self.status.set("Durduruldu.")
        self.warn.set("")
        self.canvas.delete("all")

    def _draw_meters(self, labels, levels):
        c = self.canvas
        c.delete("all")
        for i, (lab, db) in enumerate(zip(labels, levels)):
            x = 8 + i * (METER_W + 14)
            frac = 0.0 if db <= -60 else min(1.0, (db + 60) / 60)
            c.create_rectangle(x, 4, x + METER_W, 4 + METER_H, outline="#888")
            h = frac * METER_H
            color = "#2a2" if db < -12 else "#dd2" if db < -3 else "#d22"
            if h > 0:
                c.create_rectangle(x + 1, 4 + METER_H - h, x + METER_W - 1, 4 + METER_H,
                                   fill=color, outline="")
            c.create_text(x + METER_W / 2, METER_H + 14, text=lab)

    def _tick(self):
        while not self.logs.empty():
            msg = self.logs.get()
            self.log["state"] = "normal"
            self.log.insert("end", msg + "\n")
            self.log.see("end")
            self.log["state"] = "disabled"
        if self.pipe is not None:
            st = self.pipe.status()
            self._draw_meters(st["labels"], [max(FLOOR_DB, d) for d in st["levels_db"]])
            ok = lambda k: "bağlı" if st["connected"][k] else "BAĞLANIYOR…"  # noqa: E731
            parts = [f"Kaynak: {ok('source')}"]
            if st["mode"] != "meter":
                parts.append(f"Kol: {ok('controller')}")
                if "main" in st["names"]:
                    parts.append(f"Laptop: {ok('main')}")
                parts.append("TELSİZ AÇIK" if st["gate_open"] else "telsiz kapalı")
                parts.append(f"gecikme {st['buffered_ms'].get('in', 0) + st['buffered_ms'].get('controller', 0):.0f} ms")
                parts.append(f"taşma {st['overflows']} / boşalma {sum(st['underruns'].values())}")
            parts.append(f"kesinti {st['discontinuities']}")
            rc = sum(st["reconnects"].values())
            if rc:
                parts.append(f"yeniden bağlanma {rc}")
            g = st.get("game")
            if g is not None:
                parts.append("Oyun: " + ("bağlı değil" if not g["connected"] else
                                         "TELEFON" if g["phone"] else
                                         "KONUŞMA" if g["scripted"] else "sessiz")
                             + (f" (aranma {g['wanted']})" if g["connected"] and g["wanted"] else ""))
            self.status.set(" | ".join(parts))
            warns = []
            if st["stereo_suspected"]:
                warns.append("Merkez (FC) kanal sessiz: oyun stereo çıkıyor. Oyunda ve Windows'ta "
                             "ses çıkışını 5.1/7.1 yap.")
            if st["mode"] in ("center", "game") and len(st["labels"]) < 3:
                warns.append("Kaynak çok kanallı değil.")
            self.warn.set(" ".join(warns))
        self.root.after(100, self._tick)

    def on_close(self):
        self.stop()
        self.root.destroy()


def main():
    root = tk.Tk()
    try:
        ttk.Style(root).theme_use("vista")
    except tk.TclError:
        pass
    App(root)
    root.mainloop()


if __name__ == "__main__":
    main()
