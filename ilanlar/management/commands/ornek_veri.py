"""Demo amaçlı örnek akademisyen ve ilanlar oluşturur:  python manage.py ornek_veri"""
from datetime import timedelta

from django.contrib.auth.models import User
from django.core.management.base import BaseCommand
from django.utils import timezone

from ilanlar.models import Ilan, Profil

HOCALAR = [
    ("aylmaz", "Ayşe", "Yılmaz", "Doç. Dr.", "Mühendislik ve Mimarlık Fakültesi", "Bilgisayar Mühendisliği"),
    ("mdemir", "Mehmet", "Demir", "Prof. Dr.", "Su Ürünleri Fakültesi", "Su Ürünleri Temel Bilimleri"),
    ("zkaya", "Zeynep", "Kaya", "Dr. Öğr. Üyesi", "Sağlık Bilimleri Fakültesi", "Hemşirelik"),
]

ILANLAR = [
    (0, "Derin öğrenme ile balık türlerinin görüntüden sınıflandırılması", "makale", "Su ürünleri / ihtiyoloji",
     "görüntü işleme, balık, sınıflandırma", "Tür tanımlama ve veri setinin etiketlenmesi", "SCI-E dergi", 0),
    (1, "Karadeniz kıyı ekosisteminde mikroplastik izleme", "proje", "Analitik kimya, spektroskopi",
     "mikroplastik, FTIR, deniz", "Numune analizi ve laboratuvar desteği", "TÜBİTAK 1001", 0),
    (2, "Yaşlı bireylerde dijital sağlık okuryazarlığı", "bildiri", "Biyoistatistik",
     "anket, ölçek geliştirme, istatistik", "Ölçek geçerlik-güvenirlik analizleri", "Ulusal Hemşirelik Kongresi", 0),
    (0, "Sinop turizm verileriyle talep tahmini", "proje", "Turizm işletmeciliği",
     "turizm, zaman serisi", "Sektör verisine erişim ve yorumlama", "BAP projesi", 0),
    (1, "Hamsi stoklarında iklim etkisi", "makale", "Meteoroloji / iklim modelleme",
     "iklim, hamsi, model", "İklim verisinin modellenmesi", "", 40),
    (2, "Hemşirelik öğrencilerinde simülasyon eğitimi", "kitap", "Eğitim teknolojileri",
     "simülasyon, eğitim", "Bir bölümün yazımı", "", -1),
]


class Command(BaseCommand):
    help = "Örnek kullanıcı ve ilanlar oluşturur (yalnızca demo/geliştirme için)."

    def handle(self, *args, **opts):
        kullanicilar = []
        for kad, ad, soyad, unvan, fak, bol in HOCALAR:
            u, yeni = User.objects.get_or_create(username=kad, defaults={
                "first_name": ad, "last_name": soyad, "email": f"{kad}@ornek.edu.tr"})
            if yeni:
                u.set_password("demo12345")
                u.save()
            Profil.objects.update_or_create(kullanici=u, defaults={"unvan": unvan, "fakulte": fak, "bolum": bol})
            kullanicilar.append(u)

        for i, baslik, tur, uzm, kel, katki, hedef, gecmis in ILANLAR:
            if Ilan.objects.filter(baslik=baslik).exists():
                continue
            ilan = Ilan.objects.create(
                sahibi=kullanicilar[i], baslik=baslik, tur=tur, aranan_uzmanlik=uzm, anahtar_kelimeler=kel,
                beklenen_katki=katki, hedef=hedef,
                uzman_ozellikleri=f"{uzm} alanında yayın veya proje deneyimi olan, analiz ve yazım süreçlerine katkı verebilecek bir öğretim üyesi.", iletisim_eposta=kullanicilar[i].email,
                ozet=f"{baslik} konulu çalışmamız için {uzm.lower()} alanında deneyimli bir araştırmacıyla birlikte çalışmak istiyoruz.",
            )
            ilan.yayinla()
            if gecmis > 0:  # süresi dolmuş ilan
                t = timezone.now() - timedelta(days=gecmis)
                Ilan.objects.filter(pk=ilan.pk).update(
                    yayin_tarihi=t, bitis_tarihi=t + timedelta(days=30),
                    durum=Ilan.Durum.SURESI_DOLDU, kapanis_tarihi=t + timedelta(days=30))
            elif gecmis < 0:  # uzman bulundu
                ilan.kapat(Ilan.Durum.UZMAN_BULUNDU, "Eğitim Fakültesi'nden bir hocamızla çalışmaya başladık.")
        yonetici, yeni = User.objects.get_or_create(username="yonetici", defaults={
            "email": "yonetici@ornek.edu.tr", "is_staff": True, "is_superuser": True})
        if yeni:
            yonetici.set_password("demo12345")
            yonetici.save()
        self.stdout.write(self.style.SUCCESS(
            "Örnek veriler hazır. Hocalar: aylmaz, mdemir, zkaya · Yönetici: yonetici · Demo şifre: demo12345"))
