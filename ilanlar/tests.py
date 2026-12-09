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


# ---------------- Kurum dışı katılımcı kaydı ----------------

import re
from datetime import timedelta as _td

from django.core import mail
from django.test import override_settings

from . import guvenlik
from .models import GuvenlikKaydi

SIFRE = "GucluSifre!2026x"


def kayit_verisi(**kw):
    veri = dict(
        unvan="Doç. Dr.", ad="Mehmet", soyad="Kaya", eposta="mkaya@ankara.edu.tr", telefon="0532 123 45 67",
        universite="Ankara Üniversitesi", fakulte="Fen Fakültesi", bolum="İstatistik", program="Uygulamalı İstatistik",
        sifre1=SIFRE, sifre2=SIFRE, beyan="on", onam="on", web_sitesi="",
    )
    veri.update(kw)
    return veri


def dogrulama_yolu(eposta_govdesi):
    return re.search(r"https?://[^/]+(/kayit/dogrula/[^\s]+/)", eposta_govdesi).group(1)


@override_settings(KURUM_EPOSTA_ALANI="sinop.edu.tr", DIS_KAYIT_BILDIRIM_EPOSTA=["ardek@sinop.edu.tr"],
                   DIS_KAYIT_YONETICI_ONAYI=False)
class DisKayitTest(TestCase):
    def kayit_ol(self, **kw):
        return self.client.post(reverse("kayit"), kayit_verisi(**kw))

    def dogrula(self):
        yol = dogrulama_yolu(mail.outbox[0].body)
        self.assertEqual(self.client.get(yol).status_code, 200)  # yalnızca onay düğmesi
        return self.client.post(yol)

    def test_edu_tr_kurali(self):
        self.assertTrue(guvenlik.edu_tr_mi("a@ankara.edu.tr"))
        self.assertTrue(guvenlik.edu_tr_mi("a@fen.ankara.edu.tr"))
        for kotu in ["a@gmail.com", "a@edu.tr", "a@ankaraedu.tr", "a@ankara.edu.tr.evil.com", "a@ankara.edu", "ankara.edu.tr"]:
            self.assertFalse(guvenlik.edu_tr_mi(kotu), kotu)

    def test_giris_sayfasinda_kayit_bolumu(self):
        r = self.client.get(reverse("giris"))
        self.assertContains(r, "dışından katılımcılar için kayıt")
        self.assertContains(r, reverse("kayit"))

    def test_edu_tr_olmayan_reddedilir(self):
        r = self.kayit_ol(eposta="mkaya@gmail.com")
        self.assertContains(r, ".edu.tr uzantılı")
        self.assertFalse(User.objects.filter(email="mkaya@gmail.com").exists())

    def test_kendi_kurumumuz_ve_ogrenci_reddedilir(self):
        self.assertContains(self.kayit_ol(eposta="hoca@sinop.edu.tr"), "kurumsal kullanıcı adı")
        self.assertContains(self.kayit_ol(eposta="ali@ogr.ankara.edu.tr"), "Öğrenci")
        self.assertEqual(User.objects.count(), 0)

    def test_zorunlu_alanlar(self):
        for alan in ["ad", "soyad", "telefon", "universite", "bolum", "program", "unvan", "beyan", "onam"]:
            r = self.kayit_ol(**{alan: ""})
            self.assertEqual(r.status_code, 200, alan)
        self.assertContains(self.kayit_ol(telefon="12"), "telefon")
        self.assertEqual(User.objects.count(), 0)

    def test_zayif_sifre_ve_bal_kupu(self):
        self.kayit_ol(sifre1="12345678", sifre2="12345678")
        self.kayit_ol(web_sitesi="http://spam")
        self.assertEqual(User.objects.count(), 0)

    def test_kayit_dogrulama_ve_bildirim(self):
        r = self.kayit_ol()
        self.assertRedirects(r, reverse("kayit_tamam"))
        u = User.objects.get(email="mkaya@ankara.edu.tr")
        self.assertFalse(u.is_active)
        self.assertTrue(u.profil.dis_katilimci)
        self.assertTrue(u.profil.onam_gecerli)
        # 1) hocaya doğrulama, 2) ARDEK'e bildirim
        self.assertEqual(len(mail.outbox), 2)
        self.assertEqual(mail.outbox[0].to, ["mkaya@ankara.edu.tr"])
        self.assertEqual(mail.outbox[1].to, ["ardek@sinop.edu.tr"])
        self.assertIn("Ankara Üniversitesi", mail.outbox[1].body)
        # Doğrulamadan giriş yapılamaz; şifre doğruysa uyarı görünür
        r = self.client.post(reverse("giris"), {"username": "mkaya@ankara.edu.tr", "password": SIFRE})
        self.assertContains(r, "henüz doğrulanmadı")
        self.assertFalse(self.client.login(username="mkaya@ankara.edu.tr", password=SIFRE))
        # Doğrula
        yol = dogrulama_yolu(mail.outbox[0].body)
        self.assertRedirects(self.dogrula(), reverse("giris"))
        u.refresh_from_db()
        self.assertTrue(u.is_active)
        self.assertIsNotNone(u.profil.eposta_dogrulama_tarihi)
        self.assertTrue(GuvenlikKaydi.objects.filter(olay="dogrulama", eposta=u.email).exists())
        # Büyük harfle yazılan e-posta ile de giriş yapılabilir
        r = self.client.post(reverse("giris"), {"username": "MKaya@Ankara.edu.tr", "password": SIFRE})
        self.assertRedirects(r, reverse("panel"), fetch_redirect_response=False)
        # Bağlantı tek kullanımlık
        self.client.logout()
        self.client.post(yol)
        self.assertTrue(User.objects.get(pk=u.pk).is_active)

    def test_sahte_dogrulama_baglantisi(self):
        self.kayit_ol()
        u = User.objects.get(email="mkaya@ankara.edu.tr")
        from django.utils.encoding import force_bytes
        from django.utils.http import urlsafe_base64_encode
        r = self.client.post(reverse("kayit_dogrula", args=[urlsafe_base64_encode(force_bytes(u.pk)), "sahte-token"]))
        self.assertEqual(r.status_code, 400)
        u.refresh_from_db()
        self.assertFalse(u.is_active)

    def test_ayni_eposta_ikinci_kez_kayit_olamaz(self):
        self.kayit_ol()
        self.assertContains(self.kayit_ol(eposta="MKAYA@ankara.edu.tr"), "zaten bir kayıt var")
        self.assertEqual(User.objects.count(), 1)

    def _dogrulanmis_hoca(self):
        self.kayit_ol()
        self.dogrula()
        mail.outbox.clear()
        self.client.login(username="mkaya@ankara.edu.tr", password=SIFRE)
        return User.objects.get(email="mkaya@ankara.edu.tr")

    def test_ilan_bilgileri_sabit_ve_ardek_bilgilendirilir(self):
        u = self._dogrulanmis_hoca()
        r = self.client.get(reverse("ilan_yeni"))
        self.assertNotContains(r, 'name="iletisim_telefon"')
        veri = dict(baslik="Ortak proje", tur="proje", ozet="Açıklama", aranan_uzmanlik="Biyoistatistik",
                    uzman_ozellikleri="R", beklenen_katki="Analiz", aranan_kisi_sayisi=1,
                    calisma_yontemi="fark_etmez", iletisim_telefon="0000", yayinla="1")
        self.client.post(reverse("ilan_yeni"), veri)
        ilan = Ilan.objects.get(sahibi=u)
        self.assertEqual(ilan.durum, Ilan.Durum.YAYINDA)
        self.assertEqual(ilan.sahip_ad, "Doç. Dr. Mehmet Kaya")
        self.assertEqual(ilan.sahip_universite, "Ankara Üniversitesi")
        self.assertEqual(ilan.sahip_bolum, "İstatistik")
        self.assertEqual(ilan.sahip_program, "Uygulamalı İstatistik")
        self.assertEqual(ilan.iletisim_eposta, "mkaya@ankara.edu.tr")
        self.assertEqual(ilan.iletisim_telefon, "0532 123 45 67")  # gönderilen "0000" yok sayıldı
        self.assertTrue(ilan.telefon_goster)
        self.assertEqual([m.to for m in mail.outbox], [["ardek@sinop.edu.tr"]])
        self.assertContains(self.client.get(ilan.get_absolute_url()), "Ankara Üniversitesi")

    def test_profil_kurum_bilgileri_degistirilemez(self):
        u = self._dogrulanmis_hoca()
        self.client.post(reverse("profil"), {
            "universite": "Başka Üniversite", "bolum": "X", "program": "Y", "telefon": "0555 555 55 55",
            "first_name": "Sahte", "uzmanlik_alanlari": "istatistik",
        })
        p = Profil.objects.get(kullanici=u)
        self.assertEqual((p.universite, p.bolum, p.program, p.telefon),
                         ("Ankara Üniversitesi", "İstatistik", "Uygulamalı İstatistik", "0532 123 45 67"))
        self.assertEqual(p.uzmanlik_alanlari, "istatistik")
        self.assertEqual(User.objects.get(pk=u.pk).first_name, "Mehmet")

    @override_settings(DIS_KAYIT_YONETICI_ONAYI=True)
    def test_yonetici_onayi_acikken_yayin_engellenir(self):
        u = self._dogrulanmis_hoca()
        ilan = ilan_olustur(u)
        self.client.post(reverse("ilan_yayinla", args=[ilan.pk]))
        ilan.refresh_from_db()
        self.assertEqual(ilan.durum, Ilan.Durum.TASLAK)
        Profil.objects.filter(kullanici=u).update(yayin_onay_tarihi=timezone.now())
        self.client.post(reverse("ilan_yayinla", args=[ilan.pk]))
        ilan.refresh_from_db()
        self.assertEqual(ilan.durum, Ilan.Durum.YAYINDA)

    @override_settings(DIS_KAYIT_IP_SAATLIK_SINIR=3)
    def test_kayit_hiz_siniri(self):
        for i in range(3):
            self.kayit_ol(eposta=f"x{i}@gmail.com")
        r = self.kayit_ol()
        self.assertContains(r, "çok sayıda kayıt denemesi")
        self.assertEqual(User.objects.count(), 0)

    def test_hatali_giris_kilidi(self):
        User.objects.create_user("misafir", "m@x.edu.tr", SIFRE)
        for _ in range(5):
            self.client.post(reverse("giris"), {"username": "misafir", "password": "yanlis"})
        r = self.client.post(reverse("giris"), {"username": "misafir", "password": SIFRE})
        self.assertContains(r, "giriş 15 dakika süreyle engellendi")
        self.assertNotIn("_auth_user_id", self.client.session)

    def test_dogrulanmayan_kayitlar_silinir(self):
        self.kayit_ol()
        User.objects.filter(email="mkaya@ankara.edu.tr").update(date_joined=timezone.now() - _td(days=8))
        call_command("ilanlari_sonlandir")
        self.assertFalse(User.objects.filter(email="mkaya@ankara.edu.tr").exists())

    def test_dogrulama_tekrar_hesap_sizdirmaz(self):
        self.kayit_ol()
        mail.outbox.clear()
        r1 = self.client.post(reverse("dogrulama_tekrar"), {"eposta": "mkaya@ankara.edu.tr"}, follow=True)
        r2 = self.client.post(reverse("dogrulama_tekrar"), {"eposta": "yok@ankara.edu.tr"}, follow=True)
        self.assertContains(r1, "varsa yeni doğrulama")
        self.assertContains(r2, "varsa yeni doğrulama")
        self.assertEqual(len(mail.outbox), 1)

    @override_settings(DIS_KAYIT_ACIK=False)
    def test_kayit_kapatilabilir(self):
        self.assertEqual(self.client.get(reverse("kayit")).status_code, 404)
