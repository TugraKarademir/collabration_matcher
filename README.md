# Araştırma Kümeleri Oluşturma Platformu

Hocalarımızın makale, proje, bildiri vb. çalışmaları için **farklı uzmanlıktaki
akademisyenlerle araştırma kümeleri oluşturmasını** sağlayan web uygulaması.
Kurum dışındaki akademisyenler de `.edu.tr` e-postalarıyla kayıt olup katılabilir.

- **Aktif İlanlar** (`/`) — giriş gerektirmez, herkes görür, ilan sahibine e-posta/telefonla ulaşır.
- **Tamamlananlar** (`/arsiv/`) — uzman bulunan ve süresi dolan ilanlar.
- **Panel** (`/panel/`) — kurumsal hesapla giriş; ilan oluştur, taslak kaydet, **yayınla**,
  düzenle, **yayından kaldır**, **uzman bulundu** olarak işaretle, kapanan ilanı yeniden aç.
- İlanlar yayından **30 gün sonra otomatik** olarak arşive düşer.
- Yönetici paneli (`/yonetim/`) — moderasyon, toplu kaldırma.

Teknoloji: Python 3.11+ · Django 5.2 · **PostgreSQL** · Gunicorn + Nginx (Linux) ·
Giriş: **LDAP / Active Directory** ve/veya **Microsoft Entra ID (Office 365)**.

Benzer platformların incelemesi: [docs/BENZER_SISTEMLER.md](docs/BENZER_SISTEMLER.md)

---

## Yerelde hızlı deneme (PostgreSQL olmadan)

```bash
python -m venv venv && source venv/bin/activate     # Windows: venv\Scripts\activate
pip install Django python-dotenv
cp .env.example .env    # sonra .env içinde: DB_ENGINE=sqlite, DJANGO_DEBUG=True
python manage.py migrate
python manage.py createsuperuser
python manage.py ornek_veri     # isteğe bağlı: demo ilanlar
python manage.py runserver
```

## Linux sunucu kurulumu (Ubuntu/Debian)

