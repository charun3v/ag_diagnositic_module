from django.conf import settings
from django.db import models
from django.utils import timezone


class ICD11Entity(models.Model):
    """
    Central ICD-11 MMS entity preserving chapters, blocks, categories, and extension codes.
    Uses internal BigAutoField PK rather than assuming Code is unique across versions or present on all rows.
    """
    CLASS_KIND_CHOICES = [
        ('chapter', 'Chapter'),
        ('block', 'Block'),
        ('category', 'Category'),
    ]

    id = models.BigAutoField(primary_key=True)
    code = models.CharField(max_length=32, blank=True, default='', db_index=True)
    original_title = models.CharField(max_length=500)
    clean_title = models.CharField(max_length=500, db_index=True)
    clean_title_lower = models.CharField(max_length=500, db_index=True)
    foundation_uri = models.CharField(max_length=300, blank=True, default='')
    linearization_uri = models.CharField(max_length=300, db_index=True)
    block_id = models.CharField(max_length=64, blank=True, default='', db_index=True)
    class_kind = models.CharField(max_length=20, choices=CLASS_KIND_CHOICES, db_index=True)
    depth_in_kind = models.PositiveSmallIntegerField(default=1)
    hierarchy_depth = models.PositiveSmallIntegerField(default=0)
    parent = models.ForeignKey(
        'self',
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name='children',
    )
    chapter_no = models.CharField(max_length=16, db_index=True)
    chapter_title = models.CharField(max_length=300, blank=True, default='')
    is_residual = models.BooleanField(default=False)
    is_leaf = models.BooleanField(default=False)
    is_primary_tabulation = models.BooleanField(null=True, blank=True)
    grouping1 = models.CharField(max_length=64, blank=True, default='')
    grouping2 = models.CharField(max_length=64, blank=True, default='')
    grouping3 = models.CharField(max_length=64, blank=True, default='')
    grouping4 = models.CharField(max_length=64, blank=True, default='')
    grouping5 = models.CharField(max_length=64, blank=True, default='')
    browser_link = models.URLField(max_length=500, blank=True, default='')
    source_version = models.CharField(max_length=120, db_index=True)
    is_selectable = models.BooleanField(default=False, db_index=True)
    is_extension_code = models.BooleanField(default=False, db_index=True)
    is_active = models.BooleanField(default=True, db_index=True)
    sort_order = models.PositiveIntegerField(default=0, db_index=True)

    class Meta:
        db_table = 'term_icd11_entity'
        ordering = ['sort_order', 'id']
        constraints = [
            models.UniqueConstraint(
                fields=['linearization_uri', 'source_version'],
                name='uniq_icd11_lin_uri_version',
            ),
        ]
        indexes = [
            models.Index(fields=['is_selectable', 'is_active', 'code'], name='idx_icd11_sel_code'),
            models.Index(fields=['is_selectable', 'is_active', 'clean_title_lower'], name='idx_icd11_sel_title'),
            models.Index(fields=['chapter_no', 'parent', 'sort_order'], name='idx_icd11_tree_nav'),
        ]
        verbose_name = 'ICD-11 Entity'
        verbose_name_plural = 'ICD-11 Entities'

    def save(self, *args, **kwargs):
        if self.clean_title:
            self.clean_title_lower = self.clean_title.lower()
        super().save(*args, **kwargs)

    def __str__(self):
        if self.code:
            return f"{self.code} — {self.clean_title}"
        return self.clean_title

    @property
    def hierarchy_breadcrumb(self):
        parts = []
        node = self.parent
        guard = 0
        while node is not None and guard < 15:
            parts.append(node.clean_title)
            node = node.parent
            guard += 1
        parts.reverse()
        return " > ".join(parts)


class ICD11Synonym(models.Model):
    """Approved clinical abbreviations, synonyms, and alternative spellings for ICD-11 entities."""
    SYNONYM_TYPE_CHOICES = [
        ('synonym', 'Approved Synonym'),
        ('abbreviation', 'Clinical Abbreviation'),
        ('alternative_spelling', 'Alternative Spelling'),
    ]

    id = models.BigAutoField(primary_key=True)
    icd11_entity = models.ForeignKey(
        ICD11Entity,
        on_delete=models.CASCADE,
        related_name='synonyms',
    )
    synonym_term = models.CharField(max_length=300, db_index=True)
    synonym_term_lower = models.CharField(max_length=300, db_index=True)
    synonym_type = models.CharField(max_length=32, choices=SYNONYM_TYPE_CHOICES, default='synonym')
    is_validated = models.BooleanField(default=False, db_index=True)
    is_active = models.BooleanField(default=True, db_index=True)
    notes = models.CharField(max_length=255, blank=True, default='')
    created_by = models.CharField(max_length=100, blank=True, default='')
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = 'term_icd11_synonym'
        ordering = ['synonym_term']
        constraints = [
            models.UniqueConstraint(
                fields=['icd11_entity', 'synonym_term_lower'],
                name='uniq_icd11_synonym_entity_term',
            ),
        ]

    def save(self, *args, **kwargs):
        self.synonym_term = self.synonym_term.strip()
        self.synonym_term_lower = self.synonym_term.lower()
        super().save(*args, **kwargs)

    def __str__(self):
        return f"{self.synonym_term} -> {self.icd11_entity.code or self.icd11_entity.clean_title}"


