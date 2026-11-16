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

    def test_bes_hatadan_sonra_hesap_kilitlenir_apiye_gidilmez(self):
        for _ in range(5):
            self.assertContains(self.dene("ayilmaz", "yanlis"), "şifre hatalı")
        cagri = self.api_cagrisi
        r = self.dene("ayilmaz", "dogru")  # doğru şifre de kilitliyken reddedilir
        self.assertContains(r, "Çok fazla hatalı giriş denemesi")
        self.assertEqual(self.api_cagrisi, cagri)  # kurum servisine istek gitmedi
        self.assertNotIn("_auth_user_id", self.client.session)

    def test_kullanici_adi_ve_eposta_ayni_hesap_sayilir_baska_ipden_de_kilitli(self):
        for i in range(5):
            self.dene("ayilmaz@sinop.edu.tr" if i % 2 else "AYilmaz", "yanlis", ip=f"10.0.0.{i}")
        self.assertContains(self.dene("ayilmaz", "dogru", ip="10.9.9.9"), "Çok fazla hatalı giriş denemesi")

    def test_kilit_baska_hesabi_etkilemez_ip_siniri_ayri(self):
        for _ in range(5):
            self.dene("ayilmaz", "yanlis")
        self.assertRedirects(self.dene("mdemir", "dogru"), reverse("panel"), fetch_redirect_response=False)
        self.client.logout()
        for i in range(20):
            self.dene(f"hesap{i}", "yanlis", ip="10.5.5.5")
        self.assertContains(self.dene("zkaya", "dogru", ip="10.5.5.5"), "Çok fazla hatalı giriş denemesi")

    def test_basarili_giris_hesap_sayacini_sifirlar(self):
        for _ in range(4):
            self.dene("ayilmaz", "yanlis")
        self.dene("ayilmaz", "dogru")
        self.client.logout()
        for _ in range(4):
            self.dene("ayilmaz", "yanlis")
        self.assertRedirects(self.dene("ayilmaz", "dogru"), reverse("panel"), fetch_redirect_response=False)

    def test_yonetim_paneli_girisi_de_sinirli(self):
        User.objects.create_superuser("yonetici", "y@ornek.edu.tr", "sifre12345")
        for _ in range(5):
            self.dene("yonetici", "yanlis", url="/yonetim/login/")
        r = self.dene("yonetici", "sifre12345", url="/yonetim/login/")
        self.assertContains(r, "Çok fazla hatalı giriş denemesi")
        self.assertNotIn("_auth_user_id", self.client.session)
