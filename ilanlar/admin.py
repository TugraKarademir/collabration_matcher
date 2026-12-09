"""Yönetim paneli (/yonetim/).

- Hocalar: listeleme, elle ekleme, CSV ile toplu ekleme, pasifleştirme, yönetici yapma
- İlanlar: moderasyon (kaldır, süre uzat, uzman bulundu), filtreleme
- Ana sayfada özet sayılar
"""
from datetime import timedelta

from django.conf import settings
from django.contrib import admin, messages
from django.contrib.auth.admin import UserAdmin
from django.contrib.auth.models import User
from django.db.models import Count, Q
from django.shortcuts import redirect, render
from django.urls import path, reverse
from django.utils import timezone
from django.utils.html import format_html

from .forms import HocaIceAktarForm, YonetimProfilForm
from .ice_aktar import hocalari_ice_aktar
from .models import GuvenlikKaydi, Ilan, Profil


# settings: "ilanlar.apps.YonetimAdminConfig" sayesinde admin.site bir YonetimSitesi örneğidir
yonetim = admin.site
if admin.site.is_registered(User):
    admin.site.unregister(User)


# ---------------- Hocalar ----------------

class ProfilInline(admin.StackedInline):
    model = Profil
    form = YonetimProfilForm  # unvan listeden seçilir
    can_delete = False
    verbose_name_plural = "Akademik profil"
    fields = ("unvan", "universite", "fakulte", "bolum", "program", "telefon", "uzmanlik_alanlari", "orcid",
              "akademik_profil_url", "kaynak", "onam_tarihi", "onam_surumu",
              "eposta_dogrulama_tarihi", "yayin_onay_tarihi")
    readonly_fields = ("onam_tarihi", "onam_surumu", "eposta_dogrulama_tarihi")