class TumourBehaviour(models.Model):
    """Standardised ICD-O tumour behaviour lookup table."""
    code = models.CharField(max_length=4, unique=True)
    description = models.CharField(max_length=200)
    display_order = models.PositiveSmallIntegerField(default=1)
    is_active = models.BooleanField(default=True)

    class Meta:
        db_table = 'term_tumour_behaviour'
        ordering = ['display_order', 'code']

    def __str__(self):
        return f"/{self.code} — {self.description}"


class HistologyCode(models.Model):
    """ICD-O morphology + behaviour classification code within a terminology release."""
    id = models.BigAutoField(primary_key=True)
    morphology_code = models.CharField(max_length=10, db_index=True)
    behaviour = models.ForeignKey(
        TumourBehaviour,
        on_delete=models.PROTECT,
        related_name='histology_codes',
    )
    behaviour_code = models.CharField(max_length=4, db_index=True)
    combined_code = models.CharField(max_length=16, db_index=True)
    source_version = models.CharField(max_length=120, db_index=True)
    is_active = models.BooleanField(default=True, db_index=True)

    class Meta:
        db_table = 'term_histology_code'
        ordering = ['combined_code', '-source_version']
        constraints = [
            models.UniqueConstraint(
                fields=['morphology_code', 'behaviour_code', 'source_version'],
                name='uniq_hist_code_version',
            ),
        ]
        indexes = [
            models.Index(fields=['is_active', 'combined_code'], name='idx_hist_code_active'),
        ]

    def save(self, *args, **kwargs):
        self.morphology_code = str(self.morphology_code).strip()
        self.behaviour_code = str(self.behaviour_code).strip()
        self.combined_code = f"{self.morphology_code}/{self.behaviour_code}"
        super().save(*args, **kwargs)

    def __str__(self):
        return self.combined_code


class HistologyTerm(models.Model):
    """Exact preferred and non-preferred histological descriptions linked to a HistologyCode."""
    id = models.BigAutoField(primary_key=True)
    histology_code = models.ForeignKey(
        HistologyCode,
        on_delete=models.PROTECT,
        related_name='terms',
    )
    histology_term = models.CharField(max_length=500, db_index=True)
    histology_term_lower = models.CharField(max_length=500, db_index=True)
    original_label = models.CharField(max_length=500)
    is_preferred = models.BooleanField(default=False, db_index=True)
    source_version = models.CharField(max_length=120, db_index=True)
    is_active = models.BooleanField(default=True, db_index=True)

    class Meta:
        db_table = 'term_histology_term'
        ordering = ['-is_preferred', 'histology_term']
        constraints = [
            models.UniqueConstraint(
                fields=['histology_code', 'original_label', 'source_version'],
                name='uniq_hist_term_code_label_ver',
            ),
        ]
        indexes = [
            models.Index(fields=['is_active', '-is_preferred', 'histology_term_lower'], name='idx_hist_term_search'),
        ]

    def save(self, *args, **kwargs):
        self.histology_term = self.histology_term.strip()
        self.histology_term_lower = self.histology_term.lower()
        super().save(*args, **kwargs)

    def __str__(self):
        return f"{self.histology_term} — {self.histology_code.combined_code}"


class HistologyAlias(models.Model):
    """Clinically validated abbreviations and search aliases mapped to HistologyTerm(s)."""
    id = models.BigAutoField(primary_key=True)
    alias = models.CharField(max_length=100, db_index=True)
    alias_lower = models.CharField(max_length=100, db_index=True)
    full_name = models.CharField(max_length=300, blank=True, default='')
    histology_term = models.ForeignKey(
        HistologyTerm,
        on_delete=models.CASCADE,
        related_name='aliases',
    )
    is_validated = models.BooleanField(default=False, db_index=True)
    is_active = models.BooleanField(default=True, db_index=True)
    clinical_notes = models.CharField(max_length=255, blank=True, default='')
    validated_by = models.CharField(max_length=100, blank=True, default='')
    validated_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        db_table = 'term_histology_alias'
        ordering = ['alias', 'histology_term__histology_term']
        constraints = [
            models.UniqueConstraint(
                fields=['alias_lower', 'histology_term'],
                name='uniq_hist_alias_term',
            ),
        ]

    def save(self, *args, **kwargs):
        self.alias = self.alias.strip()
        self.alias_lower = self.alias.lower()
        super().save(*args, **kwargs)

    def __str__(self):
        return f"{self.alias} -> {self.histology_term}"


