"""
Kurum kimlik doğrulama arka uçları.

Bu modül yalnızca .env içinde LDAP_ENABLED / OIDC_ENABLED açıksa yüklenir.
Bağlantı bilgileri (sunucu, bind hesabı, tenant vb.) kurum BT birimi tarafından
.env dosyasına girilir; kod tarafında ek değişiklik gerekmez.
"""
import logging

from django.conf import settings
from django.core.exceptions import PermissionDenied

from .models import Profil

log = logging.getLogger("ilanlar")


def _eposta_alani_uygun_mu(eposta):
    alan = (settings.KURUM_EPOSTA_ALANI or "").lower().strip()
    if not alan:
        return True
    return (eposta or "").lower().endswith("@" + alan)


try:
    from django_auth_ldap.backend import LDAPBackend
except ImportError:  # LDAP kapalıysa paket kurulu olmak zorunda değil
    LDAPBackend = object


class KurumLDAPBackend(LDAPBackend):
    """Active Directory üzerinden giriş. Kullanıcı adı veya kurumsal e-posta ile
    giriş yapılabilir. AD'deki unvan/bölüm/telefon bilgileri profile aktarılır."""

    PROFIL_ESLESME = {
        "unvan": "title",
        "bolum": "department",
        "fakulte": "company",  # Kurumunuzda fakülte hangi öznitelikteyse değiştirin
        "telefon": "telephoneNumber",
    }

    def authenticate_ldap_user(self, ldap_user, password):
        user = super().authenticate_ldap_user(ldap_user, password)
        if user is None:
            return None
        profil, _ = Profil.objects.get_or_create(kullanici=user)
        attrs = ldap_user.attrs or {}
        degisti = False
        for alan, oznitelik in self.PROFIL_ESLESME.items():
            deger = attrs.get(oznitelik.lower()) or attrs.get(oznitelik)
            if deger and not getattr(profil, alan):
                setattr(profil, alan, deger[0])
                degisti = True
        if degisti:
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
        return self.UserModel.objects.filter(username__iexact=self._eposta(claims))

    def create_user(self, claims):
        eposta = self._eposta(claims)
        user = self.UserModel.objects.create_user(
            username=eposta,
            email=eposta,
            first_name=claims.get("given_name", ""),
            last_name=claims.get("family_name", ""),
        )
        Profil.objects.get_or_create(kullanici=user)
        return user

    def update_user(self, user, claims):
        user.first_name = claims.get("given_name", user.first_name)
        user.last_name = claims.get("family_name", user.last_name)
        user.email = self._eposta(claims) or user.email
        user.save()
        return user
