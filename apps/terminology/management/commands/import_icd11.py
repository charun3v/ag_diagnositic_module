from django.core.management.base import BaseCommand, CommandError
from terminology.services.importers import import_icd11_workbook


class Command(BaseCommand):
    help = 'Validate and import ICD-11 MMS SimpleTabulation Excel workbook into central terminology.'

    def add_arguments(self, parser):
        parser.add_argument('file_path', type=str, help='Path to SimpleTabulation-ICD-11-MMS Excel file')
        parser.add_argument('--dry-run', action='store_true', help='Validate workbook without committing terminology changes')
        parser.add_argument('--source-version', type=str, default=None, help='Optional override for source release version')
        parser.add_argument('--keep-previous-active', action='store_true', help='Keep earlier imported versions active for search')

    def handle(self, *args, **options):
        try:
            history = import_icd11_workbook(
                options['file_path'],
                dry_run=options['dry_run'],
                source_version=options['source_version'],
                deactivate_previous=not options['keep_previous_active'],
            )
        except FileNotFoundError as exc:
            raise CommandError(str(exc))

        self.stdout.write(history.summary_report)
        if history.status == 'failed':
            for issue in history.issues.all()[:20]:
                self.stderr.write(f"  Row {issue.row_number} [{issue.severity}]: {issue.message}")
            raise CommandError(f"ICD-11 import failed with {history.error_count} error(s).")
        self.stdout.write(self.style.SUCCESS(f"ICD-11 import finished with status: {history.status}"))
