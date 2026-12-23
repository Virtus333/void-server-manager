import os
import subprocess
import sys
import threading
import tkinter as tk
from pathlib import Path
from tkinter import messagebox, scrolledtext, ttk

PROCESSES: list[tuple[str, subprocess.Popen]] = []
LOCK = threading.Lock()


def get_base_dir() -> Path:
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent


class VoidManagerApp(tk.Tk):
    def __init__(self) -> None:
        super().__init__()
        self.title("Void Server Manager (Docker-frei)")
        self.geometry("760x520")

        self.domain_var = tk.StringVar(value="")
        self.ip_var = tk.StringVar(value="")
        self.user_var = tk.StringVar(value="void")
        self.pass_var = tk.StringVar(value="changeme-turn-pass")

        self._build_ui()
        self.protocol("WM_DELETE_WINDOW", self.on_close)

    def _build_ui(self) -> None:
        top = ttk.Frame(self, padding=12)
        top.pack(fill="x")

        ttk.Label(top, text="Domain (wss://):").grid(row=0, column=0, sticky="w", pady=4)
        ttk.Entry(top, textvariable=self.domain_var, width=36).grid(row=0, column=1, sticky="w", padx=6)

        ttk.Label(top, text="Public IP:").grid(row=0, column=2, sticky="w", pady=4)
        ttk.Entry(top, textvariable=self.ip_var, width=22).grid(row=0, column=3, sticky="w", padx=6)

        ttk.Label(top, text="TURN User:").grid(row=1, column=0, sticky="w", pady=4)
        ttk.Entry(top, textvariable=self.user_var, width=36).grid(row=1, column=1, sticky="w", padx=6)

        ttk.Label(top, text="TURN Pass:").grid(row=1, column=2, sticky="w", pady=4)
        ttk.Entry(top, textvariable=self.pass_var, width=22, show="*").grid(row=1, column=3, sticky="w", padx=6)

        btns = ttk.Frame(self, padding=(12, 0, 12, 8))
        btns.pack(fill="x")

        self.btn_start = ttk.Button(btns, text="Server starten", command=self.start_stack)
        self.btn_start.pack(side="left", padx=(0, 8))

        self.btn_stop = ttk.Button(btns, text="Server stoppen", command=self.stop_stack, state="disabled")
        self.btn_stop.pack(side="left", padx=(0, 8))

        self.btn_status = ttk.Button(btns, text="Status", command=self.show_status)
        self.btn_status.pack(side="left")

        self.log_box = scrolledtext.ScrolledText(self, wrap="word", height=22, state="disabled")
        self.log_box.pack(fill="both", expand=True, padx=12, pady=(0, 12))

    def log(self, msg: str) -> None:
        def _append() -> None:
            self.log_box.configure(state="normal")
            self.log_box.insert("end", msg + "\n")
            self.log_box.see("end")
            self.log_box.configure(state="disabled")

        self.after(0, _append)

    def _spawn(self, name: str, cmd: list[str], cwd: Path, env: dict[str, str]) -> None:
        creationflags = subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0
        proc = subprocess.Popen(
            cmd,
            cwd=str(cwd),
            env=env,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            creationflags=creationflags,
        )
        with LOCK:
            PROCESSES.append((name, proc))

        def _reader() -> None:
            assert proc.stdout is not None
            for line in proc.stdout:
                self.log(f"[{name}] {line.rstrip()}")
            self.log(f"[{name}] beendet (Code {proc.returncode})")

        threading.Thread(target=_reader, daemon=True).start()

    def start_stack(self) -> None:
        domain = self.domain_var.get().strip()
        ip = self.ip_var.get().strip()
        user = self.user_var.get().strip()
        password = self.pass_var.get().strip()

        if not domain or not ip or not user or not password:
            messagebox.showwarning("Fehlende Daten", "Bitte Domain, Public IP, TURN User und Passwort ausfüllen.")
            return

        base = get_base_dir()
        bin_dir = base / "bin"
        caddy_exe = bin_dir / "caddy.exe"
        turn_exe = bin_dir / "turnserver.exe"
        signal_exe = bin_dir / "signaling.exe"
        caddyfile = base / "Caddyfile"

        for p in (caddy_exe, turn_exe, signal_exe, caddyfile):
            if not p.exists():
                messagebox.showerror("Datei fehlt", f"Nicht gefunden:\n{p}")
                return

        self.stop_stack(quiet=True)

        env_sig = os.environ.copy()
        env_sig["PORT"] = "8080"
        self._spawn("signaling", [str(signal_exe)], bin_dir, env_sig)

        env_turn = os.environ.copy()
        env_turn["PUBLIC_IP"] = ip
        env_turn["TURN_USER"] = user
        env_turn["TURN_PASS"] = password
        env_turn["TURN_REALM"] = domain
        self._spawn("turnserver", [str(turn_exe)], bin_dir, env_turn)

        env_caddy = os.environ.copy()
        env_caddy["VOID_DOMAIN"] = domain
        self._spawn("caddy", [str(caddy_exe), "run", "--config", str(caddyfile)], base, env_caddy)

        self.btn_start.configure(state="disabled")
        self.btn_stop.configure(state="normal")
        self.log(f"[OK] Gestartet. In der Void-App nutzen: wss://{domain}/signal")

    def stop_stack(self, quiet: bool = False) -> None:
        with LOCK:
            items = list(PROCESSES)
            PROCESSES.clear()

        for name, proc in items:
            if proc.poll() is None:
                proc.terminate()
                try:
                    proc.wait(timeout=4)
                except subprocess.TimeoutExpired:
                    proc.kill()
                if not quiet:
                    self.log(f"[OK] {name} gestoppt")

        self.btn_start.configure(state="normal")
        self.btn_stop.configure(state="disabled")

    def show_status(self) -> None:
        with LOCK:
            if not PROCESSES:
                self.log("[INFO] Keine Serverprozesse aktiv.")
                return
            for name, proc in PROCESSES:
                state = "läuft" if proc.poll() is None else f"gestoppt ({proc.returncode})"
                self.log(f"[STATUS] {name}: {state}")

    def on_close(self) -> None:
        self.stop_stack(quiet=True)
        self.destroy()


if __name__ == "__main__":
    VoidManagerApp().mainloop()

