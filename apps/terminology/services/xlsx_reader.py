"""
Workbook reader supporting openpyxl (if installed) with a pure-Python stdlib
zipfile + XML streaming fallback so imports work without external dependencies.
"""
import hashlib
import re
import zipfile
import xml.etree.ElementTree as ET
from pathlib import Path

HYPERLINK_RE = re.compile(r'^=?\s*HYPERLINK\(\s*"([^"]+)"', re.IGNORECASE)


def compute_file_sha256(file_path: Path) -> str:
    h = hashlib.sha256()
    with open(file_path, 'rb') as f:
        for chunk in iter(lambda: f.read(65536), b''):
            h.update(chunk)
    return h.hexdigest()


def extract_hyperlink_url(val):
    if val is None:
        return ''
    text = str(val).strip()
    m = HYPERLINK_RE.match(text)
    if m:
        return m.group(1).strip()
    if text.startswith('http://') or text.startswith('https://'):
        return text
    return ''


def _col_index_from_ref(ref: str) -> int:
    letters = ''.join(c for c in ref if c.isalpha())
    idx = 0
    for ch in letters:
        idx = idx * 26 + (ord(ch.upper()) - ord('A') + 1)
    return max(idx - 1, 0)


def iter_xlsx_rows(file_path: Path, sheet_name: str | None = None):
    """
    Yields rows (as Python lists) from the target worksheet (or first worksheet).
    Uses openpyxl in read_only mode when available, else streams XML via zipfile.
    """
    file_path = Path(file_path)
    try:
        import openpyxl  # type: ignore
        wb = openpyxl.load_workbook(file_path, read_only=True, data_only=False)
        try:
            ws = wb[sheet_name] if sheet_name else wb.worksheets[0]
            for row in ws.iter_rows(values_only=True):
                yield list(row)
        finally:
            wb.close()
        return
    except ImportError:
        pass

    with zipfile.ZipFile(file_path, 'r') as z:
        shared_strings = []
        if 'xl/sharedStrings.xml' in z.namelist():
            with z.open('xl/sharedStrings.xml') as f:
                root = ET.parse(f).getroot()
                ns_uri = root.tag.split('}')[0].strip('{')
                t_tag = f'{{{ns_uri}}}t'
                for si in root.findall(f'{{{ns_uri}}}si'):
                    shared_strings.append(''.join(t.text or '' for t in si.iter(t_tag)))

        wb_xml = ET.parse(z.open('xl/workbook.xml')).getroot()
        wb_ns = wb_xml.tag.split('}')[0].strip('{')
        rels_xml = ET.parse(z.open('xl/_rels/workbook.xml.rels')).getroot()
        rel_map = {rel.attrib['Id']: rel.attrib['Target'] for rel in rels_xml}

        target_path = None
        for sheet in wb_xml.iter(f'{{{wb_ns}}}sheet'):
            name = sheet.attrib.get('name', '')
            if sheet_name is None or name == sheet_name:
                rid = next(
                    (v for k, v in sheet.attrib.items() if k.endswith('}id') or k == 'r:id'),
                    None,
                )
                if rid and rid in rel_map:
                    t = rel_map[rid].lstrip('/')
                    target_path = t if t.startswith('xl/') else f'xl/{t}'
                    break

        if not target_path or target_path not in z.namelist():
            raise ValueError(f"Worksheet '{sheet_name or 0}' not found in workbook {file_path.name}.")

        with z.open(target_path) as f:
            ns_uri = None
            for _, elem in ET.iterparse(f, events=('end',)):
                if ns_uri is None:
                    ns_uri = elem.tag.split('}')[0].strip('{')
                if elem.tag == f'{{{ns_uri}}}row':
                    row_vals = {}
                    for c in elem.findall(f'{{{ns_uri}}}c'):
                        ref = c.attrib.get('r', '')
                        c_type = c.attrib.get('t', 'n')
                        v_el = c.find(f'{{{ns_uri}}}v')
                        is_el = c.find(f'{{{ns_uri}}}is')
                        f_el = c.find(f'{{{ns_uri}}}f')
                        val = None
                        if c_type == 's' and v_el is not None and v_el.text is not None:
                            val = shared_strings[int(v_el.text)]
                        elif c_type == 'inlineStr' and is_el is not None:
                            val = ''.join(t.text or '' for t in is_el.iter(f'{{{ns_uri}}}t'))
                        elif c_type == 'str' and v_el is not None:
                            val = v_el.text
                        elif c_type == 'b' and v_el is not None:
                            val = v_el.text == '1'
                        elif f_el is not None and f_el.text:
                            val = f'={f_el.text}'
                        elif v_el is not None:
                            val = v_el.text
                        idx = _col_index_from_ref(ref) if ref else len(row_vals)
                        row_vals[idx] = val
                    max_col = max(row_vals.keys()) if row_vals else -1
                    yield [row_vals.get(i, None) for i in range(max_col + 1)]
                    elem.clear()
