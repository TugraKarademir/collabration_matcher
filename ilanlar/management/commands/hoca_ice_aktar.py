"""Hocaları CSV dosyasından toplu ekler.

    python manage.py hoca_ice_aktar hocalar.csv
    python manage.py hoca_ice_aktar hocalar.csv --ldap     # bilgileri LDAP'tan da çek

Örnek dosya: docs/ornek_hocalar.csv
"""
from django.core.management.base import BaseCommand

from ilanlar.ice_aktar import hocalari_ice_aktar


class Command(BaseCommand):
    help = "Hocaları CSV dosyasından sisteme ekler / günceller."

    def add_arguments(self, parser):
        parser.add_argument("dosya")
        parser.add_argument("--ldap", action="store_true", help="Her hocanın bilgilerini LDAP'tan da çek.")

    def handle(self, *args, **opts):
        with open(opts["dosya"], "rb") as f:
            rapor = hocalari_ice_aktar(f.read(), ldap_esitle=opts["ldap"])
        self.stdout.write(self.style.SUCCESS(
            f"{rapor['eklenen']} hoca eklendi, {rapor['guncellenen']} hoca güncellendi."))
        for h in rapor["hatalar"]:
            self.stdout.write(self.style.WARNING(h))
