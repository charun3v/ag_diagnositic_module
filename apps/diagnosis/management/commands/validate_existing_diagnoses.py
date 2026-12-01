from collections import Counter
from django.core.management.base import BaseCommand

from diagnosis.models import PatientDiagnosis
from diagnosis.services import apply_pathchart_validation_to_details
from terminology.services.pathchart_validator import validate_site_morphology_behaviour


class Command(BaseCommand):
    help = (
        'Retrospectively validate existing active oncology PatientDiagnosis records against '
        'diagnosis-year Cancer PathCHART releases without modifying clinical diagnoses or dates.'
    )

    def add_arguments(self, parser):
        parser.add_argument('--dry-run', action='store_true', help='Report discrepancies without modifying DB records.')
        parser.add_argument('--only-year', type=int, default=None, help='Only evaluate diagnoses from this calendar year.')
        parser.add_argument('--diagnosis-id', type=int, default=None, help='Evaluate a single diagnosis ID.')

    def handle(self, *args, **options):
        dry_run = bool(options['dry_run'])
        only_year = options['only_year']
        dx_id = options['diagnosis_id']

        qs = (
            PatientDiagnosis.objects.filter(is_active=True)
            .exclude(diagnosis_category=PatientDiagnosis.CATEGORY_OTHER)
            .select_related(
                'oncology_details__icdo_topography',
                'oncology_details__histology_code',
                'oncology_details__pathchart_release',
            )
            .order_by('diagnosis_id')
        )
        if only_year:
            qs = qs.filter(date_of_diagnosis__year=only_year)
        if dx_id:
            qs = qs.filter(diagnosis_id=dx_id)

        counts = Counter()
        total = 0
        for dx in qs.iterator(chunk_size=250):
            det = getattr(dx, 'oncology_details', None)
            if not det:
                continue
            total += 1
            if dry_run:
                res = validate_site_morphology_behaviour(
                    topography=det.icdo_topography,
                    histology_code=det.histology_code,
                    morphology_code=det.selected_morphology_code,
                    behaviour_code=det.selected_behaviour_code,
                    date_of_diagnosis=dx.date_of_diagnosis,
                    diagnosis_category=dx.diagnosis_category,
                    include_timeline=False,
                )
                status = res['interpreted_status']
            else:
                res = apply_pathchart_validation_to_details(
                    dx,
                    details=det,
                    trigger='retrospective_batch',
                )
                status = det.pathchart_interpreted_status
            counts[status] += 1
            if status in ('unlikely', 'impossible', 'not_yet_reviewed', 'missing_combination', 'release_unavailable'):
                self.stdout.write(
                    f"Dx #{dx.diagnosis_id} ({dx.date_of_diagnosis or 'unknown date'}): "
                    f"{det.selected_topography_code or '-'} + {det.selected_combined_code or '-'} "
                    f"-> {status} [{res.get('release_version') or 'NO_RELEASE'}]"
                )

        mode_label = 'DRY-RUN' if dry_run else 'APPLIED'
        self.stdout.write(
            self.style.SUCCESS(
                f"Retrospective PathCHART Validation [{mode_label}] complete: "
                f"{total} oncology diagnoses scanned; breakdown={dict(counts)}"
            )
        )
