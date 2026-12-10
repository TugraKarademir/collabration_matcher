"""
Araştırma Kümeleri Oluşturma Platformu ayarları.

Tüm ortam bağımlı değerler .env dosyasından okunur (bkz. .env.example).
"""
import os
from pathlib import Path

from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent
load_dotenv(BASE_DIR / ".env")


def env(name, default=None):
    return os.environ.get(name, default)


def env_bool(name, default=False):
    return str(env(name, default)).strip().lower() in ("1", "true", "yes", "evet", "on")


def env_list(name, default=""):
    return [x.strip() for x in str(env(name, default)).split(",") if x.strip()]


SECRET_KEY = env("DJANGO_SECRET_KEY", "gelistirme-icin-guvensiz-anahtar")
DEBUG = env_bool("DJANGO_DEBUG", False)
ALLOWED_HOSTS = env_list("DJANGO_ALLOWED_HOSTS", "localhost,127.0.0.1")
CSRF_TRUSTED_ORIGINS = env_list("DJANGO_CSRF_TRUSTED_ORIGINS", "")

# Site bir alt yolda yayınlanıyorsa (ör. https://uzmanbul.sinop.edu.tr/ortakbul): URL_ONEKI=/ortakbul
# nginx bu öneki silip uygulamaya iletir (deploy/nginx.conf); Django ürettiği tüm adreslere geri ekler.
_onek = str(env("URL_ONEKI", "")).strip().strip("/")
URL_ONEKI = f"/{_onek}" if _onek else ""
if URL_ONEKI:
    FORCE_SCRIPT_NAME = URL_ONEKI
    SESSION_COOKIE_PATH = URL_ONEKI
    CSRF_COOKIE_PATH = URL_ONEKI

# --- Uygulamaya özel ayarlar ---
SITE_ADI = env("SITE_ADI", "Araştırma Kümeleri Oluşturma Platformu")
KURUM_ADI = env("KURUM_ADI", "Üniversitemiz")
KURUM_EPOSTA_ALANI = env("KURUM_EPOSTA_ALANI", "")
ILAN_YAYIN_SURESI_GUN = int(env("ILAN_YAYIN_SURESI_GUN", "30"))
ARSIVDE_KALDIRILANLARI_GOSTER = env_bool("ARSIVDE_KALDIRILANLARI_GOSTER", False)
# Onam metni değiştiğinde artırın: tüm hocalardan yeniden onay alınır.
ONAM_SURUMU = int(env("ONAM_SURUMU", "1"))

# --- Kurum dışı katılımcı kaydı (bkz. ilanlar/guvenlik.py) ---
DIS_KAYIT_ACIK = env_bool("DIS_KAYIT_ACIK", True)
# Yeni kayıt ve kurum dışı ilan yayını bildirimlerinin gideceği adres(ler), virgülle ayrılır
DIS_KAYIT_BILDIRIM_EPOSTA = env_list("DIS_KAYIT_BILDIRIM_EPOSTA", "ardek@sinop.edu.tr")
# Kurum dışı katılımcılar bilgileri hatalıysa bu adrese yazar (profil ve ilan formunda gösterilir)
DESTEK_EPOSTA = env("DESTEK_EPOSTA", "ardek@sinop.edu.tr")
# True: e-posta doğrulansa bile yönetici "Yayın yetkisi ver" demeden ilan yayınlanamaz
DIS_KAYIT_YONETICI_ONAYI = env_bool("DIS_KAYIT_YONETICI_ONAYI", False)
# Öğrenci e-posta alt alan adları (ör. ogr.xxx.edu.tr) kabul edilmez
DIS_KAYIT_YASAK_ALT_ALANLAR = env_list("DIS_KAYIT_YASAK_ALT_ALANLAR", "ogr,ogrenci,student,stu")
DIS_KAYIT_IP_SAATLIK_SINIR = int(env("DIS_KAYIT_IP_SAATLIK_SINIR", "5"))
# Deneme için: bu adresler kurum içi olsa da dış kayıt formuyla kayıt olabilir (virgülle ayrılır; boş = kapalı).
# Aynı adresli LDAP hesabı olsa bile engellenmez. Denemeler bitince boşaltın.
DIS_KAYIT_TEST_EPOSTALARI = [x.lower() for x in env_list("DIS_KAYIT_TEST_EPOSTALARI", "")]
# Doğrulanmayan kayıtlar bu kadar gün sonra silinir (ilanlari_sonlandir komutu)
DIS_KAYIT_DOGRULANMAYAN_SIL_GUN = int(env("DIS_KAYIT_DOGRULANMAYAN_SIL_GUN", "7"))
# Doğrulama bağlantısının geçerlilik süresi (saniye)
PASSWORD_RESET_TIMEOUT = int(env("DOGRULAMA_BAGLANTI_SURESI_SAAT", "48")) * 3600
# 15 dakikada aynı hesaba bu kadar hatalı şifre girilirse giriş geçici olarak kilitlenir
GIRIS_HATA_SINIRI = int(env("GIRIS_HATA_SINIRI", "5"))

