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
from django.utils.html import escape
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


def test_adresi_mi(eposta):
    """DIS_KAYIT_TEST_EPOSTALARI'ndaki deneme adresleri (kurum kuralları bunlara uygulanmaz)."""
    return (eposta or "").lower().strip() in getattr(settings, "DIS_KAYIT_TEST_EPOSTALARI", [])


def kendi_kurumumuz_mu(eposta):
    """Kendi kurumumuzun hocaları (sinop.edu.tr ve alt alan adları) kayıt olamaz; LDAP ile girer."""
    if test_adresi_mi(eposta):
        return False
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


def sifre_siniri_asildi_mi(request, eposta):
    """Şifre sıfırlama isteği: aynı IP'den saatte 5, aynı adrese saatte 3."""
    ip = istemci_ip(request)
    olay = [Olay.SIFRE_ISTEK]
    return bool(ip and _sayi(olay, 60, ip=ip) >= 5) or _sayi(olay, 60, eposta=eposta.lower()) >= 3


def giris_kilitli_mi(request, kullanici_adi):
    """Aynı hesaba 15 dakikada GIRIS_HATA_SINIRI hatalı şifre veya aynı IP'den 15 dakikada
    4 katı hatalı deneme varsa giriş geçici olarak engellenir."""
    sinir = settings.GIRIS_HATA_SINIRI
    ip = istemci_ip(request)
    if kullanici_adi:
        hatalar = GuvenlikKaydi.objects.filter(
            olay=Olay.GIRIS_HATA, eposta=kullanici_adi.lower(), tarih__gte=timezone.now() - timedelta(minutes=15))
        # Şifre sıfırlandıysa (e-posta sahipliği kanıtlandı) önceki hatalı denemeler sayılmaz
        son_sifirlama = GuvenlikKaydi.objects.filter(
            olay=Olay.SIFRE_SIFIRLANDI, eposta=kullanici_adi.lower()).order_by("-tarih").values_list("tarih", flat=True).first()
        if son_sifirlama:
            hatalar = hatalar.filter(tarih__gt=son_sifirlama)
        if hatalar.count() >= sinir:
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


class SifreTokenUretici(PasswordResetTokenGenerator):
    """Şifre sıfırlama: Django'nun özeti şifreyi ve son girişi içerir; şifre değişince
    ya da hesaba giriş yapılınca bağlantı geçersiz olur (tek kullanımlık)."""

    key_salt = "ilanlar.guvenlik.SifreTokenUretici"


sifre_token = SifreTokenUretici()


def dogrulama_baglantisi(request, user):
    uid = urlsafe_base64_encode(force_bytes(user.pk))
    yol = reverse("kayit_dogrula", args=[uid, dogrulama_token.make_token(user)])
    return request.build_absolute_uri(yol)


def _eposta_html(baslik, icerik_html):
    """Tüm sistem e-postaları için ortak HTML çerçeve (başlık şeridi + içerik + alt not).
    E-posta istemcileri harici CSS okumadığı için stiller satır içidir."""
    return (
        '<!doctype html><html lang="tr"><body style="margin:0;padding:24px;background:#f3f5f8;'
        'font-family:Segoe UI,Arial,sans-serif">'
        '<div style="max-width:620px;margin:0 auto;background:#ffffff;border-radius:8px;overflow:hidden;'
        'border:1px solid #e5e9f0">'
        '<div style="background:#0b4a8b;color:#ffffff;padding:18px 24px">'
        f'<div style="font-size:17px;font-weight:700">{escape(settings.SITE_ADI)}</div>'
        f'<div style="font-size:12px;opacity:.85">{escape(settings.KURUM_ADI)}</div></div>'
        '<div style="padding:20px 24px 24px">'
        f'<h2 style="margin:0 0 12px;font-size:18px;color:#1f2933">{escape(baslik)}</h2>'
        f"{icerik_html}</div>"
        '<div style="padding:12px 24px;background:#f8fafc;color:#7b8794;font-size:12px;border-top:1px solid #e5e9f0">'
        "Bu e-posta sistem tarafından otomatik gönderilmiştir; lütfen yanıtlamayın.</div>"
        "</div></body></html>"
    )


