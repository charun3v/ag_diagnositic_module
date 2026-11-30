from django.core.management.base import BaseCommand, CommandError
from terminology.services.topography_importer import import_icdo_topography_file


class Command(BaseCommand):
    help = 'Validate and import ICD-O topography terminology (.xlsx or .csv) into central terminology.'

    def add_arguments(self, parser):
        parser.add_argument('file_path', type=str, help='Path to validated ICD-O topography XLSX or CSV file')
        parser.add_argument('--dry-run', action='store_true', help='Validate without committing changes')
        parser.add_argument('--release-version', type=str, default='ICD-O-3 Rev.1 (2013)', help='Release version identifier')
        parser.add_argument('--edition', type=str, default='3', help='ICD-O edition')
        parser.add_argument('--revision', type=str, default='1', help='ICD-O revision')
        parser.add_argument('--source-year', type=str, default='2013', help='Source publication year')
        parser.add_argument('--no-default', action='store_true', help='Do not mark imported release as default')

    def handle(self, *args, **options):
        try:
            history = import_icdo_topography_file(
                options['file_path'],
                dry_run=options['dry_run'],
                release_version=options['release_version'],
                edition=options['edition'],
                revision=options['revision'],
                release_year=options['source_year'],
                activate_default=not options['no_default'],
            )
        except FileNotFoundError as exc:
            raise CommandError(str(exc))

        self.stdout.write(history.summary_report)
        if history.status == 'failed':
            for issue in history.issues.all()[:20]:
                self.stderr.write(f"  Row {issue.row_number} [{issue.severity}]: {issue.message}")
            raise CommandError(f"ICD-O topography import failed with {history.error_count} error(s).")
        self.stdout.write(self.style.SUCCESS(f"ICD-O topography import finished with status: {history.status}"))
