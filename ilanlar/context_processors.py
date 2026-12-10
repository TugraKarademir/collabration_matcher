from django.conf import settings

from .forms import ONAM_ETIKETI


def site_bilgisi(request):
    onam_penceresi = False
    user = getattr(request, "user", None)
    if user is not None and user.is_authenticated and not request.path_info.startswith("/yonetim/"):
        from .models import Profil

        profil, _ = Profil.objects.get_or_create(kullanici=user)
        onam_penceresi = not profil.onam_gecerli
    return {
        "SITE_ADI": settings.SITE_ADI,
        "KURUM_ADI": settings.KURUM_ADI,
        "ILAN_YAYIN_SURESI_GUN": settings.ILAN_YAYIN_SURESI_GUN,
        "LDAP_ENABLED": settings.LDAP_ENABLED or settings.AUTHAPI_ENABLED,
        "OIDC_ENABLED": settings.OIDC_ENABLED,
        "DIS_KAYIT_ACIK": settings.DIS_KAYIT_ACIK,
        "DESTEK_EPOSTA": settings.DESTEK_EPOSTA,
        "ONAM_PENCERESI": onam_penceresi,
        "ONAM_ETIKETI": ONAM_ETIKETI,
    }