_P = 'style="margin:0 0 12px;color:#3e4652;font-size:14px;line-height:1.55"'


def dogrulama_epostasi_gonder(request, user):
    saat = settings.PASSWORD_RESET_TIMEOUT // 3600
    baglanti = dogrulama_baglantisi(request, user)
    ad = user.get_full_name()
    metin = (
        f"Sayın {ad},\n\n"
        f"{settings.KURUM_ADI} {settings.SITE_ADI} sistemine kaydınızı tamamlamak için "
        f"aşağıdaki bağlantıya tıklayın:\n\n{baglanti}\n\n"
        f"Bağlantı {saat} saat geçerlidir ve yalnızca bir kez kullanılabilir.\n"
        "Bu kaydı siz yapmadıysanız bu e-postayı dikkate almayın; doğrulanmayan kayıtlar "
        "otomatik olarak silinir."
    )
    html = _eposta_html("E-posta adresinizi doğrulayın", (
        f"<p {_P}>Sayın <strong>{escape(ad)}</strong>,</p>"
        f"<p {_P}>{escape(settings.KURUM_ADI)} <strong>{escape(settings.SITE_ADI)}</strong> sistemine "
        "kaydınızı tamamlamak için aşağıdaki düğmeye tıklayın.</p>"
        '<p style="margin:22px 0;text-align:center">'
        f'<a href="{escape(baglanti)}" style="display:inline-block;background:#f0b429;color:#1f2933;'
        'text-decoration:none;font-weight:700;font-size:15px;padding:12px 28px;border-radius:6px">'
        "E-postamı doğrula</a></p>"
        f'<p style="margin:0 0 16px;padding:10px 12px;background:#f3f5f8;border-radius:6px;color:#3e4652;'
        f'font-size:13px;line-height:1.5">Bağlantı <strong>{saat} saat</strong> geçerlidir ve '
        "<strong>yalnızca bir kez</strong> kullanılabilir.</p>"
        '<p style="margin:0 0 6px;color:#7b8794;font-size:12px">Düğme çalışmazsa bu adresi tarayıcınıza yapıştırın:</p>'
        f'<p style="margin:0 0 16px;font-size:12px;word-break:break-all"><a href="{escape(baglanti)}" '
        f'style="color:#0b4a8b">{escape(baglanti)}</a></p>'
        '<p style="margin:0;color:#7b8794;font-size:12px;line-height:1.5">Bu kaydı siz yapmadıysanız bu e-postayı '
        "dikkate almayın; doğrulanmayan kayıtlar otomatik olarak silinir.</p>"
    ))
    send_mail(
        f"[{settings.SITE_ADI}] E-posta adresinizi doğrulayın",
        metin,
        settings.DEFAULT_FROM_EMAIL,
        [user.email],
        html_message=html,
    )