class AnatomicalSite(models.Model):
    """
    Locally maintained primary anatomical site reference table (Phase 1).
    Not represented as official ICD-O topography codes; includes Phase 2 extension fields.
    """
    id = models.BigAutoField(primary_key=True)
    site_name = models.CharField(max_length=150, unique=True)
    anatomical_system = models.CharField(max_length=100, blank=True, default='')
    display_order = models.PositiveIntegerField(default=100)
    laterality_applicable = models.BooleanField(default=True)
    is_active = models.BooleanField(default=True, db_index=True)
    terminology_source = models.CharField(max_length=64, default='LOCAL_PHASE1')
    # Phase 2 ICD-O Topography architectural extension hooks (unused/null in Phase 1)
    icdo_topography_code = models.CharField(max_length=16, blank=True, null=True)
    icdo_topography_version = models.CharField(max_length=64, blank=True, default='')

    class Meta:
        db_table = 'term_anatomical_site'
        ordering = ['display_order', 'site_name']

    def __str__(self):
        return self.site_name


class AnatomicalSubsite(models.Model):
    """Locally maintained anatomical subsite linked to a local primary anatomical site."""
    id = models.BigAutoField(primary_key=True)
    anatomical_site = models.ForeignKey(
        AnatomicalSite,
        on_delete=models.PROTECT,
        related_name='subsites',
    )
    subsite_name = models.CharField(max_length=150)
    display_order = models.PositiveIntegerField(default=100)
    is_active = models.BooleanField(default=True, db_index=True)
    terminology_source = models.CharField(max_length=64, default='LOCAL_PHASE1')
    # Phase 2 ICD-O Topography extension hook
    icdo_topography_subcode = models.CharField(max_length=16, blank=True, null=True)

    class Meta:
        db_table = 'term_anatomical_subsite'
        ordering = ['anatomical_site__display_order', 'display_order', 'subsite_name']
        constraints = [
            models.UniqueConstraint(
                fields=['anatomical_site', 'subsite_name'],
                name='uniq_local_site_subsite',
            ),
        ]

    def __str__(self):
        return f"{self.anatomical_site.site_name} — {self.subsite_name}"


class DiagnosticCertainty(models.Model):
    """Diagnostic certainty reference table (independent of histopathology availability)."""
    code = models.CharField(max_length=32, unique=True)
    name = models.CharField(max_length=100, unique=True)
    description = models.CharField(max_length=255, blank=True, default='')
    display_order = models.PositiveSmallIntegerField(default=1)
    is_active = models.BooleanField(default=True)

    class Meta:
        db_table = 'term_diagnostic_certainty'
        ordering = ['display_order', 'name']
        verbose_name_plural = 'Diagnostic Certainties'

    def __str__(self):
        return self.name


class BasisOfDiagnosis(models.Model):
    """Basis of diagnosis reference table supporting multiple selections."""
    code = models.CharField(max_length=32, unique=True)
    name = models.CharField(max_length=100, unique=True)
    requires_pathology_evidence = models.BooleanField(default=False)
    is_non_established = models.BooleanField(default=False)
    display_order = models.PositiveSmallIntegerField(default=1)
    is_active = models.BooleanField(default=True)

    class Meta:
        db_table = 'term_basis_of_diagnosis'
        ordering = ['display_order', 'name']
        verbose_name_plural = 'Bases of Diagnosis'

    def __str__(self):
        return self.name


class ClinicalStatus(models.Model):
    """Clinical status reference table (independent of diagnostic certainty)."""
    code = models.CharField(max_length=32, unique=True)
    name = models.CharField(max_length=100, unique=True)
    badge_symbol = models.CharField(max_length=16, blank=True, default='●')
    css_badge_class = models.CharField(max_length=64, blank=True, default='badge-neutral')
    display_order = models.PositiveSmallIntegerField(default=1)
    is_active = models.BooleanField(default=True)

    class Meta:
        db_table = 'term_clinical_status'
        ordering = ['display_order', 'name']
        verbose_name_plural = 'Clinical Statuses'

    def __str__(self):
        return self.name


