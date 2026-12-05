"""
Monthly Preventive Maintenance Plan (form EG-FR-36) — Excel template,
upload parser and importer.

Excel layout expected on upload (sheet "PM Plan"):

    Code | Machine | Frequency | 1 | 2 | 3 | ... | 31
    DR1  | ...     | M         | X |   |   | ...

Any non-empty cell in a day column (X, x, ✓, 1 ...) means "PM planned on that day".
Empty, 0, "-" or "no" means not planned.
"""
import calendar
import io
from datetime import date

from django.db import transaction
from django.utils import timezone
from openpyxl import Workbook, load_workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter

from .models import Asset, PMMonthlyPlan, PMPlanDay, PMPlanItem

MAX_UPLOAD_BYTES = 2 * 1024 * 1024      # 2 MB
MAX_MACHINE_ROWS = 500
SHEET_NAME = 'PM Plan'
HEADER_SCAN_ROWS = 30
NOT_PLANNED_MARKERS = {'', '0', '-', '–', 'no', 'n', 'false', 'none', 'n/a'}


class PlanParseError(Exception):
    """Raised when the uploaded workbook cannot be understood.
    `.problems` holds a list of human-readable messages."""
    def __init__(self, problems):
        if isinstance(problems, str):
            problems = [problems]
        self.problems = problems
        super().__init__('; '.join(problems))


# ── Machine list taken from the paper plan EG-FR-36 (Rev.2) ────────────────
# Codes and frequency letters are copied exactly as they appear in the PDF
# text. Arabic right-to-left text can scramble the order of letters/digits when
# extracted, so the plant should verify every code against its master list
# before the first upload (the Instructions sheet says so).
def _machine_list():
    rows = []
    for n in range(1, 7):
        rows.append((f'DR{n}', f'PC Wire Drawing {n} | سحب PC WIRE {n}', '' if n == 4 else 'M'))
    for n in (1, 2):
        rows.append((f'ST{n}', f'PC Wire Stranding {n} | جدل PC WIRE {n}', '' if n == 2 else 'M'))
    for n in (1, 2):
        rows.append((f'LR{n}', f'PC Single Wire {n}', 'M'))
    thick_freq = {1: 'M', 2: '', 3: 'M', 4: 'M', 5: ''}
    for n in range(1, 6):
        rows.append((f'{n}0SDO', f'Thick Steel Drawing {n} | سحب الصلب السميك {n}', thick_freq[n]))
    rows.append(('11SDO', 'Thin Steel Drawing 1 | سحب الصلب الرفيع 1', ''))
    rows.append(('12SDO', 'Thin Steel Drawing 2 | سحب الصلب الرفيع 2', 'M'))
    rows.append(('030SS', 'Steel Stranding 3 | جدل الصلب 3', 'M'))
    rows.append(('GL0', 'Galvanizing Line 1 | خط الجلفنة 1', 'H Y'))
    rows.append(('GL1', 'Galvanizing Line 2 | خط الجلفنة 2', 'H Y'))
    rows.append(('PCKLINE', 'Pickling Line', 'M'))
    rows.append(('BO010', 'Boiler', 'M'))
    rows.append(('1QL', 'Quality Lab 1 | معمل الجودة 1', ''))
    rows.append(('2QL', 'Quality Lab 2 | معمل الجودة 2', ''))
    rows.append(('01WSS', 'Saw | المنشار', ''))
    rows.append(('01WSD', 'Drill | المثقاب', ''))
    for n in (1, 2):
        rows.append((f'WSL0{n}', f'Lathe {n} | المخرطة {n}', 'Y'))
    for n in range(1, 11):
        rows.append((f'{n:02d}OHC', f'Overhead Crane {n} | الونش العلوي {n}', 'Y'))
    for n in range(1, 17):
        rows.append((f'{n:02d}WCP', f'Water Pump {n} | طلمبة المياة {n}', 'Y'))
    for n in range(1, 8):
        rows.append((f'ACA{n:02d}', f'Air Compressor {n} | ضاغط الهواء {n}', 'H M'))
    for n in range(1, 6):
        rows.append((f'{n:02d}CTT', f'Cooling Tower {n} | برج التبريد {n}', ''))
    for n in range(2, 6):
        rows.append((f'PCR0{n}0', f'Packing Machine R{n} | ماكينة التغليف R{n}', 'Y'))
    rows.append(('1PST', 'Packing Press | المكبس التغليف', 'Y'))
    return rows


