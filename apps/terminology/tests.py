import tempfile
import zipfile
from pathlib import Path
from xml.sax.saxutils import escape

from django.contrib.auth.models import User
from django.core.management import call_command
from django.db.models import ProtectedError
from django.test import Client, TestCase
from django.urls import reverse

from core.models import Role, UserProfile
from diagnosis.models import PatientDiagnosis
from patients.models import Patient
from terminology.models import (
    AnatomicalSite,
    AnatomicalSubsite,
    ClinicalStatus,
    DiagnosticCertainty,
    HistologyAlias,
    HistologyCode,
    HistologyTerm,
    ICD11Entity,
    ICD11Synonym,
    TerminologyImportHistory,
)
from terminology.services.importers import import_histology_workbook, import_icd11_workbook
from terminology.services.reference_seeder import ensure_reference_lookups


def _write_minimal_xlsx(path: Path, sheet_name: str, rows: list[list]):
    """Create a valid minimal .xlsx workbook without requiring external libraries."""
    def col_letter(idx: int) -> str:
        res = ''
        n = idx + 1
        while n > 0:
            n, rem = divmod(n - 1, 26)
            res = chr(65 + rem) + res
        return res

    sheet_rows_xml = []
    for r_idx, row in enumerate(rows, start=1):
        cells = []
        for c_idx, val in enumerate(row):
            ref = f"{col_letter(c_idx)}{r_idx}"
            if isinstance(val, bool):
                cells.append(f'<c r="{ref}" t="b"><v>{1 if val else 0}</v></c>')
            elif val is None:
                cells.append(f'<c r="{ref}" t="inlineStr"><is><t></t></is></c>')
            else:
                cells.append(f'<c r="{ref}" t="inlineStr"><is><t>{escape(str(val))}</t></is></c>')
        sheet_rows_xml.append(f'<row r="{r_idx}">{"".join(cells)}</row>')

    sheet_xml = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
        f'<sheetData>{"".join(sheet_rows_xml)}</sheetData>'
        '</worksheet>'
    )
    wb_xml = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" '
        'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">'
        f'<sheets><sheet name="{escape(sheet_name)}" sheetId="1" r:id="rId1"/></sheets>'
        '</workbook>'
    )
    rels_xml = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
        '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" Target="worksheets/sheet1.xml"/>'
        '</Relationships>'
    )
    root_rels = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
        '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="xl/workbook.xml"/>'
        '</Relationships>'
    )
    content_types = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
        '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
        '<Default Extension="xml" ContentType="application/xml"/>'
        '<Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/>'
        '<Override PartName="/xl/worksheets/sheet1.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>'
        '</Types>'
    )
    with zipfile.ZipFile(path, 'w', zipfile.ZIP_DEFLATED) as z:
        z.writestr('[Content_Types].xml', content_types)
        z.writestr('_rels/.rels', root_rels)
        z.writestr('xl/workbook.xml', wb_xml)
        z.writestr('xl/_rels/workbook.xml.rels', rels_xml)
        z.writestr('xl/worksheets/sheet1.xml', sheet_xml)


ICD11_HEADERS = [
    'Foundation URI', 'Linearization URI', 'Code', 'BlockId', 'Title',
    'ClassKind', 'DepthInKind', 'IsResidual', 'ChapterNo', 'BrowserLink',
    'isLeaf', 'Primary tabulation', 'Grouping1', 'Version:2025 Test',
]


