"""
Kurum dışı katılımcı kaydı için güvenlik modülü.

Bu modülde toplanan önlemler:
- E-posta kuralı: yalnızca ".edu.tr" uzantılı adresler; kendi kurumumuzun alan adı
  (KURUM_EPOSTA_ALANI) kayıt formunu kullanamaz, kurumsal girişe yönlendirilir.
- E-posta doğrulama: imzalı, süreli, TEK KULLANIMLIK bağlantı. Doğrulanana kadar hesap
  pasiftir; giriş yapılamaz, ilan oluşturulamaz.
- Bildirim: her yeni kayıtta ve kurum dışı katılımcının her ilan yayınında
  DIS_KAYIT_BILDIRIM_EPOSTA adresine (ARDEK) e-posta gider.
- Hız sınırlaması: aynı IP'den kısa sürede çok sayıda kayıt / giriş / doğrulama isteği engellenir;
  aynı hesaba art arda hatalı şifre girilirse hesap geçici olarak kilitlenir.
- Denetim günlüğü: tüm olaylar IP ve zaman bilgisiyle GuvenlikKaydi tablosuna yazılır
  (Yönetim Paneli → Güvenlik kayıtları).
"""
import logging
from datetime import timedelta

from django.conf import settings
from django.contrib.auth.tokens import PasswordResetTokenGenerator
from django.core.mail import send_mail
from django.urls import reverse
from django.utils import timezone
from django.utils.encoding import force_bytes
from django.utils.http import urlsafe_base64_encode

from .models import GuvenlikKaydi

log = logging.getLogger("ilanlar")
Olay = GuvenlikKaydi.Olay


# ---------------- E-posta kuralları ----------------

def eposta_alani(eposta):
    return (eposta or "").rsplit("@", 1)[-1].lower().strip()


def edu_tr_mi(eposta):
    """Alan adı tam olarak '.edu.tr' ile bitmeli ve en az bir kurum etiketi içermeli
    (ör. 'ankara.edu.tr', 'ogr.ankara.edu.tr'). 'edu.tr' tek başına ya da 'xedu.tr' kabul edilmez."""
    alan = eposta_alani(eposta)
    if "@" not in (eposta or "") or not alan.endswith(".edu.tr"):
        return False
    kurum = alan[: -len(".edu.tr")]
    return bool(kurum) and all(parca and parca.replace("-", "").isalnum() for parca in kurum.split("."))


def kendi_kurumumuz_mu(eposta):
    """Kendi kurumumuzun hocaları (sinop.edu.tr ve alt alan adları) kayıt olamaz; LDAP ile girer."""
    kurum = (settings.KURUM_EPOSTA_ALANI or "").lower().strip()
    if not kurum:
        return False
    alan = eposta_alani(eposta)
    return alan == kurum or alan.endswith("." + kurum)


def ogrenci_adresi_mi(eposta):
    """Öğrenci e-posta alt alan adları (ör. ogr.xxx.edu.tr) — akademisyen kaydı için reddedilir."""
    onekler = settings.DIS_KAYIT_YASAK_ALT_ALANLAR
    return any(eposta_alani(eposta).startswith(o + ".") for o in onekler)


# ---------------- İstemci IP ----------------

def istemci_ip(request):
    """Nginx 'X-Real-IP' başlığını $remote_addr ile her istekte yeniden yazar (deploy/nginx.conf);
    istemcinin gönderdiği X-Forwarded-For'a güvenilmez."""
    ip = request.META.get("HTTP_X_REAL_IP") or request.META.get("REMOTE_ADDR") or ""
    return ip.strip() or None


# ---------------- Günlük ve hız sınırlaması ----------------

def kaydet(request, olay, eposta="", kullanici=None, aciklama=""):
    GuvenlikKaydi.objects.create(
        olay=olay,
        ip=istemci_ip(request) if request is not None else None,
        eposta=(eposta or "")[:254].lower(),
        kullanici=kullanici,
        aciklama=aciklama[:300],
    )
    log.info("Güvenlik olayı: %s %s", olay, eposta)


def _sayi(olaylar, dakika, **filtre):
    sinir = timezone.now() - timedelta(minutes=dakika)
    return GuvenlikKaydi.objects.filter(olay__in=olaylar, tarih__gte=sinir, **filtre).count()


def kayit_siniri_asildi_mi(request):
    """Aynı IP'den saatte en fazla DIS_KAYIT_IP_SAATLIK_SINIR kayıt denemesi."""
    ip = istemci_ip(request)
    if not ip:
        return False
    return _sayi([Olay.KAYIT, Olay.KAYIT_REDDI], 60, ip=ip) >= settings.DIS_KAYIT_IP_SAATLIK_SINIR


def dogrulama_tekrar_siniri_asildi_mi(request, eposta):
    ip = istemci_ip(request)
    olay = [Olay.DOGRULAMA_TEKRAR]
    return (ip and _sayi(olay, 60, ip=ip) >= 5) or _sayi(olay, 60, eposta=eposta.lower()) >= 3


