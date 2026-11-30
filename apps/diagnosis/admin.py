from django.contrib import admin
from diagnosis.models import (
    PatientDiagnosis,
    OncologyDiagnosisDetails,
    DiagnosisRelationship,
    DiagnosisAuditHistory,
    DiagnosisStatusHistory,
    TreatmentModuleLink,
    DiseaseEventRecord,
)


class ImmutableAuditAdmin(admin.ModelAdmin):
    """Audit history is strictly protected against modification or deletion."""
    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(PatientDiagnosis)
class PatientDiagnosisAdmin(admin.ModelAdmin):
    list_display = (
        'diagnosis_id', 'patient', 'diagnosis_category', 'selected_icd11_code',
        'selected_diagnosis_term', 'diagnostic_certainty', 'clinical_status', 'date_of_diagnosis', 'is_active',
    )
    list_filter = ('diagnosis_category', 'diagnostic_certainty', 'clinical_status', 'is_active')
    search_fields = ('patient__mr_no', 'patient__pt_name', 'selected_icd11_code', 'selected_diagnosis_term')
    raw_id_fields = ('patient', 'icd11_entity')


@admin.register(OncologyDiagnosisDetails)
class OncologyDiagnosisDetailsAdmin(admin.ModelAdmin):
    list_display = ('diagnosis', 'primary_site', 'anatomical_subsite', 'laterality', 'selected_combined_code', 'selected_histology_term_text')
    search_fields = ('diagnosis__patient__mr_no', 'selected_combined_code', 'selected_histology_term_text')
    raw_id_fields = ('diagnosis', 'histology_term', 'histology_code')


@admin.register(DiagnosisRelationship)
class DiagnosisRelationshipAdmin(admin.ModelAdmin):
    list_display = ('source_diagnosis', 'relationship_type', 'target_diagnosis', 'is_active', 'created_at')
    list_filter = ('relationship_type', 'is_active')


@admin.register(DiagnosisAuditHistory)
class DiagnosisAuditHistoryAdmin(ImmutableAuditAdmin):
    list_display = ('diagnosis', 'modified_field', 'previous_value', 'new_value', 'modified_by_name', 'modified_at', 'reason')
    list_filter = ('modified_field',)
    search_fields = ('diagnosis__patient__mr_no', 'reason')


@admin.register(DiagnosisStatusHistory)
class DiagnosisStatusHistoryAdmin(ImmutableAuditAdmin):
    list_display = ('diagnosis', 'previous_status', 'new_status', 'effective_date', 'changed_by_name', 'changed_at')


admin.site.register(TreatmentModuleLink)
admin.site.register(DiseaseEventRecord)
