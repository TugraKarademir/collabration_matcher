from datetime import timedelta

from django.contrib.auth.models import User
from django.core.management import call_command
from django.test import TestCase, override_settings

# Mevcut testler yalnızca veritabanı girişini kullanır; .env'de AuthAPI açık olsa bile
# gerçek kurum servisine istek gitmez.
YEREL_GIRIS = override_settings(AUTHAPI_ENABLED=False,
                                AUTHENTICATION_BACKENDS=["django.contrib.auth.backends.ModelBackend"])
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


@YEREL_GIRIS
class IlanAkisiTest(TestCase):
    def setUp(self):
        self.hoca = User.objects.create_user("hoca", "hoca@sinop.edu.tr", "sifre12345", first_name="Ayşe", last_name="Yılmaz")
        Profil.objects.create(kullanici=self.hoca, unvan="Doç. Dr.", bolum="Bilgisayar Müh.", uzmanlik_alanlari="istatistik")
        self.diger = User.objects.create_user("diger", "d@sinop.edu.tr", "sifre12345")
        Profil.objects.create(kullanici=self.diger, unvan="Dr. Öğr. Üyesi")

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


@YEREL_GIRIS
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

    def test_hoca_ad_eposta_degistiremez_unvani_degistirebilir(self):
        giris(self.client, "hoca")
        self.client.post(reverse("profil"), {
            "unvan": "Prof. Dr.", "first_name": "Sahte", "email": "sahte@x.com", "fakulte": "Fen", "bolum": "Kimya",
        })
        self.hoca.refresh_from_db()
        profil = Profil.objects.get(kullanici=self.hoca)
        self.assertEqual((profil.unvan, self.hoca.first_name, self.hoca.email), ("Prof. Dr.", "Ayşe", "hoca@sinop.edu.tr"))
        self.assertEqual(profil.fakulte, "Fen")

    def test_unvansiz_kullanici_profile_yonlendirilir_kaydedince_devam_eder(self):
        Profil.objects.filter(kullanici=self.hoca).update(unvan="")
        giris(self.client, "hoca")
        for url in [reverse("panel"), reverse("ilan_yeni")]:
            self.assertRedirects(self.client.get(url), reverse("profil"), fetch_redirect_response=False)
        self.assertContains(self.client.get(reverse("profil")), "unvanınızı")
        r = self.client.post(reverse("profil"), {"unvan": "", "fakulte": "Fen"})
        self.assertContains(r, "Lütfen unvanınızı seçin.")
        self.client.post(reverse("profil"), {"unvan": "Arş. Gör.", "fakulte": "Fen"})
        self.assertEqual(Profil.objects.get(kullanici=self.hoca).unvan, "Arş. Gör.")
        self.assertEqual(self.client.get(reverse("panel")).status_code, 200)

    def test_listede_olmayan_unvan_kabul_edilmez_mevcut_yazim_korunur(self):
        Profil.objects.filter(kullanici=self.hoca).update(unvan="Doç.Dr.")  # CSV'den farklı yazım
        giris(self.client, "hoca")
        self.assertContains(self.client.get(reverse("profil")), 'value="Doç.Dr." selected')
        r = self.client.post(reverse("profil"), {"unvan": "Rektör", "fakulte": "Fen"})
        self.assertContains(r, "mevcut seçeneklerden biri değil")
        self.assertEqual(Profil.objects.get(kullanici=self.hoca).unvan, "Doç.Dr.")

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