def giris_kilitli_mi(request, kullanici_adi):
    """Aynı hesaba 15 dakikada GIRIS_HATA_SINIRI hatalı şifre veya aynı IP'den 15 dakikada
    4 katı hatalı deneme varsa giriş geçici olarak engellenir."""
    sinir = settings.GIRIS_HATA_SINIRI
    ip = istemci_ip(request)
    if kullanici_adi and _sayi([Olay.GIRIS_HATA], 15, eposta=kullanici_adi.lower()) >= sinir:
        return True
    return bool(ip) and _sayi([Olay.GIRIS_HATA], 15, ip=ip) >= sinir * 4


# ---------------- E-posta doğrulama bağlantısı ----------------

class DogrulamaTokenUretici(PasswordResetTokenGenerator):
    """Bağlantı hesap aktifleşince geçersiz olur (tek kullanımlık) ve
    PASSWORD_RESET_TIMEOUT (varsayılan 48 saat) sonra süresi dolar."""

    key_salt = "ilanlar.guvenlik.DogrulamaTokenUretici"

    def _make_hash_value(self, user, timestamp):
        return f"{user.pk}{user.email}{user.is_active}{user.password}{timestamp}"


dogrulama_token = DogrulamaTokenUretici()


def dogrulama_baglantisi(request, user):
    uid = urlsafe_base64_encode(force_bytes(user.pk))
    yol = reverse("kayit_dogrula", args=[uid, dogrulama_token.make_token(user)])
    return request.build_absolute_uri(yol)


def dogrulama_epostasi_gonder(request, user):
    saat = settings.PASSWORD_RESET_TIMEOUT // 3600
    send_mail(
        f"[{settings.SITE_ADI}] E-posta adresinizi doğrulayın",
        f"Sayın {user.get_full_name()},\n\n"
        f"{settings.KURUM_ADI} {settings.SITE_ADI} sistemine kaydınızı tamamlamak için "
        f"aşağıdaki bağlantıya tıklayın:\n\n{dogrulama_baglantisi(request, user)}\n\n"
        f"Bağlantı {saat} saat geçerlidir ve yalnızca bir kez kullanılabilir.\n"
        "Bu kaydı siz yapmadıysanız bu e-postayı dikkate almayın; doğrulanmayan kayıtlar "
        "otomatik olarak silinir.",
        settings.DEFAULT_FROM_EMAIL,
        [user.email],
    )


# ---------------- Yönetici (ARDEK) bildirimleri ----------------

def _bildirim_alicilari():
    return [x for x in settings.DIS_KAYIT_BILDIRIM_EPOSTA if x]


def _kisi_ozeti(user, request=None):
    p = user.profil
    satirlar = [
        f"Unvan / Ad Soyad : {p.unvan} {user.get_full_name()}",
        f"E-posta         : {user.email}",
        f"Telefon         : {p.telefon}",
        f"Üniversite      : {p.universite}",
        f"Fakülte         : {p.fakulte or '-'}",
        f"Bölüm           : {p.bolum}",
        f"Program         : {p.program}",
    ]
    if request is not None:
        satirlar.append(f"IP adresi       : {istemci_ip(request) or '-'}")
        yonetim = request.build_absolute_uri(reverse("admin:auth_user_change", args=[user.pk]))
        satirlar.append(f"\nHesabı incelemek / askıya almak için: {yonetim}")
    return "\n".join(satirlar)


def yeni_kayit_bildir(request, user):
    alicilar = _bildirim_alicilari()
    if not alicilar:
        return
    send_mail(
        f"[{settings.SITE_ADI}] Kurum dışından yeni akademisyen kaydı: {user.get_full_name()}",
        "Sisteme kurum dışından yeni bir akademisyen kayıt oldu.\n"
        "E-posta adresini doğruladıktan sonra ilan oluşturup yayınlayabilecektir.\n\n"
        + _kisi_ozeti(user, request),
        settings.DEFAULT_FROM_EMAIL,
        alicilar,
        fail_silently=True,
    )


def dis_ilan_yayin_bildir(request, ilan):
    alicilar = _bildirim_alicilari()
    if not alicilar:
        return
    ilan_url = request.build_absolute_uri(ilan.get_absolute_url())
    yonetim = request.build_absolute_uri(reverse("admin:ilanlar_ilan_change", args=[ilan.pk]))
    send_mail(
        f"[{settings.SITE_ADI}] Kurum dışı katılımcı ilan yayınladı: {ilan.baslik}",
        f"İlan: {ilan.baslik}\nTür: {ilan.get_tur_display()}\nİlan sayfası: {ilan_url}\n"
        f"Moderasyon (yayından kaldırma): {yonetim}\n\nİlan sahibi:\n" + _kisi_ozeti(ilan.sahibi),
        settings.DEFAULT_FROM_EMAIL,
        alicilar,
        fail_silently=True,
    )
