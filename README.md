# Uzman Bul — Akademik İşbirliği Platformu

Hocalarımızın makale, proje, bildiri vb. çalışmaları için **farklı uzmanlıktaki
akademisyenleri bulmasını** sağlayan web uygulaması.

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

```bash
sudo apt install python3-venv python3-dev postgresql nginx libldap2-dev libsasl2-dev build-essential
sudo locale-gen tr_TR.UTF-8
sudo useradd --system --home /opt/uzmanbul --shell /usr/sbin/nologin uzmanbul
sudo git clone https://github.com/TugraKarademir/collabration_matcher.git /opt/uzmanbul
cd /opt/uzmanbul
sudo python3 -m venv venv && sudo venv/bin/pip install -r requirements.txt

# Veritabanı (şifreyi dosyada değiştirin)
sudo -u postgres psql -f deploy/postgresql_kurulum.sql

sudo cp .env.example .env && sudo nano .env      # DB, SECRET_KEY, LDAP/OIDC bilgileri
sudo venv/bin/python manage.py migrate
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
`https://uzmanbul.kurum.edu.tr/oidc/callback/`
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

## Testler
```bash
DB_ENGINE=sqlite python manage.py test ilanlar
```
