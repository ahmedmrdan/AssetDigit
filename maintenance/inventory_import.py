"""
Excel import of spare parts.

* Reads every sheet of the workbook; a sheet whose name contains "elec" / "كهرب" is the Electrical
  store, "mech" / "ميكا" the Mechanical store, any other sheet gets the store chosen on the form.
* Finds the header row and the columns by name (English or Arabic synonyms) — no fixed layout needed.
* Nothing is saved until the person has seen the preview.
"""
import io
import re
from decimal import Decimal, InvalidOperation

from openpyxl import Workbook, load_workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

from . import inventory_service as inv
from .models import StockItem

MAX_ROWS = 6000

FIELDS = ['code', 'name', 'category', 'group', 'unit', 'qty', 'min_stock', 'reorder_qty', 'price',
          'location', 'supplier', 'manufacturer', 'part_number', 'critical']

SYN = {
    'code': ['code', 'itemcode', 'item', 'storecode', 'materialcode', 'materialno', 'materialnumber', 'sku', 'stockcode',
             'partno', 'partcode', 'itemno', 'itemnumber', 'كود', 'الكود', 'كودالصنف', 'رقمالصنف', 'كودالمادة', 'رقمالقطعة', 'م'],
    'name': ['name', 'itemname', 'description', 'itemdescription', 'materialdescription', 'partname', 'partdescription', 'details',
             'وصف', 'الوصف', 'اسمالصنف', 'الصنف', 'البيان', 'اسمالقطعة', 'بيانالصنف', 'اسم'],
    'category': ['category', 'store', 'type', 'inventory', 'stocktype', 'section', 'المخزن', 'النوع', 'القسم', 'التصنيف'],
    'group': ['group', 'family', 'class', 'subcategory', 'itemgroup', 'المجموعة', 'الفئة', 'العائلة'],
    'unit': ['unit', 'uom', 'unitofmeasure', 'measure', 'الوحدة', 'وحدةالقياس', 'وحدة'],
    'qty': ['qty', 'quantity', 'onhand', 'stock', 'balance', 'currentstock', 'stockqty', 'instock', 'available', 'الكمية', 'الرصيد', 'الرصيدالحالي', 'كمية', 'المتاح'],
    'min_stock': ['min', 'minimum', 'minstock', 'minqty', 'minlevel', 'reorderlevel', 'reorderpoint', 'safetystock', 'الحدالادنى', 'حدالطلب', 'الحدالأدنى'],
    'reorder_qty': ['reorderqty', 'orderqty', 'orderquantity', 'reorderquantity', 'كميةالطلب', 'كميةإعادةالطلب'],
    'price': ['price', 'unitprice', 'cost', 'unitcost', 'lastprice', 'lastcost', 'avgcost', 'rate', 'السعر', 'سعرالوحدة', 'التكلفة', 'سعر'],
    'location': ['location', 'bin', 'shelf', 'rack', 'binlocation', 'storagelocation', 'position', 'الموقع', 'الرف', 'مكانالتخزين', 'المكان'],
    'supplier': ['supplier', 'vendor', 'suppliername', 'المورد', 'الموردين'],
    'manufacturer': ['manufacturer', 'brand', 'make', 'maker', 'الشركةالمصنعة', 'الماركة', 'الشركة'],
    'part_number': ['partnumber', 'mfrpartno', 'mpn', 'manufacturerpartno', 'oemno', 'oem', 'رقمالمصنع'],
    'critical': ['critical', 'criticalspare', 'iscritical', 'حرج', 'قطعةحرجة', 'حرجة'],
}
_AR_DIGITS = str.maketrans('٠١٢٣٤٥٦٧٨٩٫٬', '0123456789.,')


def _norm(h):
    return re.sub(r'[^0-9a-zA-Z؀-ۿ]', '', str(h or '')).lower()


def _lookup():
    d = {}
    for f, names in SYN.items():
        for n in names:
            d.setdefault(_norm(n), f)
    return d


LOOK = _lookup()


def detect_store(sheet_name):
    n = (sheet_name or '').lower()
    if 'elec' in n or 'كهرب' in n:
        return 'Electrical'
    if 'mech' in n or 'ميكا' in n:
        return 'Mechanical'
    return None


def _num(v):
    """Number from a cell; '' -> None; text like '1,250.50' or '١٢٣' works; junk raises ValueError."""
    if v is None or (isinstance(v, str) and v.strip() in ('', '-', '—', '--')):
        return None
    if isinstance(v, (int, float, Decimal)):
        return Decimal(str(v))
    s = str(v).translate(_AR_DIGITS).strip().replace(' ', '')
    s = re.sub(r'[^\d.,\-]', '', s)
    if s.count(',') and s.count('.'):
        s = s.replace(',', '')
    elif s.count(',') == 1 and len(s.split(',')[1]) != 3:
        s = s.replace(',', '.')
    else:
        s = s.replace(',', '')
    try:
        return Decimal(s)
    except InvalidOperation:
        raise ValueError(str(v))


