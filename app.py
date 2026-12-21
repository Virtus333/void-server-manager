import json
import os
import secrets
import socket
import subprocess
import threading
import tkinter as tk
from tkinter import filedialog, messagebox
import customtkinter as ctk
import qrcode

ctk.set_appearance_mode("dark")
ctk.set_default_color_theme("blue")

APP_NAME = "Void Server Manager"
BASE_DIR = os.path.join(os.path.expanduser("~"), "VoidServer")
CONFIG_FILE = os.path.join(BASE_DIR, "manager-config.json")

SIGNALING_PACKAGE_JSON = """{
  "name": "void-signaling",
  "version": "1.0.0",
  "private": true,
  "dependencies": {
    "ws": "^8.18.0"
  }
}
"""

SIGNALING_DOCKERFILE = """FROM node:22-alpine
WORKDIR /app
COPY package.json ./
RUN npm ci --omit=dev
COPY server.js ./
EXPOSE 8080
CMD ["node", "server.js"]
"""

SIGNALING_SERVER_JS = """const WebSocket = require("ws");
const PORT = Number(process.env.PORT || 8080);
const rooms = new Map();
const wss = new WebSocket.Server({ port: PORT, path: "/signal" });

function leaveRoom(ws) {
  const roomId = ws.roomId;
  if (!roomId || !rooms.has(roomId)) return;
  const peers = rooms.get(roomId);
  peers.delete(ws);
  if (peers.size === 0) rooms.delete(roomId);
}

wss.on("connection", (ws) => {
  ws.on("message", (raw) => {
    let msg;
    try { msg = JSON.parse(raw.toString()); } catch { return; }
    if (msg.type === "join" && typeof msg.room === "string") {
      leaveRoom(ws);
      ws.roomId = msg.room;
      if (!rooms.has(msg.room)) rooms.set(msg.room, new Set());
      rooms.get(msg.room).add(ws);
      ws.send(JSON.stringify({ type: "joined", room: msg.room, peers: rooms.get(msg.room).size }));
      return;
    }
    if (ws.roomId && rooms.has(ws.roomId)) {
      const payload = JSON.stringify(msg);
      for (const peer of rooms.get(ws.roomId)) {
        if (peer !== ws && peer.readyState === WebSocket.OPEN) peer.send(payload);
      }
    }
  });
  ws.on("close", () => leaveRoom(ws));
  ws.on("error", () => leaveRoom(ws));
});
console.log(`Void signaling listening on :${PORT}/signal`);
"""

COMPOSE_TEMPLATE = """services:
  signaling:
    build: ./signaling
    container_name: void-signaling
    restart: unless-stopped
    environment:
      - PORT={sig_port}
    ports:
      - "{sig_port}:{sig_port}"

  coturn:
    image: coturn/coturn:4.6-alpine
    container_name: void-coturn
    restart: unless-stopped
    command: ["-c", "/etc/coturn/turnserver.conf"]
    volumes:
      - ./turnserver.conf:/etc/coturn/turnserver.conf:ro
    ports:
      - "3478:3478/tcp"
      - "3478:3478/udp"
      - "5349:5349/tcp"
      - "5349:5349/udp"
      - "49160-49200:49160-49200/udp"

  wireguard:
    image: lscr.io/linuxserver/wireguard:latest
    container_name: void-wireguard
    restart: unless-stopped
    profiles: ["vpn"]
    cap_add:
      - NET_ADMIN
      - SYS_MODULE
    environment:
      - PUID=1000
      - PGID=1000
      - TZ=Europe/Berlin
      - PEERS=void-client-1
    ports:
      - "{vpn_port}:51820/udp"
    volumes:
      - ./wg-config:/config
    sysctls:
      - net.ipv4.conf.all.src_valid_mark=1
"""


def get_lan_ip():
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("8.8.8.8", 80))
        ip = s.getsockname()[0]
        s.close()
        return ip
    except Exception:
        return "127.0.0.1"


