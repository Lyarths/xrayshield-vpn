#!/usr/bin/env python3
"""XrayShield VPN Lite — Zero-dependency fallback for Debian 12 / Pardus & Windows.

Features:
- Uses ONLY Python 3 standard library (zero pip installs required).
- Launches a sleek dark Tkinter GUI if a display & tkinter are available.
- Automatically falls back to an interactive Terminal CLI mode (`--cli` or headless).
- No autostart / startup entries; guaranteed Xray + system proxy cleanup on exit.
"""

from __future__ import annotations

import atexit
import os
import platform
import signal
import sys
import threading
from datetime import datetime

from core.auto_repair import run_smart_repair_and_optimize
from core.config_generator import write_xray_config
from core.constants import (
    APP_NAME,
    APP_VERSION,
    HTTP_HOST,
    HTTP_PORT,
    SOCKS_HOST,
    SOCKS_PORT,
    get_runtime_config_path,
    get_xray_binary_path,
)
from core.models import ServerProfile
from core.network_utils import fetch_peer_cert_sha256, fetch_public_ip, tcp_ping
from core.parser import parse_bulk_uris
from core.profile_store import ProfileStore
from core.proxy_manager import SystemProxyManager
from core.traffic_stats import TrafficStatsClient, format_bytes, format_speed
from core.xray_downloader import download_xray_core, is_xray_installed
from core.xray_runner import XrayRunner


class LiteController:
    """Shared connection/diagnostic controller for both Tk GUI and CLI modes."""

    def __init__(self, log_cb) -> None:
        self.log = log_cb
        self.store = ProfileStore()
        self.profiles: list[ServerProfile] = self.store.load_profiles()
        self.proxy = SystemProxyManager(on_log=self.log)
        self.runner = XrayRunner(on_log=self.log)
        self.stats = TrafficStatsClient(get_xray_binary_path())
        self.connected = False
        self.enable_fragment = False
        self.enable_doh = True
        self.enable_sys_proxy = True

        self.proxy.recover_stale_proxy()

    def ensure_xray(self) -> bool:
        if is_xray_installed():
            return True
        self.log("[SİSTEM] Xray-core bulunamadı, GitHub Releases üzerinden indiriliyor...")
        try:
            download_xray_core(
                progress_cb=lambda pct, msg: (
                    self.log(f"[İNDİRME] %{pct} - {msg}") if not msg.startswith("İndiriliyor:") else None
                )
            )
            self.stats = TrafficStatsClient(get_xray_binary_path())
            return True
        except Exception as exc:
            self.log(f"[HATA] Xray-core indirilemedi: {exc}")
            return False

    def connect(self, profile: ServerProfile) -> bool:
        if not self.ensure_xray():
            return False
        self.disconnect()

        pinned_sha256: str | None = None
        if profile.security.lower() == "tls" and profile.allow_insecure and not profile.pinned_cert_sha256:
            sni = profile.sni or profile.host or profile.address
            self.log(f"[TLS] Sertifika parmak izi alınıyor ({profile.address}:{profile.port})...")
            pinned_sha256 = fetch_peer_cert_sha256(profile.address, profile.port, sni=sni, timeout=4.0)

        cfg_path = get_runtime_config_path()
        write_xray_config(
            profile,
            cfg_path,
            enable_doh=self.enable_doh,
            enable_fragment=self.enable_fragment,
            enable_stats=True,
            log_level="warning",
            pinned_cert_sha256_override=pinned_sha256,
        )
        self.runner.start(get_xray_binary_path(), cfg_path)
        if self.enable_sys_proxy:
            self.proxy.enable(HTTP_HOST, HTTP_PORT, SOCKS_HOST, SOCKS_PORT)
        self.stats.reset()
        self.connected = True
        self.log(f"[SİSTEM] Bağlandı -> {profile.name} (SOCKS5:{SOCKS_PORT} / HTTP:{HTTP_PORT})")
        return True

    def disconnect(self) -> None:
        self.runner.stop()
        self.proxy.disable()
        self.stats.reset()
        self.connected = False


