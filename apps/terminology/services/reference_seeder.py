from django.utils import timezone
from terminology.models import (
    TumourBehaviour,
    DiagnosticCertainty,
    BasisOfDiagnosis,
    ClinicalStatus,
    HistopathologyAvailability,
    HistologicalGrade,
    AnatomicalSite,
    AnatomicalSubsite,
    HistologyTerm,
    HistologyAlias,
    ICD11Entity,
    ICD11Synonym,
)


BEHAVIOURS = [
    ('0', 'Benign', 1),
    ('1', 'Uncertain whether benign or malignant', 2),
    ('2', 'In situ', 3),
    ('3', 'Malignant, primary site', 4),
    ('6', 'Malignant, metastatic site', 5),
    ('9', 'Malignant, uncertain whether primary or metastatic', 6),
]

CERTAINTIES = [
    ('provisional', 'Provisional', 'Working clinical diagnosis pending further confirmation', 1),
    ('differential', 'Differential', 'Considered among differential diagnoses', 2),
    ('confirmed', 'Confirmed', 'Clinically, radiologically, or pathologically confirmed', 3),
    ('refuted', 'Refuted', 'Ruled out following evaluation', 4),
    ('unknown', 'Unknown', 'Diagnostic certainty not documented', 5),
]

BASES_OF_DIAGNOSIS = [
    ('clinical', 'Clinical', False, False, 1),
    ('radiological', 'Radiological', False, False, 2),
    ('cytological', 'Cytological', True, False, 3),
    ('histopathological', 'Histopathological', True, False, 4),
    ('immunophenotypic', 'Immunophenotypic', True, False, 5),
    ('molecular', 'Molecular', True, False, 6),
    ('other', 'Other', False, False, 7),
    ('not_established', 'Not established', False, True, 8),
]

CLINICAL_STATUSES = [
    ('active', 'Active', '●', 'status-active', 1),
    ('inactive', 'Inactive', '○', 'status-inactive', 2),
    ('remission', 'Remission', '◆', 'status-remission', 3),
    ('resolved', 'Resolved', '✓', 'status-resolved', 4),
    ('unknown', 'Unknown', '?', 'status-unknown', 5),
]

HISTOPATHOLOGY_AVAILABILITIES = [
    ('available', 'Available', True, 1),
    ('pending', 'Pending', False, 2),
    ('not_performed', 'Not performed', False, 3),
    ('inconclusive', 'Inconclusive', False, 4),
    ('unknown', 'Unknown', False, 5),
]

HISTOLOGICAL_GRADES = [
    ('g1', 'Grade 1', 'WHO / Three-tier', 1),
    ('g2', 'Grade 2', 'WHO / Three-tier', 2),
    ('g3', 'Grade 3', 'WHO / Three-tier', 3),
    ('g4', 'Grade 4', 'CNS WHO / Four-tier', 4),
    ('low_grade', 'Low grade', 'Two-tier', 5),
    ('high_grade', 'High grade', 'Two-tier', 6),
    ('not_assessed', 'Not assessed', 'General', 7),
    ('not_applicable', 'Not applicable', 'General', 8),
    ('unknown', 'Unknown', 'General', 9),
]