@admin.register(User, site=yonetim)
class HocaAdmin(UserAdmin):
    inlines = [ProfilInline]
    list_display = ("username", "tam_ad", "email", "universite", "fakulte", "kaynak", "dogrulandi", "onam",
                    "ilan_sayisi", "is_active", "is_staff")
    list_filter = ("is_active", "is_staff", "profil__kaynak", "profil__universite", "profil__fakulte")
    search_fields = ("username", "first_name", "last_name", "email", "profil__bolum", "profil__universite",
                     "profil__uzmanlik_alanlari")
    ordering = ("last_name", "first_name")
    actions = ["pasiflestir", "aktiflestir", "yayin_yetkisi_ver", "yayin_yetkisini_kaldir"]
    change_list_template = "admin/hoca_listesi.html"
    add_fieldsets = (
        (None, {
            "classes": ("wide",),
            "description": "LDAP ile giriş yapacak hocalar için kullanıcı adını AD kullanıcı adıyla aynı girin "
                           "ve şifre alanlarını boş bırakın. LDAP'ta olmayan (ör. misafir) hocalar için şifre belirleyin.",
            "fields": ("username", "email", "first_name", "last_name", "usable_password", "password1", "password2"),
        }),
    )

    def get_queryset(self, request):
        return super().get_queryset(request).select_related("profil").annotate(_ilan=Count("ilanlar"))

    @admin.display(description="Ad Soyad")
    def tam_ad(self, obj):
        p = getattr(obj, "profil", None)
        return f"{p.unvan if p else ''} {obj.get_full_name()}".strip()

    @admin.display(description="Fakülte")
    def fakulte(self, obj):
        return getattr(getattr(obj, "profil", None), "fakulte", "")

    @admin.display(description="Üniversite")
    def universite(self, obj):
        p = getattr(obj, "profil", None)
        return p.universite_adi if p else ""

    @admin.display(description="E-posta doğrulandı", boolean=True)
    def dogrulandi(self, obj):
        p = getattr(obj, "profil", None)
        if not p or not p.dis_katilimci:
            return None  # kurum içi hesaplar LDAP/Microsoft ile doğrulanır
        return bool(p.eposta_dogrulama_tarihi)

    @admin.display(description="Kaynak")
    def kaynak(self, obj):
        p = getattr(obj, "profil", None)
        return p.get_kaynak_display() if p else "—"

    @admin.display(description="Onam", boolean=True)
    def onam(self, obj):
        p = getattr(obj, "profil", None)
        return bool(p and p.onam_gecerli)

    @admin.display(description="İlan", ordering="_ilan")
    def ilan_sayisi(self, obj):
        return obj._ilan

    @admin.action(description="Seçili hocaları pasifleştir (giriş yapamaz)")
    def pasiflestir(self, request, queryset):
        n = queryset.exclude(pk=request.user.pk).update(is_active=False)
        self.message_user(request, f"{n} hesap pasifleştirildi.")

    @admin.action(description="Seçili hocaları aktifleştir")
    def aktiflestir(self, request, queryset):
        n = queryset.update(is_active=True)
        self.message_user(request, f"{n} hesap aktifleştirildi.")

    @admin.action(description="Kurum dışı: yayın yetkisi ver")
    def yayin_yetkisi_ver(self, request, queryset):
        n = Profil.objects.filter(kullanici__in=queryset, kaynak=Profil.Kaynak.DIS_KAYIT).update(
            yayin_onay_tarihi=timezone.now())
        self.message_user(request, f"{n} kurum dışı hesaba yayın yetkisi verildi.")

    @admin.action(description="Kurum dışı: yayın yetkisini kaldır")
    def yayin_yetkisini_kaldir(self, request, queryset):
        n = Profil.objects.filter(kullanici__in=queryset, kaynak=Profil.Kaynak.DIS_KAYIT).update(
            yayin_onay_tarihi=None)
        self.message_user(request, f"{n} kurum dışı hesabın yayın yetkisi kaldırıldı.")

    def save_related(self, request, form, formsets, change):
        # Önce sayfadaki "Akademik profil" formu kaydedilir; profil girilmediyse boş profil açılır.
        # (save_model içinde açılırsa, profil formu ikinci kez eklemeye çalışıp hata veriyordu.)
        super().save_related(request, form, formsets, change)
        Profil.objects.get_or_create(kullanici=form.instance)

    def get_urls(self):
        return [
            path("ice-aktar/", self.admin_site.admin_view(self.ice_aktar), name="hoca_ice_aktar"),
        ] + super().get_urls()

    def ice_aktar(self, request):
        if request.method == "POST":
            form = HocaIceAktarForm(request.POST, request.FILES)
            if form.is_valid():
                rapor = hocalari_ice_aktar(form.cleaned_data["dosya"].read(), form.cleaned_data["ldap_esitle"])
                messages.success(request, f"{rapor['eklenen']} hoca eklendi, {rapor['guncellenen']} hoca güncellendi.")
                for h in rapor["hatalar"][:50]:
                    messages.warning(request, h)
                return redirect("admin:auth_user_changelist")
        else:
            form = HocaIceAktarForm()
        return render(request, "admin/hoca_ice_aktar.html", {
            **self.admin_site.each_context(request), "form": form, "title": "Hocaları CSV ile içe aktar",
            "ldap_acik": settings.LDAP_ENABLED, "opts": self.model._meta,
        })


User._meta.verbose_name = "Hoca / Kullanıcı"
User._meta.verbose_name_plural = "Hocalar / Kullanıcılar"


# ---------------- İlanlar ----------------