MACHINE_LIST = _machine_list()


# ── Template ───────────────────────────────────────────────────────────────
def build_template(year, month, with_machines=True):
    """Return the bytes of an .xlsx template for the given month."""
    dim = calendar.monthrange(year, month)[1]
    month_name = dict(PMMonthlyPlan.MONTH_CHOICES)[month]

    font = 'Arial'
    f_title = Font(name=font, size=14, bold=True, color='FFFFFF')
    f_head = Font(name=font, size=10, bold=True, color='FFFFFF')
    f_body = Font(name=font, size=10)
    f_note = Font(name=font, size=9, italic=True, color='555555')
    fill_title = PatternFill('solid', start_color='1A1A2E')
    fill_head = PatternFill('solid', start_color='2563EB')
    fill_weekend = PatternFill('solid', start_color='E5E7EB')
    fill_na = PatternFill('solid', start_color='9CA3AF')
    thin = Side(style='thin', color='CBD5E1')
    border = Border(left=thin, right=thin, top=thin, bottom=thin)
    center = Alignment(horizontal='center', vertical='center')

    wb = Workbook()
    ws = wb.active
    ws.title = SHEET_NAME

    ws['A1'] = f'Preventive Maintenance Plan — {month_name} {year}   (Form EG-FR-36)'
    ws['A1'].font = f_title
    ws['A1'].alignment = Alignment(vertical='center')
    for col in range(1, 4 + 31):
        ws.cell(row=1, column=col).fill = fill_title
    ws.row_dimensions[1].height = 26
    ws['A2'] = ('Put an X in the day columns when the PM is planned for that machine. '
                'Grey columns are Fridays/Saturdays; dark grey columns do not exist in this month.')
    ws['A2'].font = f_note

    header_row = 4
    for col, text in enumerate(['Code', 'Machine', 'Frequency'], start=1):
        c = ws.cell(row=header_row, column=col, value=text)
        c.font, c.fill, c.border, c.alignment = f_head, fill_head, border, center
    for d in range(1, 32):
        c = ws.cell(row=header_row, column=3 + d, value=d)   # numeric day headers
        c.font, c.fill, c.border, c.alignment = f_head, fill_head, border, center

    machines = MACHINE_LIST if with_machines else []
    last_row = header_row + max(len(machines), 1)
    for r_off, (code, name, freq) in enumerate(machines, start=1):
        r = header_row + r_off
        for col, val in enumerate((code, name, freq), start=1):
            c = ws.cell(row=r, column=col, value=val or None)
            c.font, c.border = f_body, border
    for r in range(header_row + 1, last_row + 1):
        for d in range(1, 32):
            c = ws.cell(row=r, column=3 + d)
            c.font, c.border, c.alignment = f_body, border, center
            if d > dim:
                c.fill = fill_na
            elif date(year, month, d).weekday() in (4, 5):
                c.fill = fill_weekend

    ws.column_dimensions['A'].width = 12
    ws.column_dimensions['B'].width = 44
    ws.column_dimensions['C'].width = 11
    for d in range(1, 32):
        ws.column_dimensions[get_column_letter(3 + d)].width = 4.2
    ws.freeze_panes = ws.cell(row=header_row + 1, column=4)

    # Instructions sheet (legend + one example row — the example is NOT on the data sheet)
    wi = wb.create_sheet('Instructions')
    wi.column_dimensions['A'].width = 26
    wi.column_dimensions['B'].width = 90
    lines = [
        ('How to use this file', None),
        ('1. Edit sheet "PM Plan"', 'Edit only the Code / Machine / Frequency columns and the day columns (1–31).'),
        ('2. Mark planned days', 'Type X (or ✓ or 1) in the day column when the PM is planned. Leave blank when not planned.'),
        ('3. Add / remove machines', 'Add a new row for a new machine. Delete a row (or leave days blank) to drop it.'),
        ('4. Keep the header row', 'Do not rename the headers "Code", "Machine", "Frequency" or the day numbers 1–31.'),
        ('5. Upload', 'In AssetDigit open PM Monthly Plan → Upload Plan, choose the month and this file.'),
        ('Verify the codes', 'The machine codes and frequency letters in this template were copied from the PDF of form '
                             'EG-FR-36. Arabic right-to-left text can scramble letters/digits, so check every code '
                             'against your master equipment list before the first upload.'),
        ('Linking to Assets', 'If a Code exactly matches an Asset ID already registered in AssetDigit, the plan row is '
                              'linked to that asset automatically.'),
        ('Re-uploading a month', 'You can upload the same month again. New days are added; days still "Planned" that you '
                                 'removed are deleted; days already Completed / Not Done are never touched.'),
        ('', ''),
        ('Example row', None),
        ('Code', 'DR1'),
        ('Machine', 'PC Wire Drawing 1'),
        ('Frequency', 'M'),
        ('Days', 'X in columns 5, 12, 19 and 26 → PM planned on the 5th, 12th, 19th and 26th'),
    ]
    for r, (a, b) in enumerate(lines, start=1):
        ca = wi.cell(row=r, column=1, value=a)
        ca.font = Font(name=font, size=11 if b is None else 10, bold=True)
        if b is not None:
            cb = wi.cell(row=r, column=2, value=b)
            cb.font = f_body
            cb.alignment = Alignment(wrap_text=True, vertical='top')
            ca.alignment = Alignment(vertical='top')

    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


