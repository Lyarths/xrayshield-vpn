# XrayShield VPN — Mimari

Python + PyQt6 ile yazılmış, çapraz platform (Windows / Debian 12 / Pardus) bir V2Ray/Xray masaüstü istemcisi.
Uygulama VPN protokolünü kendisi uygulamaz; resmi **XTLS/Xray-core** ikilisini alt süreç olarak çalıştırır ve ona `config.json` üretir.

## 1. Genel Bakış

```mermaid
flowchart LR
    UI["ui/ (PyQt6 Fluent Dark)"] --> CORE["core/ (iş mantığı)"]
    LITE["lite.py (Tkinter / CLI)"] --> CORE
    CORE -->|config.json| XRAY["xray / xray.exe"]
    CORE -->|registry / gsettings / xfconf| OS["OS sistem proxy"]
    XRAY -->|VLESS/VMess + TLS + WS| SRV["Uzak sunucu"]
    APP["Tarayıcı / uygulamalar"] -->|HTTP 10809 / SOCKS5 10808| XRAY
    CORE -->|Stats API 10085| XRAY
```

Katman kuralı: `core/` Qt'ye **bağımlı değildir**. Bu sayede `ui/` (PyQt6) ve `lite.py` (standart kütüphane) aynı çekirdeği kullanır.

## 2. Klasör Yapısı

```text
xray-vpn-client/
├── main.py                  # Giriş noktası; atexit/sinyal/excepthook ile güvenli çıkış
├── lite.py                  # Sıfır bağımlılık: Tkinter GUI, yoksa terminal (CLI)
├── core/
│   ├── constants.py         # Portlar, SNI/port ön ayarları ve dosya yolları
│   ├── models.py            # ServerProfile (dataclass), JSON ve vless/vmess/trojan URI dönüşümü
│   ├── parser.py            # vless://, vmess:// ve trojan:// ayrıştırıcı (type=raw dahil)
│   ├── config_generator.py  # Xray config.json üreticisi
│   ├── profile_store.py     # profiles.json kalıcılığı (ilk açılışta boş liste)
│   ├── settings_store.py    # UI anahtarları ve son seçili profil kalıcılığı
│   ├── xray_downloader.py   # GitHub Releases'ten Xray-core indirme/çıkarma
│   ├── xray_runner.py       # Xray alt süreci + canlı log akışı
│   ├── proxy_manager.py     # Windows/Linux sistem proxy aç-kapat + yedek/geri yükleme
│   ├── network_utils.py     # TCP ping, dış IP, saat sapması, sertifika parmak izi
│   ├── traffic_stats.py     # Xray Stats API ile canlı hız/trafik
│   └── auto_repair.py       # Otomatik Onar + En İyi Ayarları Bul
├── ui/
│   ├── styles.py            # Windows 11 Fluent Dark QSS
│   ├── widgets.py           # Animasyonlu bağlan butonu, sunucu kartı
│   ├── workers.py           # QThread işçileri (UI'yi dondurmamak için)
│   └── main_window.py       # Ana pencere ve tüm akış
├── packaging/               # build_windows.bat, build_linux.sh, run_debian12.sh,
│                            # kurulum_debian.sh, nihaikapat.sh ve çift-tık .desktop kısayolları
├── dist/                    # Derlenmiş Windows XrayShield-VPN.exe + bin/ (Xray-core)
└── tests/test_core.py       # Birim testleri
```

## 3. Çalışma Zamanı Veri Akışı

### Bağlanma
1. `MainWindow._connect_vpn()` bir **bağlantı nesli** (`_connect_generation`) artırır ve `ConnectWorker` başlatır.
2. `ConnectWorker` (arka plan iş parçacığı):
   - TLS profilinde sunucunun sertifika **SHA-256 parmak izini** okur (`fetch_peer_cert_sha256`).
   - `write_xray_config()` ile `config.json` yazar.
   - `XrayRunner.start()` ile Xray'i başlatır ve yerel portların açılmasını bekler.
