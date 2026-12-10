import math
from datetime import timedelta

from django.conf import settings
from django.db import models
from django.db.models import Q
from django.urls import reverse
from django.utils import timezone


class Profil(models.Model):
    """Akademisyenin kurum içi bilgileri. LDAP/OIDC girişinde otomatik oluşturulur.
    Unvan, ad, soyad ve e-posta LDAP'tan gelir; hoca bunları değiştiremez
    (yalnızca yönetici, LDAP'ta olmayan hocalar için düzenleyebilir)."""

    class Kaynak(models.TextChoices):
        LDAP = "ldap", "Kurumsal dizin (LDAP)"
        MICROSOFT = "microsoft", "Microsoft Entra ID"
        ELLE = "elle", "Yönetici tarafından eklendi"
        DIS_KAYIT = "dis_kayit", "Kurum dışı (kendi kaydı)"

    kullanici = models.OneToOneField(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="profil"
    )
    unvan = models.CharField("Unvan", max_length=60, blank=True, help_text="Örn. Doç. Dr.")
    kaynak = models.CharField("Hesap kaynağı", max_length=20, choices=Kaynak.choices, default=Kaynak.ELLE)
    onam_tarihi = models.DateTimeField("Onam tarihi", null=True, blank=True)
    onam_surumu = models.PositiveSmallIntegerField("Onam metni sürümü", default=0)
    universite = models.CharField(
        "Üniversite", max_length=200, blank=True,
        help_text="Kurum içi hocalarda boş bırakılır (kurum adı kullanılır).",
    )
    fakulte = models.CharField("Fakülte / Enstitü / YO", max_length=150, blank=True)
    bolum = models.CharField("Bölüm / Anabilim Dalı", max_length=150, blank=True)
    program = models.CharField("Program / Bilim Dalı", max_length=150, blank=True)
    eposta_dogrulama_tarihi = models.DateTimeField("E-posta doğrulama tarihi", null=True, blank=True)
    yayin_onay_tarihi = models.DateTimeField(
        "Yayın yetkisi verilme tarihi", null=True, blank=True,
        help_text="Yalnızca DIS_KAYIT_YONETICI_ONAYI açıksa kurum dışı katılımcılar için gereklidir.",
    )
    telefon = models.CharField("Telefon", max_length=40, blank=True)
    uzmanlik_alanlari = models.TextField(
        "Uzmanlık alanlarım",
        blank=True,
        help_text="Virgülle ayırın. Bu alanlara uyan ilanlar panelinizde önerilir.",
    )
    orcid = models.CharField("ORCID", max_length=40, blank=True)
    akademik_profil_url = models.URLField(
        "Akademik profil bağlantısı", blank=True, help_text="YÖK Akademik, Google Scholar vb."
    )

    class Meta:
        verbose_name = "Profil"
        verbose_name_plural = "Profiller"

    def __str__(self):
        return self.tam_ad

    @property
    def tam_ad(self):
        ad = self.kullanici.get_full_name() or self.kullanici.username
        return f"{self.unvan} {ad}".strip()

    @property
    def dis_katilimci(self):
        """Kurum dışından kendi kaydını yapan akademisyen. Kimlik ve kurum bilgileri
        kayıtta girilir ve sonradan hoca tarafından değiştirilemez."""
        return self.kaynak == self.Kaynak.DIS_KAYIT

    @property
    def yayin_yetkisi_var(self):
        if not self.dis_katilimci:
            return True
        if not self.eposta_dogrulama_tarihi:
            return False
        return bool(self.yayin_onay_tarihi) or not settings.DIS_KAYIT_YONETICI_ONAYI

    @property
    def universite_adi(self):
        return self.universite or settings.KURUM_ADI

    @property
    def onam_gecerli(self):
        return bool(self.onam_tarihi) and self.onam_surumu >= settings.ONAM_SURUMU

    def onam_kaydet(self):
        self.onam_tarihi = timezone.now()
        self.onam_surumu = settings.ONAM_SURUMU
        self.save(update_fields=["onam_tarihi", "onam_surumu"])

    def uzmanlik_listesi(self):
        return [x.strip() for x in self.uzmanlik_alanlari.split(",") if x.strip()]


class IlanQuerySet(models.QuerySet):
    def aktif(self):
        """Herkese açık 'aktif ilanlar' sayfasında görünenler.
        Süre kontrolü sorguda da yapılır; zamanlanmış görev gecikse bile süresi
        dolan ilan aktif sayfada görünmez."""
        return self.filter(durum=Ilan.Durum.YAYINDA, bitis_tarihi__gt=timezone.now())

    def arsiv(self):
        """Süresi dolan ve uzman bulunan ilanlar."""
        durumlar = [Ilan.Durum.SURESI_DOLDU, Ilan.Durum.UZMAN_BULUNDU]
        if settings.ARSIVDE_KALDIRILANLARI_GOSTER:
            durumlar.append(Ilan.Durum.KALDIRILDI)
        return self.filter(
            Q(durum__in=durumlar)
            | Q(durum=Ilan.Durum.YAYINDA, bitis_tarihi__lte=timezone.now())
        )


