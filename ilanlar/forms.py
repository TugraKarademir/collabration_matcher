from django import forms

from .models import Ilan, Profil

ONAM_ETIKETI = "Aydınlatma ve açık rıza (onam) metnini okudum, onaylıyorum."


class OnamFormu(forms.Form):
    """Girişten sonra açılır pencerede gösterilen onay formu."""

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


UNVANLAR = [
    "Prof. Dr.", "Doç. Dr.", "Dr. Öğr. Üyesi", "Öğr. Gör. Dr.", "Öğr. Gör.",
    "Arş. Gör. Dr.", "Arş. Gör.", "Okt.", "Dr.", "Uzm. Dr.", "Uzm.",
]


class ProfilForm(forms.ModelForm):
    """Hocanın düzenleyebileceği alanlar. Ad-soyad ve e-posta kurumsal servisten
    geldiği için bu formda YOKTUR. Unvan servisten gelmez; hoca listeden seçer (zorunlu)."""

    unvan = forms.ChoiceField(
        label="Unvan", help_text="İlanlarınızda adınızın önünde görünür.",
        error_messages={"required": "Lütfen unvanınızı seçin."},
    )

    class Meta:
        model = Profil
        fields = ["unvan", "fakulte", "bolum", "telefon", "uzmanlik_alanlari", "orcid", "akademik_profil_url"]
        widgets = {"uzmanlik_alanlari": forms.Textarea(attrs={"rows": 3})}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["unvan"].choices = unvan_secenekleri(self.instance.unvan, "— Seçin —")


def unvan_secenekleri(mevcut, bos_etiket):
    """UNVANLAR listesi; kayıttaki farklı yazım (CSV vb.) varsa kaybolmasın diye başa eklenir."""
    secenekler = list(UNVANLAR)
    mevcut = (mevcut or "").strip()
    if mevcut and mevcut not in secenekler:
        secenekler.insert(0, mevcut)
    return [("", bos_etiket)] + [(u, u) for u in secenekler]


class YonetimProfilForm(forms.ModelForm):
    """Yönetim Paneli → Hoca ekle / düzenle sayfasındaki profil bölümü. Unvan listeden seçilir;
    boş bırakılırsa hoca ilk girişinde kendisi seçer."""

    unvan = forms.ChoiceField(label="Unvan", required=False)

    class Meta:
        model = Profil
        fields = "__all__"

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["unvan"].choices = unvan_secenekleri(
            self.instance.unvan, "— Boş (hoca ilk girişte seçer) —")


class HocaIceAktarForm(forms.Form):
    dosya = forms.FileField(
        label="CSV dosyası",
        help_text="Sütunlar: kullanici_adi;eposta;unvan;ad;soyad;fakulte;bolum (Excel'den 'CSV UTF-8' olarak kaydedin).",
    )
    ldap_esitle = forms.BooleanField(
        label="Bilgileri LDAP'tan da çek (LDAP açıksa)", required=False, initial=True,
    )