class HistopathologyAvailability(models.Model):
    """Histopathology availability reference table."""
    code = models.CharField(max_length=32, unique=True)
    name = models.CharField(max_length=100, unique=True)
    allows_histology_selection = models.BooleanField(default=False)
    display_order = models.PositiveSmallIntegerField(default=1)
    is_active = models.BooleanField(default=True)

    class Meta:
        db_table = 'term_histopathology_availability'
        ordering = ['display_order', 'name']
        verbose_name_plural = 'Histopathology Availability Options'

    def __str__(self):
        return self.name


class HistologicalGrade(models.Model):
    """Histological grading options supporting multiple grading schemes."""
    code = models.CharField(max_length=32, unique=True)
    name = models.CharField(max_length=100)
    grading_system = models.CharField(max_length=100, blank=True, default='General')
    display_order = models.PositiveSmallIntegerField(default=1)
    is_active = models.BooleanField(default=True)

    class Meta:
        db_table = 'term_histological_grade'
        ordering = ['display_order', 'name']

    def __str__(self):
        if self.grading_system and self.grading_system != 'General':
            return f"{self.name} ({self.grading_system})"
        return self.name


class TerminologyImportHistory(models.Model):
    """Audit and validation summary for every terminology workbook import."""
    TYPE_CHOICES = [
        ('icd11', 'ICD-11 MMS'),
        ('histology', 'Histopathology (ICD-O-3)'),
        ('icdo_topography', 'ICD-O Topography'),
        ('cancer_pathchart', 'Cancer PathCHART'),
    ]
    STATUS_CHOICES = [
        ('completed', 'Completed'),
        ('completed_with_warnings', 'Completed with Warnings'),
        ('dry_run', 'Dry Run Passed'),
        ('failed', 'Failed Validation'),
    ]

    id = models.BigAutoField(primary_key=True)
    terminology_type = models.CharField(max_length=32, choices=TYPE_CHOICES)
    release = models.ForeignKey(
        'TerminologyRelease',
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name='import_histories',
    )
    source_filename = models.CharField(max_length=255)
    file_checksum = models.CharField(max_length=64, db_index=True)
    source_version = models.CharField(max_length=120, blank=True, default='')
    imported_at = models.DateTimeField(default=timezone.now, db_index=True)
    imported_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name='terminology_imports',
    )
    imported_by_name = models.CharField(max_length=150, blank=True, default='CLI')
    is_dry_run = models.BooleanField(default=False)
    source_record_count = models.PositiveIntegerField(default=0)
    imported_count = models.PositiveIntegerField(default=0)
    updated_count = models.PositiveIntegerField(default=0)
    skipped_count = models.PositiveIntegerField(default=0)
    warning_count = models.PositiveIntegerField(default=0)
    error_count = models.PositiveIntegerField(default=0)
    status = models.CharField(max_length=32, choices=STATUS_CHOICES, default='completed')
    summary_report = models.TextField(blank=True, default='')

    class Meta:
        db_table = 'term_import_history'
        ordering = ['-imported_at']
        verbose_name_plural = 'Terminology Import Histories'

    def __str__(self):
        mode = ' [DRY-RUN]' if self.is_dry_run else ''
        return f"{self.get_terminology_type_display()} ({self.source_version}){mode} - {self.status}"


class TerminologyImportIssue(models.Model):
    """Row-level warning or error recorded during terminology import validation."""
    SEVERITY_CHOICES = [
        ('warning', 'Warning'),
        ('error', 'Error'),
    ]

    id = models.BigAutoField(primary_key=True)
    import_history = models.ForeignKey(
        TerminologyImportHistory,
        on_delete=models.CASCADE,
        related_name='issues',
    )
    row_number = models.PositiveIntegerField(null=True, blank=True)
    severity = models.CharField(max_length=16, choices=SEVERITY_CHOICES)
    code_or_key = models.CharField(max_length=255, blank=True, default='')
    message = models.TextField()
    raw_row = models.JSONField(default=dict, blank=True)

    class Meta:
        db_table = 'term_import_issue'
        ordering = ['id']

    def __str__(self):
        return f"[{self.severity.upper()}] Row {self.row_number}: {self.message[:80]}"