# ── Parser ─────────────────────────────────────────────────────────────────
def _text(v):
    return '' if v is None else str(v).strip()


def _as_day(v):
    """Return int 1..31 if the header cell represents a day number, else None."""
    if isinstance(v, bool):
        return None
    if isinstance(v, (int, float)):
        return int(v) if float(v).is_integer() and 1 <= int(v) <= 31 else None
    s = _text(v)
    return int(s) if s.isdigit() and 1 <= int(s) <= 31 else None


def _is_marked(v):
    if v is None:
        return False
    if isinstance(v, (int, float)) and not isinstance(v, bool):
        return v != 0
    return _text(v).lower() not in NOT_PLANNED_MARKERS


def parse_plan_workbook(file_obj, year, month):
    """
    Read an uploaded .xlsx and return (rows, warnings).
    rows = [{'code', 'name', 'freq', 'days': sorted list of day numbers}]
    Raises PlanParseError with a list of problems when the file is unusable.
    """
    dim = calendar.monthrange(year, month)[1]
    try:
        wb = load_workbook(file_obj, read_only=True, data_only=True)
    except Exception:
        raise PlanParseError('The file could not be read. Please upload a valid Excel .xlsx file.')

    ws = wb[SHEET_NAME] if SHEET_NAME in wb.sheetnames else wb.worksheets[0]
    all_rows = list(ws.iter_rows(values_only=True))
    wb.close()

    # find header row
    header_idx = code_col = name_col = freq_col = None
    day_cols = {}
    for i, row in enumerate(all_rows[:HEADER_SCAN_ROWS]):
        labels = [_text(c).lower() for c in row]
        if 'code' in labels or 'machine code' in labels:
            header_idx = i
            code_col = labels.index('code') if 'code' in labels else labels.index('machine code')
            for cand in ('machine', 'machine name', 'name'):
                if cand in labels:
                    name_col = labels.index(cand)
                    break
            for cand in ('frequency', 'freq'):
                if cand in labels:
                    freq_col = labels.index(cand)
                    break
            for j, cell in enumerate(row):
                d = _as_day(cell)
                if d is not None and d not in day_cols:
                    day_cols[d] = j
            break
    if header_idx is None:
        raise PlanParseError('Header row not found. The sheet must have a header row containing "Code", "Machine" '
                             'and the day numbers 1–31. Download the template to see the expected layout.')
    if not day_cols:
        raise PlanParseError('No day columns found. The header row must contain the day numbers 1, 2, 3 … 31.')

    problems, warnings = [], []
    merged = {}                     # code -> row dict (to detect duplicates)
    ignored_marks = 0
    data_rows = all_rows[header_idx + 1:]
    if len(data_rows) > MAX_MACHINE_ROWS + 200:
        raise PlanParseError(f'The sheet has too many rows (limit is {MAX_MACHINE_ROWS} machines).')

    for offset, row in enumerate(data_rows, start=header_idx + 2):   # offset == Excel row number
        def cell(idx):
            return row[idx] if idx is not None and idx < len(row) else None

        code = _text(cell(code_col))
        marked = [d for d, j in day_cols.items() if _is_marked(cell(j))]
        if not code:
            if marked:
                problems.append(f'Row {offset}: days are marked but the Code is empty.')
            continue
        if len(code) > 50:
            problems.append(f'Row {offset}: code "{code[:20]}…" is longer than 50 characters.')
            continue
        valid_days = sorted(d for d in marked if d <= dim)
        ignored_marks += len([d for d in marked if d > dim])

        name = _text(cell(name_col))[:200]
        freq = _text(cell(freq_col))[:20]
        if code in merged:
            warnings.append(f'Row {offset}: code "{code}" appears more than once — the days were merged.')
            merged[code]['days'] = sorted(set(merged[code]['days']) | set(valid_days))
            merged[code]['name'] = merged[code]['name'] or name
            merged[code]['freq'] = merged[code]['freq'] or freq
        else:
            merged[code] = {'code': code, 'name': name, 'freq': freq, 'days': valid_days}

    if problems:
        raise PlanParseError(problems[:15] + (['… and more'] if len(problems) > 15 else []))
    rows = list(merged.values())
    if not rows:
        raise PlanParseError('No machines found below the header row.')
    if len(rows) > MAX_MACHINE_ROWS:
        raise PlanParseError(f'Too many machines ({len(rows)}). The limit is {MAX_MACHINE_ROWS}.')
    if ignored_marks:
        warnings.append(f'{ignored_marks} mark(s) in columns beyond the last day of the month were ignored.')
    if not any(r['days'] for r in rows):
        warnings.append('No planned days were found in any row — check that you typed X in the day columns.')
    return rows, warnings