LDAP_ENABLED = env_bool("LDAP_ENABLED", False)
# False: yalnızca yöneticinin önceden eklediği hocalar giriş yapabilir.
LDAP_YENI_KULLANICI_OLUSTUR = env_bool("LDAP_YENI_KULLANICI_OLUSTUR", True)
# LDAP'tan alınacak öznitelikler (kurumunuzun dizin yapısına göre değiştirin)
LDAP_ATTR_KULLANICI_ADI = env("LDAP_ATTR_KULLANICI_ADI", "sAMAccountName")
LDAP_ATTR_AD = env("LDAP_ATTR_AD", "givenName")
LDAP_ATTR_SOYAD = env("LDAP_ATTR_SOYAD", "sn")
LDAP_ATTR_EPOSTA = env("LDAP_ATTR_EPOSTA", "mail")
LDAP_ATTR_UNVAN = env("LDAP_ATTR_UNVAN", "title")
LDAP_ATTR_FAKULTE = env("LDAP_ATTR_FAKULTE", "company")
LDAP_ATTR_BOLUM = env("LDAP_ATTR_BOLUM", "department")
OIDC_ENABLED = env_bool("OIDC_ENABLED", False)

# Kurum kimlik doğrulama servisi (AuthAPI: /dualauth + /exists)
AUTHAPI_ENABLED = env_bool("AUTHAPI_ENABLED", False)
AUTHAPI_URL = env("AUTHAPI_URL", "https://api.sinop.edu.tr:7000/AuthAPI/auth")
# Giriş izni verilen userType değerleri (virgülle). Boşsa kimse AuthAPI ile giremez;
# reddedilen girişlerde gelen userType günlüğe yazılır.
AUTHAPI_IZINLI_KULLANICI_TURLERI = env_list("AUTHAPI_IZINLI_KULLANICI_TURLERI", "")
AUTHAPI_ZAMAN_ASIMI = int(env("AUTHAPI_ZAMAN_ASIMI", "10"))
AUTHAPI_SSL_DOGRULA = env_bool("AUTHAPI_SSL_DOGRULA", True)

INSTALLED_APPS = [
    "ilanlar.apps.YonetimAdminConfig",  # özel yönetim paneli
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "django.contrib.humanize",
    "ilanlar",
]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.locale.LocaleMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]

ROOT_URLCONF = "config.urls"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [BASE_DIR / "templates"],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
                "ilanlar.context_processors.site_bilgisi",
            ],
        },
    },
]

WSGI_APPLICATION = "config.wsgi.application"

# --- Veritabanı: PostgreSQL (geliştirme için sqlite seçeneği) ---
if env("DB_ENGINE", "postgresql") == "sqlite":
    DATABASES = {
        "default": {
            "ENGINE": "django.db.backends.sqlite3",
            "NAME": BASE_DIR / "db.sqlite3",
        }
    }
