"""Main PyQt6 window for XrayShield VPN (Windows 11 Fluent Dark Edition)."""

from __future__ import annotations

import platform
from datetime import datetime

from PyQt6.QtCore import QSize, Qt, QTimer, pyqtSignal
from PyQt6.QtGui import QColor, QTextCharFormat, QTextCursor
from PyQt6.QtWidgets import (
    QApplication,
    QCheckBox,
    QComboBox,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QMainWindow,
    QMessageBox,
    QPlainTextEdit,
    QProgressBar,
    QPushButton,
    QSizePolicy,
    QSplitter,
    QVBoxLayout,
    QWidget,
)

from core.constants import (
    APP_NAME,
    APP_VERSION,
    HTTP_HOST,
    HTTP_PORT,
    PORT_PRESETS,
    SNI_PRESETS,
    SOCKS_HOST,
    SOCKS_PORT,
    get_runtime_config_path,
    get_xray_binary_path,
)
from core.auto_repair import RepairResult, get_os_fix_command, kill_all_test_processes
from core.models import ServerProfile
from core.parser import parse_bulk_uris
from core.profile_store import ProfileStore
from core.proxy_manager import SystemProxyManager
from core.settings_store import AppSettings, SettingsStore
from core.traffic_stats import TrafficSnapshot, TrafficStatsClient, format_bytes, format_speed
from core.xray_downloader import is_xray_installed
from core.xray_runner import XrayRunner
from ui.widgets import (
    AnimatedConnectButton,
    BrandLogoWidget,
    FluentToggleSwitch,
    HeroCardFrame,
    ServerListItemWidget,
)
from ui.workers import (
    ClockCheckWorker,
    ConnectWorker,
    IpCheckWorker,
    PingAllWorker,
    SmartRepairOptimizeWorker,
    TrafficStatsWorker,
    XrayDownloadWorker,
)


def _apply_windows_dark_titlebar(window: QMainWindow) -> None:
    """Enable native Windows 10/11 dark titlebar via DWM API (no-op on Linux)."""
    if platform.system().lower() != "windows":
        return
    try:
        import ctypes

        hwnd = int(window.winId())
        value = ctypes.c_int(1)
        DWMWA_USE_IMMERSIVE_DARK_MODE = 20
        ctypes.windll.dwmapi.DwmSetWindowAttribute(
            hwnd, DWMWA_USE_IMMERSIVE_DARK_MODE, ctypes.byref(value), ctypes.sizeof(value)
        )
    except Exception:
        pass