class TerminologyRelease(models.Model):
    """
    Independent versioned terminology release registry across ICD-11, ICD-O Morphology,
    ICD-O Topography, and future Phase 3/4 datasets (Cancer PathCHART, SNOMED CT, ICD-O-4).
    """
    SYSTEM_CHOICES = [
        ('ICD-11', 'ICD-11 MMS'),
        ('ICD-O-Morphology', 'ICD-O Morphology'),
        ('ICD-O-Topography', 'ICD-O Topography'),
        ('PathCHART', 'Cancer PathCHART'),
        ('SNOMED-CT', 'SNOMED CT'),
        ('Other', 'Other Terminology'),
    ]
    VALIDATION_CHOICES = [
        ('draft', 'Draft / Pending Validation'),
        ('validated', 'Validated'),
        ('failed', 'Failed Validation'),
    ]

    id = models.BigAutoField(primary_key=True)
    classification_system = models.CharField(max_length=64, choices=SYSTEM_CHOICES, db_index=True)
    edition = models.CharField(max_length=32, blank=True, default='')
    revision = models.CharField(max_length=64, blank=True, default='')
    release_version = models.CharField(max_length=120, db_index=True)
    release_year = models.CharField(max_length=32, blank=True, default='')
    source_organisation = models.CharField(max_length=150, blank=True, default='WHO')
    source_filename = models.CharField(max_length=255, blank=True, default='')
    source_url = models.URLField(max_length=500, blank=True, default='')
    source_type = models.CharField(max_length=100, blank=True, default='')
    source_checksum = models.CharField(max_length=64, blank=True, default='')
    imported_at = models.DateTimeField(default=timezone.now)
    validation_status = models.CharField(max_length=24, choices=VALIDATION_CHOICES, default='draft', db_index=True)
    is_active = models.BooleanField(default=True, db_index=True)
    is_default = models.BooleanField(default=False, db_index=True)
    applicable_year = models.PositiveIntegerField(null=True, blank=True, db_index=True)
    source_worksheet = models.CharField(max_length=120, blank=True, default='')
    source_column = models.CharField(max_length=64, blank=True, default='')
    status_interpretation_version = models.CharField(max_length=64, blank=True, default='')
    clinical_interpretation_verified = models.BooleanField(default=False, db_index=True)
    target_icdo_edition = models.CharField(max_length=16, blank=True, default='3', db_index=True)
    combination_count = models.PositiveIntegerField(default=0)
    notes = models.TextField(blank=True, default='')

    class Meta:
        db_table = 'term_release'
        ordering = ['classification_system', '-is_default', '-imported_at']
        constraints = [
            models.UniqueConstraint(
                fields=['classification_system', 'release_version'],
                name='uniq_term_release_sys_ver',
            ),
            models.UniqueConstraint(
                fields=['classification_system', 'applicable_year', 'edition'],
                condition=models.Q(is_default=True, is_active=True, applicable_year__isnull=False),
                name='uniq_term_release_active_default_year_ed',
            ),
        ]

    def clean(self):
        from django.core.exceptions import ValidationError
        if self.is_default and self.validation_status != 'validated':
            raise ValidationError('A terminology release cannot be marked as default until validation is completed.')
        if self.classification_system == 'PathCHART':
            if (self.is_active or self.is_default) and not self.clinical_interpretation_verified:
                raise ValidationError(
                    'A Cancer PathCHART release cannot be activated for clinical validation until its status interpretation rules are verified against official documentation.'
                )
            if self.is_default and self.validation_status != 'validated':
                raise ValidationError('Only technically validated PathCHART releases can be marked as default.')

    def __str__(self):
        ed_rev = f"Ed.{self.edition}" if self.edition else ""
        if self.revision:
            ed_rev = f"{ed_rev} Rev.{self.revision}".strip()
        return f"{self.classification_system} ({ed_rev or self.release_version}) [{self.release_version}]"


