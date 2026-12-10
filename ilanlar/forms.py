import re

from django import forms
from django.conf import settings
from django.contrib.auth import get_user_model, password_validation
from django.contrib.auth.models import User

from . import guvenlik
from .models import Ilan, Profil

TELEFON_DESENI = re.compile(r"^(\+90|0)?\s*\(?5\d{2}\)?[\s-]*\d{3}[\s-]*\d{2}[\s-]*\d{2}$|^(\+90|0)?\s*\(?[2-4]\d{2}\)?[\s-]*\d{3}[\s-]*\d{2}[\s-]*\d{2}$")
AD_DESENI = re.compile(r"^[A-Za-zÇĞİÖŞÜçğıöşüÂâÎîÛû' .-]{2,}$")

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

    def __init__(self, *args, dis_katilimci=False, **kwargs):
        super().__init__(*args, **kwargs)
        if dis_katilimci:
            # Kurum dışı katılımcıda telefon kayıttaki numaradır ve ilanda sabit gösterilir
            for alan in ("iletisim_telefon", "telefon_goster"):
                self.fields.pop(alan)

    def clean_baslik(self):
        return _temiz(self.cleaned_data["baslik"])  # tek satır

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


class DisProfilForm(forms.ModelForm):
    """Kurum dışı katılımcının düzenleyebileceği alanlar. Kimlik, iletişim ve kurum
    bilgileri (unvan, ad, soyad, e-posta, telefon, üniversite, fakülte, bölüm, program)
    kayıtta girilir ve ilanlara sabit olarak yazılır; bu formda YOKTUR."""

    class Meta:
        model = Profil
        fields = ["uzmanlik_alanlari", "orcid", "akademik_profil_url"]
        widgets = {"uzmanlik_alanlari": forms.Textarea(attrs={"rows": 3})}


def _temiz(metin):
    return " ".join((metin or "").split())


