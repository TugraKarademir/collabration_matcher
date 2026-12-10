from functools import reduce, wraps
from operator import or_

from django.conf import settings
from django.contrib import messages
from django.contrib.auth import get_user_model
from django.contrib.auth import views as auth_views
from django.contrib.auth.decorators import login_required
from django.contrib.auth.forms import SetPasswordForm
from django.core.paginator import Paginator
from django.db import transaction
from django.db.models import F, Q
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.utils.encoding import force_str
from django.utils.http import url_has_allowed_host_and_scheme, urlsafe_base64_decode
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_POST

from . import guvenlik
from .forms import (
    DisKayitFormu, DisProfilForm, DogrulamaTekrarFormu, IlanForm, KapatForm, OnamFormu, ProfilForm,
    SifreUnuttumFormu,
)
from . import giris_siniri
from .giris_siniri import SinirliGirisFormu
from .models import GuvenlikKaydi, Ilan, Profil

Olay = GuvenlikKaydi.Olay

ARAMA_ALANLARI = ["baslik", "ozet", "aranan_uzmanlik", "anahtar_kelimeler", "sahip_ad", "sahip_bolum", "hedef"]


def _filtrele(request, qs):
    q = request.GET.get("q", "").strip()
    tur = request.GET.get("tur", "")
    fakulte = request.GET.get("fakulte", "")
    if q:
        for kelime in q.split()[:6]:
            qs = qs.filter(reduce(or_, [Q(**{f"{a}__icontains": kelime}) for a in ARAMA_ALANLARI]))
    if tur in Ilan.Tur.values:
        qs = qs.filter(tur=tur)
    if fakulte:
        qs = qs.filter(sahip_fakulte=fakulte)
    return qs, {"q": q, "tur": tur, "fakulte": fakulte}


def _liste(request, qs, sablon, baslik, aktif_sayfa):
    tum = qs
    qs, filtre = _filtrele(request, qs)
    sayfa = Paginator(qs, 12).get_page(request.GET.get("sayfa"))
    fakulteler = (
        tum.exclude(sahip_fakulte="").order_by("sahip_fakulte")
        .values_list("sahip_fakulte", flat=True).distinct()
    )
    return render(request, sablon, {
        "sayfa": sayfa,
        "filtre": filtre,
        "turler": Ilan.Tur.choices,
        "fakulteler": fakulteler,
        "baslik": baslik,
        "aktif_sayfa": aktif_sayfa,
        "toplam": qs.count(),
    })


# ---------------- Herkese açık sayfalar (giriş gerekmez) ----------------

def aktif_ilanlar(request):
    qs = Ilan.objects.aktif().order_by("-yayin_tarihi")
    return _liste(request, qs, "ilanlar/liste.html", "Uzman Aranan Çalışmalar", "aktif")


def arsiv(request):
    qs = Ilan.objects.arsiv().order_by(F("kapanis_tarihi").desc(nulls_last=True), "-bitis_tarihi")
    return _liste(request, qs, "ilanlar/liste.html", "Tamamlanan ve Süresi Dolan İlanlar", "arsiv")


def ilan_detay(request, pk):
    ilan = get_object_or_404(Ilan, pk=pk)
    sahibi_mi = request.user.is_authenticated and ilan.sahibi_id == request.user.id
    if not (ilan.herkese_acik_mi or sahibi_mi or request.user.is_staff):
        raise Http404
    if not sahibi_mi:
        goruldu = request.session.setdefault("goruldu", [])
        if pk not in goruldu:
            Ilan.objects.filter(pk=pk).update(goruntulenme=F("goruntulenme") + 1)
            goruldu.append(pk)
            request.session["goruldu"] = goruldu[-200:]
    return render(request, "ilanlar/detay.html", {"ilan": ilan, "sahibi_mi": sahibi_mi})


def hakkinda(request):
    return render(request, "ilanlar/hakkinda.html")


# ---------------- Giriş ve onam ----------------

def _profil(user):
    profil, _ = Profil.objects.get_or_create(kullanici=user)
    return profil