def sifre_sifirlama_epostasi_gonder(request, user):
    saat = settings.PASSWORD_RESET_TIMEOUT // 3600
    uid = urlsafe_base64_encode(force_bytes(user.pk))
    baglanti = request.build_absolute_uri(reverse("sifre_sifirla", args=[uid, sifre_token.make_token(user)]))
    ad = user.get_full_name()
    metin = (
        f"Sayın {ad},\n\n"
        f"{settings.SITE_ADI} hesabınız için şifre sıfırlama istendi. Yeni şifre belirlemek için "
        f"aşağıdaki bağlantıya tıklayın:\n\n{baglanti}\n\n"
        f"Bağlantı {saat} saat geçerlidir ve yalnızca bir kez kullanılabilir.\n"
        "Bu isteği siz yapmadıysanız bu e-postayı dikkate almayın; şifreniz değişmez."
    )
    html = _eposta_html("Şifre sıfırlama", (
        f"<p {_P}>Sayın <strong>{escape(ad)}</strong>,</p>"
        f"<p {_P}><strong>{escape(settings.SITE_ADI)}</strong> hesabınız için şifre sıfırlama istendi. "
        "Yeni şifre belirlemek için aşağıdaki düğmeye tıklayın.</p>"
        '<p style="margin:22px 0;text-align:center">'
        f'<a href="{escape(baglanti)}" style="display:inline-block;background:#f0b429;color:#1f2933;'
        'text-decoration:none;font-weight:700;font-size:15px;padding:12px 28px;border-radius:6px">'
        "Yeni şifre belirle</a></p>"
        f'<p style="margin:0 0 16px;padding:10px 12px;background:#f3f5f8;border-radius:6px;color:#3e4652;'
        f'font-size:13px;line-height:1.5">Bağlantı <strong>{saat} saat</strong> geçerlidir ve '
        "<strong>yalnızca bir kez</strong> kullanılabilir.</p>"
        '<p style="margin:0 0 6px;color:#7b8794;font-size:12px">Düğme çalışmazsa bu adresi tarayıcınıza yapıştırın:</p>'
        f'<p style="margin:0 0 16px;font-size:12px;word-break:break-all"><a href="{escape(baglanti)}" '
        f'style="color:#0b4a8b">{escape(baglanti)}</a></p>'
        '<p style="margin:0;color:#7b8794;font-size:12px;line-height:1.5">Bu isteği siz yapmadıysanız bu e-postayı '
        "dikkate almayın; şifreniz değişmez.</p>"
    ))
    send_mail(
        f"[{settings.SITE_ADI}] Şifre sıfırlama",
        metin,
        settings.DEFAULT_FROM_EMAIL,
        [user.email],
        html_message=html,
    )


# ---------------- Yönetici (ARDEK) bildirimleri ----------------

def _bildirim_alicilari():
    return [x for x in settings.DIS_KAYIT_BILDIRIM_EPOSTA if x]


def _kisi_bilgileri(user, request=None):
    """Bildirimlerdeki kişi tablosu: (etiket, değer) satırları."""
    p = user.profil
    satirlar = [
        ("Unvan / Ad Soyad", f"{p.unvan} {user.get_full_name()}".strip()),
        ("E-posta", user.email),
        ("Telefon", p.telefon),
        ("Üniversite", p.universite),
        ("Fakülte", p.fakulte or "-"),
        ("Bölüm", p.bolum),
        ("Program", p.program),
    ]
    if request is not None:
        satirlar.append(("IP adresi", istemci_ip(request) or "-"))
    return satirlar