class DisKayitFormu(forms.Form):
    """Kurum dışından akademisyen kaydı. Tüm kimlik ve kurum alanları zorunludur."""

    unvan = forms.ChoiceField(
        label="Unvan", choices=[("", "— Seçin —")] + [(u, u) for u in UNVANLAR],
        error_messages={"required": "Lütfen unvanınızı seçin."},
    )
    ad = forms.CharField(label="Ad", max_length=60)
    soyad = forms.CharField(label="Soyad", max_length=60)
    eposta = forms.EmailField(
        label="Kurumsal e-posta (.edu.tr)", max_length=254,
        help_text="Yalnızca üniversitenizin .edu.tr uzantılı e-posta adresi kabul edilir. Doğrulama bağlantısı bu adrese gönderilir.",
    )
    telefon = forms.CharField(label="Telefon", max_length=20, help_text="Örn. 0532 123 45 67. İlanlarınızda iletişim için gösterilir.")
    universite = forms.CharField(label="Üniversite", max_length=200)
    fakulte = forms.CharField(label="Fakülte / Enstitü / YO", max_length=150, required=False)
    bolum = forms.CharField(label="Bölüm / Anabilim Dalı", max_length=150)
    program = forms.CharField(label="Program / Bilim Dalı", max_length=150)
    sifre1 = forms.CharField(label="Şifre", strip=False, widget=forms.PasswordInput(attrs={"autocomplete": "new-password"}),
                             help_text="En az 10 karakter; yaygın veya yalnızca rakamdan oluşan şifreler kabul edilmez.")
    sifre2 = forms.CharField(label="Şifre (tekrar)", strip=False, widget=forms.PasswordInput(attrs={"autocomplete": "new-password"}))
    beyan = forms.BooleanField(
        label="Yukarıdaki bilgilerin doğru olduğunu, bu bilgilerin ilanlarımda sabit olarak yer alacağını "
              "ve sonradan tarafımca değiştirilemeyeceğini kabul ederim.",
        error_messages={"required": "Kayıt için bilgilerin doğruluğunu beyan etmeniz gerekir."},
    )
    onam = forms.BooleanField(
        label=ONAM_ETIKETI,
        error_messages={"required": "Kayıt için onam metnini onaylamanız gerekir."},
    )
    # Bal küpü (honeypot): gerçek kullanıcı görmez; dolduran bot kaydı reddedilir
    web_sitesi = forms.CharField(
        required=False, label="Bu alanı boş bırakın",
        widget=forms.TextInput(attrs={"tabindex": "-1", "autocomplete": "off"}),
    )

    def clean_eposta(self):
        eposta = self.cleaned_data["eposta"].strip().lower()
        if guvenlik.kendi_kurumumuz_mu(eposta):
            raise forms.ValidationError(
                f"{settings.KURUM_ADI} personeli bu formla kayıt olamaz; kurumsal kullanıcı adı ve şifrenizle giriş yapın."
            )
        if not guvenlik.edu_tr_mi(eposta):
            raise forms.ValidationError("Yalnızca .edu.tr uzantılı üniversite e-posta adresleriyle kayıt olunabilir.")
        if guvenlik.ogrenci_adresi_mi(eposta):
            raise forms.ValidationError("Öğrenci e-posta adresleriyle kayıt olunamaz; akademik personel adresinizi kullanın.")
        User = get_user_model()
        # Deneme adresinde aynı e-postalı LDAP hesabı engel değildir; yalnızca önceki dış kayıt engeller.
        ayni_eposta = User.objects.filter(email__iexact=eposta).exists() and not guvenlik.test_adresi_mi(eposta)
        if ayni_eposta or User.objects.filter(username__iexact=eposta).exists():
            raise forms.ValidationError(
                "Bu e-posta adresiyle zaten bir kayıt var. Giriş yapmayı deneyin veya doğrulama e-postasını yeniden isteyin."
            )
        return eposta

    def clean_telefon(self):
        telefon = _temiz(self.cleaned_data["telefon"])
        if not TELEFON_DESENI.match(telefon):
            raise forms.ValidationError("Geçerli bir Türkiye telefon numarası girin (örn. 0532 123 45 67 veya 0368 271 55 16).")
        return telefon

    def _ad_alani(self, alan):
        deger = _temiz(self.cleaned_data[alan])
        if not AD_DESENI.match(deger):
            raise forms.ValidationError("Yalnızca harf kullanın.")
        return deger

    def clean_ad(self):
        return self._ad_alani("ad")

    def clean_soyad(self):
        return self._ad_alani("soyad")

    def clean_unvan(self):
        return _temiz(self.cleaned_data["unvan"])

    def clean_universite(self):
        deger = _temiz(self.cleaned_data["universite"])
        if len(deger) < 5:
            raise forms.ValidationError("Üniversitenizin tam adını yazın.")
        return deger

    def clean_bolum(self):
        return _temiz(self.cleaned_data["bolum"])

    def clean_program(self):
        return _temiz(self.cleaned_data["program"])

    def clean_fakulte(self):
        return _temiz(self.cleaned_data["fakulte"])

    def clean(self):
        data = super().clean()
        if data.get("web_sitesi"):
            raise forms.ValidationError("Kayıt alınamadı.")
        s1, s2 = data.get("sifre1"), data.get("sifre2")
        if s1 and s2 and s1 != s2:
            self.add_error("sifre2", "Şifreler eşleşmiyor.")
        elif s1:
            gecici = User(username=data.get("eposta") or "", email=data.get("eposta") or "",
                          first_name=data.get("ad") or "", last_name=data.get("soyad") or "")
            try:
                password_validation.validate_password(s1, gecici)
            except forms.ValidationError as e:
                self.add_error("sifre1", e)
        return data


class DogrulamaTekrarFormu(forms.Form):
    eposta = forms.EmailField(label="Kayıt olduğunuz e-posta adresi")


class SifreUnuttumFormu(forms.Form):
    eposta = forms.EmailField(label="Kayıt olduğunuz e-posta adresi")


class HocaIceAktarForm(forms.Form):
    dosya = forms.FileField(
        label="CSV dosyası",
        help_text="Sütunlar: kullanici_adi;eposta;unvan;ad;soyad;fakulte;bolum (Excel'den 'CSV UTF-8' olarak kaydedin).",
    )
    ldap_esitle = forms.BooleanField(
        label="Bilgileri LDAP'tan da çek (LDAP açıksa)", required=False, initial=True,
    )
