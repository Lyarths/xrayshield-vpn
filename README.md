# XrayShield VPN

Windows ve Linux (Debian / Pardus, GNOME / XFCE) için Python ve PyQt6 ile yazılmış çapraz platform V2Ray / Xray masaüstü istemcisi.

Uygulama VPN protokolünü kendisi uygulamaz; resmi `XTLS/Xray-core` ikilisini alt süreç olarak çalıştırır, kullanıcı profillerinden `config.json` üretir ve yerel SOCKS5 / HTTP proxy ile işletim sistemi proxy ayarlarını yönetir. **Hazır sunucu içermez** — kullanıcı kendi `vless://`, `vmess://` veya `trojan://` linklerini ekleyerek kullanır.

---

## Özellikler

- **Otomatik Xray-core İndirme:** `bin/` klasöründe `xray` / `xray.exe` bulunmazsa resmi `XTLS/Xray-core` GitHub Releases üzerinden sisteme uygun sürümü indirip çıkarır.
- **VLESS, VMess ve Trojan Desteği:** Panodan tekli veya çoklu `vless://`, `vmess://` ve `trojan://` linklerini ayrıştırır (`tls`, `reality`, `ws`, `grpc`, `tcp`/`raw`, `httpupgrade`, `sni`, `host`, `path`, `fp`, `pbk`, `sid`, `flow`).
- **Bağlantı ve DPI Seçenekleri:**
  - Hızlı SNI ve port geçişi (`443`, `80`, `2087`, `2053`, `2083`, `2096`).
  - İsteğe bağlı TLS Fragmentation (`tlshello` parçalama).
  - DNS over HTTPS (DoH: `1.1.1.1` ve `8.8.8.8`).
  - Sistem saati 60 saniyeden fazla sapmışsa uyarı.
- **Otomatik Sistem Proxy ve Güvenli Temizlik:**
  - Yerel SOCKS5 (`127.0.0.1:10808`) ve HTTP (`127.0.0.1:10809`) portlarını açar.
  - Windows'ta Kayıt Defteri + WinINet yenileme; Linux'ta GNOME/Cinnamon (`gsettings`), XFCE (`xfconf-query`) ve terminal için `~/.config/xray-vpn-client/proxy.env` dosyası oluşturur.
  - Kapanışta (`atexit`, `SIGINT`/`SIGTERM`, `excepthook`) ve **PANIC** butonuyla proxy ayarlarını yedekten geri yükler.
- **Tanılama ve Canlı Takip:** Paralel TCP gecikme ölçümü, Xray Stats API üzerinden canlı hız/trafik göstergesi, dış IP kontrolü, canlı Xray log konsolu ve **Onar & En İyi Ayarı Bul** tanılama aracı.
- **Lite Sürüm (`lite.py`):** PyQt6 kurulu olmayan veya grafik ortamı bulunmayan sistemler için yalnızca Python standart kütüphanesiyle çalışan Tkinter arayüzü ve terminal (`--cli`) modu.

---

## Proje Yapısı

```text
xray-vpn-client/
├── main.py                  # PyQt6 ana uygulama giriş noktası
├── lite.py                  # Sıfır bağımlılık Tkinter / CLI sürümü
├── requirements.txt         # Python bağımlılıkları
├── core/
│   ├── constants.py         # Portlar, SNI/port ön ayarları, dosya yolları
│   ├── models.py            # ServerProfile veri modeli (JSON & URI dönüşümü)
│   ├── parser.py            # vless://, vmess:// ve trojan:// ayrıştırıcı
│   ├── config_generator.py  # Xray config.json üreticisi
│   ├── profile_store.py     # Kullanıcı profillerinin JSON kalıcılığı
│   ├── settings_store.py    # UI tercihlerinin kalıcılığı
│   ├── xray_downloader.py   # XTLS/Xray-core otomatik indirici
│   ├── xray_runner.py       # Xray-core alt süreç ve log yönetimi
│   ├── proxy_manager.py     # Windows / Linux sistem proxy yönetimi
│   ├── network_utils.py     # TCP ping, dış IP, saat sapması, sertifika parmak izi
│   ├── traffic_stats.py     # Xray Stats API hız ve trafik ölçümü
│   └── auto_repair.py       # Sistem sağlığı ve profil/ayar tarama aracı
├── ui/
│   ├── main_window.py       # Ana pencere
│   ├── widgets.py           # Bağlan butonu ve sunucu kartları
│   ├── workers.py           # Arka plan QThread işçileri
│   └── styles.py            # Karanlık tema QSS stilleri
├── packaging/               # Windows/Linux derleme ve Debian/Pardus kısayol betikleri
└── tests/
    └── test_core.py         # Birim testleri
```

Teknik ayrıntılar için [ARCHITECTURE.md](ARCHITECTURE.md) dosyasına bakabilirsiniz.

---

## Kurulum ve Çalıştırma

### Windows
```powershell
python -m venv .venv
.\.venv\Scripts\activate
pip install -r requirements.txt
python main.py
```

### Linux (Debian 12 / Pardus)
```bash
sudo apt update
sudo apt install -y python3 python3-pyqt6 python3-tk
chmod +x packaging/run_debian12.sh
./packaging/run_debian12.sh
```

Lite sürümü doğrudan çalıştırmak için:
```bash
python3 lite.py        # Tkinter arayüz (ekran yoksa otomatik CLI)
python3 lite.py --cli  # Doğrudan terminal modu
```

Linux terminalinde aktif proxy'yi kullanmak için:
```bash
source ~/.config/xray-vpn-client/proxy.env
```

---

## Kullanım

1. Uygulamayı başlatın (gerekirse Xray-core ilk açılışta otomatik indirilir).
2. Kendi `vless://`, `vmess://` veya `trojan://` bağlantınızı panoya kopyalayıp **+ Panodan Yapıştır** butonuna tıklayın (CLI modunda `a` komutu).
3. Listeden profili seçip **Bağlan** butonuna basın.

---

## Paketleme ve Test

```cmd
packaging\build_windows.bat
```

```bash
chmod +x packaging/build_linux.sh
./packaging/build_linux.sh
```

```bash
python -m unittest discover -s tests -v
```

---

## Lisans

Bu proje [MIT Lisansı](LICENSE) ile lisanslanmıştır.
