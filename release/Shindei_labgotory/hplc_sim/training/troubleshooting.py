"""Shindei LC Troubleshooting Eğitim Laboratuvarı: 8 kör tanı senaryosu ve puanlama."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Callable

from hplc_sim.physics.faults import FaultConfig


@dataclass(frozen=True)
class TroubleshootingScenario:
    """Kullanıcıya semptom gösterip kök neden ve fiziksel çözüm seçtiren kör vaka."""

    scenario_id: str
    title: str
    difficulty: str
    symptom_brief: str
    hint: str
    expected_root_cause: str
    expected_fix_key: str
    explanation: str
    fault_factory: Callable[[], FaultConfig]
    diagnosis_options: tuple[str, ...]
    fix_options: tuple[tuple[str, str], ...]


TROUBLESHOOTING_SCENARIOS: tuple[TroubleshootingScenario, ...] = (
    TroubleshootingScenario(
        scenario_id="ts_01_air_bubble",
        title="Senaryo 1 — Dalgalı Basınç ve Kararsız t_R",
        difficulty="Temel",
        symptom_brief=(
            "Pompa basıncı 2–4 bar aralığında ritmik dalgalanma gösteriyor, taban çizgisinde "
            "periyodik testere dişi gürültü var ve alıkonma zamanları tekrarlarda %3 kayıyor."
        ),
        hint="Pompa kafası (pump head) içinde sıkışabilir bir gaz kabarcığı basınç kararlılığını bozar.",
        expected_root_cause="Pompa kafasında hava kabarcığı (Degasser / Purge yetersiz)",
        expected_fix_key="purge_and_degas",
        explanation=(
            "Hava kabarcığı pompa strokunda sıkışıp genleşerek basınç dalgalanmasına (ripple) ve "
            "akış hızında anlık düşüşlere yol açar; Purge vanası açılıp 3-5 mL/dk purge yapılarak giderilir."
        ),
        fault_factory=lambda: FaultConfig(pump_air_bubble=0.65),
        diagnosis_options=(
            "Pompa kafasında hava kabarcığı (Degasser / Purge yetersiz)",
            "Kolon frit tıkanması (Aşırı geri basınç)",
            "UV lambası ömrünü tamamlamış",
            "Enjeksiyon iğnesi tıkalı (Numune gelmiyor)",
        ),
        fix_options=(
            ("purge_and_degas", "Purge vanasını aç + Yüksek akışla degaz / purge yap"),
            ("replace_frit", "Kolon giriş fritini temizle / ters yıka"),
            ("replace_lamp", "D2 lambasını değiştir ve yeniden başlat"),
            ("clean_needle", "Autosampler iğnesini ultrasonik banyoda temizle"),
        ),
    ),
    TroubleshootingScenario(
        scenario_id="ts_02_check_valve",
        title="Senaryo 2 — Strok Başına Basınç Düşüşü",
        difficulty="Orta",
        symptom_brief=(
            "Akış sabitlenmiyor, her piston çevriminde basınç sıfıra doğru keskin düşüşler yaşıyor "
            "ve t_R değerleri beklenenden uzun çıkıyor."
        ),
        hint="Solventin pompa odacığından geri kaçmasını engelleyen tek yönlü valfe odaklanın.",
        expected_root_cause="Kirli veya yapışmış çekvalf (Check Valve)",
        expected_fix_key="clean_check_valve",
        explanation=(
            "Tampon tuz kristalleri veya partiküller çekvalf yakut topunu yuvasına oturamaz hale getirir; "
            "çekvalfi izopropanol/su içinde ultrasonik temizlemek veya değiştirmek akışı düzeltir."
        ),
        fault_factory=lambda: FaultConfig(check_valve_fouled=0.70),
        diagnosis_options=(
            "Kirli veya yapışmış çekvalf (Check Valve)",
            "Yanlış mobil faz pH'ı",
            "Önceki koşudan geç gelen pik (Carryover)",
            "Fırın kapısı açık kalmış",
        ),
        fix_options=(
            ("clean_check_valve", "Giriş/çıkış çekvalfini IPA'da ultrasonik temizle / değiştir"),
            ("adjust_ph", "Mobil faz tampon pH'ını yeniden ayarla"),
            ("extend_wash", "Yüksek %B yıkama basamağını uzat"),
            ("close_oven", "Kolon fırını kapısını kapat ve ısıyı dengele"),
        ),
    ),
    TroubleshootingScenario(
        scenario_id="ts_03_frit_clog",
        title="Senaryo 3 — Yüksek Basınç ve Bölünmüş (Split) Pikler",
        difficulty="Orta",
        symptom_brief=(
            "Sistem basıncı normalin +8 MPa üzerine çıktı ve tüm analit pikleri çift tepeli (split peak) "
            "görünmeye başladı."
        ),
        hint="Partikül filtrasyonu yapılmamış örnekler kolon girişinde kanallaşma (channeling) yapar.",
        expected_root_cause="Kolon giriş friti tıkanması / Kanallaşma",
        expected_fix_key="replace_frit",
        explanation=(
            "Tıkalı giriş friti akışı tek bir eksende dağıtmak yerine iki ayrı kanal oluşturur ve her analit "
            "iki yarı pik (split) olarak elüe olur. Guard kolon / frit değişimi veya ters yıkama gerekir."
        ),
        fault_factory=lambda: FaultConfig(frit_or_column_clog=0.60),
        diagnosis_options=(
            "Kolon giriş friti tıkanması / Kanallaşma",
            "Enjektör sonrası kaçak (Post-injector leak)",
            "Purge vanası açık unutulmuş",
            "Yetersiz kolon dengeleme süresi",
        ),
        fix_options=(
            ("replace_frit", "Guard kolonu / giriş fritini değiştir ve kolonu koru"),
            ("tighten_fitting", "Enjektör sonrası PEEK/çelik rakoru sık"),
            ("close_purge", "Purge vanasını sıkıca kapat"),
            ("equilibrate", "Başlangıç %B oranında 10 kolon hacmi dengele"),
        ),
    ),
    TroubleshootingScenario(
        scenario_id="ts_04_pre_leak",
        title="Senaryo 4 — Düşük Basınç ama Normal Pik Alanı, Uzun t_R",
        difficulty="Orta",
        symptom_brief=(
            "Basınç belirgin şekilde düşük, piklerin t_R değerleri uzamış ancak enjeksiyon sonrası pik alanı "
            "neredeyse aynı kalmış."
        ),
        hint="Kaçak, enjektörden önce mi sonra mı olursa enjeksiyon kütlesi korunur?",
        expected_root_cause="Ön-kolon (Pre-column) pompa hattında sızıntı",
        expected_fix_key="tighten_pre_fitting",
        explanation=(
            "Kaçak enjektör ile pompa arasındaysa örneğin tamamı kolona ulaşır (alan korunur), ancak kolondaki "
            "hacimsel akış düştüğü için alıkonma süreleri uzar ve basınç düşer."
        ),
        fault_factory=lambda: FaultConfig(pre_column_leak_frac=0.35),
        diagnosis_options=(
            "Ön-kolon (Pre-column) pompa hattında sızıntı",
            "Enjektör sonrası (Post-injector) sızıntı",
            "Kolon boşluğu / Yanlış pH",
            "Tıkalı autosampler iğnesi",
        ),
        fix_options=(
            ("tighten_pre_fitting", "Pompa-enjektör hattı rakor ve contalarını sık / değiştir"),
            ("tighten_post_fitting", "Enjektör-kolon rakorunu yeniden montajla"),
            ("replace_column", "Kolonu değiştir ve pH'ı kontrol et"),
            ("clean_needle", "Enjeksiyon iğnesini temizle"),
        ),
    ),
    TroubleshootingScenario(
        scenario_id="ts_05_post_leak",
        title="Senaryo 5 — Normal t_R ve Basınçta Ciddi Pik Alanı Kaybı",
        difficulty="Temel",
        symptom_brief=(
            "Pik alıkonma zamanları neredeyse sabit fakat tüm kalibrasyon ve numune piklerinin alanı "
            "%40 daha küçük çıkıyor."
        ),
        hint="Kolon girişindeki sızıntı örnek kütlesinin bir kısmını atığa kaçırır.",
        expected_root_cause="Enjektör-kolon bağlantısında sızıntı (Post-injector leak)",
        expected_fix_key="tighten_post_fitting",
        explanation=(
            "Enjeksiyon valfi ile kolon girişi arasında kaçak varsa örneğin bir kısmı sızar (pik alanı düşer), "
            "kolon akışı ciddi oranda değişmediği için t_R yakın kalabilir."
        ),
        fault_factory=lambda: FaultConfig(post_injector_leak_frac=0.40),
        diagnosis_options=(
            "Enjektör-kolon bağlantısında sızıntı (Post-injector leak)",
            "Ön-kolon sızıntısı",
            "Hava kabarcığı",
            "Eskimiş UV lambası",
        ),
        fix_options=(
            ("tighten_post_fitting", "Kolon giriş rakorunu/ferrule'ünü sık veya değiştir"),
            ("tighten_pre_fitting", "Pompa çıkış hattını kontrol et"),
            ("purge_and_degas", "Hattı purge et"),
            ("replace_lamp", "UV lambasını değiştir"),
        ),
    ),
    TroubleshootingScenario(
        scenario_id="ts_06_void_ph",
        title="Senaryo 6 — Şiddetli Kuyruklanma (Tailing A_s > 2.5) ve Düşük N",
        difficulty="İleri",
        symptom_brief=(
            "Özellikle bazik/iyonize bileşik pikleri keskinliğini yitirdi, plaka sayısı (N) yarıya düştü "
            "ve asimetri faktörü A_s > 2.5 oldu."
        ),
        hint="Silanol etkileşimleri veya kolon yatağı çökmesi pik simetrisini doğrudan bozar.",
        expected_root_cause="Kolon yatağı boşluğu (Void) veya yanlış mobil faz pH'ı",
        expected_fix_key="adjust_ph_or_column",
        explanation=(
            "Yanlış pH'ta ikincil silanol etkileşimleri artar veya kolon girişinde oluşan fiziksel boşluk "
            "yayvanlaşmaya yol açar. Tampon pH'ı optimize edilmeli veya kolon yenilenmelidir."
        ),
        fault_factory=lambda: FaultConfig(column_void_or_wrong_pH=0.75),
        diagnosis_options=(
            "Kolon yatağı boşluğu (Void) veya yanlış mobil faz pH'ı",
            "Kirli çekvalf",
            "Geç gelen carryover pik",
            "Purge vanası açık",
        ),
        fix_options=(
            ("adjust_ph_or_column", "Tampon pH'ını doğrula; düzelmezse kolonu değiştir"),
            ("clean_check_valve", "Çekvalfi temizle"),
            ("extend_wash", "Metot sonuna yüksek %B yıkama ekle"),
            ("close_purge", "Purge vanasını kapat"),
        ),
    ),
    TroubleshootingScenario(
        scenario_id="ts_07_equilibration",
        title="Senaryo 7 — Erken Koşularda Sürüklenen Taban ve Kayan Erken Pikler",
        difficulty="Orta",
        symptom_brief=(
            "Gradient koşu sonunda taban çizgisi hızla yükselip başlangıçta aşağı sürükleniyor; "
            "ilk 2 dakikadaki piklerin t_R değeri erken çıkıyor."
        ),
        hint="Gradient sonrası kolona eski başlangıç bileşimine dönmek için yeterli süre verilmediğinde oluşur.",
        expected_root_cause="Yetersiz kolon dengeleme (Equilibration) süresi",
        expected_fix_key="equilibrate_column",
        explanation=(
            "Gradient bitiminde kolon içi hâlâ yüksek %B içeriyorsa sonraki enjeksiyonun erken pikleri "
            "hızlı elüe olur ve taban sürüklenir. En az 5-10 kolon hacmi başlangıç %B ile dengelenmelidir."
        ),
        fault_factory=lambda: FaultConfig(insufficient_equilibration=0.70),
        diagnosis_options=(
            "Yetersiz kolon dengeleme (Equilibration) süresi",
            "Tıkalı enjeksiyon iğnesi",
            "Eskimiş lamba / Karışmayan çözücüler",
            "Frit tıkanması",
        ),
        fix_options=(
            ("equilibrate_column", "Post-run dengeleme süresini en az 5-10 kolon hacmine çıkar"),
            ("clean_needle", "İğne yıkama süresini artır"),
            ("replace_lamp", "Lambayı değiştir ve uyumlu çözücü hazırla"),
            ("replace_frit", "Kolon fritini değiştir"),
        ),
    ),
    TroubleshootingScenario(
        scenario_id="ts_08_carryover_or_lamp",
        title="Senaryo 8 — Boş (Blank) Koşuda Hayalet Pik (Ghost Peak)",
        difficulty="Temel",
        symptom_brief=(
            "Standart veya yüksek konsantrasyonlu numune sonrası çekilen Blank enjeksiyonunda "
            "beklenmedik keskin/yayvan bir hayalet pik görülüyor."
        ),
        hint="Bir önceki enjeksiyondan kolonda veya enjektörde kalan geç elüe bileşeni düşünün.",
        expected_root_cause="Geç elüe olan kalıntı (Carryover / Ghost Peak)",
        expected_fix_key="extend_wash_and_rinse",
        explanation=(
            "Yüksek logP'li bileşikler zayıf gradient sonunda tamamen yıkanamazsa bir sonraki blank "
            "koşusunda ortaya çıkar; %95 B yıkama basamağı ve güçlü iğne yıkama çözeltisi gerekir."
        ),
        fault_factory=lambda: FaultConfig(late_eluting_carryover=True),
        diagnosis_options=(
            "Geç elüe olan kalıntı (Carryover / Ghost Peak)",
            "Pompa hava kabarcığı",
            "Ön-kolon kaçağı",
            "Kolon void oluşumu",
        ),
        fix_options=(
            ("extend_wash_and_rinse", "Gradient sonuna %95 B yıkama ekle + dış iğne yıkaması uygula"),
            ("purge_and_degas", "Pompayı purge et"),
            ("tighten_pre_fitting", "Ön-kolon rakorunu sık"),
            ("replace_column", "Yeni kolon tak"),
        ),
    ),
)


@dataclass(frozen=True)
class DiagnosisEvaluation:
    """Kullanıcı teşhis & müdahale değerlendirme sonucu."""

    scenario_id: str
    diagnosis_correct: bool
    fix_correct: bool
    score_pct: int
    feedback: str


def evaluate_troubleshooting(
    scenario: TroubleshootingScenario,
    chosen_diagnosis: str,
    chosen_fix_key: str,
) -> DiagnosisEvaluation:
    """Seçilen kök neden ve düzeltici aksiyonu puanlar (0 / 50 / 100)."""
    diag_ok = chosen_diagnosis.strip() == scenario.expected_root_cause
    fix_ok = chosen_fix_key.strip() == scenario.expected_fix_key
    score = (50 if diag_ok else 0) + (50 if fix_ok else 0)
    if diag_ok and fix_ok:
        prefix = "Tam İsabet (100/100): Kök neden ve fiziksel çözüm doğru."
    elif diag_ok or fix_ok:
        prefix = f"Kısmi Doğru ({score}/100): Bir adım doğru, diğerini gözden geçirin."
    else:
        prefix = "Yanlış Tanı (0/100): Semptomları basınç, t_R ve taban çizgisi birlikte değerlendirin."

    return DiagnosisEvaluation(
        scenario_id=scenario.scenario_id,
        diagnosis_correct=diag_ok,
        fix_correct=fix_ok,
        score_pct=score,
        feedback=f"{prefix}\n\nAçıklama: {scenario.explanation}",
    )
