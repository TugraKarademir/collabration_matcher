from django import forms

from .models import Ilan, Profil


class IlanForm(forms.ModelForm):
    class Meta:
        model = Ilan
        fields = [
            "baslik", "tur", "ozet", "aranan_uzmanlik", "anahtar_kelimeler",
            "beklenen_katki", "aranan_kisi_sayisi", "hedef", "hedef_tarih",
            "calisma_yontemi", "kurum_disi_kabul",
            "iletisim_eposta", "iletisim_telefon", "telefon_goster",
        ]
        widgets = {
            "ozet": forms.Textarea(attrs={"rows": 5}),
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
    first_name = forms.CharField(label="Ad", max_length=150)
    last_name = forms.CharField(label="Soyad", max_length=150)

    class Meta:
        model = Profil
        fields = ["unvan", "fakulte", "bolum", "telefon", "uzmanlik_alanlari", "orcid", "akademik_profil_url"]
        widgets = {"uzmanlik_alanlari": forms.Textarea(attrs={"rows": 3})}

    def __init__(self, *args, user=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.user = user
        if user:
            self.fields["first_name"].initial = user.first_name
            self.fields["last_name"].initial = user.last_name

    def save(self, commit=True):
        profil = super().save(commit)
        if self.user:
            self.user.first_name = self.cleaned_data["first_name"]
            self.user.last_name = self.cleaned_data["last_name"]
            self.user.save(update_fields=["first_name", "last_name"])
        return profil