class Ilan(models.Model):
    class Tur(models.TextChoices):
        MAKALE = "makale", "Makale"
        PROJE = "proje", "Proje"
        BILDIRI = "bildiri", "Bildiri"
        KITAP = "kitap", "Kitap / Kitap Bölümü"
        PATENT = "patent", "Patent / Faydalı Model"
        SANAYI = "sanayi", "Üniversite-Sanayi İşbirliği"
        ETKINLIK = "etkinlik", "Etkinlik / Çalıştay"
        DIGER = "diger", "Diğer"

    class Durum(models.TextChoices):
        TASLAK = "taslak", "Taslak"
        YAYINDA = "yayinda", "Yayında"
        UZMAN_BULUNDU = "uzman_bulundu", "Uzman bulundu"
        SURESI_DOLDU = "suresi_doldu", "Süresi doldu"
        KALDIRILDI = "kaldirildi", "Kaldırıldı"

    class Yontem(models.TextChoices):
        YUZYUZE = "yuzyuze", "Yüz yüze"
        UZAKTAN = "uzaktan", "Uzaktan"
        KARMA = "karma", "Karma"
        FARK_ETMEZ = "fark_etmez", "Fark etmez"

    sahibi = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="ilanlar"
    )
    baslik = models.CharField("Çalışmanın başlığı", max_length=200)
    tur = models.CharField("Çalışma türü", max_length=20, choices=Tur.choices)
    ozet = models.TextField(
        "Çalışmanın kısa açıklaması",
        max_length=1500,
        help_text="Çalışmanın konusu ve amacı (en fazla 1500 karakter). Gizli bilgi paylaşmayın; ilan herkese açık yayınlanır.",
    )
    aranan_uzmanlik = models.CharField(
        "Aranan uzmanlık alanı", max_length=250, help_text="Kısa başlık. Örn. Biyoistatistik, Makine öğrenmesi"
    )
    uzman_ozellikleri = models.TextField(
        "Aranan uzmanın özellikleri",
        max_length=1500,
        default="",
        help_text="Örn. SPSS/R ile ileri analiz deneyimi, alanında SCI yayını, saha çalışmasına katılabilecek, İngilizce yazım.",
    )
    anahtar_kelimeler = models.CharField(
        "Anahtar kelimeler", max_length=250, blank=True, help_text="Virgülle ayırın."
    )
    beklenen_katki = models.TextField(
        "Uzmandan beklenen katkı", help_text="Örn. veri analizi, saha çalışması, yazım desteği"
    )
    aranan_kisi_sayisi = models.PositiveSmallIntegerField("Aranan kişi sayısı", default=1)
    hedef = models.CharField(
        "Hedef dergi / çağrı / kongre",
        max_length=200,
        blank=True,
        help_text="Örn. TÜBİTAK 1001, SSCI dergi, ulusal kongre",
    )
    hedef_tarih = models.DateField(
        "Hedef tarih", null=True, blank=True, help_text="Başvuru / gönderim son tarihi (varsa)"
    )
    calisma_yontemi = models.CharField(
        "Çalışma şekli", max_length=20, choices=Yontem.choices, default=Yontem.FARK_ETMEZ
    )
    kurum_disi_kabul = models.BooleanField(
        "Kurum dışından araştırmacılar da başvurabilir", default=True
    )

    # İletişim (ilan anındaki bilgiler saklanır)
    iletisim_eposta = models.EmailField("İletişim e-postası")
    iletisim_telefon = models.CharField("İletişim telefonu", max_length=40, blank=True)
    telefon_goster = models.BooleanField("Telefonum ilanda görünsün", default=False)
    sahip_ad = models.CharField(max_length=200, editable=False, blank=True)
    sahip_fakulte = models.CharField(max_length=150, editable=False, blank=True)
    sahip_bolum = models.CharField(max_length=150, editable=False, blank=True)
    sahip_universite = models.CharField(max_length=200, editable=False, blank=True)
    sahip_program = models.CharField(max_length=150, editable=False, blank=True)

    durum = models.CharField(max_length=20, choices=Durum.choices, default=Durum.TASLAK, db_index=True)
    olusturma_tarihi = models.DateTimeField(auto_now_add=True)
    guncelleme_tarihi = models.DateTimeField(auto_now=True)
    yayin_tarihi = models.DateTimeField(null=True, blank=True)
    bitis_tarihi = models.DateTimeField(null=True, blank=True, db_index=True)
    kapanis_tarihi = models.DateTimeField(null=True, blank=True)
    kapanis_notu = models.CharField(
        "Kapanış notu", max_length=300, blank=True,
        help_text="Örn. Biyoistatistik alanından bir öğretim üyesi ile çalışmaya başlandı.",
    )
    goruntulenme = models.PositiveIntegerField(default=0)

    objects = IlanQuerySet.as_manager()

    class Meta:
        verbose_name = "İlan"
        verbose_name_plural = "İlanlar"
        ordering = ["-yayin_tarihi", "-olusturma_tarihi"]
        indexes = [models.Index(fields=["durum", "bitis_tarihi"])]

    def __str__(self):
        return self.baslik

    def get_absolute_url(self):
        return reverse("ilan_detay", args=[self.pk])

    # --- Durum geçişleri ---
    def sahip_bilgisini_guncelle(self):
        profil = getattr(self.sahibi, "profil", None)
        self.sahip_ad = profil.tam_ad if profil else (self.sahibi.get_full_name() or self.sahibi.username)
        self.sahip_fakulte = profil.fakulte if profil else ""
        self.sahip_bolum = profil.bolum if profil else ""
        self.sahip_universite = profil.universite_adi if profil else settings.KURUM_ADI
        self.sahip_program = profil.program if profil else ""
        if self.sahibi.email:  # iletişim e-postası her zaman kayıtlı adres (LDAP / doğrulanmış e-posta)
            self.iletisim_eposta = self.sahibi.email
        if profil and profil.dis_katilimci:
            # Kurum dışı katılımcı: kayıtta verilen telefon ilanda sabit olarak yer alır
            self.iletisim_telefon = profil.telefon
            self.telefon_goster = True

    def yayinla(self):
        simdi = timezone.now()
        self.sahip_bilgisini_guncelle()
        self.durum = self.Durum.YAYINDA
        self.yayin_tarihi = simdi
        self.bitis_tarihi = simdi + timedelta(days=settings.ILAN_YAYIN_SURESI_GUN)
        self.kapanis_tarihi = None
        self.save()

    def kapat(self, durum, not_=""):
        self.durum = durum
        self.kapanis_tarihi = timezone.now()
        if not_:
            self.kapanis_notu = not_
        self.save()

    # --- Yardımcılar ---
    @property
    def gercek_durum(self):
        if self.durum == self.Durum.YAYINDA and self.bitis_tarihi and self.bitis_tarihi <= timezone.now():
            return self.Durum.SURESI_DOLDU
        return self.durum

    @property
    def gercek_durum_etiketi(self):
        return self.Durum(self.gercek_durum).label

    @property
    def aktif_mi(self):
        return self.gercek_durum == self.Durum.YAYINDA

    @property
    def kalan_gun(self):
        if not self.aktif_mi:
            return 0
        saniye = (self.bitis_tarihi - timezone.now()).total_seconds()
        return max(math.ceil(saniye / 86400), 0)

    @property
    def herkese_acik_mi(self):
        return self.gercek_durum != self.Durum.TASLAK and (
            self.gercek_durum != self.Durum.KALDIRILDI or settings.ARSIVDE_KALDIRILANLARI_GOSTER
        )

    def anahtar_kelime_listesi(self):
        return [x.strip() for x in self.anahtar_kelimeler.split(",") if x.strip()]