# ── Importer ───────────────────────────────────────────────────────────────
@transaction.atomic
def import_plan(year, month, rows, user, filename=''):
    """
    Create or merge the plan for (year, month). Never touches days that are
    already Completed / Not Done. Returns (plan, summary_dict).
    """
    plan, created = PMMonthlyPlan.objects.get_or_create(
        year=year, month=month,
        defaults={'uploaded_by': user, 'source_filename': filename[:255]})
    if not created:
        plan.source_filename = filename[:255] or plan.source_filename
        plan.uploaded_by = user
        plan.save(update_fields=['source_filename', 'uploaded_by', 'updated_at'])

    assets = {a.asset_id.strip().lower(): a for a in Asset.objects.all()}
    existing_items = {i.machine_code: i for i in plan.items.all()}
    summary = {'plan_created': created, 'items_created': 0, 'items_updated': 0,
               'days_added': 0, 'days_removed': 0, 'days_kept_locked': 0, 'linked_assets': 0}

    for order, r in enumerate(rows, start=1):
        item = existing_items.get(r['code'])
        if item is None:
            item = PMPlanItem(plan=plan, machine_code=r['code'])
            summary['items_created'] += 1
        else:
            summary['items_updated'] += 1
        if r['name']:
            item.machine_name = r['name']
        if r['freq']:
            item.frequency = r['freq']
        item.sort_order = order
        asset = assets.get(r['code'].lower())
        if asset and item.asset_id is None:
            item.asset = asset
            summary['linked_assets'] += 1
        item.save()

        wanted = {date(year, month, d) for d in r['days']}
        current = {d.date: d for d in item.days.all()}
        for dt, obj in current.items():
            if dt in wanted:
                continue
            if obj.status == 'Planned':
                obj.delete()
                summary['days_removed'] += 1
            else:
                summary['days_kept_locked'] += 1
        new_days = [PMPlanDay(item=item, date=dt) for dt in sorted(wanted) if dt not in current]
        PMPlanDay.objects.bulk_create(new_days)
        summary['days_added'] += len(new_days)
    return plan, summary