def _text(v):
    if v is None:
        return ''
    if isinstance(v, float) and v.is_integer():
        v = int(v)
    return str(v).strip()


def read_workbook(fileobj, default_store='Mechanical'):
    """-> (sheets, problems).  sheets = [{name, store, mapping, headers, rows:[{row_no, raw:{field: value}}]}]"""
    try:
        wb = load_workbook(fileobj, read_only=True, data_only=True)
    except Exception:
        return [], ['This is not a valid Excel (.xlsx) file.']
    sheets, problems = [], []
    for ws in wb.worksheets:
        grid = [list(r) for r in ws.iter_rows(min_row=1, max_row=MAX_ROWS + 20, values_only=True)]
        header_idx, best = None, 0
        for i, row in enumerate(grid[:20]):
            hits = {LOOK[_norm(c)] for c in row if c is not None and _norm(c) in LOOK}
            if len(hits) > best:
                best, header_idx = len(hits), i
        if header_idx is None or best < 2:
            if any(any(c is not None for c in r) for r in grid):
                problems.append(f'Sheet "{ws.title}": could not find a header row (need at least a Code/Description column).')
            continue
        headers = grid[header_idx]
        mapping, unmapped = {}, []
        for ci, h in enumerate(headers):
            f = LOOK.get(_norm(h)) if h is not None else None
            if f and f not in mapping:
                mapping[f] = ci
            elif h is not None and str(h).strip():
                unmapped.append(str(h).strip())
        # a sheet with a part-number column but no code column: the part number is the code
        if 'code' not in mapping and 'part_number' in mapping:
            mapping['code'] = mapping.pop('part_number')
        rows = []
        for ri, row in enumerate(grid[header_idx + 1:], start=header_idx + 2):
            if all(c is None or str(c).strip() == '' for c in row):
                continue
            raw = {f: (row[ci] if ci < len(row) else None) for f, ci in mapping.items()}
            rows.append({'row_no': ri, 'raw': raw})
        if len(rows) > MAX_ROWS:
            problems.append(f'Sheet "{ws.title}" has more than {MAX_ROWS} rows — split the file.')
            rows = rows[:MAX_ROWS]
        sheets.append({'name': ws.title, 'store': detect_store(ws.title) or default_store,
                       'store_detected': bool(detect_store(ws.title)), 'mapping': {f: get_column_letter(c + 1) for f, c in mapping.items()},
                       'unmapped': unmapped, 'rows': rows})
    return sheets, problems


def validate(sheets):
    """Turn raw rows into clean rows with errors / warnings and the action to take."""
    existing = {c: pk for c, pk in StockItem.objects.values_list('code', 'pk')}
    seen, out = set(), []
    for sh in sheets:
        if 'code' not in sh['mapping'] or 'name' not in sh['mapping']:
            continue
        for r in sh['rows']:
            raw, errs, warns = r['raw'], [], []
            code, name = _text(raw.get('code')), _text(raw.get('name'))
            if not code and not name:
                continue
            row = {'sheet': sh['name'], 'row_no': r['row_no'], 'code': code, 'name': name}
            if not code:
                errs.append('missing code')
            if not name:
                errs.append('missing description')
            cat = _text(raw.get('category')).lower()
            row['category'] = ('Electrical' if cat.startswith(('elec', 'كهرب')) else 'Mechanical' if cat.startswith(('mech', 'ميكا')) else sh['store'])
            for f in ('group', 'unit', 'location', 'supplier', 'manufacturer', 'part_number'):
                row[f] = _text(raw.get(f))
            row['unit'] = row['unit'] or 'pcs'
            for f in ('qty', 'min_stock', 'reorder_qty', 'price'):
                try:
                    v = _num(raw.get(f))
                    if v is not None and v < 0:
                        errs.append(f'{f} is negative')
                        v = None
                    row[f] = None if v is None else str(v)
                except ValueError as e:
                    errs.append(f'{f}: "{e}" is not a number')
                    row[f] = None
            crit = _text(raw.get('critical')).lower()
            row['critical'] = crit in ('1', 'y', 'yes', 'true', 'x', '✓', 'نعم', 'حرج', 'حرجة')
            if code in seen:
                errs.append('duplicate code in the file')
            seen.add(code)
            if row.get('qty') and Decimal(row['qty']) > 0 and not row.get('price'):
                warns.append('has stock but no price — value will be 0')
            row['action'] = 'error' if errs else ('update' if code in existing else 'create')
            row['errors'], row['warnings'] = errs, warns
            out.append(row)
    return out