@YEREL_GIRIS
class YonetimTest(TestCase):
    def setUp(self):
        self.admin = User.objects.create_superuser("yonetici", "y@sinop.edu.tr", "sifre12345")
        self.client.login(username="yonetici", password="sifre12345")

    def _hoca_ekle(self, kad, **profil):
        veri = {
            "username": kad, "email": f"{kad}@sinop.edu.tr", "first_name": "Elif", "last_name": "Deneme",
            "usable_password": "false", "password1": "", "password2": "",
            "profil-TOTAL_FORMS": "1", "profil-INITIAL_FORMS": "0",
            "profil-MIN_NUM_FORMS": "0", "profil-MAX_NUM_FORMS": "1",
            "profil-0-kaynak": "elle", "_save": "Kaydet",
        }
        veri.update({f"profil-0-{k}": v for k, v in profil.items()})
        return self.client.post("/yonetim/auth/user/add/", veri)

    def test_panelden_profil_bilgisiyle_hoca_ekleme(self):
        yanit = self._hoca_ekle("elif", unvan="Dr. Öğr. Üyesi", fakulte="Eğitim", bolum="BÖTE")
        self.assertEqual(yanit.status_code, 302)
        profil = Profil.objects.get(kullanici__username="elif")
        self.assertEqual((profil.unvan, profil.bolum), ("Dr. Öğr. Üyesi", "BÖTE"))

    def test_panelden_listede_olmayan_unvanla_hoca_eklenemez(self):
        yanit = self._hoca_ekle("asd", unvan="asd")
        self.assertEqual(yanit.status_code, 200)  # form hatayla geri döner
        self.assertContains(yanit, "mevcut seçeneklerden biri değil")
        self.assertFalse(User.objects.filter(username="asd").exists())

    def test_panel_unvan_listesi_ve_eski_yazim_korunur(self):
        self.assertContains(self.client.get("/yonetim/auth/user/add/"), '<option value="Prof. Dr.">')
        hoca = User.objects.create_user("eski", "eski@sinop.edu.tr")
        Profil.objects.create(kullanici=hoca, unvan="Doç.Dr.")
        self.assertContains(self.client.get(f"/yonetim/auth/user/{hoca.pk}/change/"), 'value="Doç.Dr." selected')

    def test_panelden_profilsiz_hoca_ekleme_bos_profil_acar(self):
        self.assertEqual(self._hoca_ekle("ali").status_code, 302)
        self.assertTrue(Profil.objects.filter(kullanici__username="ali").exists())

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


from unittest import mock

from django.contrib.auth import authenticate

from .auth import KurumAPIBackend

API_BACKENDS = ["ilanlar.auth.KurumAPIBackend", "django.contrib.auth.backends.ModelBackend"]


def sahte_api(dualauth=None, exists=None, hata=None):
    """KurumAPIBackend._istek yerine geçer; gerçek servise istek gitmez."""
    def istek(self, yol, veri):
        if hata:
            raise hata
        if yol == "dualauth":
            return dualauth or {}
        return exists or {}
    return mock.patch.object(KurumAPIBackend, "_istek", istek)


@override_settings(AUTHAPI_ENABLED=True, AUTHENTICATION_BACKENDS=API_BACKENDS,
                   AUTHAPI_IZINLI_KULLANICI_TURLERI=["Akademik"], KURUM_EPOSTA_ALANI="sinop.edu.tr",
                   LDAP_YENI_KULLANICI_OLUSTUR=True)
