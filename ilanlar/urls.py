from django.contrib.auth import views as auth_views
from django.urls import path

from . import views

urlpatterns = [
    # Herkese açık
    path("", views.aktif_ilanlar, name="aktif_ilanlar"),
    path("arsiv/", views.arsiv, name="arsiv"),
    path("ilan/<int:pk>/", views.ilan_detay, name="ilan_detay"),
    path("hakkinda/", views.hakkinda, name="hakkinda"),
    # Giriş / çıkış
    path("giris/", views.GirisView.as_view(), name="giris"),
    path("onam/", views.onam, name="onam"),
    # Kurum dışı katılımcı kaydı
    path("kayit/", views.kayit, name="kayit"),
    path("kayit/tamam/", views.kayit_tamam, name="kayit_tamam"),
    path("kayit/dogrula/<uidb64>/<token>/", views.kayit_dogrula, name="kayit_dogrula"),
    path("kayit/dogrulama-tekrar/", views.dogrulama_tekrar, name="dogrulama_tekrar"),
    path("sifre/unuttum/", views.sifre_unuttum, name="sifre_unuttum"),
    path("sifre/sifirla/<uidb64>/<token>/", views.sifre_sifirla, name="sifre_sifirla"),
    path("cikis/", auth_views.LogoutView.as_view(), name="cikis"),
    # Panel
    path("panel/", views.panel, name="panel"),
    path("panel/profil/", views.profil_duzenle, name="profil"),
    path("panel/ilan/yeni/", views.ilan_yeni, name="ilan_yeni"),
    path("panel/ilan/<int:pk>/duzenle/", views.ilan_duzenle, name="ilan_duzenle"),
    path("panel/ilan/<int:pk>/yayinla/", views.ilan_yayinla, name="ilan_yayinla"),
    path("panel/ilan/<int:pk>/kaldir/", views.ilan_kaldir, name="ilan_kaldir"),
    path("panel/ilan/<int:pk>/uzman-bulundu/", views.ilan_uzman_bulundu, name="ilan_uzman_bulundu"),
    path("panel/ilan/<int:pk>/kopyala/", views.ilan_kopyala, name="ilan_kopyala"),
]
