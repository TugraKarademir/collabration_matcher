from django.contrib import admin

from .models import Ilan, Profil


@admin.register(Ilan)
class IlanAdmin(admin.ModelAdmin):
    list_display = ("baslik", "tur", "sahip_ad", "sahip_fakulte", "durum", "yayin_tarihi", "bitis_tarihi", "goruntulenme")
    list_filter = ("durum", "tur", "sahip_fakulte")
    search_fields = ("baslik", "aranan_uzmanlik", "anahtar_kelimeler", "sahip_ad")
    date_hierarchy = "yayin_tarihi"
    readonly_fields = ("olusturma_tarihi", "guncelleme_tarihi", "goruntulenme", "sahip_ad", "sahip_fakulte", "sahip_bolum")
    actions = ["yayindan_kaldir"]

    @admin.action(description="Seçili ilanları yayından kaldır (moderasyon)")
    def yayindan_kaldir(self, request, queryset):
        for ilan in queryset.filter(durum=Ilan.Durum.YAYINDA):
            ilan.kapat(Ilan.Durum.KALDIRILDI)


@admin.register(Profil)
class ProfilAdmin(admin.ModelAdmin):
    list_display = ("__str__", "fakulte", "bolum")
    search_fields = ("kullanici__username", "kullanici__first_name", "kullanici__last_name", "uzmanlik_alanlari")