class GirisView(auth_views.LoginView):
    """Kullanıcı adı + şifre. Onam, girişten sonra açılır pencere olarak sorulur.
    Hatalı denemeler günlüğe yazılır; çok sayıda hatalı denemede giriş geçici olarak kilitlenir."""

    template_name = "registration/giris.html"
    redirect_authenticated_user = True
    authentication_form = SinirliGirisFormu  # hatalı deneme sınırı

    def _kullanici_adi(self):
        kad = (self.request.POST.get("username") or "").strip()
        return kad.lower() if "@" in kad else kad

    def get_form_kwargs(self):
        kwargs = super().get_form_kwargs()
        if "data" in kwargs:
            veri = kwargs["data"].copy()
            veri["username"] = self._kullanici_adi()
            kwargs["data"] = veri
        return kwargs

    def post(self, request, *args, **kwargs):
        if guvenlik.giris_kilitli_mi(request, self._kullanici_adi()):
            form = self.get_form()
            return self.render_to_response(self.get_context_data(form=form, kilitli=True))
        return super().post(request, *args, **kwargs)

    def form_valid(self, form):
        guvenlik.kaydet(self.request, Olay.GIRIS, form.get_user().get_username(), form.get_user())
        return super().form_valid(form)

    def form_invalid(self, form):
        kad = self._kullanici_adi()
        guvenlik.kaydet(self.request, Olay.GIRIS_HATA, kad)
        dogrulanmamis = False
        u = get_user_model().objects.filter(username__iexact=kad, is_active=False).select_related("profil").first()
        p = getattr(u, "profil", None) if u else None
        if p and p.dis_katilimci and not p.eposta_dogrulama_tarihi and u.check_password(self.request.POST.get("password", "")):
            dogrulanmamis = True  # yalnızca şifre doğruysa söylenir (hesap varlığı sızdırılmaz)
        return self.render_to_response(self.get_context_data(form=form, dogrulanmamis=dogrulanmamis))


# ---------------- Kurum dışı katılımcı kaydı ----------------

def _dis_kayit_acik():
    if not settings.DIS_KAYIT_ACIK:
        raise Http404


@never_cache
def kayit(request):
    """Kurum dışından akademisyen kaydı: .edu.tr zorunlu, e-posta doğrulanana kadar hesap pasif."""
    _dis_kayit_acik()
    if request.user.is_authenticated:
        return redirect("panel")
    sinir_asildi = False
    if request.method == "POST":
        form = DisKayitFormu(request.POST)
        if guvenlik.kayit_siniri_asildi_mi(request):
            sinir_asildi = True
        elif form.is_valid():
            d = form.cleaned_data
            with transaction.atomic():
                user = get_user_model().objects.create_user(
                    username=d["eposta"], email=d["eposta"], password=d["sifre1"],
                    first_name=d["ad"], last_name=d["soyad"], is_active=False,
                )
                Profil.objects.create(
                    kullanici=user, kaynak=Profil.Kaynak.DIS_KAYIT, unvan=d["unvan"], telefon=d["telefon"],
                    universite=d["universite"], fakulte=d["fakulte"], bolum=d["bolum"], program=d["program"],
                    onam_tarihi=timezone.now(), onam_surumu=settings.ONAM_SURUMU,
                )
                guvenlik.kaydet(request, Olay.KAYIT, user.email, user, d["universite"])
            try:
                guvenlik.dogrulama_epostasi_gonder(request, user)
            except Exception:  # SMTP hatasında kayıt silinmez; kullanıcı yeniden isteyebilir
                guvenlik.log.exception("Doğrulama e-postası gönderilemedi: %s", user.email)
            guvenlik.yeni_kayit_bildir(request, user)
            request.session["kayit_eposta"] = user.email
            return redirect("kayit_tamam")
        else:
            guvenlik.kaydet(request, Olay.KAYIT_REDDI, request.POST.get("eposta", ""),
                            aciklama=", ".join(form.errors.keys()))
    else:
        form = DisKayitFormu()
    return render(request, "registration/kayit.html", {"form": form, "sinir_asildi": sinir_asildi, "dis_kayit": True})


def kayit_tamam(request):
    _dis_kayit_acik()
    return render(request, "registration/kayit_tamam.html", {"eposta": request.session.get("kayit_eposta", "")})


