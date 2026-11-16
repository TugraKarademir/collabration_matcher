"""Hocaların toplu (CSV) olarak sisteme eklenmesi.

CSV sütunları (başlık satırı zorunlu, ayraç ; veya ,):
    kullanici_adi;eposta;unvan;ad;soyad;fakulte;bolum
- kullanici_adi: AD kullanıcı adı (sAMAccountName). Boşsa e-postanın @ öncesi kullanılır.
- eposta: kurumsal e-posta (zorunlu). LDAP girişinde hoca bu e-postayla eşleştirilir.
Mevcut hoca (aynı e-posta / kullanıcı adı) varsa bilgileri güncellenir, yenisi açılmaz.
"""
import csv
import io

from django.conf import settings
from django.contrib.auth import get_user_model
from django.db import transaction

from .auth import mevcut_kullaniciyi_bul
from .models import Profil

SUTUNLAR = ["kullanici_adi", "eposta", "unvan", "ad", "soyad", "fakulte", "bolum"]


def _metni_coz(veri):
    if isinstance(veri, str):
        return veri
    for kod in ("utf-8-sig", "cp1254"):
        try:
            return veri.decode(kod)
        except UnicodeDecodeError:
            continue
    return veri.decode("latin-1")


def hocalari_ice_aktar(veri, ldap_esitle=False):
    metin = _metni_coz(veri)
    ilk_satir = metin.splitlines()[0] if metin.strip() else ""
    ayrac = ";" if ilk_satir.count(";") >= ilk_satir.count(",") else ","
    okuyucu = csv.DictReader(io.StringIO(metin), delimiter=ayrac)
    okuyucu.fieldnames = [(f or "").strip().lower() for f in (okuyucu.fieldnames or [])]
    if "eposta" not in okuyucu.fieldnames:
        return {"eklenen": 0, "guncellenen": 0, "hatalar": ["Başlık satırında 'eposta' sütunu bulunamadı."]}

    User = get_user_model()
    rapor = {"eklenen": 0, "guncellenen": 0, "hatalar": []}
    ldap_backend = None
    if ldap_esitle and settings.LDAP_ENABLED:
        from .auth import KurumLDAPBackend
        ldap_backend = KurumLDAPBackend()

    for no, satir in enumerate(okuyucu, start=2):
        s = {k: (satir.get(k) or "").strip() for k in SUTUNLAR}
        eposta = s["eposta"].lower()
        if not eposta or "@" not in eposta:
            rapor["hatalar"].append(f"{no}. satır: geçerli e-posta yok, atlandı.")
            continue
        kad = (s["kullanici_adi"] or eposta.split("@")[0]).lower()
        with transaction.atomic():
            user = mevcut_kullaniciyi_bul(eposta, kad)
            if user is None:
                user = User(username=kad, email=eposta)
                user.set_unusable_password()  # şifre LDAP'tan doğrulanır
                rapor["eklenen"] += 1
            else:
                rapor["guncellenen"] += 1
            user.email = eposta
            if s["ad"]:
                user.first_name = s["ad"]
            if s["soyad"]:
                user.last_name = s["soyad"]
            user.is_active = True
            user.save()
            profil, _ = Profil.objects.get_or_create(kullanici=user)
            if s["unvan"]:
                profil.unvan = s["unvan"]
            if s["fakulte"]:
                profil.fakulte = s["fakulte"]
            if s["bolum"]:
                profil.bolum = s["bolum"]
            profil.save()
        if ldap_backend is not None:
            try:
                if ldap_backend.populate_user(kad) is None:
                    rapor["hatalar"].append(f"{no}. satır: {kad} LDAP'ta bulunamadı (elle girilen bilgiler kullanılacak).")
            except Exception as hata:  # LDAP bağlantı hatası içe aktarmayı durdurmasın
                rapor["hatalar"].append(f"{no}. satır: LDAP hatası: {hata}")
    return rapor