class GuvenlikKaydi(models.Model):
    """Güvenlik/denetim günlüğü: kayıt, doğrulama, giriş ve yayın olayları.
    Hız sınırlaması (aynı IP'den çok sayıda deneme) da bu kayıtlar üzerinden yapılır;
    böylece birden fazla Gunicorn işçisinde de doğru çalışır."""

    class Olay(models.TextChoices):
        KAYIT = "kayit", "Kurum dışı kayıt"
        KAYIT_REDDI = "kayit_reddi", "Kayıt reddedildi"
        DOGRULAMA = "dogrulama", "E-posta doğrulandı"
        DOGRULAMA_HATA = "dogrulama_hata", "Geçersiz doğrulama bağlantısı"
        DOGRULAMA_TEKRAR = "dogrulama_tekrar", "Doğrulama e-postası yeniden istendi"
        SIFRE_ISTEK = "sifre_istek", "Şifre sıfırlama istendi"
        SIFRE_SIFIRLANDI = "sifre_sifirlandi", "Şifre sıfırlandı"
        SIFRE_HATA = "sifre_hata", "Geçersiz şifre sıfırlama bağlantısı"
        GIRIS = "giris", "Başarılı giriş"
        GIRIS_HATA = "giris_hata", "Başarısız giriş"
        YAYIN = "yayin", "İlan yayınlandı (kurum dışı)"
        DUZENLEME = "duzenleme", "Yayındaki ilan düzenlendi (kurum dışı)"

    olay = models.CharField(max_length=30, choices=Olay.choices, db_index=True)
    tarih = models.DateTimeField(auto_now_add=True, db_index=True)
    ip = models.GenericIPAddressField("IP adresi", null=True, blank=True)
    eposta = models.CharField("E-posta / kullanıcı adı", max_length=254, blank=True, db_index=True)
    kullanici = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+"
    )
    aciklama = models.CharField(max_length=300, blank=True)

    class Meta:
        verbose_name = "Güvenlik kaydı"
        verbose_name_plural = "Güvenlik kayıtları"
        ordering = ["-tarih"]

    def __str__(self):
        return f"{self.get_olay_display()} · {self.eposta}"
