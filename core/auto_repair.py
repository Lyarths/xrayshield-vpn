"""Intelligent Auto-Repair & Discord.com Deep Diagnostic Engine."""

from __future__ import annotations

import copy
import os
import platform
import socket
import ssl
import stat
import subprocess
import tempfile
import threading
import time
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

from core.config_generator import write_xray_config
from core.constants import (
    DISCORD_PROBE_URL,
    HTTP_HOST,
    HTTP_PORT,
    OPTIMIZER_PROBE_TARGETS,
    PORT_PRESETS,
    SOCKS_PORT,
    get_xray_binary_path,
)
from core.models import ServerProfile
from core.network_utils import check_clock_drift, fetch_peer_cert_sha256, tcp_ping
from core.xray_downloader import is_xray_installed

LogCallback = Callable[[str], None]

# Ephemeral Xray test processes spawned by the optimizer/repair (tracked so PANIC can kill them)
_active_test_procs: set[subprocess.Popen] = set()
_active_lock = threading.Lock()


def kill_all_test_processes() -> int:
    """Terminate ONLY the Xray test processes this app spawned, and delete their temp configs."""
    with _active_lock:
        procs = list(_active_test_procs)
        _active_test_procs.clear()
    killed = 0
    for proc in procs:
        try:
            if proc.poll() is None:
                proc.kill()
                killed += 1
        except OSError:
            pass
    tmp_dir = Path(tempfile.gettempdir())
    for pattern in ("xray_opt_*.json", "xray_repair_*.json"):
        for f in tmp_dir.glob(pattern):
            try:
                f.unlink()
            except OSError:
                pass
    return killed


@dataclass
class ProbeResult:
    ok: bool
    status_code: int | None = None
    latency_ms: int | None = None
    diagnosis: str = ""
    raw_error: str = ""
    passed_targets: int = 0
    total_targets: int = 1
    target_report: str = ""


@dataclass
class RepairResult:
    success: bool
    recommended_profile_id: str | None = None
    recommended_port: int | None = None
    recommended_sni: str | None = None
    recommended_doh: bool = True
    recommended_fragment: bool = False
    discord_latency_ms: int | None = None
    summary: str = ""


def probe_url_via_proxy(
    url: str,
    site_label: str,
    proxy_host: str,
    proxy_port: int,
    timeout: float = 5.5,
) -> ProbeResult:
    """Send an HTTPS request to a target URL via HTTP proxy and classify failure causes."""
    opener = urllib.request.build_opener(
        urllib.request.ProxyHandler(
            {
                "http": f"http://{proxy_host}:{proxy_port}",
                "https": f"http://{proxy_host}:{proxy_port}",
            }
        )
    )
    req = urllib.request.Request(
        url,
        method="GET",
        headers={
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/126.0 Safari/537.36",
            "Accept": "*/*",
        },
    )
    start = time.perf_counter()
    try:
        with opener.open(req, timeout=timeout) as resp:
            elapsed = max(1, int((time.perf_counter() - start) * 1000))
            code = getattr(resp, "status", 200)
            return ProbeResult(
                ok=True,
                status_code=code,
                latency_ms=elapsed,
                diagnosis=f"{site_label} erişimi sağlıklı (HTTP {code}, {elapsed} ms).",
                passed_targets=1,
                total_targets=1,
                target_report=f"{site_label} ✓ ({elapsed}ms)",
            )
    except urllib.error.HTTPError as exc:
        elapsed = max(1, int((time.perf_counter() - start) * 1000))
        if 200 <= exc.code < 500:
            return ProbeResult(
                ok=True,
                status_code=exc.code,
                latency_ms=elapsed,
                diagnosis=f"{site_label} erişimi doğrulandı (HTTP {exc.code}, {elapsed} ms).",
                passed_targets=1,
                total_targets=1,
                target_report=f"{site_label} ✓ ({elapsed}ms)",
            )
        return ProbeResult(
            ok=False,
            status_code=exc.code,
            latency_ms=elapsed,
            diagnosis=f"{site_label} HTTP {exc.code} döndürdü.",
            raw_error=str(exc),
            passed_targets=0,
            total_targets=1,
            target_report=f"{site_label} ✗ (HTTP {exc.code})",
        )
    except Exception as exc:
        msg = str(exc)
        low = msg.lower()
        if isinstance(exc, (TimeoutError, socket.timeout)) or "timed out" in low:
            diag = "Zaman aşımı: Sunucu portu/IP'si güvenlik duvarı tarafından düşürülüyor olabilir."
        elif "eof" in low or "reset" in low or "10054" in low or "broken pipe" in low:
            diag = "Bağlantı sıfırlandı (DPI / SNI filtresi veya yanlış sunucu portu)."
        elif isinstance(exc, ssl.SSLError) or "ssl" in low or "certificate" in low:
            diag = "TLS el sıkışma / sertifika hatası (SNI maskeleme veya sertifika sabitleme gerekli)."
        elif "refused" in low or "10061" in low:
            diag = "Yerel Xray proxy portu (HTTP) dinlemiyor."
        else:
            diag = f"Tünel iletişim hatası: {msg[:120]}"
        return ProbeResult(
            ok=False,
            diagnosis=diag,
            raw_error=msg,
            passed_targets=0,
            total_targets=1,
            target_report=f"{site_label} ✗",
        )