def _bildirim_gonder(konu, baslik, aciklama, bolumler, alicilar):
    """ARDEK bildirimi: düz metin + HTML (biçimli) sürüm.
    bolumler: [(bölüm başlığı, [(etiket, değer), ...]), ...]; değer (metin, url) ise bağlantı olur."""

    def deger_metin(d):
        return f"{d[0]}: {d[1]}" if isinstance(d, tuple) else str(d or "-")

    def deger_html(d):
        if isinstance(d, tuple):
            return f'<a href="{escape(d[1])}" style="color:#0b4a8b">{escape(d[0])}</a>'
        return escape(d or "-")

    # Düz metin
    genislik = max(len(e) for _, satirlar in bolumler for e, _ in satirlar)
    metin = [baslik, "=" * len(baslik), "", aciklama, ""]
    for bolum_basligi, satirlar in bolumler:
        metin += [bolum_basligi, "-" * len(bolum_basligi)]
        metin += [f"{e.ljust(genislik)} : {deger_metin(d)}" for e, d in satirlar]
        metin.append("")
    metin.append(f"{settings.KURUM_ADI} · {settings.SITE_ADI}")

    # HTML (e-posta istemcileri için satır içi stil)
    tablolar = ""
    for bolum_basligi, satirlar in bolumler:
        tr = "".join(
            f'<tr><td style="padding:8px 12px;border-bottom:1px solid #e5e9f0;color:#5b6472;white-space:nowrap;'
            f'vertical-align:top;width:150px">{escape(e)}</td>'
            f'<td style="padding:8px 12px;border-bottom:1px solid #e5e9f0;color:#1f2933;font-weight:600">'
            f"{deger_html(d)}</td></tr>"
            for e, d in satirlar
        )
        tablolar += (
            f'<h3 style="margin:24px 0 8px;font-size:15px;color:#0b4a8b">{escape(bolum_basligi)}</h3>'
            f'<table role="presentation" style="width:100%;border-collapse:collapse;font-size:14px;'
            f'border:1px solid #e5e9f0;border-radius:6px">{tr}</table>'
        )
    html = _eposta_html(baslik, f'<p style="margin:0;color:#3e4652;font-size:14px;line-height:1.5">'
                                f"{escape(aciklama)}</p>{tablolar}")
    # Konu kullanıcı metni (ilan başlığı, ad) içerir: satır sonu başlık hatasına (BadHeaderError) yol açıp
    # bildirimi düşürmesin diye tek satıra indirilir.
    konu = " ".join(konu.split())
    try:
        send_mail(konu, "\n".join(metin), settings.DEFAULT_FROM_EMAIL, alicilar, fail_silently=True, html_message=html)
    except Exception:  # bildirim hatası kullanıcının işlemini (kayıt / yayın) bozmasın
        log.exception("ARDEK bildirimi gönderilemedi: %s", konu)


def yeni_kayit_bildir(request, user):
    alicilar = _bildirim_alicilari()
    if not alicilar:
        return
    _bildirim_gonder(
        f"[{settings.SITE_ADI}] Kurum dışından yeni akademisyen kaydı: {user.get_full_name()}",
        "Kurum dışından yeni akademisyen kaydı",
        "Sisteme kurum dışından yeni bir akademisyen kayıt oldu. "
        "E-posta adresini doğruladıktan sonra ilan oluşturup yayınlayabilecektir.",
        [("Kayıt bilgileri", _kisi_bilgileri(user, request))],
        alicilar,
    )


def dis_ilan_yayin_bildir(request, ilan, degisen_alanlar=None):
    """Kurum dışı katılımcı ilan yayınladığında; degisen_alanlar verilirse yayındaki ilanı düzenlediğinde."""
    alicilar = _bildirim_alicilari()
    if not alicilar:
        return
    ilan_url = request.build_absolute_uri(ilan.get_absolute_url())
    yonetim = request.build_absolute_uri(reverse("admin:ilanlar_ilan_change", args=[ilan.pk]))
    if degisen_alanlar is None:
        konu, baslik = "Kurum dışı katılımcı ilan yayınladı", "Kurum dışı katılımcı ilan yayınladı"
        aciklama = "Kurum dışından kayıtlı bir akademisyen yeni bir ilan yayınladı."
        ek = []
    else:
        konu, baslik = "Kurum dışı katılımcı yayındaki ilanını düzenledi", "Yayındaki ilan düzenlendi"
        aciklama = ("Kurum dışından kayıtlı bir akademisyen yayındaki ilanını düzenledi. "
                    "Güncel içeriği ilan sayfasından kontrol edebilirsiniz.")
        ek = [("Değişen alanlar", ", ".join(degisen_alanlar) or "-")]
    _bildirim_gonder(
        f"[{settings.SITE_ADI}] {konu}: {ilan.baslik}",
        baslik,
        aciklama,
        [
            ("İlan", [
                ("Başlık", ilan.baslik),
                ("Tür", ilan.get_tur_display()),
                *ek,
                ("İlan sayfası", ("İlanı görüntüle", ilan_url)),
                ("Moderasyon", ("Yönetim panelinde aç (yayından kaldırma)", yonetim)),
            ]),
            ("İlan sahibi", _kisi_bilgileri(ilan.sahibi)),
        ],
        alicilar,
    )
