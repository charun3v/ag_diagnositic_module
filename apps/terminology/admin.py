from django.contrib import admin
from terminology.models import (
    ICD11Entity,
    ICD11Synonym,
    ICDOTopography,
    ICDOTopographyTerm,
    AnatomicalSiteMapping,
    AnatomicalSubsiteMapping,
    TerminologyRelease,
    TumourBehaviour,
    HistologyCode,
    HistologyTerm,
    HistologyAlias,
    AnatomicalSite,
    AnatomicalSubsite,
    DiagnosticCertainty,
    BasisOfDiagnosis,
    ClinicalStatus,
    HistopathologyAvailability,
    HistologicalGrade,
    TerminologyImportHistory,
    TerminologyImportIssue,
)


class ProtectedOfficialTerminologyAdmin(admin.ModelAdmin):
    """Prevents ordinary users from altering official classification codes or deleting referenced terms."""
    def has_add_permission(self, request):
        return request.user.is_superuser

    def has_change_permission(self, request, obj=None):
        return request.user.is_superuser

    def has_delete_permission(self, request, obj=None):
        if not request.user.is_superuser:
            return False
        if obj is not None:
            if hasattr(obj, 'patient_diagnoses') and obj.patient_diagnoses.exists():
                return False
            if hasattr(obj, 'oncology_diagnoses') and obj.oncology_diagnoses.exists():
                return False
        return True


@admin.register(ICD11Entity)
class ICD11EntityAdmin(ProtectedOfficialTerminologyAdmin):
    list_display = ('code', 'clean_title', 'class_kind', 'chapter_no', 'is_selectable', 'is_extension_code', 'source_version', 'is_active')
    list_filter = ('class_kind', 'chapter_no', 'is_selectable', 'is_extension_code', 'is_active', 'source_version')
    search_fields = ('code', 'clean_title', 'linearization_uri')
    raw_id_fields = ('parent',)


@admin.register(HistologyCode)
class HistologyCodeAdmin(ProtectedOfficialTerminologyAdmin):
    list_display = ('combined_code', 'morphology_code', 'behaviour', 'source_version', 'is_active')
    list_filter = ('behaviour_code', 'is_active', 'source_version')
    search_fields = ('combined_code', 'morphology_code')


@admin.register(HistologyTerm)
class HistologyTermAdmin(ProtectedOfficialTerminologyAdmin):
    list_display = ('histology_term', 'histology_code', 'is_preferred', 'source_version', 'is_active')
    list_filter = ('is_preferred', 'is_active', 'source_version')
    search_fields = ('histology_term', 'histology_code__combined_code')
    raw_id_fields = ('histology_code',)


@admin.register(TumourBehaviour)
class TumourBehaviourAdmin(ProtectedOfficialTerminologyAdmin):
    list_display = ('code', 'description', 'display_order', 'is_active')


@admin.register(ICD11Synonym)
class ICD11SynonymAdmin(admin.ModelAdmin):
    list_display = ('synonym_term', 'synonym_type', 'icd11_entity', 'is_validated', 'is_active')
    list_filter = ('synonym_type', 'is_validated', 'is_active')
    search_fields = ('synonym_term', 'icd11_entity__code', 'icd11_entity__clean_title')
    raw_id_fields = ('icd11_entity',)


@admin.register(HistologyAlias)
class HistologyAliasAdmin(admin.ModelAdmin):
    list_display = ('alias', 'full_name', 'histology_term', 'is_validated', 'is_active')
    list_filter = ('is_validated', 'is_active')
    search_fields = ('alias', 'full_name', 'histology_term__histology_term')
    raw_id_fields = ('histology_term',)


@admin.register(AnatomicalSite)
class AnatomicalSiteAdmin(admin.ModelAdmin):
    list_display = ('site_name', 'anatomical_system', 'laterality_applicable', 'display_order', 'is_active', 'terminology_source')
    list_filter = ('anatomical_system', 'laterality_applicable', 'is_active')
    search_fields = ('site_name',)

    def has_delete_permission(self, request, obj=None):
        if obj is not None and obj.oncology_diagnoses.exists():
            return False
        return super().has_delete_permission(request, obj)


@admin.register(AnatomicalSubsite)
class AnatomicalSubsiteAdmin(admin.ModelAdmin):
    list_display = ('subsite_name', 'anatomical_site', 'display_order', 'is_active', 'terminology_source')
    list_filter = ('anatomical_site', 'is_active')
    search_fields = ('subsite_name', 'anatomical_site__site_name')

    def has_delete_permission(self, request, obj=None):
        if obj is not None and obj.oncology_diagnoses.exists():
            return False
        return super().has_delete_permission(request, obj)


admin.site.register(DiagnosticCertainty)
admin.site.register(BasisOfDiagnosis)
admin.site.register(ClinicalStatus)
admin.site.register(HistopathologyAvailability)
admin.site.register(HistologicalGrade)


@admin.register(TerminologyImportHistory)
class TerminologyImportHistoryAdmin(admin.ModelAdmin):
    list_display = ('terminology_type', 'source_filename', 'source_version', 'is_dry_run', 'status', 'imported_count', 'updated_count', 'warning_count', 'error_count', 'imported_at')
    list_filter = ('terminology_type', 'status', 'is_dry_run')
    readonly_fields = [f.name for f in TerminologyImportHistory._meta.fields]


@admin.register(TerminologyImportIssue)
class TerminologyImportIssueAdmin(admin.ModelAdmin):
    list_display = ('import_history', 'row_number', 'severity', 'code_or_key', 'message')
    list_filter = ('severity',)


@admin.register(TerminologyRelease)
class TerminologyReleaseAdmin(ProtectedOfficialTerminologyAdmin):
    list_display = ('classification_system', 'edition', 'revision', 'release_version', 'release_year', 'validation_status', 'is_active', 'is_default')
    list_filter = ('classification_system', 'validation_status', 'is_active', 'is_default')


@admin.register(ICDOTopography)
class ICDOTopographyAdmin(ProtectedOfficialTerminologyAdmin):
    list_display = ('code', 'clean_display_term', 'classification_level', 'parent_category', 'is_selectable', 'source_page', 'release', 'is_active')
    list_filter = ('classification_level', 'is_selectable', 'is_nos', 'is_overlapping', 'is_active', 'release')
    search_fields = ('code', 'dotless_code', 'clean_display_term')
    raw_id_fields = ('parent_category',)


@admin.register(ICDOTopographyTerm)
class ICDOTopographyTermAdmin(admin.ModelAdmin):
    list_display = ('term', 'term_type', 'topography', 'validation_status', 'is_active')
    list_filter = ('term_type', 'validation_status', 'is_active')
    search_fields = ('term', 'topography__code')
    raw_id_fields = ('topography',)


@admin.register(AnatomicalSiteMapping)
class AnatomicalSiteMappingAdmin(admin.ModelAdmin):
    list_display = ('local_site', 'topography', 'mapping_relationship', 'mapping_status', 'approved_by', 'is_active')
    list_filter = ('mapping_status', 'mapping_relationship', 'is_active')


@admin.register(AnatomicalSubsiteMapping)
class AnatomicalSubsiteMappingAdmin(admin.ModelAdmin):
    list_display = ('local_subsite', 'topography', 'mapping_relationship', 'mapping_status', 'approved_by', 'is_active')
    list_filter = ('mapping_status', 'mapping_relationship', 'is_active')
    raw_id_fields = ('local_subsite', 'topography')