class ICDOTopography(models.Model):
    """
    Official ICD-O anatomical topography master table preserving both 3-character
    category headings (non-selectable) and assignable 4-character topography codes.
    """
    LEVEL_CATEGORY = 'category'
    LEVEL_SUBCATEGORY = 'subcategory'
    LEVEL_CHOICES = [
        (LEVEL_CATEGORY, 'Anatomical Category Heading'),
        (LEVEL_SUBCATEGORY, 'Assignable Topography Subcategory'),
    ]

    id = models.BigAutoField(primary_key=True)
    release = models.ForeignKey(
        TerminologyRelease,
        on_delete=models.PROTECT,
        related_name='icdo_topographies',
    )
    code = models.CharField(max_length=16, db_index=True)
    dotless_code = models.CharField(max_length=16, db_index=True)
    original_source_code = models.CharField(max_length=16, blank=True, default='')
    preferred_term = models.CharField(max_length=300, db_index=True)
    original_source_term = models.CharField(max_length=500, blank=True, default='')
    clean_display_term = models.CharField(max_length=300, db_index=True)
    clean_display_term_lower = models.CharField(max_length=300, db_index=True)
    parent_category = models.ForeignKey(
        'self',
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name='subcategories',
    )
    classification_level = models.CharField(max_length=24, choices=LEVEL_CHOICES, db_index=True)
    is_selectable = models.BooleanField(default=False, db_index=True)
    is_nos = models.BooleanField(default=False)
    is_overlapping = models.BooleanField(default=False)
    source_page = models.CharField(max_length=16, blank=True, default='')
    source_reference = models.CharField(max_length=255, blank=True, default='')
    is_active = models.BooleanField(default=True, db_index=True)
    created_at = models.DateTimeField(auto_now_add=True)
    modified_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'term_icdo_topography'
        ordering = ['code']
        constraints = [
            models.UniqueConstraint(
                fields=['release', 'code'],
                name='uniq_icdo_topo_release_code',
            ),
        ]
        indexes = [
            models.Index(fields=['is_selectable', 'is_active', 'code'], name='idx_topo_sel_code'),
            models.Index(fields=['is_selectable', 'is_active', 'dotless_code'], name='idx_topo_sel_dotless'),
            models.Index(fields=['is_selectable', 'is_active', 'clean_display_term_lower'], name='idx_topo_sel_term'),
        ]
        verbose_name = 'ICD-O Topography'
        verbose_name_plural = 'ICD-O Topographies'

    def save(self, *args, **kwargs):
        self.code = self.code.strip().upper()
        self.dotless_code = self.code.replace('.', '')
        if not self.clean_display_term:
            self.clean_display_term = self.preferred_term
        self.clean_display_term_lower = self.clean_display_term.strip().lower()
        super().save(*args, **kwargs)

    def __str__(self):
        return f"{self.code} — {self.clean_display_term}"


class ICDOTopographyTerm(models.Model):
    """
    Preferred terms, official synonyms, official related terms, spelling variants,
    and locally validated clinical aliases linked to an ICDOTopography entry.
    """
    TERM_TYPE_CHOICES = [
        ('preferred', 'Preferred Term'),
        ('official_synonym', 'Official Synonym'),
        ('official_related', 'Official Related Term'),
        ('local_alias', 'Local Clinical Alias'),
        ('spelling_variant', 'Spelling Variant'),
        ('abbreviation', 'Abbreviation'),
    ]
    VALIDATION_CHOICES = [
        ('pending', 'Pending Review'),
        ('validated', 'Validated'),
        ('flagged', 'Flagged for Review'),
        ('rejected', 'Rejected'),
    ]

    id = models.BigAutoField(primary_key=True)
    topography = models.ForeignKey(
        ICDOTopography,
        on_delete=models.CASCADE,
        related_name='terms',
    )
    term = models.CharField(max_length=400, db_index=True)
    normalized_term = models.CharField(max_length=400, db_index=True)
    term_type = models.CharField(max_length=32, choices=TERM_TYPE_CHOICES, db_index=True)
    source = models.CharField(max_length=200, blank=True, default='')
    source_page = models.CharField(max_length=16, blank=True, default='')
    validation_status = models.CharField(max_length=24, choices=VALIDATION_CHOICES, default='pending', db_index=True)
    is_active = models.BooleanField(default=True, db_index=True)
    notes = models.CharField(max_length=255, blank=True, default='')

    class Meta:
        db_table = 'term_icdo_topography_term'
        ordering = ['term_type', 'term']
        constraints = [
            models.UniqueConstraint(
                fields=['topography', 'normalized_term', 'term_type'],
                name='uniq_icdo_topo_term',
            ),
        ]
        indexes = [
            models.Index(fields=['is_active', 'validation_status', 'normalized_term'], name='idx_topo_term_search'),
        ]

    def save(self, *args, **kwargs):
        self.term = self.term.strip()
        self.normalized_term = ' '.join(self.term.lower().split())
        super().save(*args, **kwargs)

    def __str__(self):
        return f"{self.term} ({self.get_term_type_display()}) -> {self.topography.code}"


