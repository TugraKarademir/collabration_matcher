"""
Süresi dolan ilanları 'Süresi doldu' durumuna alır (arşiv sayfasına düşer).
Linux'ta systemd timer veya cron ile saatlik çalıştırılır:
    python manage.py ilanlari_sonlandir
İsteğe bağlı: --hatirlat ile bitimine 3 gün kalan ilan sahiplerine e-posta gönderir.
Ayrıca DIS_KAYIT_DOGRULANMAYAN_SIL_GUN günden eski, e-postası doğrulanmamış kurum dışı
kayıtları siler ve 1 yıldan eski güvenlik kayıtlarını temizler.
"""
from datetime import timedelta

from django.conf import settings
from django.core.mail import send_mail
from django.core.management.base import BaseCommand
from django.utils import timezone

from django.contrib.auth import get_user_model

from ilanlar.models import GuvenlikKaydi, Ilan, Profil


class Command(BaseCommand):
    help = "Yayın süresi dolan ilanları arşive taşır."

    def add_arguments(self, parser):
        parser.add_argument("--hatirlat", action="store_true",
                            help="Bitimine 3 gün kalan ilanların sahiplerine e-posta gönder.")

    def handle(self, *args, **opts):
        simdi = timezone.now()
        sayi = Ilan.objects.filter(durum=Ilan.Durum.YAYINDA, bitis_tarihi__lte=simdi).update(
            durum=Ilan.Durum.SURESI_DOLDU, kapanis_tarihi=simdi
        )
        self.stdout.write(f"{sayi} ilanın süresi doldu ve arşive taşındı.")

        eski = simdi - timedelta(days=settings.DIS_KAYIT_DOGRULANMAYAN_SIL_GUN)
        silinen, _ = get_user_model().objects.filter(
            is_active=False, date_joined__lt=eski, last_login__isnull=True,
            profil__kaynak=Profil.Kaynak.DIS_KAYIT, profil__eposta_dogrulama_tarihi__isnull=True,
        ).delete()
        if silinen:
            self.stdout.write(f"Doğrulanmamış kurum dışı kayıtlar silindi ({silinen} kayıt).")
        GuvenlikKaydi.objects.filter(tarih__lt=simdi - timedelta(days=365)).delete()

        if opts["hatirlat"]:
            yakinda = Ilan.objects.aktif().filter(
                bitis_tarihi__gt=simdi + timedelta(days=2), bitis_tarihi__lte=simdi + timedelta(days=3)
            )
            for ilan in yakinda:
                send_mail(
                    f"[{settings.SITE_ADI}] İlanınızın süresi 3 gün içinde dolacak",
                    f"Sayın {ilan.sahip_ad},\n\n\"{ilan.baslik}\" başlıklı ilanınız "
                    f"{timezone.localtime(ilan.bitis_tarihi):%d.%m.%Y} tarihinde yayından kalkacaktır.\n"
                    "Uzman bulduysanız panelinizden 'Uzman bulundu' olarak işaretleyebilirsiniz.",
                    settings.DEFAULT_FROM_EMAIL,
                    [ilan.iletisim_eposta],
                    fail_silently=True,
                )
            self.stdout.write(f"{yakinda.count()} hatırlatma e-postası gönderildi.")