def run_cli_mode() -> int:
    """Zero-GUI interactive terminal mode (works on any Debian 12 / SSH / TTY)."""
    def cli_log(msg: str) -> None:
        ts = datetime.now().strftime("%H:%M:%S")
        print(f"[{ts}] {msg}", flush=True)

    ctrl = LiteController(cli_log)
    atexit.register(ctrl.disconnect)
    for sig_name in ("SIGINT", "SIGTERM"):
        sig = getattr(signal, sig_name, None)
        if sig is not None:
            try:
                signal.signal(sig, lambda _s, _f: (ctrl.disconnect(), sys.exit(0)))
            except Exception:
                pass

    print(f"\n=== {APP_NAME} Lite (CLI) v{APP_VERSION} [{platform.system()} {platform.machine()}] ===")
    print("Başlangıçta çalışmaz • Çıkışta Xray & sistem proxy otomatik temizlenir.\n")

    selected_idx = 0
    while True:
        status = "BAĞLI" if ctrl.connected else "BAĞLI DEĞİL"
        frag = "AÇIK" if ctrl.enable_fragment else "KAPALI"
        print(f"\n--- Durum: {status} | TLS Fragmentation: {frag} ---")
        if not ctrl.profiles:
            print(" (Henüz sunucu yok. Eklemek için [a] yazın.)")
        for i, p in enumerate(ctrl.profiles):
            marker = "*" if i == selected_idx else " "
            ms = f"{p.latency_ms}ms" if isinstance(p.latency_ms, int) and p.latency_ms >= 0 else "--"
            print(f" [{marker}] {i + 1}. {p.name} ({p.address}:{p.port}, {p.network}/{p.security}, {ms})")

        print(
            "\nKomutlar: [1-9] Sunucu seç | [b] Bağlan | [k] Kes | [p] Ping | "
            "[o] Onar & En İyi Ayarı Bul | [f] TLS Fragmentation | [i] IP & Hız | [a] Link Ekle | [q] Çıkış"
        )
        try:
            cmd = input("> ").strip().lower()
        except (EOFError, KeyboardInterrupt):
            ctrl.disconnect()
            return 0

        if cmd == "q":
            ctrl.disconnect()
            print("Güvenli çıkış yapıldı.")
            return 0
        if cmd.isdigit():
            idx = int(cmd) - 1
            if 0 <= idx < len(ctrl.profiles):
                selected_idx = idx
                print(f"Seçili sunucu: {ctrl.profiles[selected_idx].name}")
        elif cmd == "b" and ctrl.profiles:
            try:
                ctrl.connect(ctrl.profiles[selected_idx])
            except Exception as exc:
                cli_log(f"[HATA] {exc}")
        elif cmd == "k":
            ctrl.disconnect()
            cli_log("[SİSTEM] Bağlantı kesildi.")
        elif cmd == "p":
            for p in ctrl.profiles:
                ms = tcp_ping(p.address, p.port, timeout=3.0)
                p.latency_ms = ms if ms is not None else -1
                cli_log(f"[PING] {p.name} -> {f'{ms} ms' if ms else 'Zaman aşımı'}")
        elif cmd == "f":
            ctrl.enable_fragment = not ctrl.enable_fragment
            cli_log(f"[DPI] TLS Fragmentation -> {'Açık' if ctrl.enable_fragment else 'Kapalı'}")
        elif cmd == "i":
            ip, err = fetch_public_ip(use_local_proxy=ctrl.connected, timeout=6.0)
            cli_log(f"[IP] {ip if ip else f'Hata: {err}'}")
            if ctrl.connected:
                snap = ctrl.stats.poll()
                if snap:
                    cli_log(
                        f"[TRAFİK] ↓ {format_speed(snap.down_bps)} • ↑ {format_speed(snap.up_bps)} • "
                        f"Toplam: {format_bytes(snap.total_down + snap.total_up)}"
                    )
        elif cmd in ("o", "e"):
            active_id = ctrl.profiles[selected_idx].id if ctrl.profiles else None
            res = run_smart_repair_and_optimize(ctrl.profiles, active_id, ctrl.connected, cli_log)
            if res.success and res.recommended_profile_id:
                for idx, p in enumerate(ctrl.profiles):
                    if p.id == res.recommended_profile_id:
                        selected_idx = idx
                        if res.recommended_port is not None:
                            p.port = int(res.recommended_port)
                        if res.recommended_sni is not None:
                            p.sni = res.recommended_sni
                        break
                ctrl.store.save_profiles(ctrl.profiles)
                ctrl.enable_doh = res.recommended_doh
                ctrl.enable_fragment = res.recommended_fragment
                ctrl.connect(ctrl.profiles[selected_idx])
        elif cmd == "a":
            raw = input("vless://, vmess:// veya trojan:// linkini yapıştırın: ").strip()
            new_p, errs = parse_bulk_uris(raw)
            if new_p:
                ctrl.profiles.extend(new_p)
                ctrl.store.save_profiles(ctrl.profiles)
                cli_log(f"[PROFİL] {len(new_p)} profil eklendi.")
            else:
                cli_log(f"[HATA] {errs[0] if errs else 'Geçersiz link'}")


