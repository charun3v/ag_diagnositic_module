from django.shortcuts import render
from django.contrib.auth.decorators import login_required
from django.db.models import Count
from patients.models import Patient
from diagnosis.models import PatientDiagnosis
from terminology.models import ICD11Entity, HistologyTerm, AnatomicalSite, TerminologyImportHistory


@login_required
def dashboard_view(request):
    patients = Patient.objects.filter(soft_deleted=False).order_by('-date_of_registration', 'pt_name')[:25]
    stats = {
        'patient_count': Patient.objects.filter(soft_deleted=False).count(),
        'diagnosis_count': PatientDiagnosis.objects.filter(is_active=True).count(),
        'icd11_selectable_count': ICD11Entity.objects.filter(is_selectable=True, is_active=True).count(),
        'histology_term_count': HistologyTerm.objects.filter(is_active=True).count(),
        'site_count': AnatomicalSite.objects.filter(is_active=True).count(),
    }
    recent_imports = TerminologyImportHistory.objects.filter(is_dry_run=False).order_by('-imported_at')[:5]
    return render(request, 'core/dashboard.html', {
        'patients': patients,
        'stats': stats,
        'recent_imports': recent_imports,
    })