def probe_discord_via_proxy(
    proxy_host: str,
    proxy_port: int,
    timeout: float = 6.0,
) -> ProbeResult:
    """Send an HTTPS request to discord.com via HTTP proxy."""
    return probe_url_via_proxy(DISCORD_PROBE_URL, "discord.com", proxy_host, proxy_port, timeout=timeout)


def probe_all_targets_via_proxy(
    proxy_host: str,
    proxy_port: int,
    timeout: float = 5.5,
) -> ProbeResult:
    """Probe discord.com, netflix.com, and roblox.com in parallel through the tunnel."""
    results: dict[str, ProbeResult] = {}
    with ThreadPoolExecutor(max_workers=len(OPTIMIZER_PROBE_TARGETS)) as pool:
        futs = {
            pool.submit(probe_url_via_proxy, url, label, proxy_host, proxy_port, timeout): label
            for label, url in OPTIMIZER_PROBE_TARGETS
        }
        for fut in as_completed(futs):
            label = futs[fut]
            results[label] = fut.result()

    ordered_reports: list[str] = []
    latencies: list[int] = []
    passed = 0
    first_error_diag = ""
    for label, _url in OPTIMIZER_PROBE_TARGETS:
        r = results[label]
        ordered_reports.append(r.target_report)
        if r.ok:
            passed += 1
            if r.latency_ms is not None:
                latencies.append(r.latency_ms)
        elif not first_error_diag:
            first_error_diag = r.diagnosis

    avg_ms = int(sum(latencies) / len(latencies)) if latencies else None
    report_str = " | ".join(ordered_reports)
    return ProbeResult(
        ok=passed > 0,
        latency_ms=avg_ms,
        diagnosis=report_str if passed > 0 else first_error_diag,
        passed_targets=passed,
        total_targets=len(OPTIMIZER_PROBE_TARGETS),
        target_report=report_str,
    )


def _test_profile_isolated(
    xray_binary: Path,
    profile: ServerProfile,
    enable_fragment: bool,
    log: LogCallback,
    *,
    enable_doh: bool = True,
    slot_index: int = 0,
    cert_cache: dict[tuple[str, int, str], str | None] | None = None,
) -> ProbeResult:
    """Spin up an isolated ephemeral Xray process to test a profile against discord.com."""
    test_socks = 19300 + (slot_index * 2)
    test_http = 19301 + (slot_index * 2)
    pinned_sha256: str | None = None

    if profile.security.lower() == "tls" and profile.allow_insecure and not profile.pinned_cert_sha256:
        effective_sni = profile.sni or profile.host or profile.address
        cache_key = (profile.address, int(profile.port), effective_sni)
        if cert_cache is not None and cache_key in cert_cache:
            pinned_sha256 = cert_cache[cache_key]
        else:
            pinned_sha256 = fetch_peer_cert_sha256(
                profile.address, profile.port, sni=effective_sni, timeout=3.0
            )
            if cert_cache is not None:
                cert_cache[cache_key] = pinned_sha256

    tmp_cfg = Path(tempfile.gettempdir()) / f"xray_opt_{slot_index}_{profile.port}.json"
    write_xray_config(
        profile,
        tmp_cfg,
        socks_port=test_socks,
        http_port=test_http,
        enable_doh=enable_doh,
        enable_fragment=enable_fragment,
        enable_stats=False,
        log_level="warning",
        pinned_cert_sha256_override=pinned_sha256,
    )

    creationflags = subprocess.CREATE_NO_WINDOW if platform.system().lower() == "windows" else 0
    env = os.environ.copy()
    env["XRAY_LOCATION_ASSET"] = str(xray_binary.parent)

    proc = subprocess.Popen(
        [str(xray_binary), "run", "-c", str(tmp_cfg)],
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        stdin=subprocess.DEVNULL,
        text=True,
        encoding="utf-8",
        errors="replace",
        env=env,
        creationflags=creationflags,
    )
    with _active_lock:
        _active_test_procs.add(proc)
    try:
        deadline = time.monotonic() + 2.0
        ready = False
        while time.monotonic() < deadline:
            if proc.poll() is not None:
                break
            try:
                with socket.create_connection(("127.0.0.1", test_http), timeout=0.2):
                    ready = True
                    break
            except OSError:
                time.sleep(0.08)

        if not ready:
            return ProbeResult(ok=False, diagnosis="Xray test süreci bu kombinasyonla başlatılamadı.")

        doh_tag = "DoH:Açık" if enable_doh else "DoH:Kapalı"
        frag_tag = "Frag:Açık" if enable_fragment else "Frag:Kapalı"
        log(f"[OPTİMİZE] Deneniyor: {profile.name} :{profile.port} ({doh_tag}, {frag_tag}, SNI:{profile.sni or '-'})")
        return probe_all_targets_via_proxy("127.0.0.1", test_http, timeout=5.5)
    finally:
        with _active_lock:
            _active_test_procs.discard(proc)
        if proc.poll() is None:
            proc.terminate()
            try:
                proc.wait(timeout=2.0)
            except subprocess.TimeoutExpired:
                proc.kill()
        try:
            tmp_cfg.unlink(missing_ok=True)
        except OSError:
            pass


