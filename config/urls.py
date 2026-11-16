from django.conf import settings
from django.contrib import admin
from django.urls import include, path

admin.site.site_header = f"{settings.SITE_ADI} - Yönetim"
admin.site.site_title = settings.SITE_ADI

urlpatterns = [
    path("yonetim/", admin.site.urls),
    path("", include("ilanlar.urls")),
]

if settings.OIDC_ENABLED:
    urlpatterns.append(path("oidc/", include("mozilla_django_oidc.urls")))
