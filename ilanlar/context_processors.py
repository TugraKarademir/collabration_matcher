from django.conf import settings


def site_bilgisi(request):
    return {
        "SITE_ADI": settings.SITE_ADI,
        "KURUM_ADI": settings.KURUM_ADI,
        "ILAN_YAYIN_SURESI_GUN": settings.ILAN_YAYIN_SURESI_GUN,
        "LDAP_ENABLED": settings.LDAP_ENABLED,
        "OIDC_ENABLED": settings.OIDC_ENABLED,
    }