else:
    DATABASES = {
        "default": {
            "ENGINE": "django.db.backends.postgresql",
            "NAME": env("DB_NAME", "uzmanbul"),
            "USER": env("DB_USER", "uzmanbul"),
            "PASSWORD": env("DB_PASSWORD", ""),
            "HOST": env("DB_HOST", "127.0.0.1"),
            "PORT": env("DB_PORT", "5432"),
            "CONN_MAX_AGE": 60,
        }
    }

DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

# --- Kimlik doğrulama ---
# ModelBackend her zaman açık: yerel yönetici (createsuperuser) hesabı için.
AUTHENTICATION_BACKENDS = ["django.contrib.auth.backends.ModelBackend"]

if LDAP_ENABLED:
    import ldap
    from django_auth_ldap.config import ActiveDirectoryGroupType, LDAPSearch

    AUTH_LDAP_SERVER_URI = env("LDAP_SERVER_URI")
    AUTH_LDAP_BIND_DN = env("LDAP_BIND_DN", "")
    AUTH_LDAP_BIND_PASSWORD = env("LDAP_BIND_PASSWORD", "")
    AUTH_LDAP_START_TLS = env_bool("LDAP_START_TLS", False)
    AUTH_LDAP_USER_SEARCH = LDAPSearch(
        env("LDAP_USER_SEARCH_BASE"),
        ldap.SCOPE_SUBTREE,
        env("LDAP_USER_FILTER", "(sAMAccountName=%(user)s)"),
    )
    # AD özniteliklerinden kullanıcı bilgisi doldurma (her girişte güncellenir)
    AUTH_LDAP_USER_ATTR_MAP = {
        "first_name": LDAP_ATTR_AD,
        "last_name": LDAP_ATTR_SOYAD,
        "email": LDAP_ATTR_EPOSTA,
    }
    AUTH_LDAP_ALWAYS_UPDATE_USER = True
    AUTH_LDAP_CONNECTION_OPTIONS = {
        ldap.OPT_REFERRALS: 0,  # Active Directory için gerekli
        ldap.OPT_NETWORK_TIMEOUT: 10,
    }
    if env("LDAP_CA_CERT_FILE"):
        AUTH_LDAP_GLOBAL_OPTIONS = {ldap.OPT_X_TLS_CACERTFILE: env("LDAP_CA_CERT_FILE")}
    if env("LDAP_REQUIRE_GROUP") or env("LDAP_YONETICI_GROUP"):
        AUTH_LDAP_GROUP_SEARCH = LDAPSearch(
            env("LDAP_GROUP_SEARCH_BASE", env("LDAP_USER_SEARCH_BASE")),
            ldap.SCOPE_SUBTREE, "(objectClass=group)",
        )
        AUTH_LDAP_GROUP_TYPE = ActiveDirectoryGroupType()
    if env("LDAP_REQUIRE_GROUP"):
        AUTH_LDAP_REQUIRE_GROUP = env("LDAP_REQUIRE_GROUP")
    if env("LDAP_YONETICI_GROUP"):
        # Bu AD grubundaki kişiler otomatik olarak yönetim paneline erişir
        AUTH_LDAP_USER_FLAGS_BY_GROUP = {
            "is_staff": env("LDAP_YONETICI_GROUP"),
            "is_superuser": env("LDAP_YONETICI_GROUP"),
        }
    AUTHENTICATION_BACKENDS.insert(0, "ilanlar.auth.KurumLDAPBackend")

if AUTHAPI_ENABLED:
    AUTHENTICATION_BACKENDS.insert(0, "ilanlar.auth.KurumAPIBackend")

