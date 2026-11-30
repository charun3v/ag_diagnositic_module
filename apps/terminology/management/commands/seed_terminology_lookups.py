from django.core.management.base import BaseCommand
from terminology.services.reference_seeder import ensure_reference_lookups, seed_validated_clinical_aliases


class Command(BaseCommand):
    help = 'Seed standardised clinical lookup tables, local anatomical sites/subsites, and validated aliases.'

    def handle(self, *args, **options):
        ensure_reference_lookups()
        seed_validated_clinical_aliases()
        self.stdout.write(self.style.SUCCESS('Reference lookups, local anatomical sites, and validated aliases seeded successfully.'))
