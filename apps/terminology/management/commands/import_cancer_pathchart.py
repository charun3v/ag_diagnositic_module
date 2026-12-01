from pathlib import Path
from django.core.management.base import BaseCommand, CommandError

from terminology.services.pathchart_importer import import_cancer_pathchart_file


class Command(BaseCommand):
    help = 'Import and reconcile Cancer PathCHART Site-Morphology-Behaviour validation lists (XLSX or CSV).'

    def add_arguments(self, parser):
        parser.add_argument('file_path', type=str, help='Path to Cancer PathCHART .xlsx or .csv file.')
        parser.add_argument('--sheet', type=str, default=None, help='Optional Excel worksheet name.')
        parser.add_argument('--dry-run', action='store_true', help='Validate workbook and reconcile without writing DB rows.')
        parser.add_argument('--batch-size', type=int, default=5000, help='Bulk insert/update batch size (default: 5000).')
        parser.add_argument('--inactive', action='store_true', help='Import releases as inactive instead of activating them.')

    def handle(self, *args, **options):
        file_path = Path(options['file_path'])
        if not file_path.exists():
            raise CommandError(f"File not found: {file_path}")

        result = import_cancer_pathchart_file(
            file_path,
            sheet_name=options['sheet'],
            dry_run=options['dry_run'],
            batch_size=options['batch_size'],
            activate_releases=not options['inactive'],
        )
        self.stdout.write(result['history'].summary_report)
        if result['errors'] > 0:
            raise CommandError(f"Cancer PathCHART import failed with {result['errors']} error(s).")
        self.stdout.write(
            self.style.SUCCESS(
                f"Done [{result['status']}] — Combinations C/U/S: "
                f"{result['combinations_created']}/{result['combinations_updated']}/{result['combinations_unchanged']}; "
                f"Validities C/U/S: "
                f"{result['validities_created']}/{result['validities_updated']}/{result['validities_unchanged']}"
            )
        )
