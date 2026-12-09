"""Özel yönetim sitesi: ana sayfada özet sayılar gösterir.
Ayrı modülde durur (ilanlar.admin ile döngüsel içe aktarmayı önlemek için)."""
from datetime import timedelta

from django.contrib.admin import AdminSite
from django.db.models import Count, Q
from django.urls import reverse
from django.utils import timezone


class YonetimSitesi(AdminSite):
    site_header = "Araştırma Kümeleri — Yönetim Paneli"
    site_title = "Araştırma Kümeleri Yönetim"
    index_title = "Yönetim"
    index_template = "admin/yonetim_index.html"

    @property
    def login_form(self):  # hatalı deneme sınırı (geç içe aktarma: uygulama yüklenirken döngü olmasın)
        from .giris_siniri import SinirliYonetimGirisFormu

        return SinirliYonetimGirisFormu

    def index(self, request, extra_context=None):
        from django.contrib.auth.models import User

        from .models import Ilan

        simdi = timezone.now()
        aktif = Ilan.objects.aktif()
        ozet = {
            "aktif": aktif.count(),
            "bu_hafta_bitecek": aktif.filter(bitis_tarihi__lte=simdi + timedelta(days=7)).count(),
            "uzman_bulundu": Ilan.objects.filter(durum=Ilan.Durum.UZMAN_BULUNDU).count(),
            "suresi_doldu": Ilan.objects.arsiv().exclude(durum=Ilan.Durum.UZMAN_BULUNDU).count(),
            "taslak": Ilan.objects.filter(durum=Ilan.Durum.TASLAK).count(),
            "hoca": User.objects.filter(is_active=True).count(),
            "onamsiz": User.objects.filter(is_active=True).filter(
                Q(profil__isnull=True) | Q(profil__onam_tarihi__isnull=True)).count(),
        }
        fakulteler = (
            Ilan.objects.exclude(durum=Ilan.Durum.TASLAK).exclude(sahip_fakulte="")
            .values("sahip_fakulte").annotate(sayi=Count("id")).order_by("-sayi")[:8]
        )
        extra_context = {**(extra_context or {}), "ozet": ozet, "fakulteler": fakulteler,
                         "ice_aktar_url": reverse("admin:hoca_ice_aktar")}
        return super().index(request, extra_context)