class AuthAPIGirisTest(TestCase):
    BASARILI = {"isSuccess": True, "message": "Success", "username": "ayilmaz", "userType": "Akademik"}
    ISIM = {"exists": True, "firstName": "Ayşe", "lastName": "Yılmaz", "userType": "Akademik"}

    def test_yeni_akademisyen_olusur_ad_soyad_apiden(self):
        with sahte_api(self.BASARILI, self.ISIM):
            user = authenticate(username="ayilmaz", password="x")
        self.assertIsNotNone(user)
        self.assertEqual((user.username, user.email), ("ayilmaz", "ayilmaz@sinop.edu.tr"))
        self.assertEqual((user.first_name, user.last_name), ("Ayşe", "Yılmaz"))
        self.assertFalse(user.has_usable_password())
        self.assertEqual(user.profil.kaynak, Profil.Kaynak.LDAP)

    def test_kullanici_adi_epostadan_alinir_apideki_ad_soyad_degil(self):
        with sahte_api({**self.BASARILI, "username": "ayşe yılmaz"}, self.ISIM):
            user = authenticate(username="ayilmaz@sinop.edu.tr", password="x")
        self.assertEqual(user.username, "ayilmaz")
        user.full_clean()  # Django kullanıcı adı kurallarına uygun (boşluk yok)

    def test_tablodaki_hocaya_baglanir_unvan_korunur(self):
        hoca = User.objects.create_user("eski", "ayilmaz@sinop.edu.tr", first_name="Eski")
        Profil.objects.create(kullanici=hoca, unvan="Doç. Dr.")
        with sahte_api(self.BASARILI, self.ISIM):
            user = authenticate(username="ayilmaz@sinop.edu.tr", password="x")
        self.assertEqual(user.pk, hoca.pk)
        self.assertEqual(User.objects.count(), 1)
        self.assertEqual(user.first_name, "Ayşe")
        self.assertEqual(Profil.objects.get(kullanici=hoca).unvan, "Doç. Dr.")

    def test_ogrenci_reddedilir(self):
        with sahte_api({**self.BASARILI, "userType": "Ogrenci", "studentNumber": 123}, self.ISIM):
            self.assertIsNone(authenticate(username="ayilmaz", password="x"))
        self.assertFalse(User.objects.exists())

    def test_yanlis_sifre_reddedilir(self):
        with sahte_api({"isSuccess": False, "message": "Hatalı"}):
            self.assertIsNone(authenticate(username="ayilmaz", password="x"))

    def test_baska_alan_adi_apiye_gitmez(self):
        with sahte_api(hata=AssertionError("API çağrılmamalı")):
            self.assertIsNone(authenticate(username="biri@gmail.com", password="x"))

    def test_api_erisilemezse_veritabani_sifresi_calisir(self):
        User.objects.create_user("misafir", "misafir@sinop.edu.tr", "sifre12345")
        with sahte_api(hata=OSError("bağlantı yok")):
            self.assertIsNotNone(authenticate(username="misafir", password="sifre12345"))

    @override_settings(LDAP_YENI_KULLANICI_OLUSTUR=False)
    def test_kayitsiz_kisi_yeni_hesap_kapaliyken_giremez(self):
        with sahte_api(self.BASARILI, self.ISIM):
            self.assertIsNone(authenticate(username="ayilmaz", password="x"))
        self.assertFalse(User.objects.exists())

    def test_pasif_hoca_giremez(self):
        User.objects.create_user("ayilmaz", "ayilmaz@sinop.edu.tr", is_active=False)
        with sahte_api(self.BASARILI, self.ISIM):
            self.assertIsNone(authenticate(username="ayilmaz", password="x"))

    def test_giris_sayfasi_ile_tam_akis(self):
        with sahte_api(self.BASARILI, self.ISIM):
            yanit = self.client.post(reverse("giris"), {"username": "ayilmaz", "password": "x"})
        self.assertRedirects(yanit, reverse("panel"), fetch_redirect_response=False)


@YEREL_GIRIS
@override_settings(FORCE_SCRIPT_NAME="/ortakbul", STATIC_URL="/ortakbul/static/",
                   SESSION_COOKIE_PATH="/ortakbul", CSRF_COOKIE_PATH="/ortakbul")