@never_cache
def kayit_dogrula(request, uidb64, token):
    _dis_kayit_acik()
    try:
        uid = force_str(urlsafe_base64_decode(uidb64))
        user = get_user_model().objects.select_related("profil").get(pk=uid)
    except (TypeError, ValueError, OverflowError, get_user_model().DoesNotExist):
        user = None
    profil = getattr(user, "profil", None) if user else None
    if user and profil and profil.dis_katilimci and profil.eposta_dogrulama_tarihi:
        messages.info(request, "E-posta adresiniz zaten doğrulanmış. Giriş yapabilirsiniz.")
        return redirect("giris")
    if user is None or profil is None or not profil.dis_katilimci or not guvenlik.dogrulama_token.check_token(user, token):
        guvenlik.kaydet(request, Olay.DOGRULAMA_HATA, getattr(user, "email", ""))
        return render(request, "registration/dogrulama_hata.html", status=400)
    if request.method != "POST":
        # E-posta güvenlik tarayıcıları bağlantıyı önceden açabildiği için doğrulama bir düğmeyle yapılır
        return render(request, "registration/dogrulama_onay.html", {"kisi": user})
    user.is_active = True
    user.save(update_fields=["is_active"])
    profil.eposta_dogrulama_tarihi = timezone.now()
    profil.save(update_fields=["eposta_dogrulama_tarihi"])
    guvenlik.kaydet(request, Olay.DOGRULAMA, user.email, user)
    messages.success(request, "E-posta adresiniz doğrulandı. Artık giriş yapabilirsiniz.")
    return redirect("giris")


@never_cache
def dogrulama_tekrar(request):
    _dis_kayit_acik()
    if request.method == "POST":
        form = DogrulamaTekrarFormu(request.POST)
        if form.is_valid():
            eposta = form.cleaned_data["eposta"].lower()
            if not guvenlik.dogrulama_tekrar_siniri_asildi_mi(request, eposta):
                guvenlik.kaydet(request, Olay.DOGRULAMA_TEKRAR, eposta)
                user = get_user_model().objects.filter(
                    email__iexact=eposta, is_active=False, profil__kaynak=Profil.Kaynak.DIS_KAYIT,
                    profil__eposta_dogrulama_tarihi__isnull=True,
                ).first()
                if user:
                    try:
                        guvenlik.dogrulama_epostasi_gonder(request, user)
                    except Exception:
                        guvenlik.log.exception("Doğrulama e-postası gönderilemedi: %s", eposta)
            # Hesabın varlığı sızdırılmaz: her durumda aynı mesaj
            messages.info(request, "Bu adresle doğrulanmamış bir kayıt varsa yeni doğrulama bağlantısı gönderildi.")
            return redirect("giris")
    else:
        form = DogrulamaTekrarFormu()
    return render(request, "registration/dogrulama_tekrar.html", {"form": form})


def _sifre_sifirlanabilir(user):
    """Yalnızca e-postası doğrulanmış, etkin kurum dışı hesaplar (kurum içi hocalar kurum şifresini kullanır)."""
    profil = getattr(user, "profil", None)
    return bool(user and user.is_active and profil and profil.dis_katilimci and profil.eposta_dogrulama_tarihi)


@never_cache
def sifre_unuttum(request):
    if request.method == "POST":
        form = SifreUnuttumFormu(request.POST)
        if form.is_valid():
            eposta = form.cleaned_data["eposta"].lower()
            if not guvenlik.sifre_siniri_asildi_mi(request, eposta):
                guvenlik.kaydet(request, Olay.SIFRE_ISTEK, eposta)
                user = get_user_model().objects.select_related("profil").filter(
                    email__iexact=eposta, profil__kaynak=Profil.Kaynak.DIS_KAYIT,
                ).first()
                if user and _sifre_sifirlanabilir(user):
                    try:
                        guvenlik.sifre_sifirlama_epostasi_gonder(request, user)
                    except Exception:
                        guvenlik.log.exception("Şifre sıfırlama e-postası gönderilemedi: %s", eposta)
            # Hesabın varlığı sızdırılmaz: her durumda aynı sayfa
            return render(request, "registration/sifre_gonderildi.html", {"eposta": eposta})
    else:
        form = SifreUnuttumFormu()
    return render(request, "registration/sifre_unuttum.html", {"form": form})


@never_cache
def sifre_sifirla(request, uidb64, token):
    try:
        uid = force_str(urlsafe_base64_decode(uidb64))
        user = get_user_model().objects.select_related("profil").get(pk=uid)
    except (TypeError, ValueError, OverflowError, get_user_model().DoesNotExist):
        user = None
    if user is None or not _sifre_sifirlanabilir(user) or not guvenlik.sifre_token.check_token(user, token):
        guvenlik.kaydet(request, Olay.SIFRE_HATA, getattr(user, "email", ""))
        return render(request, "registration/sifre_hata.html", status=400)
    form = SetPasswordForm(user, request.POST or None)
    if request.method == "POST" and form.is_valid():
        form.save()  # şifre değişince bağlantı geçersiz olur
        guvenlik.kaydet(request, Olay.SIFRE_SIFIRLANDI, user.email, user)
        giris_siniri.basarili_giris(request, user.get_username())  # hesap kilidi kalkar
        messages.success(request, "Şifreniz değiştirildi. Yeni şifrenizle giriş yapabilirsiniz.")
        return redirect("giris")
    return render(request, "registration/sifre_sifirla.html", {"form": form, "kisi": user})