Site adresi: **https://uzmanbul.sinop.edu.tr/ortakbul/** — `.env` içinde `URL_ONEKI=/ortakbul`,
nginx tarafında `deploy/nginx.conf` (önek nginx'te silinir, Django adreslere geri ekler).

```bash
sudo apt install python3-venv python3-dev postgresql nginx libldap2-dev libsasl2-dev build-essential
sudo locale-gen tr_TR.UTF-8
sudo useradd --system --home /opt/uzmanbul --shell /usr/sbin/nologin uzmanbul
sudo git clone https://github.com/TugraKarademir/collabration_matcher.git /opt/uzmanbul
cd /opt/uzmanbul
sudo python3 -m venv venv && sudo venv/bin/pip install -r requirements.txt

# Veritabanı (şifreyi dosyada değiştirin)
sudo -u postgres psql -f deploy/postgresql_kurulum.sql

sudo cp .env.example .env && sudo nano .env      # DB, SECRET_KEY, AuthAPI/LDAP/OIDC bilgileri; URL_ONEKI=/ortakbul
sudo venv/bin/python manage.py migrate
sudo venv/bin/python manage.py createcachetable   # giriş deneme sınırı sayaçları
sudo venv/bin/python manage.py collectstatic --noinput
sudo venv/bin/python manage.py createsuperuser   # yerel yönetici hesabı
sudo chown -R uzmanbul:www-data /opt/uzmanbul && sudo chmod 600 /opt/uzmanbul/.env

# Servisler
sudo cp deploy/uzmanbul.service deploy/uzmanbul-sonlandir.service deploy/uzmanbul-sonlandir.timer /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable --now uzmanbul uzmanbul-sonlandir.timer
sudo cp deploy/nginx.conf /etc/nginx/sites-available/uzmanbul
sudo ln -s /etc/nginx/sites-available/uzmanbul /etc/nginx/sites-enabled/
sudo nginx -t && sudo systemctl reload nginx
```

## Giriş (kimlik doğrulama) ayarları — kurum BT birimi tarafından doldurulur

Kod tarafında değişiklik gerekmez; yalnızca `.env` doldurulur. İkisi birlikte de açılabilir.

### A) LDAP / Active Directory (kullanıcı adı + şifre)
```
LDAP_ENABLED=True
LDAP_SERVER_URI=ldaps://dc01.kurum.edu.tr:636
LDAP_BIND_DN=CN=svc-uzmanbul,OU=Servis,DC=kurum,DC=edu,DC=tr
LDAP_BIND_PASSWORD=...
LDAP_USER_SEARCH_BASE=OU=Akademik,DC=kurum,DC=edu,DC=tr
LDAP_USER_FILTER=(|(sAMAccountName=%(user)s)(userPrincipalName=%(user)s)(mail=%(user)s))
LDAP_REQUIRE_GROUP=CN=Akademisyenler,OU=Gruplar,DC=kurum,DC=edu,DC=tr   # isteğe bağlı
```
- Kullanıcı kurumsal kullanıcı adı **veya** e-postasıyla giriş yapabilir.
- AD'deki `givenName`, `sn`, `mail`, `title`, `department`, `telephoneNumber` alanları
  profile otomatik aktarılır (eşleşme: `ilanlar/auth.py` → `PROFIL_ESLESME`).
- Şifreler uygulamada **saklanmaz**; doğrulama her girişte AD'ye yapılır.

### B) Microsoft Entra ID / Office 365 (tek tıkla “Microsoft ile giriş”)
Azure portalında *App registration* oluşturun, Redirect URI:
`https://uzmanbul.sinop.edu.tr/ortakbul/oidc/callback/` (alt yol `URL_ONEKI` ile aynı olmalı)
```
OIDC_ENABLED=True
OIDC_TENANT_ID=...
OIDC_CLIENT_ID=...
OIDC_CLIENT_SECRET=...
KURUM_EPOSTA_ALANI=kurum.edu.tr     # yalnızca bu alan adındaki hesaplar girebilir
```

Giriş sayfasındaki bilgilendirme metni ve yardım bağlantıları:
`templates/registration/giris.html` içindeki **“Kurumun dolduracağı alan”** bölümü.

## İlan yaşam döngüsü

```
Taslak ──Yayınla──► Yayında (30 gün) ──► Süresi doldu ─┐
                       │                                ├─► Tamamlananlar sayfası
                       ├──Uzman bulundu ────────────────┘
                       └──Yayından kaldır ──► Kaldırıldı (varsayılan: arşivde görünmez)
```
- Süre sorguda da kontrol edildiği için zamanlayıcı gecikse bile süresi dolan ilan aktif sayfada görünmez.
- Kaldırılan ilanların arşivde görünmesi için: `ARSIVDE_KALDIRILANLARI_GOSTER=True`.
- Süre: `ILAN_YAYIN_SURESI_GUN=30`.
- Bitime 3 gün kala hatırlatma e-postası: zamanlayıcı komutuna `--hatirlat` ekleyin.

## Onam (açık rıza)

- Hoca sisteme girdiğinde (LDAP veya Microsoft) onam metni **açılır pencere** olarak gelir. Onaylayana kadar
  pencere kapanmaz ve hiçbir işlem (ilan oluşturma, yayınlama vb.) yapılamaz; “Onaylamıyorum” oturumu kapatır.
- Pencere yalnızca bir kez çıkar. Onay tarihi ve metin sürümü hocanın kaydına yazılır
  (Yönetim Paneli → Hocalar listesinde “Onam” sütunu).
- Metin: `templates/onam_metni.html` (hukuk biriminiz düzenleyebilir). Metni değiştirdiğinizde
  `.env` içindeki `ONAM_SURUMU` değerini 1 artırın; tüm hocalardan yeniden onay alınır.

## Kurum dışı katılımcı kaydı (`/kayit/`)

Giriş sayfasında “Sinop Üniversitesi dışından katılımcılar için kayıt” bölümü bulunur.

- **Zorunlu:** `.edu.tr` uzantılı e-posta, unvan, ad, soyad, telefon, üniversite, bölüm, program (fakülte isteğe bağlı),
  güçlü şifre, bilgilerin doğruluk beyanı ve onam. Kendi kurumumuzun adresleri (`KURUM_EPOSTA_ALANI`) ve
  öğrenci alt alan adları (`ogr.` vb.) reddedilir.
- **E-posta doğrulama:** Kayıttan sonra hesap pasiftir. E-postadaki tek kullanımlık, 48 saat geçerli bağlantıyla
  doğrulanınca giriş yapılabilir. 7 gün içinde doğrulanmayan kayıtlar zamanlayıcı tarafından silinir.
- **Bildirim:** Her yeni kayıtta ve kurum dışı katılımcının her ilan yayınında `DIS_KAYIT_BILDIRIM_EPOSTA`
  (varsayılan `ardek@sinop.edu.tr`) adresine kişi bilgileri, IP ve yönetim paneli bağlantısıyla e-posta gider.
- **Kilitli bilgiler:** Unvan, ad, soyad, e-posta, telefon, üniversite, fakülte, bölüm ve program kayıttan sonra
  hoca tarafından değiştirilemez; her ilana sabit olarak yazılır (telefon ilanda her zaman görünür).
  Gerekirse yalnızca yönetici düzeltebilir.
- **İsteğe bağlı yönetici onayı:** `DIS_KAYIT_YONETICI_ONAYI=True` ise kurum dışı hoca, yönetici
  Hocalar listesinde “Kurum dışı: yayın yetkisi ver” işlemini yapana kadar yalnızca taslak kaydedebilir.
- **Güvenlik:** IP başına kayıt sınırı, 15 dakikada 5 hatalı şifrede geçici giriş kilidi, bot tuzağı (honeypot),
  güçlü şifre kuralları, Nginx istek sınırı ve salt okunur **Güvenlik kayıtları** (Yönetim Paneli) — kayıt,
  doğrulama, giriş ve yayın olayları IP ve zamanla tutulur (1 yıl saklanır). Hesap askıya almak için
  Hocalar listesinde “pasifleştir”.
- **E-posta (SMTP) ayarları zorunludur**; aksi halde doğrulama e-postaları gönderilemez.
- Kayıt bölümünü kapatmak için: `DIS_KAYIT_ACIK=False`.

## Hoca bilgileri (LDAP'tan kilitli)

- **Ad, soyad ve kurumsal e-posta** her girişte LDAP'tan / kurum servisinden (AuthAPI) yeniden yazılır; hoca profil
  sayfasında bunları yalnızca görür, değiştiremez. İlanlardaki iletişim e-postası da her zaman bu kurumsal adrestir.
- **Unvan** kurum servisinden (AuthAPI) gelmez: hoca profil sayfasında listeden seçer ve istediği zaman değiştirebilir.
  Unvanı boş olan kullanıcı (ör. ilk girişte) unvanını kaydedene kadar yalnızca profil sayfasını kullanabilir.
  (Gerçek LDAP açıksa ve `title` doluysa unvan her girişte LDAP'taki değerle yeniden yazılır.)
- Hoca ayrıca fakülte/bölüm, telefon, uzmanlık alanları, ORCID ve akademik profil bağlantısını düzenler.
- LDAP öznitelik adları kurumunuzda farklıysa `.env` içindeki `LDAP_ATTR_*` değerlerini değiştirin.

## Hocaları elle ekleme

Üç yol var (hepsi aynı kuralları kullanır — aynı e-posta varsa yeni kayıt açılmaz, güncellenir):

1. **Yönetim Paneli → Hocalar → “CSV ile içe aktar”**: Excel'den CSV yükleyin. Örnek: [docs/ornek_hocalar.csv](docs/ornek_hocalar.csv)
   ```
   kullanici_adi;eposta;unvan;ad;soyad;fakulte;bolum
   ```
2. **Yönetim Paneli → Hocalar → “Hoca ekle”**: tek tek ekleme. LDAP kullanıcıları için şifreyi boş bırakın.
3. **Komut satırı**:
   ```bash
   python manage.py hoca_ice_aktar hocalar.csv --ldap
   ```
   `--ldap` ile her hocanın bilgileri giriş yapmasını beklemeden LDAP'tan çekilir.

- Eklenen hoca LDAP ile ilk girişinde **e-posta veya kullanıcı adı** üzerinden bu kayda bağlanır.
- LDAP'ta olmayan hocalar (misafir, emekli vb.) için Yönetim Panelinden şifre belirleyin; bu hocalar yerel şifreyle girer.
- Sisteme **yalnızca eklediğiniz hocaların** girmesini istiyorsanız: `LDAP_YENI_KULLANICI_OLUSTUR=False`.

## Yönetim Paneli (`/yonetim/`)

- Ana sayfada özet: aktif ilan, 7 gün içinde bitecek, uzman bulunan, süresi dolan, taslak, hoca ve onam vermemiş hoca sayıları; birimlere göre ilan sayısı.
- **Hocalar**: arama/filtre, ekleme, CSV içe aktarma, pasifleştirme (giriş yapamaz), yönetici yetkisi verme (“Yönetici durumu”).
- **İlanlar**: toplu işlemler — yayından kaldır, süreyi 30 gün uzat, uzman bulundu, yeniden yayınla; ilanı düzenleme.
- Yönetici olmak için: `python manage.py createsuperuser` **veya** hocanın kaydında “Yönetici durumu” ve “Süper kullanıcı” kutuları
  **veya** `.env` içinde `LDAP_YONETICI_GROUP=` ile bir AD grubu tanımlayın. Yöneticiler sitenin üst menüsünde “Yönetim Paneli” bağlantısını görür.

## Testler
```bash
DB_ENGINE=sqlite python manage.py test ilanlar
```