class MainWindow(QMainWindow):
    """Primary Fluent Dark application window."""

    _log_signal = pyqtSignal(str)
    _xray_exited_signal = pyqtSignal(int)

    def __init__(self, proxy_manager: SystemProxyManager) -> None:
        super().__init__()
        self.setWindowTitle(f"{APP_NAME} v{APP_VERSION}")
        self.setMinimumSize(1020, 690)
        self.resize(1140, 740)

        self._proxy_manager = proxy_manager
        self._store = ProfileStore()
        self._settings_store = SettingsStore()
        self._settings: AppSettings = self._settings_store.load()
        self._profiles: list[ServerProfile] = self._store.load_profiles()
        # Session baseline used by PANIC to undo port/SNI/insecure edits (never adds/deletes profiles)
        self._baseline = {p.id: (p.port, p.sni, p.allow_insecure) for p in self._profiles}
        self._panic_mode = False

        self._connected = False
        self._connecting = False
        self._connected_at: datetime | None = None
        self._connected_profile_id: str | None = None
        self._connect_generation = 0
        self._failover_tried_ids: set[str] = set()
        self._latency_samples: dict[str, list[int]] = {}

        self._download_worker: XrayDownloadWorker | None = None
        self._connect_worker: ConnectWorker | None = None
        self._ping_worker: PingAllWorker | None = None
        self._ip_worker: IpCheckWorker | None = None
        self._health_worker: IpCheckWorker | None = None
        self._clock_worker: ClockCheckWorker | None = None
        self._stats_worker: TrafficStatsWorker | None = None
        self._smart_worker: SmartRepairOptimizeWorker | None = None
        self._stats_client = TrafficStatsClient(get_xray_binary_path())

        self._runner = XrayRunner(
            on_log=self._log_signal.emit,
            on_unexpected_exit=self._xray_exited_signal.emit,
        )

        self._log_signal.connect(self._append_log)
        self._xray_exited_signal.connect(self._handle_unexpected_xray_exit)

        self._uptime_timer = QTimer(self)
        self._uptime_timer.setInterval(1000)
        self._uptime_timer.timeout.connect(self._update_uptime)

        self._stats_timer = QTimer(self)
        self._stats_timer.setInterval(1500)
        self._stats_timer.timeout.connect(self._poll_traffic_stats)

        self._auto_ping_timer = QTimer(self)
        self._auto_ping_timer.setInterval(15000)  # Refresh server latencies every 15s
        self._auto_ping_timer.timeout.connect(lambda: self._run_ping_test(silent=True))
        self._ping_silent = False

        self._build_ui()
        _apply_windows_dark_titlebar(self)
        self._apply_loaded_settings()

        initial_idx = 0
        if self._settings.last_profile_id:
            for i, p in enumerate(self._profiles):
                if p.id == self._settings.last_profile_id:
                    initial_idx = i
                    break
        self._refresh_server_list(select_index=initial_idx)

        if self._proxy_manager.recover_stale_proxy():
            self._append_log("[SİSTEM] Önceki oturumdan kalan sistem proxy ayarları temizlendi.")

        self._append_log(
            f"[SİSTEM] {APP_NAME} v{APP_VERSION} başlatıldı ({platform.system()} {platform.machine()})."
        )
        if self._profiles:
            self._append_log(f"[SİSTEM] {len(self._profiles)} sunucu profili yüklendi.")
        else:
            self._append_log(
                "[SİSTEM] Kayıtlı sunucu profili yok. '+ Panodan Yapıştır' ile vless://, vmess:// veya trojan:// linki ekleyebilirsiniz."
            )

        QTimer.singleShot(250, self._check_clock_skew)
        QTimer.singleShot(400, self._ensure_xray_binary)
        QTimer.singleShot(700, lambda: self._run_ping_test(silent=True))
        self._auto_ping_timer.start()

    # ------------------------------------------------------------------
    # UI Construction (Fluent Dark)
    # ------------------------------------------------------------------
    def _build_ui(self) -> None:
        root = QWidget()
        root_layout = QVBoxLayout(root)
        root_layout.setContentsMargins(0, 0, 0, 0)
        root_layout.setSpacing(0)

        # --- Top Header Bar ---
        header = QFrame()
        header.setObjectName("HeaderBar")
        header_layout = QHBoxLayout(header)
        header_layout.setContentsMargins(20, 12, 20, 12)
        header_layout.setSpacing(10)

        logo = BrandLogoWidget()
        title = QLabel(APP_NAME)
        title.setObjectName("TitleLabel")

        subtitle = QLabel("Kurumsal DPI / SNI Aşma • V2Ray / Xray İstemcisi")
        subtitle.setObjectName("MutedLabel")

        title_col = QVBoxLayout()
        title_col.setSpacing(1)
        title_col.addWidget(title)
        title_col.addWidget(subtitle)

        brand_row = QHBoxLayout()
        brand_row.setSpacing(10)
        brand_row.addWidget(logo)
        brand_row.addLayout(title_col)

        self._smart_btn = QPushButton("🛠️ Onar & En İyi Ayarı Bul")
        self._smart_btn.setObjectName("PrimaryBtn")
        self._smart_btn.setToolTip(
            "Sistem sağlığını kontrol eder (saat/izin/port), çözüm komutlarını verir ve "
            "discord.com + netflix.com + roblox.com için en hızlı çalışan ayarı otomatik uygular"
        )
        self._smart_btn.clicked.connect(self._run_smart_repair_optimize)

        self._core_status_badge = QLabel("Xray-core: Kontrol ediliyor...")
        self._core_status_badge.setObjectName("PillBadge")

        os_badge = QLabel(f"{platform.system()} • {platform.machine()}")
        os_badge.setObjectName("PillBadge")

        header_layout.addLayout(brand_row)
        header_layout.addStretch()
        self._panic_btn = QPushButton("🚨 PANIC")
        self._panic_btn.setObjectName("PanicBtn")
        self._panic_btn.setToolTip(
            "Acil durum: bağlantıyı keser, sistem proxy'sini eski haline getirir, test süreçlerini sonlandırır "
            "ve ayarları oturum başlangıcına döndürür"
        )
        self._panic_btn.clicked.connect(self._panic)

        header_layout.addWidget(self._panic_btn)
        header_layout.addWidget(self._core_status_badge)
        header_layout.addWidget(os_badge)
        header_layout.addWidget(self._smart_btn)
        root_layout.addWidget(header)

        # --- Clock Drift Warning Banner ---
        self._clock_banner = QFrame()
        self._clock_banner.setObjectName("WarningBanner")
        self._clock_banner.setVisible(False)
        banner_layout = QHBoxLayout(self._clock_banner)
        banner_layout.setContentsMargins(14, 8, 14, 8)
        self._clock_banner_label = QLabel()
        self._clock_banner_label.setStyleSheet(
            "color: #FCE100; font-weight: 600; background: transparent;"
        )
        self._clock_banner_label.setWordWrap(True)
        recheck_clock_btn = QPushButton("Tekrar Kontrol Et")
        recheck_clock_btn.clicked.connect(self._check_clock_skew)
        banner_layout.addWidget(self._clock_banner_label, 1)
        banner_layout.addWidget(recheck_clock_btn)

        banner_wrap = QWidget()
        bw_layout = QVBoxLayout(banner_wrap)
        bw_layout.setContentsMargins(16, 10, 16, 0)
        bw_layout.addWidget(self._clock_banner)
        root_layout.addWidget(banner_wrap)

        # --- Main Splitter ---
        splitter = QSplitter(Qt.Orientation.Horizontal)
        splitter.setHandleWidth(8)

        left_panel = self._build_left_panel()
        right_panel = self._build_right_panel()

        splitter.addWidget(left_panel)
        splitter.addWidget(right_panel)
        splitter.setStretchFactor(0, 2)
        splitter.setStretchFactor(1, 3)
        splitter.setSizes([390, 720])

        body = QWidget()
        body_layout = QVBoxLayout(body)
        body_layout.setContentsMargins(16, 12, 16, 16)
        body_layout.addWidget(splitter)
        root_layout.addWidget(body, 1)

        self.setCentralWidget(root)

    def _build_left_panel(self) -> QFrame:
        card = QFrame()
        card.setObjectName("Card")
        layout = QVBoxLayout(card)
        layout.setContentsMargins(14, 14, 14, 14)
        layout.setSpacing(10)

        # Header + Paste Button
        top_row = QHBoxLayout()
        sec_title = QLabel("Sunucular")
        sec_title.setObjectName("SectionTitle")

        self._paste_btn = QPushButton("+ Panodan Yapıştır")
        self._paste_btn.setObjectName("PrimaryBtn")
        self._paste_btn.setToolTip("Panodaki vless://, vmess:// veya trojan:// linklerini ekler")
        self._paste_btn.clicked.connect(self._paste_from_clipboard)

        top_row.addWidget(sec_title)
        top_row.addStretch()
        top_row.addWidget(self._paste_btn)
        layout.addLayout(top_row)

        # Server List (Double-click any card to connect immediately)
        self._server_list = QListWidget()
        self._server_list.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self._server_list.currentRowChanged.connect(self._on_profile_selected)
        self._server_list.itemDoubleClicked.connect(self._on_server_double_clicked)
        layout.addWidget(self._server_list, 1)

        # Profile Management Row
        manage_row = QHBoxLayout()
        manage_row.setSpacing(6)

        copy_uri_btn = QPushButton("Kopyala")
        copy_uri_btn.setToolTip("Seçili profili vless://, vmess:// veya trojan:// linki olarak panoya kopyalar")
        copy_uri_btn.clicked.connect(self._copy_selected_uri)

        delete_btn = QPushButton("Sil")
        delete_btn.setObjectName("DangerBtn")
        delete_btn.clicked.connect(self._delete_selected_profile)

        manage_row.addWidget(copy_uri_btn)
        manage_row.addWidget(delete_btn)
        layout.addLayout(manage_row)

        # Divider
        diag_sep = QFrame()
        diag_sep.setFrameShape(QFrame.Shape.HLine)
        diag_sep.setStyleSheet("background-color: #35353B; max-height: 1px; border: none;")
        layout.addWidget(diag_sep)

        # Diagnostics Row (Parallel Ping + Active IP)
        diag_row = QHBoxLayout()
        diag_row.setSpacing(8)
        self._ping_btn = QPushButton("⚡ Gecikme Testi (ms)")
        self._ping_btn.setToolTip("Sunucu gecikmeleri her 15 saniyede bir otomatik yenilenir; anında ölçmek için tıklayın")
        self._ping_btn.clicked.connect(lambda: self._run_ping_test(silent=False))

        self._ip_btn = QPushButton("🌐 Aktif IP Kontrolü")
        self._ip_btn.clicked.connect(self._run_ip_check)

        diag_row.addWidget(self._ping_btn)
        diag_row.addWidget(self._ip_btn)
        layout.addLayout(diag_row)

        self._ip_display = QLabel("Dış IP: Henüz sorgulanmadı")
        self._ip_display.setObjectName("IpDisplay")
        self._ip_display.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        layout.addWidget(self._ip_display)

        return card

    def _build_right_panel(self) -> QWidget:
        container = QWidget()
        layout = QVBoxLayout(container)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(12)

        # --- 1) Connection Hero Card (with ambient radial glow) ---
        self._hero_card = HeroCardFrame()
        hero_layout = QHBoxLayout(self._hero_card)
        hero_layout.setContentsMargins(22, 16, 22, 16)
        hero_layout.setSpacing(22)

        self._connect_btn = AnimatedConnectButton()
        self._connect_btn.clicked.connect(self._toggle_connection)

        info_col = QVBoxLayout()
        info_col.setSpacing(6)

        self._status_label = QLabel("○ Bağlı değil")
        self._status_label.setStyleSheet(
            "font-size: 20px; font-weight: 700; color: #9A9AA6; background: transparent;"
        )

        self._active_profile_label = QLabel("Seçili Sunucu: -")
        self._active_profile_label.setStyleSheet(
            "font-size: 13px; color: #E4E4EC; background: transparent;"
        )

        self._uptime_label = QLabel("Süre: 00:00:00")
        self._uptime_label.setObjectName("MutedLabel")

        speed_row = QHBoxLayout()
        speed_row.setSpacing(6)
        self._speed_down_pill = QLabel("↓ 0 B/s")
        self._speed_down_pill.setObjectName("SpeedDownPill")
        self._speed_up_pill = QLabel("↑ 0 B/s")
        self._speed_up_pill.setObjectName("SpeedUpPill")
        self._speed_total_pill = QLabel("Toplam: 0 B")
        self._speed_total_pill.setObjectName("SpeedTotalPill")
        speed_row.addWidget(self._speed_down_pill)
        speed_row.addWidget(self._speed_up_pill)
        speed_row.addWidget(self._speed_total_pill)
        speed_row.addStretch()

        self._proxy_ports_badge = QLabel(
            f"SOCKS5  {SOCKS_HOST}:{SOCKS_PORT}   •   HTTP  {HTTP_HOST}:{HTTP_PORT}"
        )
        self._proxy_ports_badge.setObjectName("PillBadge")
        self._proxy_ports_badge.setSizePolicy(QSizePolicy.Policy.Maximum, QSizePolicy.Policy.Fixed)

        self._download_progress = QProgressBar()
        self._download_progress.setVisible(False)
        self._download_progress.setRange(0, 100)

        info_col.addStretch()
        info_col.addWidget(self._status_label)
        info_col.addWidget(self._active_profile_label)
        info_col.addWidget(self._uptime_label)
        info_col.addLayout(speed_row)
        info_col.addWidget(self._proxy_ports_badge)
        info_col.addWidget(self._download_progress)
        info_col.addStretch()

        hero_layout.addWidget(self._connect_btn)
        hero_layout.addLayout(info_col, 1)
        layout.addWidget(self._hero_card)

        # --- 2) DPI & Censorship Bypass Controls Card ---
        dpi_card = QFrame()
        dpi_card.setObjectName("Card")
        dpi_layout = QVBoxLayout(dpi_card)
        dpi_layout.setContentsMargins(16, 14, 16, 14)
        dpi_layout.setSpacing(10)

        dpi_title = QLabel("Bağlantı ve sansür aşma")
        dpi_title.setObjectName("SectionTitle")
        dpi_layout.addWidget(dpi_title)

        # Quick Recommended SNI Chips right above SNI / Bug Host input
        rec_sni_row = QHBoxLayout()
        rec_sni_row.setSpacing(8)
        rec_lbl = QLabel("Önerilenler:")
        rec_lbl.setMinimumWidth(132)
        rec_lbl.setStyleSheet("background: transparent; font-weight: 600; color: #9E9EA8; font-size: 12px;")

        rec_eba_btn = QPushButton("1. www.eba.gov.tr")
        rec_eba_btn.setToolTip("Mevcut SNI/Bug Host yazısını silip www.eba.gov.tr olarak uygular")
        rec_eba_btn.clicked.connect(lambda: self._select_recommended_sni("www.eba.gov.tr"))

        rec_ms_btn = QPushButton("2. microsoft.com")
        rec_ms_btn.setToolTip("Mevcut SNI/Bug Host yazısını silip microsoft.com olarak uygular")
        rec_ms_btn.clicked.connect(lambda: self._select_recommended_sni("microsoft.com"))

        rec_default_btn = QPushButton("↺ Varsayılan")
        rec_default_btn.setObjectName("SubtleBtn")
        rec_default_btn.setToolTip("Seçili profilin orijinal varsayılan SNI adresini geri yükler")
        rec_default_btn.clicked.connect(self._restore_default_sni)

        rec_sni_row.addWidget(rec_lbl)
        rec_sni_row.addWidget(rec_eba_btn)
        rec_sni_row.addWidget(rec_ms_btn)
        rec_sni_row.addWidget(rec_default_btn)
        rec_sni_row.addStretch()
        dpi_layout.addLayout(rec_sni_row)

        # Row A: Quick SNI / Bug Host Switcher
        sni_row = QHBoxLayout()
        sni_lbl = QLabel("Hızlı SNI / Bug Host:")
        sni_lbl.setMinimumWidth(132)
        sni_lbl.setStyleSheet("background: transparent; font-weight: 600; color: #D4D4DC;")

        self._sni_combo = QComboBox()
        self._sni_combo.setEditable(True)
        self._sni_combo.addItems(SNI_PRESETS)
        self._sni_combo.setToolTip("Hazır SNI seçin veya özel bir alan adı yazıp Uygula'ya basın")

        apply_sni_btn = QPushButton("Uygula")
        apply_sni_btn.setObjectName("PrimaryBtn")
        apply_sni_btn.clicked.connect(self._apply_sni_change)

        sni_row.addWidget(sni_lbl)
        sni_row.addWidget(self._sni_combo, 1)
        sni_row.addWidget(apply_sni_btn)
        dpi_layout.addLayout(sni_row)

        # Row B: Quick Port Switcher
        port_row = QHBoxLayout()
        port_lbl = QLabel("Hızlı Port Geçişi:")
        port_lbl.setMinimumWidth(132)
        port_lbl.setStyleSheet("background: transparent; font-weight: 600; color: #D4D4DC;")
        port_row.addWidget(port_lbl)

        self._port_buttons: dict[int, QPushButton] = {}
        for port in PORT_PRESETS:
            btn = QPushButton(str(port))
            btn.setObjectName("PortBtn")
            btn.setProperty("active", False)
            btn.clicked.connect(lambda _checked=False, p=port: self._apply_port_change(p))
            self._port_buttons[port] = btn
            port_row.addWidget(btn)
        port_row.addStretch()
        dpi_layout.addLayout(port_row)

        # Row C: 2-Column Fluent Animated Toggle Switch Grid
        toggles_grid = QGridLayout()
        toggles_grid.setHorizontalSpacing(18)
        toggles_grid.setVerticalSpacing(6)

        self._allow_insecure_cb = FluentToggleSwitch("Allow Insecure (Sertifika Sabitleme)", checked=True)
        self._allow_insecure_cb.toggled.connect(self._on_allow_insecure_toggled)

        self._doh_cb = FluentToggleSwitch("DNS over HTTPS (1.1.1.1 & 8.8.8.8)", checked=True)
        self._doh_cb.toggled.connect(lambda _c: self._save_ui_settings())

        self._sys_proxy_cb = FluentToggleSwitch("Otomatik Sistem Proxy", checked=True)
        self._sys_proxy_cb.toggled.connect(lambda _c: self._save_ui_settings())

        self._failover_cb = FluentToggleSwitch("Otomatik Yedek Geçişi (Failover)", checked=True)
        self._failover_cb.setToolTip(
            "Bağlı sunucu yanıt vermezse listedeki sonraki yedek sunucuya otomatik geçer"
        )
        self._failover_cb.toggled.connect(lambda _c: self._save_ui_settings())

        self._fragment_cb = FluentToggleSwitch("TLS Fragmentation (DPI Parçalama)", checked=False)
        self._fragment_cb.setToolTip(
            "TLS ClientHello paketini 20-50 baytlık parçalara bölerek kurumsal SNI/DPI filtrelerini aşar"
        )
        self._fragment_cb.toggled.connect(self._on_fragment_toggled)

        toggles_grid.addWidget(self._allow_insecure_cb, 0, 0)
        toggles_grid.addWidget(self._doh_cb, 0, 1)
        toggles_grid.addWidget(self._sys_proxy_cb, 1, 0)
        toggles_grid.addWidget(self._failover_cb, 1, 1)
        toggles_grid.addWidget(self._fragment_cb, 2, 0, 1, 2)
        dpi_layout.addLayout(toggles_grid)

        layout.addWidget(dpi_card)

        # --- 3) Live Xray Console Log Card ---
        log_card = QFrame()
        log_card.setObjectName("Card")
        log_layout = QVBoxLayout(log_card)
        log_layout.setContentsMargins(14, 12, 14, 12)
        log_layout.setSpacing(8)

        log_header = QHBoxLayout()
        log_title = QLabel("Canlı günlük")
        log_title.setObjectName("SectionTitle")

        self._log_level_combo = QComboBox()
        self._log_level_combo.addItem("Log: Özet (Hızlı)", "warning")
        self._log_level_combo.addItem("Log: Detaylı (Info)", "info")
        self._log_level_combo.setToolTip(
            "Özet modu daha az CPU tüketir; Detaylı mod tüm alan adı isteklerini gösterir"
        )
        self._log_level_combo.currentIndexChanged.connect(lambda _i: self._save_ui_settings())

        copy_log_btn = QPushButton("Kopyala")
        copy_log_btn.setObjectName("SubtleBtn")
        copy_log_btn.clicked.connect(self._copy_logs)

        clear_log_btn = QPushButton("Temizle")
        clear_log_btn.setObjectName("SubtleBtn")
        clear_log_btn.clicked.connect(lambda: self._log_console.clear())

        log_header.addWidget(log_title)
        log_header.addStretch()
        log_header.addWidget(self._log_level_combo)
        log_header.addWidget(copy_log_btn)
        log_header.addWidget(clear_log_btn)
        log_layout.addLayout(log_header)

        self._log_console = QPlainTextEdit()
        self._log_console.setObjectName("LogConsole")
        self._log_console.setReadOnly(True)
        self._log_console.setMaximumBlockCount(1200)
        log_layout.addWidget(self._log_console, 1)

        layout.addWidget(log_card, 1)
        return container

    # ------------------------------------------------------------------
    # Profile List & Selection
    # ------------------------------------------------------------------
    def _current_profile(self) -> ServerProfile | None:
        row = self._server_list.currentRow()
        if 0 <= row < len(self._profiles):
            return self._profiles[row]
        return None

    def _refresh_server_list(self, select_index: int | None = None) -> None:
        prev_row = self._server_list.currentRow()
        target = (
            select_index
            if select_index is not None
            else max(0, min(prev_row, len(self._profiles) - 1))
        )

        self._server_list.blockSignals(True)
        self._server_list.clear()

        for idx, profile in enumerate(self._profiles):
            item = QListWidgetItem(self._server_list)
            is_live = self._connected and profile.id == self._connected_profile_id
            widget = ServerListItemWidget(
                profile,
                is_selected=(idx == target),
                is_connected=is_live,
            )
            samples = self._latency_samples.get(profile.id, [])
            if samples and profile.latency_ms is not None and profile.latency_ms >= 0:
                widget.set_latency(
                    profile.latency_ms,
                    sample_count=len(samples),
                    last_ms=samples[-1],
                    min_ms=min(samples),
                )
            item.setSizeHint(QSize(0, 66))
            self._server_list.addItem(item)
            self._server_list.setItemWidget(item, widget)

        self._server_list.blockSignals(False)

        if self._profiles:
            self._server_list.setCurrentRow(target)
            self._sync_profile_controls(self._profiles[target])
        else:
            self._sync_profile_controls(None)

    def _update_connected_card_highlights(self) -> None:
        """Update emerald green active highlight on server list cards in-place."""
        for idx, profile in enumerate(self._profiles):
            item = self._server_list.item(idx)
            if item is not None:
                widget = self._server_list.itemWidget(item)
                if isinstance(widget, ServerListItemWidget):
                    widget.set_connected(self._connected and profile.id == self._connected_profile_id)

    def _on_server_double_clicked(self, _item: QListWidgetItem) -> None:
        """Connect (or switch active tunnel) immediately when double-clicking a server card."""
        profile = self._current_profile()
        if not profile:
            return
        if self._connected and profile.id == self._connected_profile_id:
            return
        self._failover_tried_ids.clear()
        if self._connected or self._connecting:
            self._disconnect_vpn()
        self._connect_vpn()

    def _on_profile_selected(self, row: int) -> None:
        # Update Fluent left indicator pill in-place (zero widget overlap)
        for idx in range(self._server_list.count()):
            item = self._server_list.item(idx)
            if item is not None:
                widget = self._server_list.itemWidget(item)
                if isinstance(widget, ServerListItemWidget):
                    widget.set_selected(idx == row)

        profile = self._profiles[row] if 0 <= row < len(self._profiles) else None
        self._sync_profile_controls(profile)
        if profile is not None:
            self._save_ui_settings()

    def _apply_loaded_settings(self) -> None:
        """Restore persisted UI toggles and log level on startup."""
        s = self._settings
        for sw, val in (
            (self._doh_cb, s.enable_doh),
            (self._fragment_cb, s.enable_fragment),
            (self._sys_proxy_cb, s.enable_sys_proxy),
            (self._failover_cb, s.enable_failover),
        ):
            sw.blockSignals(True)
            sw.setChecked(val)
            sw._pos = 1.0 if val else 0.0
            sw.update()
            sw.blockSignals(False)

        idx = self._log_level_combo.findData(s.log_level)
        if idx >= 0:
            self._log_level_combo.blockSignals(True)
            self._log_level_combo.setCurrentIndex(idx)
            self._log_level_combo.blockSignals(False)

    def _save_ui_settings(self) -> None:
        """Persist current UI toggles, log level, and selected server ID."""
        prof = self._current_profile()
        self._settings = AppSettings(
            enable_doh=self._doh_cb.isChecked(),
            enable_fragment=self._fragment_cb.isChecked(),
            enable_sys_proxy=self._sys_proxy_cb.isChecked(),
            enable_failover=self._failover_cb.isChecked(),
            log_level=str(self._log_level_combo.currentData() or "warning"),
            last_profile_id=prof.id if prof else self._settings.last_profile_id,
        )
        try:
            self._settings_store.save(self._settings)
        except Exception:
            pass

    def _sync_profile_controls(self, profile: ServerProfile | None) -> None:
        if not profile:
            self._active_profile_label.setText("Seçili Sunucu: Yok")
            return

        self._active_profile_label.setText(
            f"Sunucu: {profile.name}  ({profile.address}:{profile.port})"
        )

        self._sni_combo.blockSignals(True)
        self._sni_combo.setCurrentText(profile.sni or "")
        self._sni_combo.blockSignals(False)

        for port, btn in self._port_buttons.items():
            btn.setProperty("active", profile.port == port)
            btn.style().unpolish(btn)
            btn.style().polish(btn)

        self._allow_insecure_cb.blockSignals(True)
        self._allow_insecure_cb.setChecked(profile.allow_insecure)
        self._allow_insecure_cb.blockSignals(False)

    def _paste_from_clipboard(self) -> None:
        clipboard = QApplication.clipboard()
        text = clipboard.text().strip() if clipboard else ""
        if not text:
            QMessageBox.information(
                self, "Pano Boş", "Panoda yapıştırılacak bir VLESS, VMess veya Trojan linki bulunamadı."
            )
            return

        new_profiles, errors = parse_bulk_uris(text)
        if not new_profiles:
            detail = (
                "\n".join(errors[:3])
                if errors
                else "Geçerli vless://, vmess:// veya trojan:// linki bulunamadı."
            )
            QMessageBox.warning(self, "Ayrıştırma Hatası", detail)
            return

        self._profiles.extend(new_profiles)
        self._store.save_profiles(self._profiles)
        self._refresh_server_list(select_index=len(self._profiles) - 1)
        self._append_log(f"[PROFİL] Panodan {len(new_profiles)} yeni sunucu profili eklendi.")
        if errors:
            self._append_log(f"[UYARI] {len(errors)} satır ayrıştırılamadı.")

    def _delete_selected_profile(self) -> None:
        row = self._server_list.currentRow()
        if not (0 <= row < len(self._profiles)):
            return
        removed = self._profiles.pop(row)
        self._store.save_profiles(self._profiles)
        self._refresh_server_list(select_index=max(0, row - 1))
        self._append_log(f"[PROFİL] '{removed.name}' silindi.")

    def _copy_selected_uri(self) -> None:
        profile = self._current_profile()
        if not profile:
            return
        clipboard = QApplication.clipboard()
        if clipboard:
            clipboard.setText(profile.to_uri())
            self._append_log(f"[PROFİL] '{profile.name}' paylaşım linki panoya kopyalandı.")

    # ------------------------------------------------------------------
    # Quick DPI Controls (SNI, Port, Allow Insecure)
    # ------------------------------------------------------------------
    def _select_recommended_sni(self, sni_value: str) -> None:
        """Clear current SNI input, set recommended value, and apply immediately."""
        self._sni_combo.setEditText(sni_value)
        self._apply_sni_change()

    def _restore_default_sni(self) -> None:
        """Restore the selected profile's original baseline/default SNI in one click."""
        profile = self._current_profile()
        if not profile:
            return
        orig_sni = ""
        base = self._baseline.get(profile.id)
        if base is not None:
            orig_sni = base[1]
        else:
            orig_sni = profile.host or profile.address
        self._sni_combo.setEditText(orig_sni)
        self._apply_sni_change()

    def _apply_sni_change(self) -> None:
        profile = self._current_profile()
        if not profile:
            return
        new_sni = self._sni_combo.currentText().strip()
        profile.sni = new_sni
        self._store.save_profiles(self._profiles)
        self._refresh_server_list()
        self._append_log(f"[DPI] '{profile.name}' için SNI güncellendi -> {new_sni or '(boş)'}")
        if self._connected or self._connecting:
            self._reconnect_active_profile()

    def _apply_port_change(self, port: int) -> None:
        profile = self._current_profile()
        if not profile:
            return
        profile.port = port
        self._store.save_profiles(self._profiles)
        self._refresh_server_list()
        self._append_log(f"[DPI] '{profile.name}' portu değiştirildi -> {port}")
        if self._connected or self._connecting:
            self._reconnect_active_profile()

    def _on_allow_insecure_toggled(self, checked: bool) -> None:
        profile = self._current_profile()
        if not profile:
            return
        profile.allow_insecure = checked
        self._store.save_profiles(self._profiles)
        self._append_log(f"[DPI] Allow Insecure -> {'Açık' if checked else 'Kapalı'}")
        if self._connected or self._connecting:
            self._reconnect_active_profile()

    def _on_fragment_toggled(self, checked: bool) -> None:
        self._save_ui_settings()
        self._append_log(f"[DPI] TLS Fragmentation (DPI Parçalama) -> {'Açık' if checked else 'Kapalı'}")
        if self._connected or self._connecting:
            self._reconnect_active_profile()

    # ------------------------------------------------------------------
    # Xray Core Auto-Download & Async Connection Lifecycle
    # ------------------------------------------------------------------
    def _ensure_xray_binary(self) -> None:
        if is_xray_installed():
            self._set_core_ready_badge()
            return

        self._core_status_badge.setText("Xray-core: İndiriliyor...")
        self._download_progress.setVisible(True)
        self._download_progress.setValue(5)
        self._connect_btn.setEnabled(False)
        self._append_log("[SİSTEM] Xray-core bulunamadı. GitHub Releases üzerinden indiriliyor...")

        self._download_worker = XrayDownloadWorker()
        self._download_worker.progress.connect(self._on_download_progress)
        self._download_worker.finished_ok.connect(self._on_download_ok)
        self._download_worker.failed.connect(self._on_download_failed)
        self._download_worker.start()

    def _set_core_ready_badge(self) -> None:
        self._core_status_badge.setText("Xray-core: Hazır ✓")
        self._core_status_badge.setStyleSheet(
            "background-color: #163C2B; border: 1px solid #6CCB5F; border-radius: 11px;"
            "padding: 4px 11px; color: #8BE07E; font-size: 11.5px; font-weight: 600;"
        )

    def _on_download_progress(self, pct: int, msg: str) -> None:
        self._download_progress.setValue(pct)
        self._core_status_badge.setText(f"Xray-core: %{pct}")
        if not msg.startswith("İndiriliyor:"):
            self._append_log(f"[İNDİRME] {msg}")

    def _on_download_ok(self, path_str: str) -> None:
        self._download_progress.setVisible(False)
        self._connect_btn.setEnabled(True)
        self._set_core_ready_badge()
        self._append_log(f"[SİSTEM] Xray-core hazır: {path_str}")

    def _on_download_failed(self, err: str) -> None:
        self._download_progress.setVisible(False)
        self._connect_btn.setEnabled(True)
        self._core_status_badge.setText("Xray-core: İndirme Hatası")
        self._append_log(f"[HATA] Xray-core indirilemedi: {err}")
        QMessageBox.warning(
            self,
            "Xray-core İndirme Hatası",
            f"Xray-core otomatik indirilemedi:\n{err}\n\n"
            f"Manuel olarak 'XTLS/Xray-core' indirip şu konuma koyabilirsiniz:\n{get_xray_binary_path()}",
        )

    # ------------------------------------------------------------------
    # PANIC: cut everything and put the app + OS back to the initial state
    # ------------------------------------------------------------------
    def _panic(self) -> None:
        self._append_log("══════════ 🚨 PANIC: HER ŞEY GERİ ALINIYOR ══════════")
        self._panic_mode = True
        self._connect_generation += 1  # invalidate any in-flight connect/health results
        self._failover_tried_ids.clear()

        # 1) Stop running smart repair/optimize and kill only OUR spawned test Xray processes
        if self._smart_worker is not None and self._smart_worker.isRunning():
            self._smart_worker.cancel()
        killed = kill_all_test_processes()
        if killed:
            self._append_log(f"[PANIC] {killed} test Xray süreci sonlandırıldı.")

        # 2) Cut the connection first, then restore OS proxy (+ clear leftovers pointing at us)
        self._disconnect_vpn()
        self._proxy_manager.emergency_clear()
        self._append_log("[PANIC] Bağlantı kesildi, sistem proxy ayarları geri alındı.")

        # 3) Remove the generated runtime config
        try:
            get_runtime_config_path().unlink(missing_ok=True)
        except OSError:
            pass

        # 4) Reset toggles to defaults (signals blocked: no reconnect side effects)
        for cb, value in (
            (self._doh_cb, True),
            (self._fragment_cb, False),
            (self._sys_proxy_cb, True),
            (self._failover_cb, True),
        ):
            cb.blockSignals(True)
            cb.setChecked(value)
            cb.blockSignals(False)
        self._save_ui_settings()

        # 5) Revert port / SNI / allow-insecure edits to the session-start values (no profile is added/deleted)
        reverted = 0
        for p in self._profiles:
            base = self._baseline.get(p.id)
            if base and (p.port, p.sni, p.allow_insecure) != base:
                p.port, p.sni, p.allow_insecure = base
                reverted += 1
        if reverted:
            self._store.save_profiles(self._profiles)
            self._append_log(f"[PANIC] {reverted} profilin port/SNI ayarı oturum başlangıcına döndürüldü.")
        self._refresh_server_list()

        self._ip_display.setText("Dış IP: Henüz sorgulanmadı")
        self._append_log("══════════ PANIC TAMAMLANDI: ilk hale dönüldü ══════════")

    def _toggle_connection(self) -> None:
        if self._connected or self._connecting:
            self._failover_tried_ids.clear()
            self._disconnect_vpn()
        else:
            self._failover_tried_ids.clear()
            self._connect_vpn()

    def _connect_vpn(self, is_failover: bool = False) -> None:
        profile = self._current_profile()
        if not profile:
            QMessageBox.warning(
                self, "Profil Seçilmedi", "Lütfen önce bir sunucu profili seçin veya ekleyin."
            )
            return

        if not is_xray_installed():
            self._ensure_xray_binary()
            return

        if not is_failover:
            self._failover_tried_ids = {profile.id}
        else:
            self._failover_tried_ids.add(profile.id)
        self._panic_mode = False

        self._connect_generation += 1
        gen = self._connect_generation
        self._connecting = True
        self._connected = False

        self._hero_card.set_ambient_mode("connecting")
        self._connect_btn.set_state(AnimatedConnectButton.STATE_CONNECTING)
        self._status_label.setText("● Bağlanıyor...")
        self._status_label.setStyleSheet(
            "font-size: 20px; font-weight: 700; color: #60CDFF; background: transparent;"
        )

        log_level = str(self._log_level_combo.currentData() or "warning")
        self._connect_worker = ConnectWorker(
            generation=gen,
            profile=profile,
            runner=self._runner,
            enable_doh=self._doh_cb.isChecked(),
            enable_fragment=self._fragment_cb.isChecked(),
            log_level=log_level,
        )
        self._connect_worker.log_message.connect(self._append_log)
        self._connect_worker.connected_ok.connect(self._on_connect_success)
        self._connect_worker.failed.connect(self._on_connect_failed)
        self._connect_worker.start()

    def _on_connect_success(self, generation: int) -> None:
        if generation != self._connect_generation:
            # User disconnected or hit PANIC while ConnectWorker was starting Xray
            self._runner.stop()
            return
        try:
            if self._sys_proxy_cb.isChecked():
                try:
                    self._proxy_manager.enable(HTTP_HOST, HTTP_PORT, SOCKS_HOST, SOCKS_PORT)
                except Exception as proxy_exc:
                    # Do NOT tear down the working Xray tunnel if GPO/policy locks OS proxy!
                    self._append_log(
                        f"[UYARI] Sistem proxy otomatik ayarlanamadı (GPO/Yetki kilidi: {proxy_exc})."
                    )
                    self._append_log(
                        f"[İPUCU] VPN tüneli AÇIK! Tarayıcıda manuel proxy kullanın: HTTP {HTTP_HOST}:{HTTP_PORT} / SOCKS5 {SOCKS_HOST}:{SOCKS_PORT}"
                    )

            self._connecting = False
            self._connected = True
            self._connected_at = datetime.now()
            active_prof = self._current_profile()
            self._connected_profile_id = active_prof.id if active_prof else None
            self._update_connected_card_highlights()
            self._stats_client = TrafficStatsClient(get_xray_binary_path())
            self._uptime_timer.start()
            self._stats_timer.start()
            self._hero_card.set_ambient_mode("connected")
            self._connect_btn.set_state(AnimatedConnectButton.STATE_CONNECTED)
            self._status_label.setText("● Bağlı — Korumalı")
            self._status_label.setStyleSheet(
                "font-size: 20px; font-weight: 700; color: #6CCB5F; background: transparent;"
            )
            self._append_log("[SİSTEM] VPN bağlantısı aktif. Tünel doğrulanıyor...")
            self._start_tunnel_health_check(generation)
        except Exception as exc:
            self._on_connect_failed(generation, str(exc))

    def _on_connect_failed(self, generation: int, error_msg: str) -> None:
        if generation != self._connect_generation:
            return
        self._disconnect_vpn()
        self._append_log(f"[HATA] Bağlantı kurulamadı: {error_msg}")
        if self._failover_cb.isChecked() and self._try_next_backup_profile():
            return
        QMessageBox.critical(self, "Bağlantı Hatası", error_msg)

    def _start_tunnel_health_check(self, generation: int) -> None:
        """Verify live tunnel connectivity; auto-switch to backup profile on failure."""
        if not self._connected or generation != self._connect_generation:
            return
        self._health_worker = IpCheckWorker(via_proxy=True, generation=generation, timeout=5.0)
        self._health_worker.result_ready.connect(self._on_tunnel_health_result)
        self._health_worker.start()

    def _on_tunnel_health_result(
        self, generation: int, ip: str, _via_proxy: bool, err: str
    ) -> None:
        if not self._connected or generation != self._connect_generation:
            return
        if ip:
            self._ip_display.setText(f"Aktif IP (VPN Tüneli): {ip}")
            self._append_log(f"[SİSTEM] Tünel doğrulandı! Çıkış IP: {ip}")
            return

        profile = self._current_profile()
        name = profile.name if profile else "Sunucu"
        self._append_log(f"[UYARI] '{name}' tüneli yanıt vermedi ({err or 'zaman aşımı'}).")
        if self._failover_cb.isChecked():
            self._try_next_backup_profile()

    def _try_next_backup_profile(self) -> bool:
        """Advance to the next untried profile in the list and reconnect."""
        if len(self._profiles) <= 1:
            return False
        current_row = self._server_list.currentRow()
        total = len(self._profiles)
        for offset in range(1, total):
            next_idx = (current_row + offset) % total
            candidate = self._profiles[next_idx]
            if candidate.id not in self._failover_tried_ids:
                self._append_log(f"[FAILOVER] Yedek sunucuya geçiliyor -> {candidate.name}")
                self._disconnect_vpn()
                self._server_list.setCurrentRow(next_idx)
                self._connect_vpn(is_failover=True)
                return True
        self._append_log("[FAILOVER] Tüm yedek sunucular denendi, çalışan tünel bulunamadı.")
        return False

    def _disconnect_vpn(self) -> None:
        self._connect_generation += 1
        self._uptime_timer.stop()
        self._stats_timer.stop()
        self._stats_client.reset()
        self._runner.stop()
        self._proxy_manager.disable()
        self._connecting = False
        self._connected = False
        self._connected_at = None
        self._connected_profile_id = None
        self._update_connected_card_highlights()
        self._uptime_label.setText("Süre: 00:00:00")
        self._speed_down_pill.setText("↓ 0 B/s")
        self._speed_up_pill.setText("↑ 0 B/s")
        self._speed_total_pill.setText("Toplam: 0 B")
        self._hero_card.set_ambient_mode("disconnected")
        self._connect_btn.set_state(AnimatedConnectButton.STATE_DISCONNECTED)
        self._status_label.setText("○ Bağlı değil")
        self._status_label.setStyleSheet(
            "font-size: 20px; font-weight: 700; color: #9E9EA8; background: transparent;"
        )

    def _reconnect_active_profile(self) -> None:
        self._append_log("[SİSTEM] Yeni DPI/SNI/Port ayarlarıyla yeniden bağlanılıyor...")
        self._disconnect_vpn()
        self._connect_vpn()

    def _handle_unexpected_xray_exit(self, exit_code: int) -> None:
        if self._connected:
            self._append_log(
                f"[HATA] Xray-core durdu (kod {exit_code}). Sistem proxy geri yükleniyor..."
            )
            self._disconnect_vpn()

    def _update_uptime(self) -> None:
        if not self._connected_at:
            return
        delta = int((datetime.now() - self._connected_at).total_seconds())
        hours, rem = divmod(delta, 3600)
        minutes, seconds = divmod(rem, 60)
        self._uptime_label.setText(f"Süre: {hours:02d}:{minutes:02d}:{seconds:02d}")

    def _poll_traffic_stats(self) -> None:
        if not self._connected:
            return
        if self._stats_worker and self._stats_worker.isRunning():
            return
        self._stats_worker = TrafficStatsWorker(self._stats_client)
        self._stats_worker.snapshot_ready.connect(self._on_traffic_snapshot)
        self._stats_worker.start()

    def _on_traffic_snapshot(self, snap: TrafficSnapshot) -> None:
        if not self._connected:
            return
        self._speed_down_pill.setText(f"↓ {format_speed(snap.down_bps)}")
        self._speed_up_pill.setText(f"↑ {format_speed(snap.up_bps)}")
        self._speed_total_pill.setText(f"Toplam: {format_bytes(snap.total_down + snap.total_up)}")

    # ------------------------------------------------------------------
    # Unified Smart Repair & Best Configuration Optimizer
    # ------------------------------------------------------------------
    def _run_smart_repair_optimize(self) -> None:
        if self._smart_worker and self._smart_worker.isRunning():
            return
        self._panic_mode = False
        self._smart_btn.setEnabled(False)
        self._smart_btn.setText("🛠️ Onarılıyor...")

        active = self._current_profile()
        self._smart_worker = SmartRepairOptimizeWorker(
            profiles=self._profiles,
            active_profile_id=active.id if active else None,
            is_connected=self._connected,
        )
        self._smart_worker.log_message.connect(self._append_log)
        self._smart_worker.finished_work.connect(self._on_smart_repair_finished)
        self._smart_worker.start()

    def _on_smart_repair_finished(self, result: RepairResult) -> None:
        self._smart_btn.setEnabled(True)
        self._smart_btn.setText("🛠️ Onar & En İyi Ayarı Bul")
        if self._panic_mode or result.summary == "İptal edildi.":
            return

        if not result.success:
            QMessageBox.warning(self, "Onarım & Tanılama Sonucu", result.summary)
            return

        active = self._current_profile()
        # If active tunnel was already 3/3 healthy (no port/sni change requested), keep it connected!
        already_optimal = (
            self._connected
            and active is not None
            and active.id == result.recommended_profile_id
            and result.recommended_port is None
            and result.recommended_sni is None
        )
        if already_optimal:
            QMessageBox.information(self, "🛠️ Bağlantı Sağlıklı (3/3)", result.summary)
            return

        target_idx = None
        if result.recommended_profile_id:
            for idx, p in enumerate(self._profiles):
                if p.id == result.recommended_profile_id:
                    target_idx = idx
                    if result.recommended_port is not None:
                        p.port = int(result.recommended_port)
                    if result.recommended_sni is not None:
                        p.sni = result.recommended_sni
                    break

        self._store.save_profiles(self._profiles)
        if target_idx is not None:
            self._refresh_server_list(select_index=target_idx)

        self._doh_cb.blockSignals(True)
        self._doh_cb.setChecked(result.recommended_doh)
        self._doh_cb.blockSignals(False)

        self._fragment_cb.blockSignals(True)
        self._fragment_cb.setChecked(result.recommended_fragment)
        self._fragment_cb.blockSignals(False)
        self._save_ui_settings()

        self._disconnect_vpn()
        self._connect_vpn()
        QMessageBox.information(self, "🛠️ En İyi Ayarlar Bulundu ve Uygulandı", result.summary)

    # ------------------------------------------------------------------
    # Diagnostics (Periodic & On-Demand Parallel Ping, Active IP, Clock Skew)
    # ------------------------------------------------------------------
    def _run_ping_test(self, silent: bool = False) -> None:
        if not self._profiles or (self._ping_worker and self._ping_worker.isRunning()):
            return
        # Skip background auto-ping while heavy smart repair/optimize is running
        if silent and (self._smart_worker and self._smart_worker.isRunning()):
            return

        self._ping_silent = silent
        if not silent:
            self._ping_btn.setEnabled(False)
            self._ping_btn.setText("Ölçülüyor...")
            self._append_log("[TEST] Tüm sunucular için paralel TCP gecikme testi başlatıldı...")

        self._ping_worker = PingAllWorker(self._profiles)
        self._ping_worker.result_ready.connect(self._on_ping_result)
        self._ping_worker.all_done.connect(self._on_ping_done)
        self._ping_worker.start()

    def _on_ping_result(self, profile_id: str, latency_ms: int) -> None:
        for idx, p in enumerate(self._profiles):
            if p.id == profile_id:
                if latency_ms >= 0:
                    samples = self._latency_samples.setdefault(profile_id, [])
                    samples.append(latency_ms)
                    avg_ms = round(sum(samples) / len(samples))
                    p.latency_ms = avg_ms
                    item = self._server_list.item(idx)
                    if item is not None:
                        widget = self._server_list.itemWidget(item)
                        if isinstance(widget, ServerListItemWidget):
                            widget.set_latency(
                                avg_ms,
                                sample_count=len(samples),
                                last_ms=latency_ms,
                                min_ms=min(samples),
                            )
                    if not self._ping_silent:
                        self._append_log(
                            f"[PING] {p.name} ({p.address}:{p.port}) -> "
                            f"son: {latency_ms} ms | ort: {avg_ms} ms ({len(samples)} ölçüm)"
                        )
                else:
                    p.latency_ms = -1
                    item = self._server_list.item(idx)
                    if item is not None:
                        widget = self._server_list.itemWidget(item)
                        if isinstance(widget, ServerListItemWidget):
                            widget.set_latency(-1)
                    if not self._ping_silent:
                        self._append_log(f"[PING] {p.name} ({p.address}:{p.port}) -> Zaman aşımı")
                break

    def _on_ping_done(self) -> None:
        self._ping_btn.setEnabled(True)
        self._ping_btn.setText("⚡ Gecikme Testi (ms)")

    def _run_ip_check(self) -> None:
        if self._ip_worker and self._ip_worker.isRunning():
            return
        self._ip_btn.setEnabled(False)
        self._ip_display.setText("Dış IP sorgulanıyor...")
        self._ip_worker = IpCheckWorker(via_proxy=self._connected, generation=self._connect_generation)
        self._ip_worker.result_ready.connect(self._on_ip_result)
        self._ip_worker.start()

    def _on_ip_result(self, _gen: int, ip: str, via_proxy: bool, err: str) -> None:
        self._ip_btn.setEnabled(True)
        mode = "VPN Tüneli" if via_proxy else "Doğrudan Bağlantı"
        if ip:
            self._ip_display.setText(f"Aktif IP ({mode}): {ip}")
            self._append_log(f"[IP] {mode} üzerinden dış IP: {ip}")
        else:
            self._ip_display.setText("IP alınamadı (bağlantı hatası)")
            self._append_log(f"[HATA] IP kontrolü başarısız ({mode}): {err}")

    def _check_clock_skew(self) -> None:
        if self._clock_worker and self._clock_worker.isRunning():
            return
        self._clock_worker = ClockCheckWorker()
        self._clock_worker.result_ready.connect(self._on_clock_result)
        self._clock_worker.start()

    def _on_clock_result(self, drift_seconds: float, is_warning: bool) -> None:
        if drift_seconds < 0:
            return
        if is_warning:
            fix_cmd = get_os_fix_command("clock_skew")
            self._clock_banner_label.setText(
                f"⚠️ Sistem saatiniz {int(drift_seconds)} saniye sapmış! TLS bağlantıları kopabilir. "
                f"Çözüm → {fix_cmd}"
            )
            self._clock_banner.setVisible(True)
            self._append_log(f"[UYARI] Saat sapması tespit edildi: {int(drift_seconds)} saniye!")
            self._append_log(f"[ÇÖZÜM KOMUTU] {fix_cmd}")
        else:
            self._clock_banner.setVisible(False)
            self._append_log(f"[SİSTEM] Sistem saati doğrulandı (sapma: {drift_seconds:.1f} sn).")

    # ------------------------------------------------------------------
    # Console & Safe Cleanup
    # ------------------------------------------------------------------
    def _append_log(self, message: str) -> None:
        timestamp = datetime.now().strftime("%H:%M:%S")
        line = f"[{timestamp}] {message}"

        # Color-code log lines for instant visual scanning
        if "[HATA]" in message or "[ONARIM/HATA]" in message or "[OPTİMİZE/HATA]" in message or "Failed" in message:
            color = "#FF99A4"
        elif "[PANIC]" in message or "PANIC" in message:
            color = "#FF6B7A"
        elif "[UYARI]" in message or "[ONARIM/UYARI]" in message or "[ÇÖZÜM" in message:
            color = "#FCE100"
        elif "KAZANAN" in message or "BAŞARILI" in message or "SAĞLIKLI" in message or "doğrulandı!" in message or "✓" in message:
            color = "#6CCB5F"
        elif "[TLS]" in message or "[DPI]" in message or "[PROXY]" in message or "[IP]" in message:
            color = "#60CDFF"
        else:
            color = "#B4B4BE"

        cursor = self._log_console.textCursor()
        cursor.movePosition(QTextCursor.MoveOperation.End)
        fmt = QTextCharFormat()
        fmt.setForeground(QColor(color))
        cursor.setCharFormat(fmt)
        if self._log_console.document().characterCount() > 1:
            cursor.insertText("\n" + line)
        else:
            cursor.insertText(line)
        self._log_console.setTextCursor(cursor)

    def _copy_logs(self) -> None:
        clipboard = QApplication.clipboard()
        if clipboard:
            clipboard.setText(self._log_console.toPlainText())

    def shutdown_cleanup(self) -> None:
        """Idempotent cleanup called on close, signal, or crash."""
        self._connect_generation += 1
        try:
            self._uptime_timer.stop()
            self._stats_timer.stop()
            self._auto_ping_timer.stop()
        except Exception:
            pass
        try:
            self._runner.stop()
        except Exception:
            pass
        try:
            self._proxy_manager.disable()
        except Exception:
            pass
        if self._smart_worker is not None and self._smart_worker.isRunning():
            self._smart_worker.cancel()
        for worker in (
            self._connect_worker,
            self._ping_worker,
            self._ip_worker,
            self._health_worker,
            self._clock_worker,
            self._download_worker,
            self._stats_worker,
            self._smart_worker,
        ):
            if worker is not None and worker.isRunning():
                worker.quit()
                worker.wait(400)

    def closeEvent(self, event) -> None:  # type: ignore[override]
        self.shutdown_cleanup()
        super().closeEvent(event)