class AltYolTest(TestCase):
    """nginx /ortakbul önekini silip iletir; Django ürettiği adreslere geri ekler."""

    def setUp(self):
        from django.urls import set_script_prefix
        # Gerçek sunucu (WSGIHandler) bunu her istekte yapar; test istemcisi yapmaz.
        set_script_prefix("/ortakbul/")
        self.addCleanup(set_script_prefix, "/")
        self.hoca = User.objects.create_user("hoca", "hoca@sinop.edu.tr", "sifre12345")
        Profil.objects.create(kullanici=self.hoca, unvan="Doç. Dr.")

    def test_sayfa_adresleri_ve_statik_onekli(self):
        r = self.client.get("/")
        self.assertContains(r, 'href="/ortakbul/giris/"')
        self.assertContains(r, "/ortakbul/static/")

    def test_giris_yonlendirmesi_ve_cerez_yolu(self):
        r = self.client.get("/panel/")
        self.assertEqual(r["Location"], "/ortakbul/giris/?next=/ortakbul/panel/")
        r = self.client.post("/giris/", {"username": "hoca", "password": "sifre12345"})
        self.assertEqual(r["Location"], "/ortakbul/panel/")
        self.assertEqual(r.cookies["sessionid"]["path"], "/ortakbul")

    def test_yonetim_panelinde_onam_penceresi_cikmaz(self):
        User.objects.create_superuser("yonetici", "y@sinop.edu.tr", "sifre12345")  # onam vermemiş
        self.client.login(username="yonetici", password="sifre12345")
        r = self.client.get("/yonetim/")
        self.assertEqual(r.status_code, 200)
        self.assertNotContains(r, "onam-acik")


@override_settings(AUTHAPI_ENABLED=True, AUTHENTICATION_BACKENDS=API_BACKENDS,
                   AUTHAPI_IZINLI_KULLANICI_TURLERI=["Akademik"], KURUM_EPOSTA_ALANI="sinop.edu.tr",
                   GIRIS_HESAP_LIMIT=5, GIRIS_IP_LIMIT=20, GIRIS_KILIT_DAKIKA=15)
