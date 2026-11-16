from datetime import timedelta

from django.contrib.auth.models import User
from django.core.management import call_command
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from .models import Ilan, Profil


def ilan_olustur(sahibi, **kw):
    veri = dict(
        sahibi=sahibi, baslik="Derin öğrenme ile tıbbi görüntü", tur=Ilan.Tur.MAKALE,
        ozet="Açıklama", aranan_uzmanlik="Radyoloji", beklenen_katki="Etiketleme",
        iletisim_eposta="hoca@sinop.edu.tr",
    )
    veri.update(kw)
    return Ilan.objects.create(**veri)


class IlanAkisiTest(TestCase):
    def setUp(self):
        self.hoca = User.objects.create_user("hoca", "hoca@sinop.edu.tr", "sifre12345", first_name="Ayşe", last_name="Yılmaz")
        Profil.objects.create(kullanici=self.hoca, unvan="Doç. Dr.", bolum="Bilgisayar Müh.", uzmanlik_alanlari="istatistik")
        self.diger = User.objects.create_user("diger", "d@sinop.edu.tr", "sifre12345")

    def test_taslak_herkese_acik_degil(self):
        ilan = ilan_olustur(self.hoca)
        self.assertEqual(self.client.get(ilan.get_absolute_url()).status_code, 404)
        self.assertNotContains(self.client.get(reverse("aktif_ilanlar")), ilan.baslik)

    def test_yayinla_aktif_sayfada_girissiz_gorunur(self):
        ilan = ilan_olustur(self.hoca)
        ilan.yayinla()
        self.assertEqual(ilan.sahip_ad, "Doç. Dr. Ayşe Yılmaz")
        r = self.client.get(reverse("aktif_ilanlar"))
        self.assertContains(r, ilan.baslik)
        self.assertContains(self.client.get(ilan.get_absolute_url()), "hoca@sinop.edu.tr")
        self.assertNotContains(self.client.get(reverse("arsiv")), ilan.baslik)

    def test_otuz_gun_sonra_arsive_duser(self):
        ilan = ilan_olustur(self.hoca)
        ilan.yayinla()
        Ilan.objects.filter(pk=ilan.pk).update(bitis_tarihi=timezone.now() - timedelta(minutes=1))
        # Zamanlanmış görev çalışmadan da aktif sayfadan düşer
        self.assertNotContains(self.client.get(reverse("aktif_ilanlar")), ilan.baslik)
        self.assertContains(self.client.get(reverse("arsiv")), ilan.baslik)
        call_command("ilanlari_sonlandir")
        ilan.refresh_from_db()
        self.assertEqual(ilan.durum, Ilan.Durum.SURESI_DOLDU)

    def test_bitis_tarihi_yayin_suresi_kadar(self):
        ilan = ilan_olustur(self.hoca)
        ilan.yayinla()
        self.assertEqual((ilan.bitis_tarihi - ilan.yayin_tarihi).days, 30)

    def test_panelden_yayinla_kaldir_uzman_bulundu(self):
        self.client.login(username="hoca", password="sifre12345")
        r = self.client.post(reverse("ilan_yeni"), {
            "baslik": "Proje", "tur": "proje", "ozet": "x", "aranan_uzmanlik": "Jeoloji",
            "beklenen_katki": "y", "aranan_kisi_sayisi": 1, "calisma_yontemi": "karma",
            "iletisim_eposta": "hoca@sinop.edu.tr", "yayinla": "1",
        })
        self.assertRedirects(r, reverse("panel"))
        ilan = Ilan.objects.get(baslik="Proje")
        self.assertEqual(ilan.durum, Ilan.Durum.YAYINDA)

        self.client.post(reverse("ilan_uzman_bulundu", args=[ilan.pk]), {"kapanis_notu": "Jeoloji bölümünden bir hocamızla anlaştık."})
        ilan.refresh_from_db()
        self.assertEqual(ilan.durum, Ilan.Durum.UZMAN_BULUNDU)
        self.assertContains(self.client.get(reverse("arsiv")), "Proje")

        ilan2 = ilan_olustur(self.hoca, baslik="Kaldırılacak")
        ilan2.yayinla()
        self.client.post(reverse("ilan_kaldir", args=[ilan2.pk]))
        ilan2.refresh_from_db()
        self.assertEqual(ilan2.durum, Ilan.Durum.KALDIRILDI)
        self.client.logout()
        self.assertNotContains(self.client.get(reverse("aktif_ilanlar")), "Kaldırılacak")
        self.assertNotContains(self.client.get(reverse("arsiv")), "Kaldırılacak")

    def test_baskasinin_ilanini_yonetemez(self):
        ilan = ilan_olustur(self.hoca)
        ilan.yayinla()
        self.client.login(username="diger", password="sifre12345")
        self.assertEqual(self.client.post(reverse("ilan_kaldir", args=[ilan.pk])).status_code, 404)
        self.assertEqual(self.client.get(reverse("ilan_duzenle", args=[ilan.pk])).status_code, 404)

    def test_panel_giris_ister(self):
        r = self.client.get(reverse("panel"))
        self.assertEqual(r.status_code, 302)
        self.assertIn(reverse("giris"), r["Location"])

    def test_arama_ve_filtre(self):
        a = ilan_olustur(self.hoca, baslik="Toprak analizi", aranan_uzmanlik="Kimya", tur="proje")
        b = ilan_olustur(self.hoca, baslik="Anket çalışması", aranan_uzmanlik="İstatistik", tur="makale")
        a.yayinla(); b.yayinla()
        r = self.client.get(reverse("aktif_ilanlar"), {"q": "kimya"})
        self.assertContains(r, "Toprak analizi")
        self.assertNotContains(r, "Anket çalışması")
        r = self.client.get(reverse("aktif_ilanlar"), {"tur": "makale"})
        self.assertContains(r, "Anket çalışması")
        self.assertNotContains(r, "Toprak analizi")

    def test_uzmanlik_onerisi(self):
        ilan = ilan_olustur(self.diger, baslik="Önerilecek ilan", aranan_uzmanlik="İstatistik ve veri")
        ilan.yayinla()
        self.client.login(username="hoca", password="sifre12345")
        # icontains Türkçe 'İ' için veritabanına göre değişebilir; anahtar kelimeyle de eşleşsin
        Ilan.objects.filter(pk=ilan.pk).update(anahtar_kelimeler="istatistik")
        self.assertContains(self.client.get(reverse("panel")), "Önerilecek ilan")

    def test_kopyala_yeni_taslak(self):
        ilan = ilan_olustur(self.hoca)
        ilan.yayinla()
        ilan.kapat(Ilan.Durum.SURESI_DOLDU)
        self.client.login(username="hoca", password="sifre12345")
        self.client.post(reverse("ilan_kopyala", args=[ilan.pk]))
        self.assertEqual(Ilan.objects.filter(sahibi=self.hoca, durum=Ilan.Durum.TASLAK).count(), 1)