@login_required
@require_POST
def onam(request):
    """Açılır penceredeki onam formunun gönderildiği adres."""
    sonraki = request.POST.get("next") or ""
    if not url_has_allowed_host_and_scheme(sonraki, {request.get_host()}):
        sonraki = ""
    if OnamFormu(request.POST).is_valid():
        _profil(request.user).onam_kaydet()
        messages.success(request, "Teşekkürler, onayınız kaydedildi.")
    else:
        messages.error(request, "Devam etmek için onam metnini onaylamanız gerekir.")
    return redirect(sonraki or "panel")


def onam_gerekli(view):
    """Onam verilmeden sayfa açılır ama üzerinde onam penceresi görünür
    (base.html); onam olmadan hiçbir işlem (POST) yapılamaz."""

    @login_required
    @wraps(view)
    def sarmalayici(request, *args, **kwargs):
        profil = _profil(request.user)
        if request.method != "GET" and not profil.onam_gecerli:
            messages.error(request, "İşlem yapabilmek için önce onam metnini onaylayın.")
            return redirect("panel")
        # Unvan kurum servisinden gelmiyor: girilene kadar yalnızca profil sayfası açılır.
        if not profil.unvan.strip() and view.__name__ != "profil_duzenle":
            messages.info(request, "Devam etmeden önce lütfen unvanınızı seçip profilinizi kaydedin.")
            return redirect("profil")
        return view(request, *args, **kwargs)

    return sarmalayici


# ---------------- Panel (giriş + onam gerekir) ----------------

def _kendi_ilani(request, pk):
    return get_object_or_404(Ilan, pk=pk, sahibi=request.user)


def _yayinla(request, ilan):
    """Yayın yetkisini kontrol ederek yayınlar. Kurum dışı katılımcı yayınlarsa bildirim gider."""
    profil = _profil(request.user)
    if not profil.yayin_yetkisi_var:
        ilan.save()
        messages.warning(request, "İlanınız taslak olarak kaydedildi. Hesabınıza yönetici tarafından yayın yetkisi "
                                  "verildiğinde yayınlayabilirsiniz.")
        return False
    ilan.yayinla()
    if profil.dis_katilimci:
        guvenlik.kaydet(request, Olay.YAYIN, request.user.email, request.user, ilan.baslik[:300])
        guvenlik.dis_ilan_yayin_bildir(request, ilan)
    return True


@onam_gerekli
def panel(request):
    profil = _profil(request.user)
    ilanlar = request.user.ilanlar.all().order_by("-olusturma_tarihi")
    oneriler = Ilan.objects.none()
    terimler = profil.uzmanlik_listesi()
    if terimler:
        kosul = reduce(or_, [
            Q(aranan_uzmanlik__icontains=t) | Q(anahtar_kelimeler__icontains=t) for t in terimler[:15]
        ])
        oneriler = Ilan.objects.aktif().filter(kosul).exclude(sahibi=request.user)[:6]
    return render(request, "panel/panel.html", {
        "ilanlar": ilanlar, "profil": profil, "oneriler": oneriler,
        "profil_eksik": not profil.dis_katilimci and not (profil.fakulte and profil.bolum and request.user.get_full_name()),
    })


@onam_gerekli
def ilan_yeni(request):
    profil = _profil(request.user)
    if not request.user.email:
        messages.error(request, "Hesabınızda kurumsal e-posta adresi bulunamadı. Lütfen yönetici ile iletişime geçin.")
        return redirect("panel")
    dis = profil.dis_katilimci
    if request.method == "POST":
        form = IlanForm(request.POST, dis_katilimci=dis)
        if form.is_valid():
            ilan = form.save(commit=False)
            ilan.sahibi = request.user
            ilan.sahip_bilgisini_guncelle()
            if "yayinla" in request.POST:
                if _yayinla(request, ilan):
                    messages.success(request, "İlanınız yayınlandı ve herkese açık sayfada görünüyor.")
            else:
                ilan.save()
                messages.info(request, "İlan taslak olarak kaydedildi.")
            return redirect("panel")
    else:
        form = IlanForm(initial={"iletisim_telefon": profil.telefon}, dis_katilimci=dis)
    return render(request, "panel/ilan_form.html", {"form": form, "yeni": True})