class GirisSiniriTest(TestCase):
    def setUp(self):
        self.api_cagrisi = 0

        def istek(backend, yol, veri):
            self.api_cagrisi += 1
            if veri.get("password") == "dogru":
                return {"isSuccess": True, "username": "x", "userType": "Akademik"} if yol == "dualauth" \
                    else {"firstName": "Ayşe", "lastName": "Yılmaz"}
            return {"isSuccess": False}

        yama = mock.patch.object(KurumAPIBackend, "_istek", istek)
        yama.start()
        self.addCleanup(yama.stop)

    def dene(self, kad, sifre, ip="10.0.0.1", url=None):
        return self.client.post(url or reverse("giris"), {"username": kad, "password": sifre},
                                REMOTE_ADDR=ip)

    def assertKilitli(self, r):
        # İki kilit birlikte çalışır: giris_siniri (önbellek) ve guvenlik (güvenlik günlüğü).
        # Hangisi önce dolarsa onun mesajı görünür.
        metin = r.content.decode()
        self.assertTrue("Çok fazla hatalı giriş denemesi" in metin or "Çok sayıda hatalı giriş denemesi" in metin,
                        "kilit mesajı yok")

    def test_bes_hatadan_sonra_hesap_kilitlenir_apiye_gidilmez(self):
        for _ in range(5):
            self.assertContains(self.dene("ayilmaz", "yanlis"), "şifre hatalı")
        cagri = self.api_cagrisi
        r = self.dene("ayilmaz", "dogru")  # doğru şifre de kilitliyken reddedilir
        self.assertKilitli(r)
        self.assertEqual(self.api_cagrisi, cagri)  # kurum servisine istek gitmedi
        self.assertNotIn("_auth_user_id", self.client.session)

    def test_kullanici_adi_ve_eposta_ayni_hesap_sayilir_baska_ipden_de_kilitli(self):
        for i in range(5):
            self.dene("ayilmaz@sinop.edu.tr" if i % 2 else "AYilmaz", "yanlis", ip=f"10.0.0.{i}")
        self.assertKilitli(self.dene("ayilmaz", "dogru", ip="10.9.9.9"))

    def test_kilit_baska_hesabi_etkilemez_ip_siniri_ayri(self):
        for _ in range(5):
            self.dene("ayilmaz", "yanlis")
        self.assertRedirects(self.dene("mdemir", "dogru"), reverse("panel"), fetch_redirect_response=False)
        self.client.logout()
        for i in range(20):
            self.dene(f"hesap{i}", "yanlis", ip="10.5.5.5")
        self.assertKilitli(self.dene("zkaya", "dogru", ip="10.5.5.5"))

    def test_basarili_giris_guvenlik_gunlugu_sayacini_sifirlamaz(self):
        # giris_siniri sayacı başarılı girişte sıfırlanır, ama güvenlik günlüğü 15 dakikadaki tüm
        # hatalı denemeleri sayar: 4 hata + başarılı giriş + 4 hata = 8 hata -> hesap kilitlenir.
        for _ in range(4):
            self.dene("ayilmaz", "yanlis")
        self.assertRedirects(self.dene("ayilmaz", "dogru"), reverse("panel"), fetch_redirect_response=False)
        self.client.logout()
        for _ in range(4):
            self.dene("ayilmaz", "yanlis")
        self.assertKilitli(self.dene("ayilmaz", "dogru"))
        self.assertNotIn("_auth_user_id", self.client.session)

    def test_yonetim_paneli_girisi_de_sinirli(self):
        User.objects.create_superuser("yonetici", "y@ornek.edu.tr", "sifre12345")
        for _ in range(5):
            self.dene("yonetici", "yanlis", url="/yonetim/login/")
        r = self.dene("yonetici", "sifre12345", url="/yonetim/login/")
        self.assertContains(r, "Çok fazla hatalı giriş denemesi")
        self.assertNotIn("_auth_user_id", self.client.session)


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
        dogrulama_html, _ = mail.outbox[0].alternatives[0]  # doğrulama e-postası da biçimli
        self.assertIn("E-postamı doğrula", dogrulama_html)
        self.assertIn(dogrulama_yolu(mail.outbox[0].body), dogrulama_html)
        html, tur = mail.outbox[1].alternatives[0]  # biçimli (HTML) sürüm
        self.assertEqual(tur, "text/html")
        self.assertIn("Ankara Üniversitesi", html)
        self.assertNotIn("askıya", mail.outbox[1].body + html)  # yönetim bağlantısı yok
        self.assertNotIn("/yonetim/", mail.outbox[1].body + html)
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
            "first_name": "Sahte", "last_name": "Sahte", "email": "sahte@ankara.edu.tr", "fakulte": "Sahte Fakülte",
            "unvan": "Prof. Dr.", "uzmanlik_alanlari": "istatistik",
        })
        p = Profil.objects.get(kullanici=u)
        self.assertEqual((p.universite, p.bolum, p.program, p.telefon),
                         ("Ankara Üniversitesi", "İstatistik", "Uygulamalı İstatistik", "0532 123 45 67"))
        self.assertEqual((p.fakulte, p.unvan), ("Fen Fakültesi", "Doç. Dr."))
        self.assertEqual(p.uzmanlik_alanlari, "istatistik")
        k = User.objects.get(pk=u.pk)
        self.assertEqual((k.first_name, k.last_name, k.email), ("Mehmet", "Kaya", "mkaya@ankara.edu.tr"))
        # Formda bu alanlar hiç yok
        r = self.client.get(reverse("profil"))
        for alan in ["first_name", "last_name", "email", "fakulte", "unvan", "universite", "bolum", "program", "telefon"]:
            self.assertNotContains(r, f'name="{alan}"')

    def test_ilan_formunda_ldap_yerine_beyan_notu(self):
        self._dogrulanmis_hoca()
        r = self.client.get(reverse("ilan_yeni"))
        self.assertNotContains(r, "LDAP")
        self.assertContains(r, "kayıt sırasında beyan ettiğiniz bilgiler")
        self.assertContains(r, "mailto:ardek@sinop.edu.tr")
        self.assertContains(r, "Fen Fakültesi")
        r = self.client.get(reverse("profil"))
        self.assertNotContains(r, "LDAP")
        self.assertContains(r, "Doç. Dr. Mehmet Kaya")
        self.assertContains(r, "Fen Fakültesi")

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

    def test_kayit_formunda_degistirilemez_uyarisi(self):
        self.assertContains(self.client.get(reverse("kayit")), 'class="kalici-uyari"', count=2)

    def test_unvan_listeden_secilir(self):
        r = self.client.post(reverse("kayit"), kayit_verisi(unvan="asd"))
        self.assertContains(r, "mevcut seçeneklerden biri değil")
        self.assertFalse(User.objects.filter(email="mkaya@ankara.edu.tr").exists())

    # ---- Şifremi unuttum ----
    def sifre_yolu(self, govde):
        return re.search(r"https?://[^/]+(/sifre/sifirla/[^\s]+/)", govde).group(1)

    def dogrulanmis_hesap(self):
        self.kayit_ol()
        self.dogrula()
        mail.outbox.clear()
        return User.objects.get(email="mkaya@ankara.edu.tr")

    def test_sifre_sifirlama_akisi(self):
        self.dogrulanmis_hesap()
        self.assertContains(self.client.get(reverse("giris")), reverse("sifre_unuttum"))
        r = self.client.post(reverse("sifre_unuttum"), {"eposta": "MKaya@ankara.edu.tr"}, follow=True)
        self.assertContains(r, "şifre sıfırlama bağlantısı gönderildi")
        self.assertEqual(len(mail.outbox), 1)
        self.assertEqual(mail.outbox[0].to, ["mkaya@ankara.edu.tr"])
        self.assertIn("Yeni şifre belirle", mail.outbox[0].alternatives[0][0])
        yol = self.sifre_yolu(mail.outbox[0].body)
        self.assertContains(self.client.get(yol), "Yeni şifre belirle")
        yeni = "BaskaGuclu!Sifre2027"
        r = self.client.post(yol, {"new_password1": yeni, "new_password2": yeni})
        self.assertRedirects(r, reverse("giris"))
        self.assertTrue(User.objects.get(email="mkaya@ankara.edu.tr").check_password(yeni))
        # Bağlantı tek kullanımlık
        self.assertEqual(self.client.get(yol).status_code, 400)
        r = self.client.post(reverse("giris"), {"username": "mkaya@ankara.edu.tr", "password": yeni})
        self.assertEqual(r.status_code, 302)

    def test_sifre_sifirlama_zayif_ve_eslesmeyen_sifre(self):
        self.dogrulanmis_hesap()
        self.client.post(reverse("sifre_unuttum"), {"eposta": "mkaya@ankara.edu.tr"})
        yol = self.sifre_yolu(mail.outbox[0].body)
        r = self.client.post(yol, {"new_password1": "123", "new_password2": "123"})
        self.assertEqual(r.status_code, 200)
        r = self.client.post(yol, {"new_password1": "BaskaGuclu!Sifre2027", "new_password2": "Farkli!Sifre2027"})
        self.assertEqual(r.status_code, 200)
        self.assertTrue(User.objects.get(email="mkaya@ankara.edu.tr").check_password(SIFRE))

    def test_sifre_sifirlama_hesap_sizdirmaz_ve_kurum_ici_e_gitmez(self):
        User.objects.create_user("ahoca", email="ahoca@sinop.edu.tr", password="x")  # kurum içi
        self.kayit_ol()  # doğrulanmamış kurum dışı
        mail.outbox.clear()
        for eposta in ["yok@ankara.edu.tr", "ahoca@sinop.edu.tr", "mkaya@ankara.edu.tr"]:
            r = self.client.post(reverse("sifre_unuttum"), {"eposta": eposta}, follow=True)
            self.assertContains(r, "şifre sıfırlama bağlantısı gönderildi")
        self.assertEqual(len(mail.outbox), 0)

    def test_sifre_sifirlama_giris_kilidini_kaldirir(self):
        self.dogrulanmis_hesap()
        for _ in range(6):
            self.client.post(reverse("giris"), {"username": "mkaya@ankara.edu.tr", "password": "yanlis-sifre"})
        r = self.client.post(reverse("giris"), {"username": "mkaya@ankara.edu.tr", "password": SIFRE})
        self.assertContains(r, "hatalı giriş denemesi")  # kilitli
        self.client.post(reverse("sifre_unuttum"), {"eposta": "mkaya@ankara.edu.tr"})
        yol = self.sifre_yolu(mail.outbox[0].body)
        yeni = "BaskaGuclu!Sifre2027"
        self.client.post(yol, {"new_password1": yeni, "new_password2": yeni})
        r = self.client.post(reverse("giris"), {"username": "mkaya@ankara.edu.tr", "password": yeni})
        self.assertEqual(r.status_code, 302)

    def test_yayindaki_ilan_duzenlenince_ardek_bilgilendirilir(self):
        u = self._dogrulanmis_hoca()
        veri = dict(baslik="Ortak proje", tur="proje", ozet="Açıklama", aranan_uzmanlik="Biyoistatistik",
                    uzman_ozellikleri="R", beklenen_katki="Analiz", aranan_kisi_sayisi=1,
                    calisma_yontemi="fark_etmez", yayinla="1")
        self.client.post(reverse("ilan_yeni"), veri)
        ilan = Ilan.objects.get(sahibi=u)
        mail.outbox.clear()
        veri.pop("yayinla")
        self.client.post(reverse("ilan_duzenle", args=[ilan.pk]), dict(veri, ozet="Yeni açıklama"))
        self.assertEqual(len(mail.outbox), 1)
        self.assertIn("düzenledi", mail.outbox[0].subject)
        self.assertIn("Değişen alanlar", mail.outbox[0].body)
        # Değişiklik yoksa bildirim yok
        self.client.post(reverse("ilan_duzenle", args=[ilan.pk]), dict(veri, ozet="Yeni açıklama"))
        self.assertEqual(len(mail.outbox), 1)

    def test_baslikta_satir_sonu_bildirimi_dusurmez(self):
        u = self._dogrulanmis_hoca()
        veri = dict(baslik="Ortak\nBcc: x@evil.com", tur="proje", ozet="A", aranan_uzmanlik="B",
                    uzman_ozellikleri="R", beklenen_katki="C", aranan_kisi_sayisi=1,
                    calisma_yontemi="fark_etmez", yayinla="1")
        self.assertEqual(self.client.post(reverse("ilan_yeni"), veri).status_code, 302)
        self.assertEqual(Ilan.objects.get(sahibi=u).baslik, "Ortak Bcc: x@evil.com")
        self.assertEqual(len(mail.outbox), 1)
        self.assertNotIn("\n", mail.outbox[0].subject)

    def test_sifre_sifirlama_sahte_baglanti_ve_sinir(self):
        self.dogrulanmis_hesap()
        self.assertEqual(self.client.get(reverse("sifre_sifirla", args=["MQ", "sahte-token"])).status_code, 400)
        for _ in range(5):
            self.client.post(reverse("sifre_unuttum"), {"eposta": "mkaya@ankara.edu.tr"})
        self.assertEqual(len(mail.outbox), 3)  # aynı adrese saatte en fazla 3

    def test_deneme_adresi_ayarla_kayit_olabilir(self):
        User.objects.create_user("deneme", email="deneme@sinop.edu.tr")  # aynı adresli LDAP hesabı
        veri = kayit_verisi(eposta="deneme@sinop.edu.tr")
        self.assertContains(self.client.post(reverse("kayit"), veri), "personeli bu formla kayıt olamaz")
        with self.settings(DIS_KAYIT_TEST_EPOSTALARI=["deneme@sinop.edu.tr"]):
            self.assertRedirects(self.client.post(reverse("kayit"), veri), reverse("kayit_tamam"))
            self.assertTrue(User.objects.filter(username="deneme@sinop.edu.tr").exists())
            # İkinci kez kayıt olunamaz
            self.assertContains(self.client.post(reverse("kayit"), veri), "zaten bir kayıt var")

    @override_settings(DIS_KAYIT_ACIK=False)
    def test_kayit_kapatilabilir(self):
        self.assertEqual(self.client.get(reverse("kayit")).status_code, 404)
