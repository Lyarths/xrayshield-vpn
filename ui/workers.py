"""Background QThread workers for non-blocking network, connect, and download operations."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor, as_completed
import threading

from PyQt6.QtCore import QThread, pyqtSignal

from core.auto_repair import RepairResult, run_smart_repair_and_optimize
from core.config_generator import write_xray_config
from core.constants import get_runtime_config_path, get_xray_binary_path
from core.models import ServerProfile
from core.network_utils import check_clock_drift, fetch_peer_cert_sha256, fetch_public_ip, tcp_ping
from core.traffic_stats import TrafficSnapshot, TrafficStatsClient
from core.xray_downloader import download_xray_core
from core.xray_runner import XrayRunner


class XrayDownloadWorker(QThread):
    """Downloads and extracts Xray-core in the background."""

    progress = pyqtSignal(int, str)
    finished_ok = pyqtSignal(str)
    failed = pyqtSignal(str)

    def run(self) -> None:
        try:
            path = download_xray_core(progress_cb=lambda pct, msg: self.progress.emit(pct, msg))
            self.finished_ok.emit(str(path))
        except Exception as exc:
            self.failed.emit(str(exc))


class ConnectWorker(QThread):
    """Performs non-blocking TLS cert pinning, config generation, and Xray startup."""

    log_message = pyqtSignal(str)
    connected_ok = pyqtSignal(int)  # generation
    failed = pyqtSignal(int, str)  # (generation, error_message)

    def __init__(
        self,
        generation: int,
        profile: ServerProfile,
        runner: XrayRunner,
        enable_doh: bool,
        enable_fragment: bool,
        log_level: str,
    ) -> None:
        super().__init__()
        self._generation = generation
        self._profile = profile
        self._runner = runner
        self._enable_doh = enable_doh
        self._enable_fragment = enable_fragment
        self._log_level = log_level

    def run(self) -> None:
        try:
            pinned_sha256: str | None = None
            if (
                self._profile.security.lower() == "tls"
                and self._profile.allow_insecure
                and not self._profile.pinned_cert_sha256
            ):
                effective_sni = self._profile.sni or self._profile.host or self._profile.address
                self.log_message.emit(
                    f"[TLS] Sunucu sertifika parmak izi alınıyor ({self._profile.address}:{self._profile.port})..."
                )
                pinned_sha256 = fetch_peer_cert_sha256(
                    self._profile.address,
                    self._profile.port,
                    sni=effective_sni,
                    timeout=4.0,
                )
                if pinned_sha256:
                    self.log_message.emit(
                        f"[TLS] Sertifika sabitlendi (SHA-256: {pinned_sha256[:16]}...)."
                    )
                else:
                    self.log_message.emit(
                        "[UYARI] Sertifika parmak izi alınamadı; standart doğrulama deneniyor."
                    )

            config_path = get_runtime_config_path()
            write_xray_config(
                self._profile,
                config_path,
                enable_doh=self._enable_doh,
                enable_fragment=self._enable_fragment,
                enable_stats=True,
                log_level=self._log_level,
                pinned_cert_sha256_override=pinned_sha256,
            )
            self.log_message.emit(
                f"[CONFIG] {self._profile.name} için config.json hazır "
                f"(SNI: {self._profile.sni or '-'}, Port: {self._profile.port}, "
                f"DoH: {'Açık' if self._enable_doh else 'Kapalı'}, "
                f"Fragment: {'Açık' if self._enable_fragment else 'Kapalı'})."
            )

            self._runner.start(get_xray_binary_path(), config_path)
            self.connected_ok.emit(self._generation)
        except Exception as exc:
            self.failed.emit(self._generation, str(exc))


class PingAllWorker(QThread):
    """Tests TCP latency for all configured server profiles in parallel."""

    result_ready = pyqtSignal(str, int)  # (profile_id, latency_ms or -1 on timeout)
    all_done = pyqtSignal()

    def __init__(self, profiles: list[ServerProfile]) -> None:
        super().__init__()
        self._profiles = list(profiles)

    def run(self) -> None:
        if not self._profiles:
            self.all_done.emit()
            return
        max_workers = min(8, len(self._profiles))
        with ThreadPoolExecutor(max_workers=max_workers) as pool:
            futures = {
                pool.submit(tcp_ping, p.address, p.port, 3.0): p
                for p in self._profiles
            }
            for future in as_completed(futures):
                profile = futures[future]
                try:
                    ms = future.result()
                except Exception:
                    ms = None
                self.result_ready.emit(profile.id, ms if ms is not None else -1)
        self.all_done.emit()


class IpCheckWorker(QThread):
    """Fetches external public IP via api.ipify.org (direct or via local proxy)."""

    result_ready = pyqtSignal(int, str, bool, str)  # (generation, ip, via_proxy, error)

    def __init__(self, via_proxy: bool, generation: int = 0, timeout: float = 6.0) -> None:
        super().__init__()
        self._via_proxy = via_proxy
        self._generation = generation
        self._timeout = timeout

    def run(self) -> None:
        ip, err = fetch_public_ip(use_local_proxy=self._via_proxy, timeout=self._timeout)
        self.result_ready.emit(self._generation, ip or "", self._via_proxy, err or "")


class ClockCheckWorker(QThread):
    """Checks local system clock drift against NTP / HTTPS Date header."""

    result_ready = pyqtSignal(float, bool)  # (drift_seconds or -1.0, is_warning)

    def run(self) -> None:
        drift, is_warn = check_clock_drift()
        self.result_ready.emit(drift if drift is not None else -1.0, is_warn)


class TrafficStatsWorker(QThread):
    """Polls Xray Stats API on a single background turn to avoid UI stutter."""

    snapshot_ready = pyqtSignal(object)  # TrafficSnapshot

    def __init__(self, client: TrafficStatsClient) -> None:
        super().__init__()
        self._client = client

    def run(self) -> None:
        snap: TrafficSnapshot | None = self._client.poll()
        if snap is not None:
            self.snapshot_ready.emit(snap)


class SmartRepairOptimizeWorker(QThread):
    """Unified worker: diagnostics + OS fix commands + 3-site parallel optimizer."""

    log_message = pyqtSignal(str)
    finished_work = pyqtSignal(object)  # RepairResult

    def __init__(
        self,
        profiles: list[ServerProfile],
        active_profile_id: str | None,
        is_connected: bool,
    ) -> None:
        super().__init__()
        self._profiles = list(profiles)
        self._active_profile_id = active_profile_id
        self._is_connected = is_connected
        self._cancel_event = threading.Event()

    def cancel(self) -> None:
        self._cancel_event.set()

    def run(self) -> None:
        result: RepairResult = run_smart_repair_and_optimize(
            profiles=self._profiles,
            active_profile_id=self._active_profile_id,
            is_currently_connected=self._is_connected,
            log=self.log_message.emit,
            cancel_event=self._cancel_event,
            max_seconds=90.0,
        )
        self.finished_work.emit(result)