def run_tk_mode() -> int:
    """Lightweight Fluent-Dark Tkinter GUI (standard library only)."""
    import tkinter as tk
    from tkinter import messagebox, scrolledtext

    root = tk.Tk()
    root.title(f"{APP_NAME} Lite v{APP_VERSION}")
    root.geometry("860x580")
    root.configure(bg="#1C1C1E")

    BG = "#1C1C1E"
    CARD = "#26262A"
    FG = "#F3F3F3"
    MUTED = "#9E9EA8"
    ACCENT = "#0078D4"
    GREEN = "#1D6F42"

    log_box: scrolledtext.ScrolledText

    def ui_log(msg: str) -> None:
        ts = datetime.now().strftime("%H:%M:%S")
        def _append() -> None:
            log_box.configure(state="normal")
            log_box.insert("end", f"[{ts}] {msg}\n")
            log_box.see("end")
            log_box.configure(state="disabled")
        root.after(0, _append)

    ctrl = LiteController(ui_log)
    atexit.register(ctrl.disconnect)

    # Top Header
    hdr = tk.Frame(root, bg="#202023", pady=10, padx=14)
    hdr.pack(fill="x")
    tk.Label(hdr, text=f"🛡️ {APP_NAME} Lite", bg="#202023", fg="#FFFFFF", font=("Segoe UI", 13, "bold")).pack(side="left")
    speed_lbl = tk.Label(hdr, text="↓ 0 B/s • ↑ 0 B/s • Toplam: 0 B", bg="#202023", fg="#60CDFF", font=("Consolas", 10, "bold"))
    speed_lbl.pack(side="left", padx=18)

    repair_btn = tk.Button(hdr, text="🛠️ Onar & En İyi Ayar", bg=ACCENT, fg="#FFFFFF", relief="flat", padx=10, pady=4)
    repair_btn.pack(side="right")

    # Body
    body = tk.Frame(root, bg=BG, padx=12, pady=10)
    body.pack(fill="both", expand=True)

    left = tk.Frame(body, bg=CARD, padx=10, pady=10, width=320)
    left.pack(side="left", fill="y", padx=(0, 10))
    left.pack_propagate(False)

    tk.Label(left, text="SUNUCU PROFİLLERİ", bg=CARD, fg=MUTED, font=("Segoe UI", 9, "bold")).pack(anchor="w")
    listbox = tk.Listbox(left, bg="#1F1F23", fg=FG, selectbackground=ACCENT, relief="flat", highlightthickness=1, highlightbackground="#35353B")
    listbox.pack(fill="both", expand=True, pady=8)

    def refresh_list(select_idx: int = 0) -> None:
        listbox.delete(0, "end")
        for p in ctrl.profiles:
            ms = f"{p.latency_ms}ms" if isinstance(p.latency_ms, int) and p.latency_ms >= 0 else "--"
            listbox.insert("end", f"{p.name} [{p.port}] ({ms})")
        if ctrl.profiles:
            listbox.selection_set(max(0, min(select_idx, len(ctrl.profiles) - 1)))

    def selected_index() -> int:
        sel = listbox.curselection()
        return int(sel[0]) if sel else 0

    right = tk.Frame(body, bg=BG)
    right.pack(side="right", fill="both", expand=True)

    ctrl_card = tk.Frame(right, bg=CARD, padx=14, pady=12)
    ctrl_card.pack(fill="x", pady=(0, 10))

    status_lbl = tk.Label(ctrl_card, text="BAĞLI DEĞİL", bg=CARD, fg=MUTED, font=("Segoe UI", 14, "bold"))
    status_lbl.pack(anchor="w")

    btn_row = tk.Frame(ctrl_card, bg=CARD)
    btn_row.pack(fill="x", pady=(8, 6))

    connect_btn = tk.Button(btn_row, text="BAĞLAN", bg=ACCENT, fg="#FFFFFF", font=("Segoe UI", 11, "bold"), relief="flat", padx=20, pady=8)
    connect_btn.pack(side="left")

    frag_var = tk.BooleanVar(value=False)
    tk.Checkbutton(
        ctrl_card, text="TLS Fragmentation (DPI Parçalama)", variable=frag_var,
        bg=CARD, fg=FG, selectcolor="#1F1F23", activebackground=CARD, activeforeground=FG,
        command=lambda: setattr(ctrl, "enable_fragment", frag_var.get()),
    ).pack(anchor="w", pady=(4, 0))

    log_box = scrolledtext.ScrolledText(right, bg="#161618", fg="#B4B4BE", font=("Consolas", 9), relief="flat", state="disabled")
    log_box.pack(fill="both", expand=True)

    def do_toggle() -> None:
        if ctrl.connected:
            ctrl.disconnect()
            status_lbl.configure(text="BAĞLI DEĞİL", fg=MUTED)
            connect_btn.configure(text="BAĞLAN", bg=ACCENT)
            speed_lbl.configure(text="↓ 0 B/s • ↑ 0 B/s • Toplam: 0 B")
            return
        if not ctrl.profiles:
            return
        prof = ctrl.profiles[selected_index()]
        status_lbl.configure(text="BAĞLANIYOR...", fg="#FCE100")
        connect_btn.configure(state="disabled")

        def _work() -> None:
            try:
                ok = ctrl.connect(prof)
                def _done() -> None:
                    connect_btn.configure(state="normal")
                    if ok:
                        status_lbl.configure(text=f"BAĞLI • {prof.name}", fg="#6CCB5F")
                        connect_btn.configure(text="BAĞLANTIYI KES", bg=GREEN)
                    else:
                        status_lbl.configure(text="BAĞLI DEĞİL", fg=MUTED)
                root.after(0, _done)
            except Exception as exc:
                ui_log(f"[HATA] {exc}")
                root.after(0, lambda: (connect_btn.configure(state="normal"), status_lbl.configure(text="BAĞLI DEĞİL", fg=MUTED)))

        threading.Thread(target=_work, daemon=True).start()

    latency_samples: dict[str, list[int]] = {}

    def do_ping_all(silent: bool = False) -> None:
        def _work() -> None:
            for p in ctrl.profiles:
                ms = tcp_ping(p.address, p.port, timeout=3.0)
                if ms is not None:
                    samples = latency_samples.setdefault(p.id, [])
                    samples.append(ms)
                    avg_ms = round(sum(samples) / len(samples))
                    p.latency_ms = avg_ms
                    if not silent:
                        ui_log(f"[PING] {p.name} -> son: {ms} ms | ort: {avg_ms} ms ({len(samples)} ölçüm)")
                else:
                    p.latency_ms = -1
                    if not silent:
                        ui_log(f"[PING] {p.name} -> Zaman aşımı")
            root.after(0, lambda: refresh_list(selected_index()))
        threading.Thread(target=_work, daemon=True).start()

    def schedule_periodic_ping() -> None:
        do_ping_all(silent=True)
        root.after(15000, schedule_periodic_ping)

    def do_repair() -> None:
        repair_btn.configure(state="disabled", text="🛠️ Taranıyor...")
        active_id = ctrl.profiles[selected_index()].id if ctrl.profiles else None
        def _work() -> None:
            res = run_smart_repair_and_optimize(ctrl.profiles, active_id, ctrl.connected, ui_log)
            def _done() -> None:
                repair_btn.configure(state="normal", text="🛠️ Onar & En İyi Ayar")
                if res.success and res.recommended_profile_id:
                    for idx, p in enumerate(ctrl.profiles):
                        if p.id == res.recommended_profile_id:
                            if res.recommended_port is not None:
                                p.port = int(res.recommended_port)
                            if res.recommended_sni is not None:
                                p.sni = res.recommended_sni
                            refresh_list(idx)
                            break
                    ctrl.store.save_profiles(ctrl.profiles)
                    ctrl.enable_doh = res.recommended_doh
                    frag_var.set(res.recommended_fragment)
                    ctrl.enable_fragment = res.recommended_fragment
                    if ctrl.connected:
                        ctrl.disconnect()
                    do_toggle()
                    messagebox.showinfo("Onarım & En İyi Ayarlar", res.summary)
                else:
                    messagebox.showwarning("Onarım & Tanılama", res.summary)
            root.after(0, _done)
        threading.Thread(target=_work, daemon=True).start()

    def poll_speed() -> None:
        if ctrl.connected:
            def _work() -> None:
                snap = ctrl.stats.poll()
                if snap:
                    text = f"↓ {format_speed(snap.down_bps)} • ↑ {format_speed(snap.up_bps)} • Toplam: {format_bytes(snap.total_down + snap.total_up)}"
                    root.after(0, lambda: speed_lbl.configure(text=text))
            threading.Thread(target=_work, daemon=True).start()
        root.after(1500, poll_speed)

    connect_btn.configure(command=do_toggle)
    repair_btn.configure(command=do_repair)

    def do_paste_clipboard() -> None:
        try:
            raw = root.clipboard_get().strip()
        except Exception:
            raw = ""
        if not raw:
            messagebox.showinfo("Pano Boş", "Panoda yapıştırılacak bir VLESS, VMess veya Trojan linki bulunamadı.")
            return
        new_p, errs = parse_bulk_uris(raw)
        if not new_p:
            detail = "\n".join(errs[:3]) if errs else "Geçerli vless://, vmess:// veya trojan:// linki bulunamadı."
            messagebox.showwarning("Ayrıştırma Hatası", detail)
            return
        ctrl.profiles.extend(new_p)
        ctrl.store.save_profiles(ctrl.profiles)
        refresh_list(len(ctrl.profiles) - 1)
        ui_log(f"[PROFİL] Panodan {len(new_p)} sunucu profili eklendi.")

    tk.Button(left, text="+ Panodan Yapıştır", bg=ACCENT, fg="#FFFFFF", relief="flat", command=do_paste_clipboard).pack(fill="x", pady=(0, 6))
    tk.Button(left, text="⚡ Gecikme Testi", bg="#323237", fg=FG, relief="flat", command=do_ping_all).pack(fill="x", pady=(0, 6))

    def on_close() -> None:
        ctrl.disconnect()
        root.destroy()

    root.protocol("WM_DELETE_WINDOW", on_close)
    refresh_list(0)
    ui_log(f"[SİSTEM] {APP_NAME} Lite başlatıldı ({platform.system()} {platform.machine()}).")
    root.after(600, schedule_periodic_ping)
    root.after(1500, poll_speed)
    root.mainloop()
    return 0


def main() -> int:
    force_cli = "--cli" in sys.argv
    has_display = platform.system().lower() == "windows" or bool(
        os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY")
    )
    if not force_cli and has_display:
        try:
            return run_tk_mode()
        except Exception as exc:
            print(f"[BİLGİ] Tkinter GUI açılamadı ({exc}), Terminal (CLI) moduna geçiliyor...")
    return run_cli_mode()


if __name__ == "__main__":
    raise SystemExit(main())
