from pathlib import Path
from django.conf import settings
from django.core.management.base import BaseCommand

from terminology.services.mapping_service import (
    generate_mapping_review_report,
    propose_local_to_icdo_mappings,
    seed_topography_aliases_and_variants,
)
from terminology.services.topography_importer import sync_phase1_releases


class Command(BaseCommand):
    help = 'Seed approved topography spelling/abbreviation variants, propose local-to-ICD-O mappings, and write review report.'

    def handle(self, *args, **options):
        sync_phase1_releases()
        aliases_added = seed_topography_aliases_and_variants()
        counts = propose_local_to_icdo_mappings()
        report_path = Path(settings.BASE_DIR) / 'reference_data' / 'local_to_icdo_mapping_review_report.md'
        generate_mapping_review_report(report_path)
        self.stdout.write(self.style.SUCCESS(
            f"Added {aliases_added} topography variants/aliases; reviewed {counts['sites_processed']} sites and "
            f"{counts['subsites_processed']} subsites. Report written to {report_path}"
        ))