if OIDC_ENABLED:
    INSTALLED_APPS.append("mozilla_django_oidc")
    _tenant = env("OIDC_TENANT_ID")
    OIDC_RP_CLIENT_ID = env("OIDC_CLIENT_ID")
    OIDC_RP_CLIENT_SECRET = env("OIDC_CLIENT_SECRET")
    OIDC_RP_SIGN_ALGO = "RS256"
    OIDC_RP_SCOPES = "openid email profile"
    OIDC_OP_AUTHORIZATION_ENDPOINT = f"https://login.microsoftonline.com/{_tenant}/oauth2/v2.0/authorize"
    OIDC_OP_TOKEN_ENDPOINT = f"https://login.microsoftonline.com/{_tenant}/oauth2/v2.0/token"
    OIDC_OP_USER_ENDPOINT = "https://graph.microsoft.com/oidc/userinfo"
    OIDC_OP_JWKS_ENDPOINT = f"https://login.microsoftonline.com/{_tenant}/discovery/v2.0/keys"
    AUTHENTICATION_BACKENDS.insert(0, "ilanlar.auth.KurumOIDCBackend")

# Giriş deneme sınırı (ilanlar/giris_siniri.py). Sayaçlar önbellekte; sunucuda PostgreSQL tablosu
# kullanılır ki tüm gunicorn işçileri aynı sayacı görsün (kurulumda: manage.py createcachetable).
GIRIS_HESAP_LIMIT = int(env("GIRIS_HESAP_LIMIT", "5"))
GIRIS_IP_LIMIT = int(env("GIRIS_IP_LIMIT", "20"))
GIRIS_KILIT_DAKIKA = int(env("GIRIS_KILIT_DAKIKA", "15"))
CACHES = {
    "default": {
        "BACKEND": "django.core.cache.backends.db.DatabaseCache",
        "LOCATION": "uzmanbul_onbellek",
    }
}

LOGIN_URL = "giris"
LOGIN_REDIRECT_URL = "panel"
LOGOUT_REDIRECT_URL = "aktif_ilanlar"

AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"},
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator", "OPTIONS": {"min_length": 10}},
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]

# --- Yerelleştirme ---
LANGUAGE_CODE = "tr"
TIME_ZONE = "Europe/Istanbul"
USE_I18N = True
USE_TZ = True

# --- Statik dosyalar ---
STATIC_URL = f"{URL_ONEKI}/static/"
STATICFILES_DIRS = [BASE_DIR / "static"]
STATIC_ROOT = BASE_DIR / "staticfiles"

# --- E-posta ---
# EMAIL_BACKEND .env ile zorlanabilir (örn. yerelde DEBUG açıkken gerçek gönderim denemek için)
EMAIL_BACKEND = env("EMAIL_BACKEND", "") or (
    "django.core.mail.backends.console.EmailBackend"
    if DEBUG or not env("EMAIL_HOST_USER")
    else "django.core.mail.backends.smtp.EmailBackend"
)
EMAIL_HOST = env("EMAIL_HOST", "localhost")
EMAIL_PORT = int(env("EMAIL_PORT", "587"))
EMAIL_HOST_USER = env("EMAIL_HOST_USER", "")
EMAIL_HOST_PASSWORD = env("EMAIL_HOST_PASSWORD", "")
EMAIL_USE_TLS = env_bool("EMAIL_USE_TLS", True)
EMAIL_TIMEOUT = int(env("EMAIL_TIMEOUT", "15"))  # SMTP takılırsa istek sonsuza dek beklemesin
DEFAULT_FROM_EMAIL = env("DEFAULT_FROM_EMAIL", "uzmanbul@localhost")

# --- Üretim güvenliği ---
if not DEBUG:
    SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")
    SESSION_COOKIE_SECURE = True
    CSRF_COOKIE_SECURE = True
    SECURE_CONTENT_TYPE_NOSNIFF = True
    SECURE_REFERRER_POLICY = "same-origin"
    SECURE_HSTS_SECONDS = int(env("SECURE_HSTS_SECONDS", "31536000"))
    X_FRAME_OPTIONS = "DENY"
    SESSION_COOKIE_HTTPONLY = True

SESSION_COOKIE_AGE = 60 * 60 * 8  # 8 saat

LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "handlers": {"console": {"class": "logging.StreamHandler"}},
    "loggers": {
        "django_auth_ldap": {"handlers": ["console"], "level": "INFO"},
        "ilanlar": {"handlers": ["console"], "level": "INFO"},
    },
}