3. Başarılıysa UI thread'de `SystemProxyManager.enable()` çağrılır, uptime ve trafik zamanlayıcıları başlar.
4. Tünel sağlık kontrolü (`api.ipify.org` proxy üzerinden). Başarısızsa ve **Failover** açıksa listedeki sıradaki profile geçilir.

Eski bir işçinin geç gelen sonucu, nesil numarası uyuşmadığı için yok sayılır (yarış durumu koruması).

### Kesme, PANIC ve Kapanış
- **Normal kesme / kapanış:** `_disconnect_vpn()` → `XrayRunner.stop()` → `SystemProxyManager.disable()`. `shutdown_cleanup()` aynı işi idempotent yapar; `closeEvent`, `aboutToQuit`, `atexit`, `SIGINT/SIGTERM` ve `sys.excepthook` hepsi bunu çağırır. Program kendi kendine **başlangıçta çalışmaz** (autostart kaydı yoktur).
- **🚨 PANIC (`MainWindow._panic()`):** Header'da Xray-core rozetinin solundaki acil durum butonu. Sırasıyla:
  1. Çalışan optimizer/onarım işlemini iptal eder, yalnızca bu uygulamanın açtığı geçici test Xray süreçlerini sonlandırır (`kill_all_test_processes()`) ve geçici dosyaları siler.
  2. Bağlantıyı keser ve `SystemProxyManager.emergency_clear()` ile yedeği geri yükler; yedek kaybolsa bile hâlâ `127.0.0.1:10809`'a işaret eden proxy ayarını kapatır.
  3. Çalışma zamanı `config.json` dosyasını siler.
  4. Anahtarları varsayılana (`DoH: Açık`, `Fragment: Kapalı`, `Sistem Proxy: Açık`, `Failover: Açık`) ve profillerin port/SNI/Allow Insecure ayarlarını oturum başlangıcındaki değerlerine döndürür (profil silmez/eklemez).

## 4. Modül Ayrıntıları

### Xray config üretimi (`config_generator.py`)
- **Inbound:** SOCKS5 `127.0.0.1:10808`, HTTP `127.0.0.1:10809` (sniffing açık).
- **Outbound:** `proxy` (`VLESS`, `VMess`, `Trojan`), `direct`, `block`, `dns-out`; isteğe bağlı `fragment-out`. `type=raw` (Xray v26 TCP taşıması) ve `VLESS + Reality` (`xtls-rprx-vision`, `pbk`, `sid`) tam desteklidir.
- **DNS:** DoH (`https://1.1.1.1/dns-query`, `https://8.8.8.8/dns-query`).
- **Stats:** `api` + `StatsService` (`127.0.0.1:10085`), outbound up/downlink sayaçları.
- **TLS sertifika doğrulaması (Xray v26):** `allowInsecure` **kaldırıldı**. Yerine:
  1. Bağlanırken okunan parmak izi `pinnedPeerCertSha256` olarak verilir (Allow Insecure açıkken).
  2. Alınamazsa `verifyPeerCertByName` yedeği kullanılır.
  3. Tüm TLS bağlantılarında JA3 parmak izi taklidi için varsayılan **`fingerprint: "chrome"` (uTLS)** aktiftir.
- **TLS Fragmentation:** `proxy` outbound'u `sockopt.dialerProxy = fragment-out` ile, `freedom.fragment` (`tlshello`, **20–50 bayt**, **5–15 ms**) üzerinden geçirir. ClientHello parçalanarak SNI'ya bakan DPI/FortiGate cihazlarının okuması zorlaşır. Varsayılan **kapalı**; `🛠️ Onar & En İyi Ayarı Bul` DPI tespit ettiğinde otomatik dener ve gerekirse açar.

### Sistem proxy (`proxy_manager.py`)
| Platform | Yöntem |
| --- | --- |
| Windows | `HKCU\...\Internet Settings` (`ProxyEnable/ProxyServer/ProxyOverride`) + `InternetSetOptionW` ile anlık yenileme |
| GNOME / Cinnamon | `gsettings org.gnome.system.proxy.*` |
| XFCE | `xfconf-query -c xfce4-session` (+ `gsettings`) |
| Terminal | `~/.config/xray-vpn-client/proxy.env` (`source` edilir) |

