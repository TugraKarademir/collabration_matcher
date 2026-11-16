from django import forms
from django.contrib.auth.forms import AuthenticationForm

from .models import Ilan, Profil

ONAM_ETIKETI = "Aydınlatma ve açık rıza (onam) metnini okudum, onaylıyorum."


class OnamliGirisFormu(AuthenticationForm):
    """Akademisyen girişi: kullanıcı adı + şifre + tek onam kutusu."""

    onam = forms.BooleanField(
        label=ONAM_ETIKETI,
        error_messages={"required": "Giriş yapmak için onam metnini onaylamanız gerekir."},
    )


class OnamFormu(forms.Form):
    """Microsoft ile giriş veya onam metni güncellendiğinde gösterilen onay formu."""

    onam = forms.BooleanField(
        label=ONAM_ETIKETI,
        error_messages={"required": "Devam etmek için onam metnini onaylamanız gerekir."},
    )


class IlanForm(forms.ModelForm):
    class Meta:
        model = Ilan
        fields = [
            "baslik", "tur", "ozet", "aranan_uzmanlik", "uzman_ozellikleri", "anahtar_kelimeler",
            "beklenen_katki", "aranan_kisi_sayisi", "hedef", "hedef_tarih",
            "calisma_yontemi", "kurum_disi_kabul", "iletisim_telefon", "telefon_goster",
        ]
        widgets = {
            "ozet": forms.Textarea(attrs={"rows": 5, "maxlength": 1500}),
            "uzman_ozellikleri": forms.Textarea(attrs={"rows": 4, "maxlength": 1500}),
            "beklenen_katki": forms.Textarea(attrs={"rows": 3}),
            "hedef_tarih": forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d"),
        }

    def clean(self):
        data = super().clean()
        if data.get("telefon_goster") and not data.get("iletisim_telefon"):
            self.add_error("iletisim_telefon", "Telefonun görünmesini istiyorsanız numara girin.")
        return data


class KapatForm(forms.Form):
    kapanis_notu = forms.CharField(
        label="Kısa not (arşiv sayfasında görünür, isteğe bağlı)",
        max_length=300, required=False,
        widget=forms.TextInput(attrs={"placeholder": "Örn. İstatistik alanından bir hocamızla çalışmaya başladık."}),
    )


class ProfilForm(forms.ModelForm):
    """Hocanın düzenleyebileceği alanlar. Unvan, ad-soyad ve e-posta LDAP'tan
    geldiği için bu formda YOKTUR."""

    class Meta:
        model = Profil
        fields = ["fakulte", "bolum", "telefon", "uzmanlik_alanlari", "orcid", "akademik_profil_url"]
        widgets = {"uzmanlik_alanlari": forms.Textarea(attrs={"rows": 3})}


class HocaIceAktarForm(forms.Form):
    dosya = forms.FileField(
        label="CSV dosyası",
        help_text="Sütunlar: kullanici_adi;eposta;unvan;ad;soyad;fakulte;bolum (Excel'den 'CSV UTF-8' olarak kaydedin).",
    )
    ldap_esitle = forms.BooleanField(
        label="Bilgileri LDAP'tan da çek (LDAP açıksa)", required=False, initial=True,
    )
