"""
Kurum kimlik doğrulama arka uçları.

Bu modül yalnızca .env içinde LDAP_ENABLED / OIDC_ENABLED açıksa kullanılır.
Bağlantı bilgileri (sunucu, bind hesabı, tenant vb.) kurum BT birimi tarafından
.env dosyasına girilir; kod tarafında ek değişiklik gerekmez.

Kurallar:
- Unvan, ad, soyad ve e-posta HER girişte LDAP'tan yeniden yazılır; hoca değiştiremez.
- Yöneticinin elle eklediği hoca, LDAP'ta aynı e-posta veya kullanıcı adıyla
  bulunursa ilk girişinde bu kayda bağlanır (yeni hesap açılmaz).
- LDAP_YENI_KULLANICI_OLUSTUR=False ise yalnızca önceden eklenen hocalar girebilir.
"""
import logging

from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.exceptions import PermissionDenied

from .models import Profil

log = logging.getLogger("ilanlar")


def _eposta_alani_uygun_mu(eposta):
    alan = (settings.KURUM_EPOSTA_ALANI or "").lower().strip()
    if not alan:
        return True
    return (eposta or "").lower().endswith("@" + alan)


def _ilk(attrs, ad):
    deger = attrs.get(ad.lower()) or attrs.get(ad) or []
    return (deger[0] if deger else "").strip()


def mevcut_kullaniciyi_bul(eposta="", kullanici_adi=""):
    User = get_user_model()
    if eposta:
        u = User.objects.filter(email__iexact=eposta).first()
        if u:
            return u
    if kullanici_adi:
        return User.objects.filter(username__iexact=kullanici_adi).first()
    return None


try:
    from django_auth_ldap.backend import LDAPBackend
except ImportError:  # LDAP kapalıysa paket kurulu olmak zorunda değil
    LDAPBackend = object


class KurumLDAPBackend(LDAPBackend):
    """Active Directory üzerinden giriş (kullanıcı adı veya kurumsal e-posta ile)."""

    def get_or_build_user(self, username, ldap_user):
        attrs = ldap_user.attrs or {}
        kad = (_ilk(attrs, settings.LDAP_ATTR_KULLANICI_ADI) or username).lower()
        eposta = _ilk(attrs, settings.LDAP_ATTR_EPOSTA).lower()
        user = mevcut_kullaniciyi_bul(eposta, kad)
        ldap_user._yeni_hesap = user is None
        if user:
            return user, False
        User = get_user_model()
        return User(username=kad), True

    def authenticate_ldap_user(self, ldap_user, password):
        user = super().authenticate_ldap_user(ldap_user, password)
        if user is None:
            return None
        return self._profili_esitle(user, ldap_user)

    def populate_user(self, username):
        """Yönetici içe aktarımında: hocanın bilgilerini giriş beklemeden LDAP'tan çeker."""
        user = super().populate_user(username)
        if user is not None:
            self._profili_esitle(user, user.ldap_user)
        return user

    def _profili_esitle(self, user, ldap_user):
        yeni = getattr(ldap_user, "_yeni_hesap", False)
        if yeni and not settings.LDAP_YENI_KULLANICI_OLUSTUR and not user.is_superuser:
            # Elle eklenmemiş kişi: hesabı geri al ve girişi reddet
            log.warning("Kayıtlı olmayan kullanıcı LDAP girişi reddedildi: %s", user.username)
            user.delete()
            return None
        profil, _ = Profil.objects.get_or_create(kullanici=user)
        attrs = ldap_user.attrs or {}
        profil.kaynak = Profil.Kaynak.LDAP
        unvan = _ilk(attrs, settings.LDAP_ATTR_UNVAN)
        if unvan:
            profil.unvan = unvan  # her girişte LDAP'tan
        # Fakülte/bölüm LDAP'ta varsa ve profilde boşsa doldur (hoca sonradan düzenleyebilir)
        for alan, oz in (("fakulte", settings.LDAP_ATTR_FAKULTE), ("bolum", settings.LDAP_ATTR_BOLUM)):
            deger = _ilk(attrs, oz)
            if deger and not getattr(profil, alan):
                setattr(profil, alan, deger)
        profil.save()
        return user


try:
    from mozilla_django_oidc.auth import OIDCAuthenticationBackend
except ImportError:
    OIDCAuthenticationBackend = object


class KurumOIDCBackend(OIDCAuthenticationBackend):
    """Microsoft Entra ID (Office 365) ile giriş. Kullanıcı adı = kurumsal e-posta."""

    def _eposta(self, claims):
        return (claims.get("email") or claims.get("preferred_username") or claims.get("upn") or "").lower()

    def verify_claims(self, claims):
        eposta = self._eposta(claims)
        if not eposta or not _eposta_alani_uygun_mu(eposta):
            log.warning("OIDC girişi reddedildi: %s", eposta)
            raise PermissionDenied("Yalnızca kurumsal hesaplar giriş yapabilir.")
        return True

    def filter_users_by_claims(self, claims):
        return self.UserModel.objects.filter(email__iexact=self._eposta(claims))

    def create_user(self, claims):
        if not settings.LDAP_YENI_KULLANICI_OLUSTUR:
            raise PermissionDenied("Bu sisteme yalnızca kayıtlı hocalar giriş yapabilir.")
        eposta = self._eposta(claims)
        user = self.UserModel.objects.create_user(username=eposta, email=eposta)
        return self.update_user(user, claims)

    def update_user(self, user, claims):
        user.first_name = claims.get("given_name", user.first_name)
        user.last_name = claims.get("family_name", user.last_name)
        user.email = self._eposta(claims) or user.email
        user.save()
        profil, _ = Profil.objects.get_or_create(kullanici=user)
        profil.kaynak = Profil.Kaynak.MICROSOFT
        if claims.get("jobTitle"):
            profil.unvan = claims["jobTitle"]
        profil.save()
        return user