LOCAL_ANATOMICAL_SITES = [
    # (site_name, anatomical_system, display_order, laterality_applicable, subsites)
    ('Breast', 'Breast', 10, True, [
        'Upper outer quadrant', 'Upper inner quadrant', 'Lower outer quadrant',
        'Lower inner quadrant', 'Central portion / retroareolar', 'Nipple / areola',
        'Axillary tail', 'Overlapping lesion', 'Unspecified subsite',
    ]),
    ('Lung', 'Thoracic', 20, True, [
        'Upper lobe', 'Middle lobe', 'Lower lobe', 'Main bronchus',
        'Overlapping lesion', 'Unspecified subsite',
    ]),
    ('Oral cavity', 'Head & Neck', 30, True, [
        'Lip', 'Oral tongue (anterior 2/3)', 'Buccal mucosa', 'Floor of mouth',
        'Hard palate', 'Upper gingiva / alveolar ridge', 'Lower gingiva / alveolar ridge',
        'Retromolar trigone', 'Unspecified subsite',
    ]),
    ('Oropharynx', 'Head & Neck', 40, True, [
        'Base of tongue', 'Tonsil / tonsillar fossa', 'Soft palate', 'Uvula',
        'Posterior pharyngeal wall', 'Vallecula', 'Unspecified subsite',
    ]),
    ('Nasopharynx', 'Head & Neck', 50, True, [
        'Fossa of Rosenmuller', 'Posterior wall', 'Lateral wall', 'Roof', 'Unspecified subsite',
    ]),
    ('Hypopharynx', 'Head & Neck', 60, True, [
        'Pyriform sinus', 'Postcricoid region', 'Posterior hypopharyngeal wall', 'Unspecified subsite',
    ]),
    ('Larynx', 'Head & Neck', 70, True, [
        'Supraglottis', 'Glottis', 'Subglottis', 'Laryngeal cartilage', 'Unspecified subsite',
    ]),
    ('Oesophagus', 'Gastrointestinal', 80, False, [
        'Cervical oesophagus', 'Upper thoracic oesophagus', 'Middle thoracic oesophagus',
        'Lower thoracic oesophagus', 'Gastro-oesophageal junction', 'Unspecified subsite',
    ]),
    ('Stomach', 'Gastrointestinal', 90, False, [
        'Cardia', 'Fundus', 'Body', 'Antrum', 'Pylorus', 'Lesser curvature',
        'Greater curvature', 'Unspecified subsite',
    ]),
    ('Colon', 'Gastrointestinal', 100, False, [
        'Caecum', 'Appendix', 'Ascending colon', 'Hepatic flexure',
        'Transverse colon', 'Splenic flexure', 'Descending colon',
        'Sigmoid colon', 'Unspecified subsite',
    ]),
    ('Rectum', 'Gastrointestinal', 110, False, [
        'Upper rectum', 'Middle rectum', 'Lower rectum', 'Rectosigmoid junction', 'Unspecified subsite',
    ]),
    ('Anal canal', 'Gastrointestinal', 120, False, [
        'Anal canal', 'Anal margin / perianal skin', 'Cloacogenic zone', 'Unspecified subsite',
    ]),
    ('Liver', 'Hepatobiliary', 130, False, [
        'Left lobe', 'Right lobe', 'Caudate lobe', 'Intrahepatic bile ducts', 'Unspecified subsite',
    ]),
    ('Pancreas', 'Hepatobiliary', 140, False, [
        'Head of pancreas', 'Uncinate process', 'Neck of pancreas',
        'Body of pancreas', 'Tail of pancreas', 'Unspecified subsite',
    ]),
    ('Cervix uteri', 'Gynaecological', 150, False, [
        'Ectocervix', 'Endocervix', 'Squamocolumnar junction', 'Cervical stump', 'Unspecified subsite',
    ]),
    ('Endometrium', 'Gynaecological', 160, False, [
        'Endometrial cavity', 'Fundus uteri', 'Lower uterine segment / isthmus', 'Unspecified subsite',
    ]),
    ('Ovary', 'Gynaecological', 170, True, [
        'Ovarian cortex / parenchyma', 'Surface epithelium', 'Unspecified subsite',
    ]),
    ('Prostate', 'Genitourinary', 180, False, [
        'Peripheral zone', 'Transition zone', 'Central zone', 'Apex', 'Base', 'Unspecified subsite',
    ]),
    ('Urinary bladder', 'Genitourinary', 190, False, [
        'Trigone', 'Dome', 'Lateral wall', 'Anterior wall', 'Posterior wall',
        'Bladder neck', 'Ureteric orifice', 'Unspecified subsite',
    ]),
    ('Kidney', 'Genitourinary', 200, True, [
        'Renal cortex / parenchyma', 'Upper pole', 'Interpolary / mid-pole',
        'Lower pole', 'Renal pelvis', 'Unspecified subsite',
    ]),
    ('Brain', 'Central Nervous System', 210, True, [
        'Frontal lobe', 'Temporal lobe', 'Parietal lobe', 'Occipital lobe',
        'Cerebellum', 'Brainstem', 'Thalamus / basal ganglia', 'Ventricular system',
        'Pineal region', 'Sellar / suprasellar region', 'Meninges (intracranial)',
        'Unspecified subsite',
    ]),
    ('Spinal cord', 'Central Nervous System', 220, False, [
        'Cervical spinal cord', 'Thoracic spinal cord', 'Lumbar spinal cord',
        'Conus medullaris', 'Cauda equina', 'Spinal meninges', 'Unspecified subsite',
    ]),
    ('Bone', 'Musculoskeletal', 230, True, [
        'Craniofacial bones', 'Vertebral column', 'Pelvis / sacrum',
        'Femur', 'Tibia / fibula', 'Humerus', 'Radius / ulna', 'Ribs / sternum / clavicle',
        'Unspecified subsite',
    ]),
    ('Soft tissue', 'Musculoskeletal', 240, True, [
        'Head and neck soft tissue', 'Upper limb / shoulder', 'Lower limb / hip',
        'Trunk / chest wall / abdominal wall', 'Retroperitoneum', 'Pelvis', 'Unspecified subsite',
    ]),
    ('Skin', 'Cutaneous', 250, True, [
        'Scalp and neck', 'Face', 'Ear / external auricle', 'Trunk',
        'Upper limb / shoulder', 'Lower limb / hip', 'Acral / palm / sole', 'Unspecified subsite',
    ]),
    ('Lymph node', 'Haematolymphoid', 260, True, [
        'Cervical lymph nodes', 'Supraclavicular lymph nodes', 'Axillary lymph nodes',
        'Mediastinal lymph nodes', 'Retroperitoneal / para-aortic lymph nodes',
        'Pelvic / iliac lymph nodes', 'Inguinal lymph nodes', 'Multiple nodal regions',
        'Unspecified subsite',
    ]),
    ('Bone marrow', 'Haematolymphoid', 270, False, [
        'Bone marrow (general)', 'Iliac crest aspirate / trephine site',
    ]),
    ('Unknown primary', 'Unknown / Occult', 990, False, [
        'Occult primary site',
    ]),
]