class BaseAnatomicalMapping(models.Model):
    """Shared metadata and clinical governance workflow for local-to-official ICD-O mappings."""
    REL_CHOICES = [
        ('exact', 'Exact'),
        ('broader', 'Broader'),
        ('narrower', 'Narrower'),
        ('related', 'Related'),
        ('unmapped', 'Unmapped'),
    ]
    STATUS_CHOICES = [
        ('suggested', 'Suggested'),
        ('pending_review', 'Pending Review'),
        ('approved', 'Approved'),
        ('rejected', 'Rejected'),
        ('requires_clarification', 'Requires Clarification'),
    ]

    mapping_relationship = models.CharField(max_length=24, choices=REL_CHOICES, default='related')
    mapping_status = models.CharField(max_length=32, choices=STATUS_CHOICES, default='pending_review', db_index=True)
    release = models.ForeignKey(
        TerminologyRelease,
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name='+',
    )
    mapping_source = models.CharField(max_length=150, blank=True, default='Local-to-ICD-O-3 Review')
    mapping_version = models.CharField(max_length=64, blank=True, default='Phase2-v1')
    confidence_method = models.CharField(max_length=120, blank=True, default='Manual / Lexical proposal')
    suggested_by = models.CharField(max_length=100, blank=True, default='')
    reviewed_by = models.CharField(max_length=100, blank=True, default='')
    reviewed_at = models.DateTimeField(null=True, blank=True)
    approved_by = models.CharField(max_length=100, blank=True, default='')
    approved_at = models.DateTimeField(null=True, blank=True)
    clinical_remarks = models.TextField(blank=True, default='')
    is_active = models.BooleanField(default=True, db_index=True)

    class Meta:
        abstract = True


class AnatomicalSiteMapping(BaseAnatomicalMapping):
    """Governance-controlled mapping from a local AnatomicalSite to official ICD-O topography."""
    id = models.BigAutoField(primary_key=True)
    local_site = models.ForeignKey(
        AnatomicalSite,
        on_delete=models.PROTECT,
        related_name='official_mappings',
    )
    topography = models.ForeignKey(
        ICDOTopography,
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name='site_mappings',
    )

    class Meta:
        db_table = 'term_anatomical_site_mapping'
        ordering = ['local_site__display_order', 'local_site__site_name']
        constraints = [
            models.UniqueConstraint(
                fields=['local_site', 'topography'],
                name='uniq_local_site_topo_map',
            ),
        ]

    def __str__(self):
        target = self.topography.code if self.topography_id else 'UNMAPPED'
        return f"{self.local_site.site_name} -> {target} [{self.mapping_status}]"


class AnatomicalSubsiteMapping(BaseAnatomicalMapping):
    """Governance-controlled mapping from a local AnatomicalSubsite to an assignable ICD-O topography."""
    id = models.BigAutoField(primary_key=True)
    local_subsite = models.ForeignKey(
        AnatomicalSubsite,
        on_delete=models.PROTECT,
        related_name='official_mappings',
    )
    topography = models.ForeignKey(
        ICDOTopography,
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name='subsite_mappings',
    )

    class Meta:
        db_table = 'term_anatomical_subsite_mapping'
        ordering = ['local_subsite__anatomical_site__display_order', 'local_subsite__display_order']
        constraints = [
            models.UniqueConstraint(
                fields=['local_subsite', 'topography'],
                name='uniq_local_subsite_topo_map',
            ),
        ]

    def __str__(self):
        target = self.topography.code if self.topography_id else 'UNMAPPED'
        return f"{self.local_subsite} -> {target} [{self.mapping_status}]"