# ── Export of one month with execution data (audit evidence) ───────────────
def build_export(plan):
    wb = Workbook()
    font = 'Arial'
    head_font = Font(name=font, size=10, bold=True, color='FFFFFF')
    head_fill = PatternFill('solid', start_color='1A1A2E')
    body = Font(name=font, size=10)
    wrap = Alignment(wrap_text=True, vertical='top')

    ws = wb.active
    ws.title = 'Execution Log'
    ws.append([f'Preventive Maintenance — {plan.month_name} {plan.year}   ({plan.form_number} Rev.{plan.revision})'])
    ws['A1'].font = Font(name=font, size=12, bold=True)
    ws.append([])
    cols = ['Date', 'Code', 'Machine', 'Frequency', 'Status', 'Mechanical activities',
            'Electrical activities', 'Performed by', 'Spare parts used', 'Recorded by (user)',
            'Recorded at', 'Notes']
    ws.append(cols)
    for c in range(1, len(cols) + 1):
        cell = ws.cell(row=3, column=c)
        cell.font, cell.fill = head_font, head_fill

    sp = wb.create_sheet('Spare Parts')
    sp_cols = ['Date', 'Code', 'Machine', 'Part name', 'Part code', 'Quantity', 'Unit', 'Remarks']
    sp.append(sp_cols)
    for c in range(1, len(sp_cols) + 1):
        cell = sp.cell(row=1, column=c)
        cell.font, cell.fill = head_font, head_fill

    days = (PMPlanDay.objects.filter(item__plan=plan)
            .select_related('item', 'recorded_by').prefetch_related('spare_parts')
            .order_by('date', 'item__sort_order', 'item__machine_code'))
    for d in days:
        parts = list(d.spare_parts.all())
        parts_text = '; '.join(f'{p.part_name} x{p.quantity:g} {p.unit}' for p in parts)
        rec_by = ''
        if d.recorded_by:
            rec_by = d.recorded_by.get_full_name() or d.recorded_by.username
        rec_at = timezone.localtime(d.completed_at).strftime('%Y-%m-%d %H:%M') if d.completed_at else ''
        ws.append([d.date.isoformat(), d.item.machine_code, d.item.machine_name, d.item.frequency,
                   d.display_status, d.mechanical_activities, d.electrical_activities,
                   d.performed_by, parts_text, rec_by, rec_at, d.notes])
        for p in parts:
            sp.append([d.date.isoformat(), d.item.machine_code, d.item.machine_name, p.part_name,
                       p.part_code, float(p.quantity), p.unit, p.remarks])

    for sheet, widths in ((ws, [11, 11, 34, 10, 11, 40, 40, 22, 36, 20, 17, 30]),
                          (sp, [11, 11, 34, 30, 14, 10, 8, 30])):
        for i, w in enumerate(widths, start=1):
            sheet.column_dimensions[get_column_letter(i)].width = w
        for row in sheet.iter_rows(min_row=2 if sheet is sp else 4):
            for c in row:
                c.font = body
                c.alignment = wrap
    ws.freeze_panes = 'A4'
    sp.freeze_panes = 'A2'

    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()