@admin.register(Ilan, site=yonetim)
class IlanAdmin(admin.ModelAdmin):
    list_display = ("baslik", "tur", "sahip_ad", "sahip_fakulte", "durum_rozeti", "yayin_tarihi", "bitis_tarihi", "goruntulenme", "sayfada_gor")
    list_filter = ("durum", "tur", "sahibi__profil__kaynak", "sahip_universite", "sahip_fakulte", "yayin_tarihi")
    search_fields = ("baslik", "ozet", "aranan_uzmanlik", "uzman_ozellikleri", "anahtar_kelimeler", "sahip_ad")
    date_hierarchy = "yayin_tarihi"
    readonly_fields = ("olusturma_tarihi", "guncelleme_tarihi", "goruntulenme", "sahip_ad", "sahip_universite", "sahip_fakulte", "sahip_bolum", "sahip_program", "iletisim_eposta")
    autocomplete_fields = ("sahibi",)
    actions = ["yayindan_kaldir", "sureyi_uzat", "uzman_bulundu_isaretle", "yeniden_yayinla"]
    fieldsets = (
        ("İlan", {"fields": ("sahibi", "baslik", "tur", "ozet", "aranan_uzmanlik", "uzman_ozellikleri",
                             "anahtar_kelimeler", "beklenen_katki", "aranan_kisi_sayisi", "hedef", "hedef_tarih",
                             "calisma_yontemi", "kurum_disi_kabul")}),
        ("İletişim", {"fields": ("iletisim_eposta", "iletisim_telefon", "telefon_goster", "sahip_ad", "sahip_universite", "sahip_fakulte", "sahip_bolum", "sahip_program")}),
        ("Durum", {"fields": ("durum", "yayin_tarihi", "bitis_tarihi", "kapanis_tarihi", "kapanis_notu",
                              "goruntulenme", "olusturma_tarihi", "guncelleme_tarihi")}),
    )

    @admin.display(description="Durum", ordering="durum")
    def durum_rozeti(self, obj):
        renk = {"yayinda": "#1f8a4c", "uzman_bulundu": "#0b4f8a", "suresi_doldu": "#8a5a00",
                "kaldirildi": "#b42318"}.get(obj.gercek_durum, "#637083")
        return format_html('<b style="color:{}">{}</b>', renk, obj.gercek_durum_etiketi)

    @admin.display(description="")
    def sayfada_gor(self, obj):
        return format_html('<a href="{}" target="_blank">Görüntüle ↗</a>', obj.get_absolute_url())

    def save_model(self, request, obj, form, change):
        obj.sahip_bilgisini_guncelle()
        super().save_model(request, obj, form, change)

    @admin.action(description="Yayından kaldır (moderasyon)")
    def yayindan_kaldir(self, request, queryset):
        n = 0
        for ilan in queryset.filter(durum__in=[Ilan.Durum.YAYINDA, Ilan.Durum.TASLAK]):
            ilan.kapat(Ilan.Durum.KALDIRILDI)
            n += 1
        self.message_user(request, f"{n} ilan kaldırıldı.")

    @admin.action(description=f"Süreyi {settings.ILAN_YAYIN_SURESI_GUN} gün uzat (yayındakiler)")
    def sureyi_uzat(self, request, queryset):
        n = 0
        for ilan in queryset.filter(durum=Ilan.Durum.YAYINDA):
            temel = max(ilan.bitis_tarihi or timezone.now(), timezone.now())
            ilan.bitis_tarihi = temel + timedelta(days=settings.ILAN_YAYIN_SURESI_GUN)
            ilan.save(update_fields=["bitis_tarihi"])
            n += 1
        self.message_user(request, f"{n} ilanın süresi uzatıldı.")

    @admin.action(description="Uzman bulundu olarak işaretle")
    def uzman_bulundu_isaretle(self, request, queryset):
        n = 0
        for ilan in queryset.filter(durum=Ilan.Durum.YAYINDA):
            ilan.kapat(Ilan.Durum.UZMAN_BULUNDU)
            n += 1
        self.message_user(request, f"{n} ilan arşive taşındı.")

    @admin.action(description="Yeniden yayınla (bugünden itibaren yeni süre)")
    def yeniden_yayinla(self, request, queryset):
        n = 0
        for ilan in queryset.exclude(durum=Ilan.Durum.YAYINDA):
            ilan.yayinla()
            n += 1
        self.message_user(request, f"{n} ilan yeniden yayınlandı.")


# ---------------- Güvenlik kayıtları (salt okunur denetim günlüğü) ----------------

@admin.register(GuvenlikKaydi, site=yonetim)
class GuvenlikKaydiAdmin(admin.ModelAdmin):
    list_display = ("tarih", "olay", "eposta", "ip", "kullanici", "aciklama")
    list_filter = ("olay", "tarih")
    search_fields = ("eposta", "ip", "aciklama")
    date_hierarchy = "tarih"

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False  # denetim günlüğü panelden silinemez