class TerminologyImportAndSearchTests(TestCase):
    def setUp(self):
        ensure_reference_lookups()
        self.tmpdir = tempfile.TemporaryDirectory()
        self.tmp = Path(self.tmpdir.name)
        self.user = User.objects.create_user('term_user', password='pw123')
        role = Role.objects.create(role_id=10, role_name='TermAdmin', cap_manage_terminology=True, cap_view_patients=True)
        UserProfile.objects.create(user=self.user, role=role)
        self.client = Client()
        self.client.force_login(self.user)

    def tearDown(self):
        self.tmpdir.cleanup()

    def _sample_icd11_rows(self):
        return [
            ICD11_HEADERS,
            ['http://id.who.int/ent/ch2', 'http://id.who.int/mms/ch2', '', '', 'Neoplasms', 'chapter', '1', 'False', '02', '=HYPERLINK("https://icd.who.int/browse/2","browser")', 'False', '', ''],
            ['http://id.who.int/ent/b1', 'http://id.who.int/mms/b1', '', 'BlockL1-2C6', '- Malignant neoplasms of breast', 'block', '1', 'False', '02', '=HYPERLINK("https://icd.who.int/browse/b1","browser")', 'False', '', ''],
            ['http://id.who.int/ent/2C61', 'http://id.who.int/mms/2C61', '2C61', '', '- - Invasive carcinoma of breast', 'category', '1', 'False', '02', '=HYPERLINK("https://icd.who.int/browse/2c61","browser")', 'False', 'True', 'BlockL1-2C6'],
            ['http://id.who.int/ent/2C61.0', 'http://id.who.int/mms/2C61.0', '2C61.0', '', '- - - Invasive ductal carcinoma of breast', 'category', '2', 'False', '02', '=HYPERLINK("https://icd.who.int/browse/2c610","browser")', 'True', 'True', 'BlockL1-2C6'],
            ['', 'http://id.who.int/mms/2C61.Z', '2C61.Z', '', '- - - Invasive carcinoma of breast, unspecified', 'category', '2', 'True', '02', '=HYPERLINK("https://icd.who.int/browse/2c61z","browser")', 'True', 'True', 'BlockL1-2C6'],
            ['http://id.who.int/ent/chX', 'http://id.who.int/mms/chX', '', '', 'Extension Codes', 'chapter', '1', 'False', 'X', '=HYPERLINK("https://icd.who.int/browse/x","browser")', 'False', '', ''],
            ['http://id.who.int/ent/XS8H', 'http://id.who.int/mms/XS8H', 'XS8H', '', '- None', 'category', '1', 'False', 'X', '=HYPERLINK("https://icd.who.int/browse/xs8h","browser")', 'True', 'False', ''],
        ]

    def _sample_hist_rows(self):
        return [
            ['Value', 'strHistologyBehaviour', 'Preferred', 'label'],
            ['8070', '3', True, 'Squamous cell carcinoma, NOS'],
            ['8070', '3', False, 'Epidermoid carcinoma, NOS'],
            ['8500', '3', True, 'Invasive carcinoma of no special type (C50._) [BREAST ONLY]'],
            ['8500', '3', False, 'Infiltrating duct carcinoma, NOS'],
            ['9680', '3', True, 'Diffuse large B-cell lymphoma, NOS'],
            ['9440', '3', True, 'Glioblastoma, NOS'],
        ]

    def test_icd11_dry_run_and_live_import_and_hierarchy_and_repeat(self):
        xlsx = self.tmp / 'icd11.xlsx'
        _write_minimal_xlsx(xlsx, 'SimpleTabulation-ICD-11-MMS-en', self._sample_icd11_rows())

        dry = import_icd11_workbook(xlsx, dry_run=True)
        self.assertEqual(dry.status, 'dry_run')
        self.assertEqual(dry.imported_count, 7)
        self.assertEqual(ICD11Entity.objects.count(), 0)

        live = import_icd11_workbook(xlsx, dry_run=False)
        self.assertEqual(live.status, 'completed')
        self.assertEqual(live.source_version, '2025 Test')
        self.assertEqual(ICD11Entity.objects.count(), 7)

        # Verify hierarchy & selectability rules
        ch2 = ICD11Entity.objects.get(linearization_uri='http://id.who.int/mms/ch2')
        blk = ICD11Entity.objects.get(linearization_uri='http://id.who.int/mms/b1')
        cat_nonleaf = ICD11Entity.objects.get(code='2C61')
        cat_leaf = ICD11Entity.objects.get(code='2C61.0')
        ext_code = ICD11Entity.objects.get(code='XS8H')

        self.assertFalse(ch2.is_selectable)
        self.assertFalse(blk.is_selectable)
        self.assertTrue(cat_nonleaf.is_selectable)  # Non-leaf category still selectable!
        self.assertTrue(cat_leaf.is_selectable)
        self.assertEqual(cat_leaf.clean_title, 'Invasive ductal carcinoma of breast')
        self.assertEqual(cat_leaf.original_title, '- - - Invasive ductal carcinoma of breast')
        self.assertEqual(cat_leaf.parent_id, cat_nonleaf.id)
        self.assertEqual(cat_nonleaf.parent_id, blk.id)
        self.assertEqual(blk.parent_id, ch2.id)
        self.assertTrue(ext_code.is_extension_code)
        self.assertFalse(ext_code.is_selectable)

        # Repeated identical import skips unchanged without duplicates
        repeat = import_icd11_workbook(xlsx, dry_run=False)
        self.assertEqual(repeat.imported_count, 0)
        self.assertEqual(repeat.updated_count, 0)
        self.assertEqual(repeat.skipped_count, 7)
        self.assertEqual(ICD11Entity.objects.count(), 7)

    def test_icd11_missing_columns_and_invalid_rows(self):
        bad_cols = self.tmp / 'bad_icd_cols.xlsx'
        _write_minimal_xlsx(bad_cols, 'Sheet1', [['Code', 'Title'], ['2C61', 'Breast']])
        hist = import_icd11_workbook(bad_cols)
        self.assertEqual(hist.status, 'failed')
        self.assertGreater(hist.error_count, 0)

        bad_row = self.tmp / 'bad_icd_row.xlsx'
        rows = [ICD11_HEADERS, ['', '', '2C61', '', 'Invalid missing URI', 'invalid_kind', '1', 'False', '02', '', 'True', 'True', '']]
        _write_minimal_xlsx(bad_row, 'Sheet1', rows)
        hist2 = import_icd11_workbook(bad_row)
        self.assertEqual(hist2.status, 'failed')
        self.assertEqual(hist2.error_count, 1)

    def test_histology_import_duplicates_conflicting_and_missing_preferred(self):
        xlsx = self.tmp / 'hist_edge.xlsx'
        rows = [
            ['Value', 'strHistologyBehaviour', 'Preferred', 'label'],
            ['8070', '3', True, 'Squamous cell carcinoma, NOS'],
            ['8070', '3', True, 'Conflicting second preferred'],  # conflict
            ['8070', '3', True, 'Squamous cell carcinoma, NOS'],  # exact duplicate
            ['8140', '3', False, 'Adenocarcinoma without preferred'],  # missing preferred
            ['999', '3', True, 'Invalid 3-digit morph'],  # invalid
            ['8000', '7', True, 'Invalid behaviour code'],  # invalid
        ]
        _write_minimal_xlsx(xlsx, 'Histology3', rows)
        hist = import_histology_workbook(xlsx)
        self.assertEqual(hist.status, 'failed')
        self.assertEqual(hist.error_count, 2)
        self.assertEqual(hist.warning_count, 3)  # duplicate + conflict + missing preferred

    def test_version_update_preserves_historical_diagnosis_references(self):
        icd_v1 = self.tmp / 'icd_v1.xlsx'
        hist_v1 = self.tmp / 'hist_v1.xlsx'
        _write_minimal_xlsx(icd_v1, 'S1', self._sample_icd11_rows())
        _write_minimal_xlsx(hist_v1, 'Histology3', self._sample_hist_rows())
        import_icd11_workbook(icd_v1, source_version='v1')
        import_histology_workbook(hist_v1, source_version='v1')

        pt = Patient.objects.create(mr_no='MR-VER-1', pt_name='Version Test')
        dx = PatientDiagnosis.objects.create(
            patient=pt,
            diagnosis_category=PatientDiagnosis.CATEGORY_SOLID,
            icd11_entity=ICD11Entity.objects.get(code='2C61.0', source_version='v1'),
            diagnostic_certainty=DiagnosticCertainty.objects.get(code='confirmed'),
            clinical_status=ClinicalStatus.objects.get(code='active'),
        )

        # Import v2 with updated title
        rows_v2 = self._sample_icd11_rows()
        rows_v2[0][-1] = 'Version:v2'
        rows_v2[4][4] = '- - - Invasive ductal carcinoma of breast (v2)'
        icd_v2 = self.tmp / 'icd_v2.xlsx'
        _write_minimal_xlsx(icd_v2, 'S1', rows_v2)
        import_icd11_workbook(icd_v2)

        dx.refresh_from_db()
        self.assertEqual(dx.icd11_entity.source_version, 'v1')
        self.assertEqual(dx.selected_diagnosis_term, 'Invasive ductal carcinoma of breast')
        self.assertEqual(ICD11Entity.objects.filter(code='2C61.0').count(), 2)
        # Referenced v1 entity cannot be deleted
        with self.assertRaises(ProtectedError):
            dx.icd11_entity.delete()

    def test_search_apis_and_tree_and_subsites(self):
        icd_xlsx = self.tmp / 'icd.xlsx'
        hist_xlsx = self.tmp / 'hist.xlsx'
        _write_minimal_xlsx(icd_xlsx, 'S1', self._sample_icd11_rows())
        _write_minimal_xlsx(hist_xlsx, 'Histology3', self._sample_hist_rows())
        import_icd11_workbook(icd_xlsx)
        import_histology_workbook(hist_xlsx)

        scc_term = HistologyTerm.objects.get(histology_code__combined_code='8070/3', is_preferred=True)
        HistologyAlias.objects.create(alias='SCC', histology_term=scc_term, is_validated=True, is_active=True)

        ent = ICD11Entity.objects.get(code='2C61.0')
        ICD11Synonym.objects.create(icd11_entity=ent, synonym_term='IDC breast', synonym_type='synonym', is_validated=True)

        # Search ICD-11 by code, name, synonym; extension code XS8H must be excluded
        r_code = self.client.get(reverse('api_icd11_search'), {'q': '2C61.0'}).json()
        self.assertEqual(r_code['results'][0]['code'], '2C61.0')

        r_syn = self.client.get(reverse('api_icd11_search'), {'q': 'IDC breast'}).json()
        self.assertEqual(r_syn['results'][0]['code'], '2C61.0')

        r_ext = self.client.get(reverse('api_icd11_search'), {'q': 'XS8H'}).json()
        self.assertEqual(r_ext['results'], [])

        # Search histology by combined code, morphology code, and validated alias
        r_hcode = self.client.get(reverse('api_histology_search'), {'q': '8070/3'}).json()
        self.assertTrue(r_hcode['results'][0]['is_preferred'])
        self.assertEqual(r_hcode['results'][0]['combined_code'], '8070/3')

        r_alias = self.client.get(reverse('api_histology_search'), {'q': 'SCC'}).json()
        self.assertEqual(r_alias['results'][0]['combined_code'], '8070/3')

        # Hierarchical tree endpoint
        r_tree = self.client.get(reverse('api_icd11_tree')).json()
        self.assertEqual(len(r_tree['nodes']), 1)  # Extension codes hidden by default
        ch_id = r_tree['nodes'][0]['id']
        r_child = self.client.get(reverse('api_icd11_tree'), {'parent_id': ch_id}).json()
        self.assertFalse(r_child['nodes'][0]['is_selectable'])

        # Dependent anatomical subsites
        breast = AnatomicalSite.objects.get(site_name='Breast')
        r_sub = self.client.get(reverse('api_anatomical_subsites'), {'site_id': breast.id}).json()
        self.assertTrue(r_sub['laterality_applicable'])
        self.assertTrue(any(s['subsite_name'] == 'Upper outer quadrant' for s in r_sub['subsites']))
