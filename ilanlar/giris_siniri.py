"""Giriş deneme sınırı (kaba kuvvet / şifre deneme koruması).

Hem sitenin giriş sayfası hem Yönetim Paneli girişi bu formları kullanır.
Sınır aşılınca kimlik doğrulama HİÇ çalıştırılmaz: kurum servisine (AuthAPI) istek gitmez.
Sayaçlar Django önbelleğinde (sunucuda PostgreSQL tablosu) tutulur; tüm gunicorn işçileri ortak görür.

- Aynı hesap: GIRIS_HESAP_LIMIT hatalı deneme (varsayılan 5)
- Aynı IP: GIRIS_IP_LIMIT hatalı deneme (varsayılan 20; kampüste çok kişi aynı IP'yi paylaşabilir)
- Süre: GIRIS_KILIT_DAKIKA (varsayılan 15). Başarılı giriş hesabın sayacını sıfırlar.
"""
import hashlib
import logging

from django import forms
from django.conf import settings
from django.contrib.admin.forms import AdminAuthenticationForm
from django.contrib.auth.forms import AuthenticationForm
from django.core.cache import cache

log = logging.getLogger("ilanlar")

KILIT_MESAJI = "Çok fazla hatalı giriş denemesi yapıldı. Lütfen {dk} dakika sonra tekrar deneyin."


def istemci_ip(request):
    # nginx gerçek istemci adresini X-Real-IP ile iletir (deploy/nginx.conf); uygulama yalnızca
    # nginx'in unix soketinden erişilebilir olduğu için bu başlık dışarıdan sahtelenemez.
    if request is None:
        return ""
    return (request.META.get("HTTP_X_REAL_IP") or request.META.get("REMOTE_ADDR") or "").strip()


def _hesap(kullanici_adi):
    ad = (kullanici_adi or "").strip().lower()
    alan = (settings.KURUM_EPOSTA_ALANI or "").strip().lower()
    if alan and ad.endswith("@" + alan):
        ad = ad[: -(len(alan) + 1)]  # "burcin" ile "burcin@sinop.edu.tr" aynı hesap
    return ad


def _anahtar(tur, deger):
    return "giris:%s:%s" % (tur, hashlib.sha256(deger.encode("utf-8")).hexdigest())


def _anahtarlar(request, kullanici_adi):
    anahtarlar = []
    hesap = _hesap(kullanici_adi)
    if hesap:
        anahtarlar.append((_anahtar("hesap", hesap), settings.GIRIS_HESAP_LIMIT))
    ip = istemci_ip(request)
    if ip:
        anahtarlar.append((_anahtar("ip", ip), settings.GIRIS_IP_LIMIT))
    return anahtarlar


def kilitli_mi(request, kullanici_adi):
    return any((cache.get(a) or 0) >= limit for a, limit in _anahtarlar(request, kullanici_adi))


def hatali_deneme(request, kullanici_adi):
    sure = settings.GIRIS_KILIT_DAKIKA * 60
    for anahtar, limit in _anahtarlar(request, kullanici_adi):
        sayi = (cache.get(anahtar) or 0) + 1
        cache.set(anahtar, sayi, sure)
        if sayi == limit:
            log.warning("Giriş kilitlendi (%s deneme): hesap=%s ip=%s",
                        sayi, _hesap(kullanici_adi), istemci_ip(request))


def basarili_giris(request, kullanici_adi):
    hesap = _hesap(kullanici_adi)
    if hesap:
        cache.delete(_anahtar("hesap", hesap))


class _SinirliGirisMixin:
    kilitli = False  # şablon, kilit mesajını genel "şifre hatalı" mesajından ayırmak için kullanır

    def clean(self):
        kullanici_adi = self.data.get("username", "")
        if kilitli_mi(self.request, kullanici_adi):
            self.kilitli = True
            raise forms.ValidationError(
                KILIT_MESAJI.format(dk=settings.GIRIS_KILIT_DAKIKA), code="kilitli")
        try:
            temiz = super().clean()
        except forms.ValidationError:
            hatali_deneme(self.request, kullanici_adi)
            raise
        basarili_giris(self.request, kullanici_adi)
        return temiz


class SinirliGirisFormu(_SinirliGirisMixin, AuthenticationForm):
    """Sitenin giriş sayfası."""


class SinirliYonetimGirisFormu(_SinirliGirisMixin, AdminAuthenticationForm):
    """Yönetim Paneli (/yonetim/) girişi."""