def summarize(rows):
    s = {'create': 0, 'update': 0, 'error': 0, 'warn': 0, 'value': Decimal('0'), 'mech': 0, 'elec': 0}
    for r in rows:
        s[r['action']] += 1
        s['warn'] += bool(r['warnings'])
        if r['action'] == 'create':
            s['mech' if r['category'] == 'Mechanical' else 'elec'] += 1
            if r.get('qty') and r.get('price'):
                s['value'] += Decimal(r['qty']) * Decimal(r['price'])
    return s


def commit(rows, user, qty_mode='ignore'):
    """qty_mode for items that already exist: 'ignore' (keep system stock) or 'set' (adjust to the file)."""
    made = upd = adj = 0
    for r in rows:
        if r['action'] == 'error':
            continue
        qty = Decimal(r['qty']) if r.get('qty') else None
        price = Decimal(r['price']) if r.get('price') else Decimal('0')
        fields = dict(name=r['name'], category=r['category'], group=r['group'], unit=r['unit'], location=r['location'],
                      supplier=r['supplier'], manufacturer=r['manufacturer'], part_number=r['part_number'])
        if r.get('min_stock') is not None:
            fields['min_stock'] = Decimal(r['min_stock'])
        if r.get('reorder_qty') is not None:
            fields['reorder_qty'] = Decimal(r['reorder_qty'])
        if r['critical']:
            fields['is_critical'] = True
        if r['action'] == 'create':
            it = StockItem.objects.create(code=r['code'], **fields)
            made += 1
            if qty and qty > 0:
                inv.receive(it, qty, price, user=user, reference='IMPORT', note='Opening balance (Excel import)', kind='Opening')
        else:
            it = StockItem.objects.get(code=r['code'])
            for f, v in fields.items():
                if v not in ('', None):
                    setattr(it, f, v)
            it.save()
            upd += 1
            if qty is not None and qty_mode == 'set' and qty != it.on_hand:
                inv.adjust(it, qty, user=user, reason='Excel import — stock set to file quantity')
                adj += 1
    return {'created': made, 'updated': upd, 'adjusted': adj}


def template_workbook():
    wb = Workbook()
    heads = ['Code', 'Description', 'Group', 'Unit', 'Quantity', 'Minimum', 'Reorder qty', 'Unit price', 'Location', 'Supplier', 'Manufacturer', 'Part number', 'Critical (Y/N)']
    examples = {'Mechanical': [['MB-6205', 'Ball bearing 6205-2RS', 'Bearings', 'pcs', 24, 10, 20, 85.5, 'A-01-02', 'SKF Egypt', 'SKF', '6205-2RS', 'Y'],
                               ['MB-GRS-02', 'Lithium grease EP2 (kg)', 'Lubricants', 'kg', 40, 15, 30, 120, 'A-03-01', '', 'Shell', '', 'N']],
                'Electrical': [['EC-CT-25', 'Contactor 25A 380V', 'Contactors', 'pcs', 6, 3, 6, 410, 'E-02-04', 'Schneider Egypt', 'Schneider', 'LC1D25', 'Y'],
                               ['EC-FUS-10', 'Fuse 10A cartridge', 'Fuses', 'pcs', 100, 40, 100, 6.5, 'E-04-01', '', 'Siemens', '', 'N']]}
    first = True
    for name, rows in examples.items():
        ws = wb.active if first else wb.create_sheet()
        first = False
        ws.title = name
        ws.append(heads)
        for r in rows:
            ws.append(r)
        for c in ws[1]:
            c.font = Font(bold=True, color='FFFFFF')
            c.fill = PatternFill('solid', fgColor='1E3A5F')
            c.alignment = Alignment(horizontal='center')
        for i, w in enumerate([14, 36, 16, 8, 10, 10, 11, 11, 12, 18, 16, 16, 12], start=1):
            ws.column_dimensions[get_column_letter(i)].width = w
        ws.freeze_panes = 'A2'
    ws = wb.create_sheet('How to fill')
    for line in ['One sheet per store: name the sheets "Mechanical" and "Electrical" and each part goes to the right store.',
                 'Only Code and Description are required. Everything else is optional.',
                 'Quantity becomes the opening stock, priced at Unit price (that price starts the FIFO cost layer).',
                 'Delete the two example rows before uploading. Column names can be English or Arabic.',
                 'Existing codes are updated (details only) — their stock is not changed unless you choose that on the preview screen.']:
        ws.append([line])
    ws.column_dimensions['A'].width = 120
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()