Bağlanmadan önceki değerler `proxy_backup.json`'a yazılır. Çökme sonrası bir sonraki açılışta `recover_stale_proxy()` yedeği bulursa geri yükler.
**GPO / Yetki Kilidi Koruması:** Kurumsal bir bilgisayarda sistem proxy'si GPO/politika ile kilitliyse (`enable()` hata verirse) VPN tüneli **kapatılmaz**; yerel `127.0.0.1:10809` (HTTP) ve `127.0.0.1:10808` (SOCKS5) açık bırakılır ve kullanıcıya manuel tarayıcı proxy talimatı verilir.

### Birleşik Akıllı Motor: `🛠️ Onar & En İyi Ayarı Bul` (`auto_repair.py`)
Eski "Otomatik Onar" ve "En İyi Ayarları Bul" butonları tek bir akıllı motorda (`run_smart_repair_and_optimize`) birleştirilmiştir:
1. **Sistem Sağlığı & İşletim Sistemine Özel Çözüm Komutları (`get_os_fix_command`):** Xray ikilisi, Linux `chmod +x` izni (otomatik düzeltir), saat sapması (>60 sn), yerel port çakışması ve internet kontrolünü yapar; sorun varsa Windows veya Debian 12 / Linux'a özel kopyalanabilir terminal komutunu doğrudan loga ve özet penceresine yazar.
2. **Deep SSL Inspection (MITM) Dedektörü (`detect_corporate_ssl_mitm`):** Sunucu TLS sertifikasında `Fortinet`, `FortiGate`, `MEB`, `Zscaler`, `Palo Alto`, `Sophos` vb. araya giren kurum sertifikası imzası tespit ederse bunu açıkça teşhis eder ve TLS Fragmentation / Reality önerir.
3. **Aktif Tünel Kontrolü:** Zaten bağlıysa önce mevcut tüneli `discord.com`, `netflix.com`, `roblox.com` üzerinde test eder; 3/3 sağlıklıysa bağlantıyı kesmeden rapor verir.
4. **Paralel En İyi Ayar Yarışı:**
   - TLS'siz VLESS profilleri atlanır (Xray v26 bunları çalıştırmaz; varsayılan listeden de çıkarılmıştır).
   - Tüm sunucu/port çiftleri ve seçili sunucunun alternatif portları paralel TCP ile taranır.
   - Cevap veren **her** çift (sınır koymadan) `DoH: Açık/Kapalı`, ardından tüm TLS hedeflerinde **`TLS Fragmentation: Açık`** ve alternatif SNI (`www.eba.gov.tr`, `www.microsoft.com`, `api.whatsapp.net`) ile 4'lü paralel izole Xray tünellerinde (portlar `19300+`, `PANIC` için takip edilir) test edilir.
   - Yalnızca **3/3** geçen ilk grup aramayı erken bitirir. Aksi halde en çok siteyi açan, eşitlikte ortalama süresi düşük olan seçilir. Üst sınır 90 sn.
- **Önerilen SNI kısayolları:** Hızlı SNI kutusunun üstündeki `1. www.eba.gov.tr`, `2. microsoft.com` ve **`↺ Varsayılan`** butonları mevcut metni silip anında uygular (veya seçili profilin orijinal SNI'sını — ör. Reality'de `www.apple.com` — geri yükler). Optimizer, Reality profillerinin SNI'sını asla değiştirmez.

### Trafik göstergesi (`traffic_stats.py`)
Ek kütüphane yok. `xray api statsquery` çağrılır, iki ölçüm arasındaki fark hıza çevrilir. Çağrı ayrı iş parçacığında yapılır.

### Gecikme
`PingAllWorker` TCP el sıkışma süresini paralel ölçer. Açılışta ve her **15 sn**'de bir sessizce tekrarlanır; kartlardaki `ms` rozeti hem **anlık ölçümü** hem de **oturum ortalamasını** (`200 ms (ort 227)`) yerinde (titremesiz) günceller.

