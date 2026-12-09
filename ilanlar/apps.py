from django.apps import AppConfig
from django.contrib.admin import apps as admin_apps


class IlanlarConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "ilanlar"
    default = True
    verbose_name = "Araştırma Kümeleri"


class YonetimAdminConfig(admin_apps.AdminConfig):
    """Django yönetim panelini özel 'YonetimSitesi' ile kullanır."""

    default = False
    default_site = "ilanlar.yonetim_site.YonetimSitesi"
