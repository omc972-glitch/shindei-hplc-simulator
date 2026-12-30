# Shindei labgotory / LCliving — Akademik HPLC Eğitim ve Simülasyon Ortamı

**Shindei labgotory** (`pampam` donanım ikizi, `kalinka` kolon repertuvarı, `anane` pik entegrasyon motoru ve `anane45` çok dalga boylu dekonvolüsyon modülü), ters-faz / HILIC sıvı kromatografisi fiziğini, dedektör simülasyonunu, arıza teşhisini (Troubleshooting Lab) ve AQbD metot geliştirmeyi öğreten **bağımsız, açık kaynaklı** bir Python / PySide6 masaüstü uygulamasıdır.

> **Yasal Uyarı / Independent Project Disclaimer:**
> Bu yazılım tamamen eğitim ve akademik simülasyon amacıyla sıfırdan geliştirilmiş bağımsız bir projedir. Herhangi bir ticari analitik cihaz üreticisiyle bağlantısı, sponsorluğu veya resmi ilişkisi yoktur; yalnızca standart kromatografi matematiği (LSS, Van 't Hoff, Darcy basınç düşümü, Van Deemter, EMG pik modeli, Ph. Eur. 2.2.46 SST) üzerine kuruludur ve üçüncü taraf telifli fotoğraf/kılavuz içermez.

## Öne Çıkan Özellikler
- **pampam Sanal Cihaz Kulesi:** Pompa (`uwu-P1` / `uwu-P2`), degasser (`uwu-Deg5`), oto-örnekleyici (`uwu-AS1` / `uwu-AS2`, 70 vial tepsisi), kolon fırını (`uwu-Ov1` / `uwu-Ov2`, `kalinka` C18 / C8 / Phenyl-Hexyl / PFPP / C18-AQ / HILIC), kontrolcü (`uwu-Ctl`), purge vanası, solvent/atık takibi ve canlı hidrolik animasyon.
- **Çoklu Dedektör Fiziği:** UV-Vis (`uwu-UV`), 2D/3D PDA (`uwu-PDA`), Floresans (`uwu-FL`), Kırılma İndisi (`uwu-RI`) ve Kütle Spektrometresi (`uwu-MS1` / `uwu-MS3`, `SCAN` / `SIM` / `MRM`).
- **anane & uwu-Classic Entegrasyon:** Rolling MAD gürültü, airPLS/SNIP/asLS taban çizgisi, Ph. Eur. 2.2.46 SST ($N$, $R_s$, $A_s$, $S/N$), manuel entegrasyon ve 21 CFR Part 11 SHA-256 elektronik imza.
- **İleri Analitik:** `anane45` MCR-ALS dekonvolüsyon, Pik Saflığı, ISTD / `1/x` / `1/x²` / kuadratik kalibrasyon, Çoklu Overlay & Blank çıkarma, 8 senaryolu Troubleshooting Laboratuvarı ve `%B × °C` AQbD çözünürlük haritası.

## Hızlı Çalıştırma (Windows & macOS)

### Geliştirici Kurulumu
```bash
python -m venv .venv
# Windows: .venv\Scripts\pip install -r requirements.txt
# macOS/Linux: .venv/bin/pip install -r requirements.txt
python launch_hplc_sim.py
```

### Taşınabilir Paket (Python Olmayan Bilgisayarlarda Otomatik Kurulum)
1. Taşınabilir paketi üretmek için:
   ```bash
   python scripts/package_portable.py
   ```
2. Çıkan `release/Shindei_labgotory/` klasöründe:
   - **Windows:** `Baslat_Windows.bat` dosyasına çift tıklayın.
   - **macOS (Apple Silicon & Intel):** `Baslat_macOS.command` dosyasına ilk seferde **Sağ Tık → Aç** yapın (Mac'te Python yüklü olmasa bile bağımsız Python 3.12 ve PySide6 otomatik kurulur).
3. GitHub Actions (`.github/workflows/build_release.yml`) üzerinden **Actions → Run workflow** tetikleyerek Windows `.exe` ve macOS `.app` derlemelerini de alabilirsiniz.

## Testleri Çalıştırma
```bash
python -m unittest discover -s tests -v
```

## Lisans ve Üçüncü Taraf Bileşenler
- Proje kaynak kodu **MIT Lisansı** ([`LICENSE`](LICENSE)) altındadır.
- Grafik arayüz bağımlılığı olan **PySide6 / Qt 6** **LGPLv3** lisanslıdır ([`LICENSES/LGPL-3.0.txt`](LICENSES/LGPL-3.0.txt)); diğer bağımlılık ve dağıtım bildirimleri için [`THIRD_PARTY_NOTICES.txt`](THIRD_PARTY_NOTICES.txt) dosyasına bakın.
