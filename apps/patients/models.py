from datetime import date
from django.db import models
from django.utils import timezone
from core.models import Consultant


class Patient(models.Model):
    """Central patient entity matching Oncology HMS tblPtDetails convention."""
    mr_no = models.CharField(
        max_length=64,
        primary_key=True,
        db_column='MR_No',
        verbose_name='MR No.',
    )
    pt_name = models.CharField(max_length=200, db_column='Pt_name', verbose_name='Patient Name')
    sex = models.CharField(
        max_length=20,
        choices=[('Female', 'Female'), ('Male', 'Male'), ('Other', 'Other')],
        default='Female',
        db_column='Sex',
    )
    date_of_birth = models.DateField(null=True, blank=True, db_column='Date_Of_birth')
    date_of_registration = models.DateField(default=date.today, db_column='Date_of_registration')
    phone = models.CharField(max_length=30, blank=True, default='', db_column='Phone')
    address = models.TextField(blank=True, default='', db_column='Address')
    primary_consultant = models.ForeignKey(
        Consultant,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        db_column='Primary_ConsultantID',
    )
    notes = models.TextField(blank=True, default='', db_column='Notes')
    entered_by = models.CharField(max_length=100, blank=True, default='', db_column='EnteredBy')
    entered_on = models.DateTimeField(default=timezone.now, db_column='EnteredOn')
    last_modified_by = models.CharField(max_length=100, blank=True, default='', db_column='LastModifiedBy')
    last_modified_on = models.DateTimeField(auto_now=True, db_column='LastModifiedOn')
    soft_deleted = models.BooleanField(default=False, db_column='Soft_Deleted')

    class Meta:
        db_table = 'tblPtDetails'
        ordering = ['-date_of_registration', 'pt_name']

    def __str__(self):
        return f"{self.pt_name} [{self.mr_no}]"

    @property
    def age(self):
        if not self.date_of_birth:
            return None
        today = date.today()
        return today.year - self.date_of_birth.year - (
            (today.month, today.day) < (self.date_of_birth.month, self.date_of_birth.day)
        )

    @property
    def diagnosis_summary(self):
        active = self.patient_diagnoses.filter(is_active=True).select_related(
            'clinical_status', 'oncology_details__primary_site'
        )
        first = active.first()
        if not first:
            return "No active diagnoses recorded"
        count = active.count()
        extra = f" (+{count - 1} more)" if count > 1 else ""
        return f"{first.short_display}{extra}"