## 5. Thread Modeli (ui/)
Ağ, süreç ve dosya işi **asla UI thread'inde yapılmaz**. İşçiler: `ConnectWorker`, `PingAllWorker`, `IpCheckWorker`, `ClockCheckWorker`, `XrayDownloadWorker`, `TrafficStatsWorker`, `SmartRepairOptimizeWorker`. Bağlanma sürerken kullanıcı **İptal / PANIC**'e basarsa eski nesil `ConnectWorker` sonucu geldiğinde yetim `xray` süreci kalmaması için `self._runner.stop()` çağrılır. Xray logları `XrayRunner` okuma thread'inden Qt sinyaliyle konsola taşınır. Kapanışta çalışan işçiler `quit()/wait()` ile durdurulur. Tüm Python modülleri **Python 3.9+** uyumludur (`from __future__ import annotations`).

## 6. Dosya Konumları
| Dosya | Windows | Linux |
| --- | --- | --- |
| Xray ikilisi | `<proje>/bin/xray.exe` (yazılamazsa `%APPDATA%\xray-vpn-client\bin`) | `<proje>/bin/xray` |
| `config.json`, `profiles.json`, `proxy_backup.json` | `%APPDATA%\xray-vpn-client\` | `~/.config/xray-vpn-client/` |

## 7. Lite Sürüm (`lite.py`) ve Debian 12 Kısayolları
Yalnızca Python standart kütüphanesi. Ekran + `tkinter` varsa hafif GUI, yoksa (veya `--cli`) etkileşimli terminal. `core/` içindeki aynı modülleri kullanır (bu modüller Qt gerektirmez).

`packaging/` altında Linux satır sonlu (`LF`) betikler ve proje konumundan bağımsız (`%k`) çift tıklanabilir kısayollar bulunur:
- `Tek-Tikla-Baslat.desktop` → `tek_tikla_baslat.sh` (tüm izinleri verir, PyQt6 yoksa kurar, varsa atlar ve doğrudan uygulamayı açar).
- `Tek-Tikla-Lite.desktop` → `tek_tikla_lite.sh` (kurulum beklemeden doğrudan sıfır bağımlılıklı `lite.py` sürümünü açar).
- `Kurulum-Debian12.desktop` → `kurulum_debian.sh` (`python3-pyqt6`, `python3-tk` kurar ve `chmod +x` yapar).
- `XrayShield-VPN.desktop` → `run_debian12.sh` (PyQt6 varsa tam Fluent Dark `main.py`, yoksa `lite.py` açar).
- `Nihai-Kapat.desktop` → `nihaikapat.sh` (Xray/Python süreçlerini sonlandırır, GNOME/XFCE proxy'sini `'none'` yapar, `proxy_backup.json` dosyasını siler).

## 8. Test Durumu ve Bilinen Sınırlar (dürüst liste)
- **Doğrulanan platformlar:**
  - **Windows 11:** Birim testleri, VLESS/Reality/Trojan/TLS-Fragmentation yapılandırma üretimi ve PyInstaller `.exe` paketlemesi.
  - **Linux (Ubuntu 24.04 / Debian 12 ortamı):** `bash -n packaging/*.sh`, birim testleri ve `Xray-linux-64.zip` otomatik indirme akışı. Masaüstü `gsettings`/`xfconf-query` ve `.desktop` çift-tık açılışı ayrıca grafik masaüstlü bir Debian 12 makinede doğrulanmalıdır.
- **Hazır sunucu içermez:** Uygulama ilk açılışta boş sunucu listesiyle başlar; kullanıcı kendi `vless://`, `vmess://` veya `trojan://` linklerini `+ Panodan Yapıştır` (veya CLI `[a]`) üzerinden ekler.
- **Xray v26 notu:** TLS'siz VLESS profilleri v26'da desteklenmez; WebSocket taşıması ve `freedom.fragment` ileri sürümlerde yerini yeni taşıma/maskeleme seçeneklerine bırakabilir.
- **IP Whitelist sınırı:** Ağ yalnızca belirli IP'lere izin veriyorsa, istemci tarafı ayarları tek başına yeterli olmaz; ağa erişebilen uygun bir sunucu profili gerekir.
