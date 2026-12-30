# Shindei labgotory — Windows ve macOS Taşınabilir Kurulum Kılavuzu

Bu klasör **Shindei labgotory (Shindei labgotory HPLC Simülatörü)** uygulamasının Windows ve macOS üzerinde — **hedef bilgisayarda Python kurulu olmasa bile** — çalışabilen taşınabilir kopyasıdır.

## 1. Windows'ta Çalıştırma
1. `Shindei_labgotory_Win_macOS.zip` dosyasını açın (**Sağ Tık → Tümünü Ayıkla**).
2. `Baslat_Windows.bat` dosyasına çift tıklayın.
3. Bilgisayarda Python 3.10+ kuruluysa onu kullanır; **Python kurulu değilse** ilk seferde `.runtime\` içine bağımsız Python 3.12 ve gerekli kütüphaneleri (`PySide6`, `pyqtgraph`, `numpy`) otomatik indirip açar *(ilk kurulum sonrası çevrimdışı çalışır)*.

## 2. macOS'ta Çalıştırma (Apple Silicon M1–M4 ve Intel — Python Gerektirmez)
1. `Shindei_labgotory_Win_macOS.zip` dosyasını Finder'da çift tıklayarak çıkarın.
2. Çıkan `Shindei_labgotory` klasöründeki **`Baslat_macOS.command`** dosyasına **ilk seferde Sağ Tık (Control + Tık) → Aç** yapın.
   - macOS Ventura/Sonoma/Sequoia uyarısında **"Aç"** deyin; "Aç" çıkmazsa **Sistem Ayarları → Gizlilik ve Güvenlik** altında **"Yine de Aç"** butonuna tıklayın.
   - Terminal üzerinden açmak isterseniz:
     ```bash
     cd /klasor/yolu/Shindei_labgotory
     xattr -dr com.apple.quarantine . 2>/dev/null || true
     ./Baslat_macOS.command
     ```
3. Mac'te Python yüklü olmasa bile ilk çalıştırmada Xcode/Homebrew gerektirmeden `.runtime/` + `.venv-mac/` içine bağımsız Python 3.12 (`arm64` veya `x86_64`) ve arayüz kütüphaneleri kurulup program otomatik açılır.
4. **Sunum / Hoca Bilgisayarı İpucu:** İlk açılışı internet olan bir yerde bir kez yapıp programı kapatırsanız `.runtime` ve `.venv-mac` klasörün içinde kalır; USB/klasör ile gittiğiniz interneti olmayan ortamda bile anında açılır.

## 3. İsteğe Bağlı: Tek Uygulama (`.exe` / `.app`) Derleme
Doğrudan tıklanabilir uygulama paketi üretmek için o işletim sisteminde:
- **Windows:** `build_tools\build_windows_exe.bat` → `dist\Shindei_labgotory\Shindei_labgotory.exe`
- **macOS:** `build_tools/build_macos_app.command` → `dist/Shindei labgotory.app`

## 4. İsteğe Bağlı Gelişmiş Bilimsel Paketler
Uygulama temel 3 paketle (`PySide6`, `pyqtgraph`, `numpy`) tam işlevli çalışır. İsterseniz gelişmiş backend hızlandırıcılarını ekleyebilirsiniz:
```bash
pip install scipy pybaselines molmass pyMCR pyteomics lmfit
```