def get_os_fix_command(issue: str) -> str:
    """Return an OS-specific copy-paste terminal command to resolve common issues."""
    is_win = platform.system().lower() == "windows"
    if issue == "clock_skew":
        if is_win:
            return "Yönetici PowerShell/CMD: w32tm /resync /force"
        return "Debian/Linux: sudo timedatectl set-ntp true && sudo systemctl restart systemd-timesyncd"
    if issue == "xray_chmod":
        return f'chmod +x "{get_xray_binary_path()}"'
    if issue == "port_in_use":
        if is_win:
            return f"CMD: netstat -ano | findstr :{HTTP_PORT}  (veya: taskkill /F /IM xray.exe)"
        return f"Terminal: ss -tulpn | grep {HTTP_PORT}  (veya: ./packaging/nihaikapat.sh)"
    if issue == "no_internet":
        if is_win:
            return "CMD: ipconfig /flushdns && ping -n 2 1.1.1.1"
        return "Terminal: ping -c 2 1.1.1.1 && nmcli networking connectivity check"
    if issue == "proxy_stuck":
        if is_win:
            return "Uygulamada 🚨 PANIC butonuna basın veya Ayarlar > Ağ ve İnternet > Ara Sunucu'yu kapatın."
        return "Terminal: ./packaging/nihaikapat.sh  (veya: gsettings set org.gnome.system.proxy mode 'none')"
    if issue == "expired_account":
        return "Yeni ücretsiz VLESS/VMess linki alıp '+ Panodan Yapıştır' ile ekleyin (eski hesabın süresi dolmuş olabilir)."
    if issue == "browser_tip":
        if is_win:
            return "Firefox kullanıyorsanız: Ayarlar > Ağ Ayarları > 'Sistem vekil sunucu ayarlarını kullan' açık olmalı."
        return "Wine/Terminal için: source ~/.config/xray-vpn-client/proxy.env  |  Firefox: Sistem vekil sunucusunu açın."
    if issue == "ssl_mitm":
        return (
            "Ağda Deep SSL Inspection (FortiGate/MEB MITM) algılandı! "
            "TLS Fragmentation'ı açın veya VLESS+Reality (XTLS) destekli bir sunucu kullanın."
        )
    return ""


_MITM_CA_KEYWORDS = (
    "fortinet",
    "fortigate",
    "zscaler",
    "palo alto",
    "sophos",
    "checkpoint",
    "bluecoat",
    "sonicwall",
    "meb.gov.tr",
    "fatih",
)


