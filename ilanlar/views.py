from functools import reduce, wraps
from operator import or_

from django.contrib import messages
from django.contrib.auth import views as auth_views
from django.contrib.auth.decorators import login_required
from django.core.paginator import Paginator
from django.db.models import F, Q
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.http import require_POST

from .forms import IlanForm, KapatForm, OnamFormu, ProfilForm
from .giris_siniri import SinirliGirisFormu
from .models import Ilan, Profil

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
    """Kullanıcı adı + şifre. Onam, girişten sonra açılır pencere olarak sorulur."""

    template_name = "registration/giris.html"
    redirect_authenticated_user = True
    authentication_form = SinirliGirisFormu  # hatalı deneme sınırı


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
        "profil_eksik": not (profil.fakulte and profil.bolum and request.user.get_full_name()),
    })


@onam_gerekli
def ilan_yeni(request):
    profil = _profil(request.user)
    if not request.user.email:
        messages.error(request, "Hesabınızda kurumsal e-posta adresi bulunamadı. Lütfen yönetici ile iletişime geçin.")
        return redirect("panel")
    if request.method == "POST":
        form = IlanForm(request.POST)
        if form.is_valid():
            ilan = form.save(commit=False)
            ilan.sahibi = request.user
            ilan.sahip_bilgisini_guncelle()
            if "yayinla" in request.POST:
                ilan.yayinla()
                messages.success(request, "İlanınız yayınlandı ve herkese açık sayfada görünüyor.")
            else:
                ilan.save()
                messages.info(request, "İlan taslak olarak kaydedildi.")
            return redirect("panel")
    else:
        form = IlanForm(initial={"iletisim_telefon": profil.telefon})
    return render(request, "panel/ilan_form.html", {"form": form, "yeni": True})


@onam_gerekli
def ilan_duzenle(request, pk):
    ilan = _kendi_ilani(request, pk)
    if ilan.gercek_durum not in (Ilan.Durum.TASLAK, Ilan.Durum.YAYINDA):
        messages.warning(request, "Kapanmış ilanlar düzenlenemez. 'Yeniden ilan aç' ile kopyasını oluşturabilirsiniz.")
        return redirect("panel")
    if request.method == "POST":
        form = IlanForm(request.POST, instance=ilan)
        if form.is_valid():
            ilan = form.save(commit=False)
            ilan.sahip_bilgisini_guncelle()
            if "yayinla" in request.POST and ilan.durum == Ilan.Durum.TASLAK:
                ilan.yayinla()
                messages.success(request, "İlanınız yayınlandı.")
            else:
                ilan.save()
                messages.success(request, "Değişiklikler kaydedildi.")
            return redirect("panel")
    else:
        form = IlanForm(instance=ilan)
    return render(request, "panel/ilan_form.html", {"form": form, "ilan": ilan, "yeni": False})


@onam_gerekli
@require_POST
def ilan_yayinla(request, pk):
    ilan = _kendi_ilani(request, pk)
    if ilan.durum != Ilan.Durum.TASLAK:
        messages.warning(request, "Yalnızca taslak ilanlar yayınlanabilir.")
    else:
        ilan.yayinla()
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
    if request.method == "POST":
        form = ProfilForm(request.POST, instance=profil)
        if form.is_valid():
            form.save()
            messages.success(request, "Profiliniz güncellendi.")
            return redirect("panel")
    else:
        form = ProfilForm(instance=profil)
    return render(request, "panel/profil.html", {"form": form, "profil": profil})