@onam_gerekli
def ilan_duzenle(request, pk):
    ilan = _kendi_ilani(request, pk)
    if ilan.gercek_durum not in (Ilan.Durum.TASLAK, Ilan.Durum.YAYINDA):
        messages.warning(request, "Kapanmış ilanlar düzenlenemez. 'Yeniden ilan aç' ile kopyasını oluşturabilirsiniz.")
        return redirect("panel")
    dis = _profil(request.user).dis_katilimci
    if request.method == "POST":
        form = IlanForm(request.POST, instance=ilan, dis_katilimci=dis)
        if form.is_valid():
            ilan = form.save(commit=False)
            ilan.sahip_bilgisini_guncelle()
            if "yayinla" in request.POST and ilan.durum == Ilan.Durum.TASLAK:
                if _yayinla(request, ilan):
                    messages.success(request, "İlanınız yayınlandı.")
            else:
                ilan.save()
                if dis and ilan.durum == Ilan.Durum.YAYINDA and form.changed_data:
                    degisen = [str(form.fields[a].label) for a in form.changed_data if a in form.fields]
                    guvenlik.kaydet(request, Olay.DUZENLEME, request.user.email, request.user,
                                    f"{ilan.baslik} — {', '.join(degisen)}"[:300])
                    guvenlik.dis_ilan_yayin_bildir(request, ilan, degisen_alanlar=degisen)
                messages.success(request, "Değişiklikler kaydedildi.")
            return redirect("panel")
    else:
        form = IlanForm(instance=ilan, dis_katilimci=dis)
    return render(request, "panel/ilan_form.html", {"form": form, "ilan": ilan, "yeni": False})


@onam_gerekli
@require_POST
def ilan_yayinla(request, pk):
    ilan = _kendi_ilani(request, pk)
    if ilan.durum != Ilan.Durum.TASLAK:
        messages.warning(request, "Yalnızca taslak ilanlar yayınlanabilir.")
    elif _yayinla(request, ilan):
        messages.success(request, "İlanınız yayınlandı.")
    return redirect("panel")


@onam_gerekli
@require_POST
def ilan_kaldir(request, pk):
    ilan = _kendi_ilani(request, pk)
    if ilan.gercek_durum in (Ilan.Durum.YAYINDA, Ilan.Durum.TASLAK):
        ilan.kapat(Ilan.Durum.KALDIRILDI)
        messages.success(request, "İlan yayından kaldırıldı.")
    return redirect("panel")


@onam_gerekli
def ilan_uzman_bulundu(request, pk):
    ilan = _kendi_ilani(request, pk)
    if ilan.gercek_durum != Ilan.Durum.YAYINDA:
        messages.warning(request, "Bu işlem yalnızca yayındaki ilanlar için yapılabilir.")
        return redirect("panel")
    if request.method == "POST":
        form = KapatForm(request.POST)
        if form.is_valid():
            ilan.kapat(Ilan.Durum.UZMAN_BULUNDU, form.cleaned_data["kapanis_notu"])
            messages.success(request, "Tebrikler! İlan 'uzman bulundu' olarak arşive taşındı.")
            return redirect("panel")
    else:
        form = KapatForm()
    return render(request, "panel/uzman_bulundu.html", {"ilan": ilan, "form": form})


@onam_gerekli
@require_POST
def ilan_kopyala(request, pk):
    eski = _kendi_ilani(request, pk)
    alanlar = IlanForm.Meta.fields
    yeni = Ilan(sahibi=request.user, **{a: getattr(eski, a) for a in alanlar})
    yeni.sahip_bilgisini_guncelle()
    yeni.save()
    messages.info(request, "İlanın kopyası taslak olarak oluşturuldu. Kontrol edip yayınlayabilirsiniz.")
    return redirect("ilan_duzenle", pk=yeni.pk)


@onam_gerekli
def profil_duzenle(request):
    profil = _profil(request.user)
    Form = DisProfilForm if profil.dis_katilimci else ProfilForm
    if request.method == "POST":
        form = Form(request.POST, instance=profil)
        if form.is_valid():
            form.save()
            messages.success(request, "Profiliniz güncellendi.")
            return redirect("panel")
    else:
        form = Form(instance=profil)
    return render(request, "panel/profil.html", {"form": form, "profil": profil})