class CancerPathchartCombination(models.Model):
    """
    Distinct Site + Histology + Behaviour tuple imported from Cancer PathCHART SMVL.
    Links cleanly to ICDOTopography and HistologyCode without modifying either master table,
    while retaining unmatched reference combinations for research and audit completeness.
    """
    id = models.BigAutoField(primary_key=True)
    legacy_key = models.CharField(max_length=32, blank=True, default='', db_index=True)
    full_key = models.CharField(max_length=32, unique=True)
    dotless_topography_code = models.CharField(max_length=8, db_index=True)
    topography_code = models.CharField(max_length=12, db_index=True)
    morphology_code = models.CharField(max_length=8, db_index=True)
    behaviour_code = models.CharField(max_length=4, db_index=True)
    combined_morphology_code = models.CharField(max_length=12, db_index=True)

    topography = models.ForeignKey(
        ICDOTopography,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name='pathchart_combinations',
    )
    histology_code = models.ForeignKey(
        HistologyCode,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name='pathchart_combinations',
    )
    is_site_matched = models.BooleanField(default=False, db_index=True)
    is_histology_matched = models.BooleanField(default=False, db_index=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'term_cpc_combination'
        ordering = ['dotless_topography_code', 'morphology_code', 'behaviour_code']
        indexes = [
            models.Index(
                fields=['dotless_topography_code', 'morphology_code', 'behaviour_code'],
                name='idx_cpc_site_morph_beh',
            ),
            models.Index(
                fields=['morphology_code', 'behaviour_code', 'dotless_topography_code'],
                name='idx_cpc_morph_beh_site',
            ),
        ]

    def __str__(self):
        return f"{self.full_key} ({self.topography_code} + {self.combined_morphology_code})"


class CancerPathchartValidity(models.Model):
    """
    Per-release Cancer PathCHART Site-Morphology-Behaviour validation status.
    Preserves the verbatim raw workbook code independently from the clinical/registry
    interpretation layer.
    """
    INTERPRETED_CHOICES = [
        ('valid', 'Valid'),
        ('unlikely', 'Unlikely / Rare (Requires Review)'),
        ('impossible', 'Impossible Combination'),
        ('not_yet_reviewed', 'Not Yet Reviewed by Cancer PathCHART'),
        ('unverified_code', 'Unverified Numeric Code'),
    ]

    id = models.BigAutoField(primary_key=True)
    combination = models.ForeignKey(
        CancerPathchartCombination,
        on_delete=models.CASCADE,
        related_name='validities',
    )
    release = models.ForeignKey(
        TerminologyRelease,
        on_delete=models.CASCADE,
        related_name='pathchart_validities',
    )
    raw_status_code = models.CharField(max_length=8, db_index=True)
    interpreted_status = models.CharField(
        max_length=32,
        choices=INTERPRETED_CHOICES,
        db_index=True,
    )
    source_column = models.CharField(max_length=32, blank=True, default='')
    source_row_number = models.PositiveIntegerField(null=True, blank=True)

    class Meta:
        db_table = 'term_cpc_validity'
        constraints = [
            models.UniqueConstraint(
                fields=['combination', 'release'],
                name='uniq_cpc_validity_comb_rel',
            ),
        ]
        indexes = [
            models.Index(
                fields=['release', 'interpreted_status'],
                name='idx_cpc_val_rel_status',
            ),
            models.Index(
                fields=['release', 'combination', 'interpreted_status'],
                name='idx_cpc_val_rel_comb_stat',
            ),
        ]

    def __str__(self):
        return f"{self.release.release_version}: {self.combination.full_key} = {self.raw_status_code} ({self.interpreted_status})"


class MissingHistologyReconciliation(models.Model):
    """
    Administrative reconciliation & review record for morphology-behaviour pairs
    present in Cancer PathCHART SMVL that are absent from the local ICD-O-3 HistologyCode master.
    Never creates synthetic labels; requires official verification prior to import.
    """
    ACTION_CHOICES = [
        ('priority_verified_import', 'Priority Review — Has Valid Combinations; Verify & Import'),
        ('in_situ_variant', 'In-Situ Variant (/2) — Verify & Add When Clinically Needed'),
        ('cns_benign_borderline', 'Benign/Borderline (/0 or /1) — Verify CNS/Site Scope'),
        ('rare_or_secondary', 'Rare/Metastatic (/6 or /9 or Unlikely-only) — Review Only'),
        ('pending_assessment', 'Pending Terminology Assessment'),
    ]
    REVIEW_CHOICES = [
        ('pending', 'Pending Clinical & Terminology Review'),
        ('verified_ready', 'Official Term Verified — Ready to Import'),
        ('imported', 'Imported into Local Histology Master'),
        ('deferred', 'Deferred / Not Required Locally'),
    ]

    id = models.BigAutoField(primary_key=True)
    morphology_code = models.CharField(max_length=8, db_index=True)
    behaviour_code = models.CharField(max_length=4, db_index=True)
    combined_code = models.CharField(max_length=12, unique=True)
    applicable_years = models.CharField(max_length=64, blank=True, default='')

    valid_count = models.PositiveIntegerField(default=0)
    unlikely_count = models.PositiveIntegerField(default=0)
    impossible_count = models.PositiveIntegerField(default=0)
    not_reviewed_count = models.PositiveIntegerField(default=0)
    associated_sites_sample = models.TextField(blank=True, default='')
    local_partial_matches = models.TextField(blank=True, default='')

    verified_official_term = models.CharField(max_length=500, blank=True, default='')
    official_term_source = models.CharField(max_length=255, blank=True, default='')
    recommended_action = models.CharField(max_length=40, choices=ACTION_CHOICES, default='pending_assessment')
    review_status = models.CharField(max_length=32, choices=REVIEW_CHOICES, default='pending', db_index=True)
    reviewed_by = models.CharField(max_length=150, blank=True, default='')
    reviewed_at = models.DateTimeField(null=True, blank=True)
    review_notes = models.TextField(blank=True, default='')
    imported_histology_code = models.ForeignKey(
        HistologyCode,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name='reconciliation_records',
    )
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'term_cpc_missing_histology'
        ordering = ['-valid_count', 'combined_code']

    def __str__(self):
        return f"{self.combined_code} [{self.review_status}] (valid={self.valid_count})"