class VoidServerManager(ctk.CTk):
    def __init__(self):
        super().__init__()
        os.makedirs(BASE_DIR, exist_ok=True)
        self.title(f"{APP_NAME} – All-in-One Server & Pairing")
        self.geometry("980x740")
        self.cfg = self._load_cfg()
        self.qr_img = None

        header = ctk.CTkFrame(self, fg_color="#111827", corner_radius=0)
        header.pack(fill="x")
        ctk.CTkLabel(header, text="Void Server Manager", font=ctk.CTkFont(size=22, weight="bold")).pack(anchor="w", padx=20, pady=(12, 2))
        ctk.CTkLabel(header, text="Signaling + coturn (STUN/TURN) + optional WireGuard + Pairing für de.voidmessenger.app", text_color="#9CA3AF").pack(anchor="w", padx=20, pady=(0, 12))

        self.tabs = ctk.CTkTabview(self)
        self.tabs.pack(fill="both", expand=True, padx=16, pady=12)

        self.t_setup = self.tabs.add("1. Setup & Hilfe")
        self.t_run = self.tabs.add("2. Server Starten")
        self.t_pair = self.tabs.add("3. QR & JSON Export")

        self._build_setup()
        self._build_run()
        self._build_pair()

    def _load_cfg(self):
        lan_ip = get_lan_ip()
        defaults = {
            "host_ip": lan_ip,
            "sig_port": 8080,
            "turn_port": 3478,
            "turn_user": "void",
            "turn_secret": secrets.token_hex(12),
            "vpn_enabled": False,
            "vpn_port": 51820,
        }
        if os.path.exists(CONFIG_FILE):
            try:
                with open(CONFIG_FILE, "r", encoding="utf-8") as f:
                    defaults.update(json.load(f))
            except Exception:
                pass
        return defaults

    def _save_cfg(self):
        self.cfg.update({
            "host_ip": self.host_entry.get().strip() or get_lan_ip(),
            "sig_port": int(self.sig_port_entry.get().strip() or 8080),
            "turn_port": int(self.turn_port_entry.get().strip() or 3478),
            "turn_user": self.turn_user_entry.get().strip() or "void",
            "turn_secret": self.turn_secret_entry.get().strip() or secrets.token_hex(12),
            "vpn_enabled": bool(self.vpn_switch.get()),
            "vpn_port": int(self.vpn_port_entry.get().strip() or 51820),
        })
        with open(CONFIG_FILE, "w", encoding="utf-8") as f:
            json.dump(self.cfg, f, indent=2)

    def _help(self, parent, text):
        f = ctk.CTkFrame(parent, fg_color="#1F2937", corner_radius=8)
        f.pack(fill="x", padx=12, pady=(6, 10))
        ctk.CTkLabel(f, text=text, justify="left", wraplength=900, text_color="#E5E7EB").pack(anchor="w", padx=12, pady=10)

    def _build_setup(self):
        self._help(
            self.t_setup,
            "Hilfe: Trage die IP/Domain ein, unter der dein Server erreichbar ist (LAN-IP für Tests, öffentliche IP/Domain für Internet). "
            "Klicke auf 'Stack-Dateien schreiben', danach im Tab 2 auf 'Server starten (Docker)'."
        )
        grid = ctk.CTkFrame(self.t_setup, fg_color="transparent")
        grid.pack(fill="x", padx=16, pady=8)

        def add_row(r, label, val, show=None):
            ctk.CTkLabel(grid, text=label).grid(row=r, column=0, sticky="w", pady=6)
            e = ctk.CTkEntry(grid, width=380, show=show or "")
            e.grid(row=r, column=1, sticky="w", padx=12, pady=6)
            e.insert(0, str(val))
            return e

        self.host_entry = add_row(0, "Server-IP / Domain:", self.cfg["host_ip"])
        self.sig_port_entry = add_row(1, "Signaling-Port (WS):", self.cfg["sig_port"])
        self.turn_port_entry = add_row(2, "STUN/TURN-Port:", self.cfg["turn_port"])
        self.turn_user_entry = add_row(3, "TURN-Benutzer:", self.cfg["turn_user"])
        self.turn_secret_entry = add_row(4, "TURN-Secret:", self.cfg["turn_secret"])
        self.vpn_port_entry = add_row(5, "WireGuard-Port (UDP):", self.cfg["vpn_port"])

        self.vpn_switch = ctk.CTkSwitch(self.t_setup, text="Optionales WireGuard-VPN im Stack aktivieren")
        self.vpn_switch.pack(anchor="w", padx=16, pady=12)
        if self.cfg["vpn_enabled"]:
            self.vpn_switch.select()

        ctk.CTkButton(self.t_setup, text="Stack-Dateien schreiben & weiter →", fg_color="#059669", command=self._write_stack_and_next).pack(anchor="e", padx=16, pady=16)

    def _write_stack_files(self):
        self._save_cfg()
        sig_dir = os.path.join(BASE_DIR, "signaling")
        os.makedirs(sig_dir, exist_ok=True)
        with open(os.path.join(sig_dir, "package.json"), "w", encoding="utf-8") as f:
            f.write(SIGNALING_PACKAGE_JSON)
        with open(os.path.join(sig_dir, "Dockerfile"), "w", encoding="utf-8") as f:
            f.write(SIGNALING_DOCKERFILE)
        with open(os.path.join(sig_dir, "server.js"), "w", encoding="utf-8") as f:
            f.write(SIGNALING_SERVER_JS)

        turn_conf = (
            f"listening-port={self.cfg['turn_port']}\n"
            "tls-listening-port=5349\n"
            "fingerprint\nlt-cred-mech\nuse-auth-secret\n"
            f"static-auth-secret={self.cfg['turn_secret']}\n"
            "realm=void.local\nmin-port=49160\nmax-port=49200\nno-cli\n"
        )
        with open(os.path.join(BASE_DIR, "turnserver.conf"), "w", encoding="utf-8") as f:
            f.write(turn_conf)

        compose = COMPOSE_TEMPLATE.format(
            sig_port=self.cfg["sig_port"],
            vpn_port=self.cfg["vpn_port"],
        )
        with open(os.path.join(BASE_DIR, "docker-compose.yml"), "w", encoding="utf-8") as f:
            f.write(compose)

    def _write_stack_and_next(self):
        self._write_stack_files()
        self._log(f"[OK] Stack geschrieben in {BASE_DIR}")
        self.tabs.set("2. Server Starten")

    def _build_run(self):
        self._help(
            self.t_run,
            "Steuerung: Startet Signaling + coturn (und optional WireGuard) über Docker Desktop / Docker Engine. "
            "Mit 'Ports prüfen' testest du direkt die Erreichbarkeit."
        )
        btns = ctk.CTkFrame(self.t_run, fg_color="transparent")
        btns.pack(fill="x", padx=16, pady=6)
        ctk.CTkButton(btns, text="Server starten", fg_color="#059669", command=self._start_stack).pack(side="left", padx=(0, 8))
        ctk.CTkButton(btns, text="Server stoppen", fg_color="#DC2626", command=self._stop_stack).pack(side="left", padx=8)
        ctk.CTkButton(btns, text="Status", command=lambda: self._compose_async(["ps"])).pack(side="left", padx=8)
        ctk.CTkButton(btns, text="Ports prüfen", fg_color="#2563EB", command=self._check_ports_async).pack(side="left", padx=8)

        self.log_box = ctk.CTkTextbox(self.t_run, height=430)
        self.log_box.pack(fill="both", expand=True, padx=16, pady=10)

    def _log(self, msg):
        self.log_box.insert(tk.END, msg + "\n")
        self.log_box.see(tk.END)

    def _compose_async(self, args):
        self._write_stack_files()
        cmd = ["docker", "compose"]
        if self.cfg["vpn_enabled"] and args[0] == "up":
            cmd += ["--profile", "vpn"]
        cmd += args

        def worker():
            try:
                res = subprocess.run(cmd, cwd=BASE_DIR, capture_output=True, text=True, timeout=300)
                out = (res.stdout or "") + (res.stderr or "")
                self.after(0, lambda: self._log(f"[{' '.join(cmd)} -> {res.returncode}]\n{out}"))
            except Exception as e:
                self.after(0, lambda: self._log(f"[FEHLER] {e}"))

        threading.Thread(target=worker, daemon=True).start()

    def _start_stack(self):
        self._compose_async(["up", "-d", "--build"])

    def _stop_stack(self):
        self._compose_async(["down"])

    def _check_ports_async(self):
        self._save_cfg()
        host = self.cfg["host_ip"]
        ports = [self.cfg["sig_port"], self.cfg["turn_port"]]

        def worker():
            lines = []
            for p in ports:
                try:
                    with socket.create_connection((host, int(p)), timeout=3):
                        lines.append(f"[OK] {host}:{p}/tcp erreichbar")
                except Exception as e:
                    lines.append(f"[FAIL] {host}:{p}/tcp -> {e}")
            self.after(0, lambda: self._log("\n".join(lines)))

        threading.Thread(target=worker, daemon=True).start()

    def _build_pair(self):
        self._help(self.t_pair, "Scanne den QR-Code in de.voidmessenger.app oder exportiere void-client-config.json.")
        btns = ctk.CTkFrame(self.t_pair, fg_color="transparent")
        btns.pack(fill="x", padx=16, pady=6)
        ctk.CTkButton(btns, text="Aktualisieren", command=self._refresh_pair).pack(side="left", padx=(0, 8))
        ctk.CTkButton(btns, text="JSON speichern", fg_color="#059669", command=self._save_json).pack(side="left", padx=8)

        body = ctk.CTkFrame(self.t_pair, fg_color="transparent")
        body.pack(fill="both", expand=True, padx=16, pady=8)

        self.json_box = ctk.CTkTextbox(body, width=540)
        self.json_box.pack(side="left", fill="both", expand=True, padx=(0, 12))

        qr_frame = ctk.CTkFrame(body, width=260)
        qr_frame.pack(side="right", fill="y")
        self.qr_label = ctk.CTkLabel(qr_frame, text="")
        self.qr_label.pack(padx=16, pady=20)
        self._refresh_pair()

    def _payload(self):
        self._save_cfg()
        h = self.cfg["host_ip"]
        return {
            "app": "de.voidmessenger.app",
            "version": 1,
            "signalingUrl": f"ws://{h}:{self.cfg['sig_port']}/signal",
            "iceServers": [
                {"urls": [f"stun:{h}:{self.cfg['turn_port']}"]},
                {
                    "urls": [f"turn:{h}:{self.cfg['turn_port']}?transport=udp"],
                    "username": self.cfg["turn_user"],
                    "credential": self.cfg["turn_secret"],
                },
            ],
            "vpnOverlay": {
                "enabled": self.cfg["vpn_enabled"],
                "endpoint": f"{h}:{self.cfg['vpn_port']}",
            },
        }

    def _refresh_pair(self):
        data = self._payload()
        self.json_box.delete("1.0", tk.END)
        self.json_box.insert(tk.END, json.dumps(data, indent=2))
        qr = qrcode.QRCode(box_size=5, border=2)
        qr.add_data(json.dumps(data, separators=(",", ":")))
        qr.make(fit=True)
        img = qr.make_image(fill_color="black", back_color="white").convert("RGB")
        self.qr_img = ctk.CTkImage(light_image=img, dark_image=img, size=(220, 220))
        self.qr_label.configure(image=self.qr_img)

    def _save_json(self):
        data = self._payload()
        p = filedialog.asksaveasfilename(defaultextension=".json", initialfile="void-client-config.json")
        if p:
            with open(p, "w", encoding="utf-8") as f:
                json.dump(data, f, indent=2)
            messagebox.showinfo(APP_NAME, f"Gespeichert:\n{p}")


if __name__ == "__main__":
    VoidServerManager().mainloop()
