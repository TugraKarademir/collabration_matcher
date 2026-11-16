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


def giris(client, kad):
    client.login(username=kad, password="sifre12345")
    Profil.objects.get_or_create(kullanici=User.objects.get(username=kad))[0].onam_kaydet()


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
        giris(self.client, "hoca")
        r = self.client.post(reverse("ilan_yeni"), {
            "baslik": "Proje", "tur": "proje", "ozet": "x", "aranan_uzmanlik": "Jeoloji", "uzman_ozellikleri": "Saha deneyimi",
            "beklenen_katki": "y", "aranan_kisi_sayisi": 1, "calisma_yontemi": "karma",
            "yayinla": "1",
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
        giris(self.client, "diger")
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
        giris(self.client, "hoca")
        # icontains Türkçe 'İ' için veritabanına göre değişebilir; anahtar kelimeyle de eşleşsin
        Ilan.objects.filter(pk=ilan.pk).update(anahtar_kelimeler="istatistik")
        self.assertContains(self.client.get(reverse("panel")), "Önerilecek ilan")

    def test_kopyala_yeni_taslak(self):
        ilan = ilan_olustur(self.hoca)
        ilan.yayinla()
        ilan.kapat(Ilan.Durum.SURESI_DOLDU)
        giris(self.client, "hoca")
        self.client.post(reverse("ilan_kopyala", args=[ilan.pk]))
        self.assertEqual(Ilan.objects.filter(sahibi=self.hoca, durum=Ilan.Durum.TASLAK).count(), 1)


class OnamVeProfilTest(TestCase):
    def setUp(self):
        self.hoca = User.objects.create_user("hoca", "hoca@sinop.edu.tr", "sifre12345", first_name="Ayşe", last_name="Yılmaz")
        Profil.objects.create(kullanici=self.hoca, unvan="Doç. Dr.")

    def test_giristen_sonra_onam_penceresi_cikar(self):
        r = self.client.post(reverse("giris"), {"username": "hoca", "password": "sifre12345"})
        self.assertRedirects(r, reverse("panel"), fetch_redirect_response=False)
        r = self.client.get(reverse("panel"))
        self.assertContains(r, 'class="onam-arka"')
        self.assertContains(r, "Açık Rıza (Onam) Metni")

    def test_onam_olmadan_islem_yapilamaz(self):
        self.client.login(username="hoca", password="sifre12345")
        r = self.client.post(reverse("ilan_yeni"), {"baslik": "x"})
        self.assertRedirects(r, reverse("panel"), fetch_redirect_response=False)
        self.assertFalse(Ilan.objects.exists())

    def test_onam_onaylaninca_pencere_kapanir(self):
        self.client.login(username="hoca", password="sifre12345")
        self.client.post(reverse("onam"), {"next": "/panel/"})  # kutu işaretsiz
        self.assertFalse(Profil.objects.get(kullanici=self.hoca).onam_gecerli)
        r = self.client.post(reverse("onam"), {"onam": "on", "next": "/panel/"})
        self.assertRedirects(r, "/panel/")
        self.assertTrue(Profil.objects.get(kullanici=self.hoca).onam_gecerli)
        self.assertNotContains(self.client.get(reverse("panel")), 'class="onam-arka"')

    def test_hoca_unvan_ad_eposta_degistiremez(self):
        giris(self.client, "hoca")
        self.client.post(reverse("profil"), {
            "unvan": "Prof. Dr.", "first_name": "Sahte", "email": "sahte@x.com", "fakulte": "Fen", "bolum": "Kimya",
        })
        self.hoca.refresh_from_db()
        profil = Profil.objects.get(kullanici=self.hoca)
        self.assertEqual((profil.unvan, self.hoca.first_name, self.hoca.email), ("Doç. Dr.", "Ayşe", "hoca@sinop.edu.tr"))
        self.assertEqual(profil.fakulte, "Fen")

    def test_ilan_epostasi_kurumsal_adres(self):
        ilan = ilan_olustur(self.hoca, iletisim_eposta="baska@gmail.com")
        ilan.yayinla()
        self.assertEqual(ilan.iletisim_eposta, "hoca@sinop.edu.tr")

    def test_kartta_iletisim_ve_detay_dugmesi(self):
        ilan = ilan_olustur(self.hoca, uzman_ozellikleri="R ile ileri analiz")
        ilan.yayinla()
        r = self.client.get(reverse("aktif_ilanlar"))
        self.assertContains(r, "İletişime geç")
        self.assertContains(r, "Detayları gör")
        self.assertContains(r, "R ile ileri analiz")


class YonetimTest(TestCase):
    def setUp(self):
        self.admin = User.objects.create_superuser("yonetici", "y@sinop.edu.tr", "sifre12345")
        self.client.login(username="yonetici", password="sifre12345")

    def test_csv_ice_aktarma(self):
        from .ice_aktar import hocalari_ice_aktar
        csv_ = (
            "kullanici_adi;eposta;unvan;ad;soyad;fakulte;bolum\n"
            ";elif@sinop.edu.tr;Dr.;Elif;Deneme;Eğitim;BÖTE\n"
        )
        rapor = hocalari_ice_aktar(csv_.encode("utf-8-sig"))
        self.assertEqual(rapor["eklenen"], 1)
        u = User.objects.get(email="elif@sinop.edu.tr")
        self.assertEqual(u.username, "elif")
        self.assertFalse(u.has_usable_password())
        self.assertEqual(u.profil.unvan, "Dr.")
        # ikinci kez: güncellenir, çoğalmaz
        rapor = hocalari_ice_aktar(csv_.replace("Dr.;", "Doç. Dr.;").encode("cp1254"))
        self.assertEqual(rapor["guncellenen"], 1)
        self.assertEqual(User.objects.filter(email="elif@sinop.edu.tr").count(), 1)

    def test_yonetim_sayfalari_acilir(self):
        for url in ["/yonetim/", "/yonetim/auth/user/", "/yonetim/auth/user/ice-aktar/",
                    "/yonetim/auth/user/add/", "/yonetim/ilanlar/ilan/"]:
            self.assertEqual(self.client.get(url).status_code, 200, url)