def ensure_reference_lookups():
    """Idempotently populate core clinical reference tables and Phase 1 local anatomical sites."""
    for code, desc, order in BEHAVIOURS:
        TumourBehaviour.objects.update_or_create(
            code=code,
            defaults={'description': desc, 'display_order': order, 'is_active': True},
        )

    for code, name, desc, order in CERTAINTIES:
        DiagnosticCertainty.objects.update_or_create(
            code=code,
            defaults={'name': name, 'description': desc, 'display_order': order, 'is_active': True},
        )

    for code, name, req_path, is_non_est, order in BASES_OF_DIAGNOSIS:
        BasisOfDiagnosis.objects.update_or_create(
            code=code,
            defaults={
                'name': name,
                'requires_pathology_evidence': req_path,
                'is_non_established': is_non_est,
                'display_order': order,
                'is_active': True,
            },
        )

    for code, name, sym, css, order in CLINICAL_STATUSES:
        ClinicalStatus.objects.update_or_create(
            code=code,
            defaults={
                'name': name,
                'badge_symbol': sym,
                'css_badge_class': css,
                'display_order': order,
                'is_active': True,
            },
        )

    for code, name, allows, order in HISTOPATHOLOGY_AVAILABILITIES:
        HistopathologyAvailability.objects.update_or_create(
            code=code,
            defaults={
                'name': name,
                'allows_histology_selection': allows,
                'display_order': order,
                'is_active': True,
            },
        )

    for code, name, system, order in HISTOLOGICAL_GRADES:
        HistologicalGrade.objects.update_or_create(
            code=code,
            defaults={
                'name': name,
                'grading_system': system,
                'display_order': order,
                'is_active': True,
            },
        )

    for site_name, system, order, lat_app, subsites in LOCAL_ANATOMICAL_SITES:
        site, _ = AnatomicalSite.objects.get_or_create(
            site_name=site_name,
            defaults={
                'anatomical_system': system,
                'display_order': order,
                'laterality_applicable': lat_app,
                'is_active': True,
                'terminology_source': 'LOCAL_PHASE1',
            },
        )
        for idx, sub_name in enumerate(subsites, start=1):
            AnatomicalSubsite.objects.get_or_create(
                anatomical_site=site,
                subsite_name=sub_name,
                defaults={
                    'display_order': idx * 10,
                    'is_active': True,
                    'terminology_source': 'LOCAL_PHASE1',
                },
            )


def seed_validated_clinical_aliases():
    """
    Seed clinically validated abbreviations ONLY when the exact official target codes
    exist in the imported terminology database. Never fabricates unvalidated mappings.
    """
    validated_hist_aliases = [
        ('SCC', '8070/3', 'Squamous cell carcinoma, NOS', 'Clinically validated oncology abbreviation for 8070/3'),
        ('DLBCL', '9680/3', 'Diffuse large B-cell lymphoma', 'Clinically validated WHO haematolymphoid abbreviation'),
        ('GBM', '9440/3', 'Glioblastoma', 'Clinically validated CNS tumour abbreviation'),
        ('SCLC', '8041/3', 'Small cell carcinoma, NOS', 'Clinically validated abbreviation; confirm pulmonary site separately'),
        ('IDC', '8500/3', 'Invasive breast carcinoma, NST', 'Clinically validated breast carcinoma abbreviation'),
        ('NST', '8500/3', 'Invasive carcinoma of no special type', 'Clinically validated breast carcinoma abbreviation'),
    ]
    for alias, combined_code, full_name, notes in validated_hist_aliases:
        term = HistologyTerm.objects.filter(
            histology_code__combined_code=combined_code,
            is_preferred=True,
            is_active=True,
        ).first()
        if term:
            HistologyAlias.objects.get_or_create(
                alias_lower=alias.lower(),
                histology_term=term,
                defaults={
                    'alias': alias,
                    'full_name': full_name,
                    'is_validated': True,
                    'is_active': True,
                    'clinical_notes': notes,
                    'validated_by': 'system_seed',
                    'validated_at': timezone.now(),
                },
            )

    validated_icd11_synonyms = [
        ('5A11', 'T2DM', 'abbreviation', 'Clinically validated abbreviation for Type 2 diabetes mellitus'),
        ('BA00', 'HTN', 'abbreviation', 'Clinically validated abbreviation for Essential hypertension'),
        ('GB61', 'CKD', 'abbreviation', 'Clinically validated abbreviation for Chronic kidney disease'),
    ]
    for code, syn, syn_type, notes in validated_icd11_synonyms:
        ent = ICD11Entity.objects.filter(code=code, is_selectable=True, is_active=True).first()
        if ent:
            ICD11Synonym.objects.get_or_create(
                icd11_entity=ent,
                synonym_term_lower=syn.lower(),
                defaults={
                    'synonym_term': syn,
                    'synonym_type': syn_type,
                    'is_validated': True,
                    'is_active': True,
                    'notes': notes,
                    'created_by': 'system_seed',
                },
            )

