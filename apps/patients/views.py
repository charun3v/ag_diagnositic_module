from django.shortcuts import render, redirect, get_object_or_404
from django.contrib import messages
from django.db.models import Q
from core.permissions import capability_required, can_view_patients, can_enter_clinical
from core.models import Consultant, AuditLog
from patients.models import Patient
from diagnosis.services import get_patient_diagnoses_context


@capability_required(can_view_patients)
def patient_list_view(request):
    q = request.GET.get('q', '').strip()
    qs = Patient.objects.filter(soft_deleted=False)
    if q:
        qs = qs.filter(Q(mr_no__icontains=q) | Q(pt_name__icontains=q) | Q(phone__icontains=q))
    return render(request, 'patients/patient_list.html', {
        'patients': qs[:100],
        'query': q,
    })


@capability_required(can_enter_clinical)
def patient_create_view(request):
    consultants = Consultant.objects.filter(is_active=True)
    if request.method == 'POST':
        mr_no = request.POST.get('mr_no', '').strip()
        pt_name = request.POST.get('pt_name', '').strip()
        if not mr_no or not pt_name:
            messages.error(request, "MR No. and Patient Name are required.")
        elif Patient.objects.filter(mr_no=mr_no).exists():
            messages.error(request, f"Patient with MR No. '{mr_no}' already exists.")
        else:
            pt = Patient.objects.create(
                mr_no=mr_no,
                pt_name=pt_name,
                sex=request.POST.get('sex', 'Female'),
                date_of_birth=request.POST.get('date_of_birth') or None,
                phone=request.POST.get('phone', '').strip(),
                address=request.POST.get('address', '').strip(),
                primary_consultant_id=request.POST.get('primary_consultant') or None,
                notes=request.POST.get('notes', '').strip(),
                entered_by=request.user.username,
            )
            AuditLog.objects.create(
                username=request.user.username,
                full_name=request.user.get_full_name(),
                action='INSERT',
                table_affected='tblPtDetails',
                record_ref=pt.mr_no,
                notes='Registered patient record',
            )
            messages.success(request, f"Patient {pt.pt_name} [{pt.mr_no}] registered.")
            return redirect('patient_detail', mr_no=pt.mr_no)
    return render(request, 'patients/patient_form.html', {'consultants': consultants})


@capability_required(can_view_patients)
def patient_detail_view(request, mr_no):
    patient = get_object_or_404(Patient, mr_no=mr_no, soft_deleted=False)
    active_tab = request.GET.get('tab', 'diagnoses')
    status_filter = request.GET.get('status', 'all')
    diag_context = get_patient_diagnoses_context(patient, status_filter=status_filter)
    return render(request, 'patients/patient_detail.html', {
        'patient': patient,
        'active_tab': active_tab,
        **diag_context,
    })