def detect_corporate_ssl_mitm(host: str, port: int, sni: str | None = None) -> str | None:
    """Inspect server TLS cert issuer for known corporate Deep SSL Inspection CAs."""
    ctx = ssl.create_default_context()
    ctx.check_hostname = False
    ctx.verify_mode = ssl.CERT_NONE
    try:
        with socket.create_connection((host, int(port)), timeout=3.0) as sock:
            with ctx.wrap_socket(sock, server_hostname=(sni or host)) as ssock:
                der = ssock.getpeercert(binary_form=True)
                if not der:
                    return None
                # Fast ASCII scan on raw DER issuer bytes (avoids extra cryptography dep)
                ascii_text = der.decode("latin-1", errors="ignore").lower()
                for kw in _MITM_CA_KEYWORDS:
                    if kw in ascii_text:
                        return kw
    except OSError:
        return None
    return None


def run_smart_repair_and_optimize(
    profiles: list[ServerProfile],
    active_profile_id: str | None,
    is_currently_connected: bool,
    log: LogCallback,
    cancel_event: threading.Event | None = None,
    max_seconds: float = 90.0,
) -> RepairResult:
    """Unified Smart Engine: System health check + actionable OS fix commands + 3-site parallel optimizer."""
    started = time.monotonic()
    log("══════════ 🛠️ ONAR & EN İYİ AYARI BUL BAŞLATILDI ══════════")

    # 1) Xray binary & Linux executable permission check
    xray_bin = get_xray_binary_path()
    if not is_xray_installed():
        msg = (
            "Xray-core ikili dosyası bulunamadı.\n"
            f"• Beklenen konum: {xray_bin}\n"
            "• Çözüm: Uygulamayı internet varken yeniden açın veya https://github.com/XTLS/Xray-core/releases adresinden indirip bu klasöre koyun."
        )
        log(f"[ONARIM/HATA] {msg}")
        return RepairResult(success=False, summary=msg)

    if os.name != "nt" and not os.access(xray_bin, os.X_OK):
        try:
            xray_bin.chmod(xray_bin.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
            log("[ONARIM ✓] Linux Xray-core çalıştırma izni (chmod +x) otomatik düzeltildi.")
        except OSError as exc:
            cmd = get_os_fix_command("xray_chmod")
            log(f"[ONARIM/HATA] Xray çalıştırma izni verilemedi ({exc}). Çözüm komutu: {cmd}")
            return RepairResult(success=False, summary=f"Xray çalıştırma izni eksik.\n• Çözüm: {cmd}")

    # 2) Clock drift check (TLS/Reality breaks if drift > 60s)
    clock_warning_note = ""
    drift, is_skew = check_clock_drift()
    if is_skew and drift is not None:
        fix_cmd = get_os_fix_command("clock_skew")
        clock_warning_note = f"\n⚠️ Saat Sapması ({int(drift)} sn): {fix_cmd}"
        log(f"[ONARIM/UYARI] Sistem saati {int(drift)} sn sapmış! TLS bağlantıları bu yüzden başarısız olabilir.")
        log(f"[ÇÖZÜM KOMUTU] {fix_cmd}")
    elif drift is not None:
        log(f"[ONARIM ✓] Sistem saati normal (sapma: {drift:.1f} sn).")

    # 3) Corporate Deep SSL Inspection (FortiGate / MEB MITM) quick check
    active_p = next((p for p in profiles if p.id == active_profile_id), profiles[0] if profiles else None)
    if active_p and active_p.security.lower() == "tls":
        mitm_hit = detect_corporate_ssl_mitm(
            active_p.address, active_p.port, sni=(active_p.sni or active_p.host or active_p.address)
        )
        if mitm_hit:
            log(f"[ONARIM/TEŞHİS] Kurumsal Deep SSL Inspection (MITM) tespit edildi ({mitm_hit.upper()})!")
            log(f"[ÇÖZÜM ÖNERİSİ] {get_os_fix_command('ssl_mitm')}")

    # 4) Port conflict check when disconnected
    if not is_currently_connected:
        for port_num in (SOCKS_PORT, HTTP_PORT):
            try:
                with socket.create_connection(("127.0.0.1", port_num), timeout=0.25):
                    fix_cmd = get_os_fix_command("port_in_use")
                    log(f"[ONARIM/UYARI] Yerel port {port_num} başka bir süreç tarafından kullanılıyor!")
                    log(f"[ÇÖZÜM KOMUTU] {fix_cmd}")
                    break
            except OSError:
                pass

    # 4) If already connected, check active tunnel against discord + netflix + roblox first
    if is_currently_connected:
        log(f"[ONARIM] Aktif tünel 3 siteye karşı test ediliyor ({HTTP_HOST}:{HTTP_PORT})...")
        live_probe = probe_all_targets_via_proxy(HTTP_HOST, HTTP_PORT, timeout=5.5)
        if live_probe.passed_targets == live_probe.total_targets:
            tip = get_os_fix_command("browser_tip")
            summary = (
                f"Aktif bağlantınız zaten mükemmel çalışıyor! (3/3)\n"
                f"• Sonuçlar: {live_probe.target_report}\n"
                f"• Ortalama Yanıt: {live_probe.latency_ms} ms\n"
                f"• İpucu: {tip}{clock_warning_note}"
            )
            log(f"[ONARIM/SAĞLIKLI ✓ 3/3] {live_probe.target_report}")
            log(f"[İPUCU] {tip}")
            log("══════════ ONARIM TAMAMLANDI (SORUN YOK) ══════════")
            return RepairResult(
                success=True,
                recommended_profile_id=active_profile_id,
                discord_latency_ms=live_probe.latency_ms,
                summary=summary,
            )
        log(
            f"[ONARIM/TEŞHİS] Aktif tünel eksik/başarısız ({live_probe.passed_targets}/{live_probe.total_targets}): "
            f"{live_probe.diagnosis}"
        )
        log("[ONARIM] Daha iyi çalışan sunucu/port/DPI kombinasyonu aranıyor...")

    # 5) Run full parallel optimizer across all reachable servers/ports/DoH/Fragment/SNI
    remaining = max(15.0, max_seconds - (time.monotonic() - started))
    res = find_best_configuration(
        profiles=profiles,
        active_profile_id=active_profile_id,
        log=log,
        cancel_event=cancel_event,
        max_seconds=remaining,
    )

    if res.success:
        if clock_warning_note:
            res.summary += clock_warning_note
        return res

    # Attach actionable OS-specific troubleshooting commands on failure
    if "TCP yanıtı vermedi" in res.summary:
        fix = get_os_fix_command("no_internet")
        log(f"[ÇÖZÜM KOMUTU] {fix}")
        res.summary += f"\n• Kontrol Komutu: {fix}"
    else:
        fix = get_os_fix_command("expired_account")
        log(f"[ÇÖZÜM ÖNERİSİ] {fix}")
        res.summary += f"\n• Öneri: {fix}"
    if clock_warning_note:
        res.summary += clock_warning_note
    return res


def run_auto_repair(
    profiles: list[ServerProfile],
    active_profile_id: str | None,
    is_currently_connected: bool,
    log: LogCallback,
) -> RepairResult:
    """Run full multi-stage diagnostics + discord.com analysis and find a working tunnel."""
    log("══════════ OTOMATİK ONARIM & TANILAMA BAŞLATILDI ══════════")

    # Stage 1: Binary & Permissions & Clock
    xray_bin = get_xray_binary_path()
    if not is_xray_installed():
        msg = "Xray-core ikili dosyası eksik. Lütfen indirme tamamlanana kadar bekleyin."
        log(f"[ONARIM/HATA] {msg}")
        return RepairResult(success=False, summary=msg)

    if os.name != "nt" and not os.access(xray_bin, os.X_OK):
        try:
            xray_bin.chmod(xray_bin.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
            log("[ONARIM] Linux Xray-core çalıştırma izni (chmod +x) onarıldı.")
        except OSError as exc:
            log(f"[ONARIM/UYARI] chmod +x uygulanamadı: {exc}")

    drift, is_skew = check_clock_drift()
    if is_skew and drift is not None:
        log(f"[ONARIM/UYARI] Sistem saati {int(drift)} sn sapmış! TLS bağlantıları reddedilebilir.")
    elif drift is not None:
        log(f"[ONARIM] Sistem saati normal (sapma: {drift:.1f} sn).")

    # Stage 2: If already connected, test active tunnel against discord.com first!
    if is_currently_connected:
        log(f"[ONARIM] Aktif tünel üzerinden discord.com testi yapılıyor ({HTTP_HOST}:{HTTP_PORT})...")
        live_probe = probe_discord_via_proxy(HTTP_HOST, HTTP_PORT, timeout=6.0)
        if live_probe.ok:
            log(f"[ONARIM/OK] {live_probe.diagnosis}")
            log("══════════ ONARIM TAMAMLANDI (SORUN YOK) ══════════")
            return RepairResult(
                success=True,
                recommended_profile_id=active_profile_id,
                recommended_fragment=False,
                discord_latency_ms=live_probe.latency_ms,
                summary=live_probe.diagnosis,
            )
        log(f"[ONARIM/TEŞHİS] Aktif tünel başarısız: {live_probe.diagnosis}")

    if not profiles:
        return RepairResult(success=False, summary="Test edilecek sunucu profili bulunamadı.")

    # Stage 3: Parallel TCP reachability scan across all profiles
    log(f"[ONARIM] {len(profiles)} sunucunun port erişilebilirliği taranıyor...")
    reachable: list[tuple[int, ServerProfile]] = []
    with ThreadPoolExecutor(max_workers=min(8, len(profiles))) as pool:
        futures = {pool.submit(tcp_ping, p.address, p.port, 3.0): p for p in profiles}
        for fut in as_completed(futures):
            p = futures[fut]
            ms = fut.result()
            if ms is not None:
                log(f"[ONARIM] ✓ {p.name} ({p.address}:{p.port}) erişilebilir ({ms} ms)")
                reachable.append((ms, p))
            else:
                log(f"[ONARIM] ✗ {p.name} ({p.address}:{p.port}) port erişilemiyor (engelli/kapalı)")

    if not reachable:
        msg = "Hiçbir sunucuya TCP bağlantısı kurulamadı. Yerel internetinizi veya kurumsal güvenlik duvarını kontrol edin."
        log(f"[ONARIM/HATA] {msg}")
        return RepairResult(success=False, summary=msg)

    # Sort by lowest TCP latency first
    reachable.sort(key=lambda item: item[0])

    # Stage 4: Probe discord.com on reachable profiles (first standard, then with TLS Fragmentation!)
    for _tcp_ms, profile in reachable:
        probe = _test_profile_isolated(xray_bin, profile, enable_fragment=False, log=log)
        if probe.ok:
            log(f"[ONARIM/BAŞARILI] {profile.name} -> {probe.diagnosis}")
            log("══════════ ONARIM TAMAMLANDI ══════════")
            return RepairResult(
                success=True,
                recommended_profile_id=profile.id,
                recommended_fragment=False,
                discord_latency_ms=probe.latency_ms,
                summary=f"'{profile.name}' ile discord.com erişimi doğrulandı ({probe.latency_ms} ms).",
            )
        log(f"[ONARIM/ANALİZ] {profile.name} (Standart) başarısız: {probe.diagnosis}")

        # If TLS profile failed due to DPI/reset/timeout, retry with TLS Fragmentation!
        if profile.security.lower() in ("tls", "reality"):
            frag_probe = _test_profile_isolated(xray_bin, profile, enable_fragment=True, log=log)
            if frag_probe.ok:
                log(f"[ONARIM/BAŞARILI] {profile.name} (TLS Fragmentation) -> {frag_probe.diagnosis}")
                log("══════════ ONARIM TAMAMLANDI ══════════")
                return RepairResult(
                    success=True,
                    recommended_profile_id=profile.id,
                    recommended_fragment=True,
                    discord_latency_ms=frag_probe.latency_ms,
                    summary=f"DPI tespit edildi! '{profile.name}' + TLS Fragmentation ile discord.com açıldı ({frag_probe.latency_ms} ms).",
                )
            log(f"[ONARIM/ANALİZ] {profile.name} (TLS-Fragment) başarısız: {frag_probe.diagnosis}")

    msg = "Erişilebilir sunuculardan hiçbiri discord.com'a tünel açamadı. Yeni bir VLESS/VMess profili yapıştırın veya SNI değiştirin."
    log(f"[ONARIM/HATA] {msg}")
    log("══════════ ONARIM SONA ERDİ ══════════")
    return RepairResult(success=False, summary=msg)


@dataclass
class _CandidateConfig:
    profile: ServerProfile
    port: int
    sni: str
    enable_doh: bool
    enable_fragment: bool
    tcp_ms: int


def find_best_configuration(
    profiles: list[ServerProfile],
    active_profile_id: str | None,
    log: LogCallback,
    cancel_event: threading.Event | None = None,
    max_seconds: float = 90.0,
) -> RepairResult:
    """Fast parallel optimizer: discovers the fastest working (Profile, Port, SNI, DoH, Fragment) for discord.com."""
    started = time.monotonic()
    deadline = started + max_seconds
    log("══════════ 🎯 EN İYİ AYARLARI BUL (AKILLI OPTİMİZASYON) ══════════")

    xray_bin = get_xray_binary_path()
    if not is_xray_installed():
        msg = "Xray-core ikili dosyası henüz hazır değil."
        log(f"[OPTİMİZE/HATA] {msg}")
        return RepairResult(success=False, summary=msg)

    if not profiles:
        return RepairResult(success=False, summary="Test edilecek sunucu profili yok.")

    # Xray-core v26+ refuses VLESS without TLS/Reality, so such profiles can never connect.
    usable = [
        p for p in profiles
        if not (p.protocol.lower() == "vless" and p.security.lower() == "none")
    ]
    for p in profiles:
        if p not in usable:
            log(f"[OPTİMİZE] ⏭ {p.name} atlandı (Xray v26 şifresiz/TLS'siz VLESS'i desteklemiyor).")
    if not usable:
        return RepairResult(success=False, summary="Tüm profiller TLS'siz VLESS; Xray v26 bunları çalıştırmaz.")
    if active_profile_id and not any(p.id == active_profile_id for p in usable):
        active_profile_id = usable[0].id
    profiles = usable

    # Stage 1: Build unique (profile, port) probes including alternate ports for the active profile
    port_probes: list[tuple[ServerProfile, int]] = []
    seen_host_port: set[tuple[str, int, str]] = set()

    for p in profiles:
        key = (p.address, int(p.port), p.id)
        if key not in seen_host_port:
            seen_host_port.add(key)
            port_probes.append((p, int(p.port)))

    active_prof = next((p for p in profiles if p.id == active_profile_id), profiles[0])
    # Also probe common TLS/HTTP ports on the active server in case user picked a broken port (e.g. 2083 -> 443/2087)
    for alt_port in PORT_PRESETS:
        if alt_port == int(active_prof.port):
            continue
        # Only test TLS ports on TLS profiles and port 80 on non-TLS profiles
        if active_prof.security.lower() == "none" and alt_port != 80:
            continue
        if active_prof.security.lower() in ("tls", "reality") and alt_port == 80:
            continue
        key = (active_prof.address, alt_port, active_prof.id)
        if key not in seen_host_port:
            seen_host_port.add(key)
            port_probes.append((active_prof, alt_port))

    log(f"[OPTİMİZE] Aşama 1: {len(port_probes)} sunucu/port hedefi paralel taranıyor...")
    reachable: list[tuple[int, ServerProfile, int]] = []
    with ThreadPoolExecutor(max_workers=min(12, len(port_probes))) as pool:
        futs = {pool.submit(tcp_ping, p.address, port, 2.5): (p, port) for p, port in port_probes}
        for fut in as_completed(futs):
            if cancel_event and cancel_event.is_set():
                return RepairResult(success=False, summary="İptal edildi.")
            p, port = futs[fut]
            ms = fut.result()
            if ms is not None:
                reachable.append((ms, p, port))
                log(f"[OPTİMİZE] ✓ {p.name} ({p.address}:{port}) -> {ms} ms")

    if not reachable:
        msg = "Hiçbir sunucu/port TCP yanıtı vermedi. İnternet bağlantınızı kontrol edin."
        log(f"[OPTİMİZE/HATA] {msg}")
        return RepairResult(success=False, summary=msg)

    reachable.sort(key=lambda item: item[0])

    # Stage 2: Build prioritized test matrix (DoH ON/OFF x Fragment OFF/ON x SNI)
    candidates: list[_CandidateConfig] = []
    # Tier 1: EVERY reachable (server, port) pair, DoH ON & OFF, no fragmentation.
    # (A port may pass discord but block roblox/netflix, so we must try all ports.)
    for tcp_ms, p, port in reachable:
        candidates.append(_CandidateConfig(p, port, p.sni, True, False, tcp_ms))
        candidates.append(_CandidateConfig(p, port, p.sni, False, False, tcp_ms))

    # Tier 2: DPI bypass (TLS Fragmentation ON with DoH ON & OFF) on every TLS/Reality target
    for tcp_ms, p, port in reachable:
        if p.security.lower() in ("tls", "reality"):
            candidates.append(_CandidateConfig(p, port, p.sni, True, True, tcp_ms))
            candidates.append(_CandidateConfig(p, port, p.sni, False, True, tcp_ms))

    # Tier 3: Alternate SNI fallback on top 2 TLS targets (never mutate Reality SNI)
    alt_snis = ["www.eba.gov.tr", "www.microsoft.com", "api.whatsapp.net"]
    for tcp_ms, p, port in reachable[:2]:
        if p.security.lower() == "tls":
            for sni in alt_snis:
                if sni.lower() != (p.sni or "").lower():
                    candidates.append(_CandidateConfig(p, port, sni, True, True, tcp_ms))

    log(
        f"[OPTİMİZE] Aşama 2: {len(candidates)} kombinasyon 4'lü paralel gruplar halinde "
        "discord.com + netflix.com + roblox.com sitelerine karşı test ediliyor..."
    )

    cert_cache: dict[tuple[str, int, str], str | None] = {}
    winners: list[tuple[int, int, _CandidateConfig, ProbeResult]] = []

    batch_size = 4
    for batch_start in range(0, len(candidates), batch_size):
        if cancel_event and cancel_event.is_set():
            return RepairResult(success=False, summary="İptal edildi.")
        if time.monotonic() >= deadline:
            log("[OPTİMİZE] Süre sınırına ulaşıldı, bulunan en iyi sonuç değerlendiriliyor...")
            break

        batch = candidates[batch_start : batch_start + batch_size]
        with ThreadPoolExecutor(max_workers=len(batch)) as pool:
            futs = {}
            for slot, cand in enumerate(batch):
                cloned = copy.deepcopy(cand.profile)
                cloned.port = cand.port
                cloned.sni = cand.sni
                futs[
                    pool.submit(
                        _test_profile_isolated,
                        xray_bin,
                        cloned,
                        cand.enable_fragment,
                        log,
                        enable_doh=cand.enable_doh,
                        slot_index=slot,
                        cert_cache=cert_cache,
                    )
                ] = cand

            for fut in as_completed(futs):
                cand = futs[fut]
                res = fut.result()
                if res.ok and res.latency_ms is not None:
                    # Prioritize highest passed_targets (3/3 > 2/3 > 1/3), then lowest avg latency
                    winners.append((-res.passed_targets, res.latency_ms, cand, res))
                    log(
                        f"[OPTİMİZE/BULUNDU ✓ {res.passed_targets}/{res.total_targets}] "
                        f"{cand.profile.name} :{cand.port} | "
                        f"DoH:{'Açık' if cand.enable_doh else 'Kapalı'} | "
                        f"Frag:{'Açık' if cand.enable_fragment else 'Kapalı'} | "
                        f"{res.target_report}"
                    )

        # Early exit ONLY when a configuration passes ALL target sites (3/3).
        # Partial results (e.g. 2/3) keep the search going so other ports get a chance.
        if any(item[0] == -len(OPTIMIZER_PROBE_TARGETS) for item in winners):
            break

    elapsed_total = time.monotonic() - started
    if not winners:
        msg = f"Tüm kombinasyonlar denendi ({elapsed_total:.1f} sn), ancak hedef sitelere ulaşan tünel bulunamadı."
        log(f"[OPTİMİZE/HATA] {msg}")
        log("══════════ OPTİMİZASYON SONA ERDİ ══════════")
        return RepairResult(success=False, summary=msg)

    winners.sort(key=lambda item: (item[0], item[1]))
    _neg_passed, best_ms, best_cand, best_probe = winners[0]
    summary = (
        f"En iyi ayarlar {elapsed_total:.1f} sn içinde bulundu!\n"
        f"• Sunucu: {best_cand.profile.name}\n"
        f"• Port: {best_cand.port} | SNI: {best_cand.sni or '-'}\n"
        f"• DNS over HTTPS (DoH): {'Açık' if best_cand.enable_doh else 'Kapalı'}\n"
        f"• TLS Fragmentation: {'Açık' if best_cand.enable_fragment else 'Kapalı'}\n"
        f"• Site Testi ({best_probe.passed_targets}/{best_probe.total_targets}): {best_probe.target_report}\n"
        f"• Ortalama Yanıt Süresi: {best_ms} ms"
    )
    log(
        f"[OPTİMİZE/KAZANAN 🏆] {best_cand.profile.name} :{best_cand.port} "
        f"(DoH:{'Açık' if best_cand.enable_doh else 'Kapalı'}, "
        f"Frag:{'Açık' if best_cand.enable_fragment else 'Kapalı'}) -> "
        f"{best_probe.target_report} ({elapsed_total:.1f} sn)"
    )
    log("══════════ EN İYİ AYARLAR UYGULANIYOR ══════════")

    return RepairResult(
        success=True,
        recommended_profile_id=best_cand.profile.id,
        recommended_port=best_cand.port,
        recommended_sni=best_cand.sni,
        recommended_doh=best_cand.enable_doh,
        recommended_fragment=best_cand.enable_fragment,
        discord_latency_ms=best_ms,
        summary=summary,
    )
